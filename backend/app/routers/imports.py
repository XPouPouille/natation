# -*- coding: utf-8 -*-
"""Déclenchement des imports (planifié en tâche de fond via /api/settings,
manuel, ou ciblé sur une année précise) et consultation de l'historique."""
from __future__ import annotations

import datetime as dt
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_session
from ..models import Club, ImportRun, Settings
from ..schemas import ImportRunOut, ImportTriggerRequest, ImportTargetedRequest, ImportStatusOut
from .. import import_manager

router = APIRouter(prefix="/api/import", tags=["import"])


def _require_club(session: Session) -> Club:
    club = session.query(Club).filter(Club.is_tracked.is_(True)).first()
    if club is None:
        raise HTTPException(status_code=400, detail="Aucun club configuré. Configurez d'abord le club suivi.")
    return club


@router.post("/run", response_model=dict)
def trigger_import(payload: ImportTriggerRequest, session: Session = Depends(get_session)):
    """Import manuel: par défaut sur les années suivies configurées dans les réglages."""
    _require_club(session)

    years = payload.years
    if not years:
        settings = session.get(Settings, 1)
        years = list(settings.tracked_years) if settings and settings.tracked_years else [dt.datetime.now().year]

    started = import_manager.start_import(season_years=years, trigger_type="manual")
    if not started:
        raise HTTPException(status_code=409, detail="Un import est déjà en cours")

    return {"started": True, "years": years}


@router.post("/targeted", response_model=dict)
def trigger_targeted_import(payload: ImportTargetedRequest, session: Session = Depends(get_session)):
    """Import ciblé sur UNE année en particulier (bouton dédié dans l'interface)."""
    _require_club(session)

    started = import_manager.start_import(season_years=[payload.year], trigger_type="targeted_year")
    if not started:
        raise HTTPException(status_code=409, detail="Un import est déjà en cours")

    return {"started": True, "year": payload.year}


@router.get("/status", response_model=ImportStatusOut)
def import_status(session: Session = Depends(get_session)):
    state = import_manager.current_state()
    last_run = None
    if state.get("last_run_id"):
        last_run = session.get(ImportRun, state["last_run_id"])

    return ImportStatusOut(
        running=state["running"],
        trigger_type=state.get("trigger_type"),
        last_run=last_run,
    )


@router.get("/runs", response_model=List[ImportRunOut])
def list_import_runs(limit: int = 20, session: Session = Depends(get_session)):
    stmt = select(ImportRun).order_by(ImportRun.started_at.desc()).limit(limit)
    return session.execute(stmt).scalars().all()
