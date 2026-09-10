# -*- coding: utf-8 -*-
"""Gestion de l'exécution des imports en tâche de fond (un seul à la fois)."""
from __future__ import annotations

import logging
import threading
from typing import List, Optional

from .db import session_scope
from .models import Club
from .scraper.importer import run_import
from .scraper.ffn_client import FFNClient

logger = logging.getLogger("natation.import_manager")

_lock = threading.Lock()
_state = {
    "running": False,
    "trigger_type": None,
    "started_at": None,
    "last_run_id": None,
}


def is_running() -> bool:
    return _state["running"]


def current_state() -> dict:
    return dict(_state)


def start_import(season_years: List[int], trigger_type: str) -> bool:
    """Démarre un import en arrière-plan. Retourne False si un import est
    déjà en cours (pas de file d'attente, un seul import à la fois)."""
    if not _lock.acquire(blocking=False):
        return False

    _state["running"] = True
    _state["trigger_type"] = trigger_type

    thread = threading.Thread(target=_run_and_release, args=(season_years, trigger_type), daemon=True)
    thread.start()
    return True


def _run_and_release(season_years: List[int], trigger_type: str) -> None:
    try:
        with session_scope() as session:
            club = session.query(Club).filter(Club.is_tracked.is_(True)).first()
            if club is None:
                logger.error("Import annulé: aucun club configuré")
                return

            client = FFNClient()
            run = run_import(session=session, club=club, season_years=season_years, trigger_type=trigger_type, client=client)
            _state["last_run_id"] = run.id
    except Exception:  # noqa: BLE001
        logger.exception("Erreur non gérée pendant l'import")
    finally:
        _state["running"] = False
        _lock.release()
