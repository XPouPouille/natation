# -*- coding: utf-8 -*-
"""Sauvegarde / restauration de la base de données.

La base étant SQLite (un seul fichier), la sauvegarde utilise l'API de
backup native de sqlite3 (cohérente même si l'application écrit en même
temps), et la restauration remplace le fichier de façon atomique après
avoir vidé le pool de connexions SQLAlchemy.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import shutil
import sqlite3
import tempfile
import threading

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import FileResponse
from sqlalchemy import select, func
from starlette.background import BackgroundTask

from ..db import DB_PATH, engine, get_session, session_scope
from ..models import Swimmer, Competition, Result, Club, Settings
from .. import import_manager
from .. import scheduler

logger = logging.getLogger("natation.api.backup")
router = APIRouter(prefix="/api/backup", tags=["backup"])

REQUIRED_TABLES = {"clubs", "swimmers", "competitions", "results", "settings", "age_category_rules"}

_restore_lock = threading.Lock()


@router.get("/info")
def backup_info(session=Depends(get_session)):
    size = os.path.getsize(DB_PATH) if os.path.exists(DB_PATH) else 0
    mtime = dt.datetime.fromtimestamp(os.path.getmtime(DB_PATH), tz=dt.timezone.utc) if os.path.exists(DB_PATH) else None

    return {
        "db_size_bytes": size,
        "db_last_modified": mtime,
        "swimmers_count": session.execute(select(func.count()).select_from(Swimmer)).scalar_one(),
        "competitions_count": session.execute(select(func.count()).select_from(Competition)).scalar_one(),
        "results_count": session.execute(select(func.count()).select_from(Result)).scalar_one(),
        "club_count": session.execute(select(func.count()).select_from(Club)).scalar_one(),
    }


@router.get("/export")
def export_backup():
    """Télécharge une copie cohérente de la base SQLite (API de backup sqlite3)."""
    if not os.path.exists(DB_PATH):
        raise HTTPException(status_code=404, detail="Base de données introuvable")

    fd, tmp_path = tempfile.mkstemp(suffix=".db", prefix="natation-export-")
    os.close(fd)

    try:
        src = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        dst = sqlite3.connect(tmp_path)
        with dst:
            src.backup(dst)
        src.close()
        dst.close()
    except Exception as exc:  # noqa: BLE001
        os.remove(tmp_path)
        logger.exception("Echec de l'export de la base")
        raise HTTPException(status_code=500, detail=f"Échec de l'export: {exc}") from exc

    filename = f"natation-backup-{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}.db"

    return FileResponse(
        tmp_path,
        media_type="application/vnd.sqlite3",
        filename=filename,
        background=BackgroundTask(lambda: os.path.exists(tmp_path) and os.remove(tmp_path)),
    )


def _validate_sqlite_file(path: str) -> None:
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise ValueError(f"contrôle d'intégrité SQLite échoué: {integrity}")

        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        conn.close()
    except sqlite3.DatabaseError as exc:
        raise ValueError("le fichier fourni n'est pas une base SQLite valide") from exc

    missing = REQUIRED_TABLES - tables
    if missing:
        raise ValueError(f"fichier incompatible - tables manquantes: {', '.join(sorted(missing))}")


@router.post("/import")
async def import_backup(file: UploadFile = File(...)):
    """Restaure la base à partir d'un fichier exporté précédemment.

    ATTENTION: remplace intégralement les données actuelles. Refusé si un
    import de résultats FFN est en cours."""
    if import_manager.is_running():
        raise HTTPException(status_code=409, detail="Un import de résultats est en cours, réessayez ensuite")

    if not _restore_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Une restauration est déjà en cours")

    try:
        fd, tmp_path = tempfile.mkstemp(suffix=".db", prefix="natation-import-", dir=os.path.dirname(DB_PATH))
        try:
            with os.fdopen(fd, "wb") as f:
                shutil.copyfileobj(file.file, f)

            try:
                _validate_sqlite_file(tmp_path)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

            # Ferme toutes les connexions du pool avant de remplacer le fichier.
            engine.dispose()
            os.replace(tmp_path, DB_PATH)
        except Exception:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            raise

        # Ré-applique la planification (les réglages viennent peut-être de changer)
        # et recalcule les statistiques à partir de la base restaurée.
        with session_scope() as session:
            settings = session.get(Settings, 1)
            if settings:
                scheduler.apply_settings(settings)

            stats = {
                "swimmers_count": session.execute(select(func.count()).select_from(Swimmer)).scalar_one(),
                "competitions_count": session.execute(select(func.count()).select_from(Competition)).scalar_one(),
                "results_count": session.execute(select(func.count()).select_from(Result)).scalar_one(),
            }

        return {"restored": True, **stats}
    finally:
        _restore_lock.release()
