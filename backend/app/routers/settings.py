# -*- coding: utf-8 -*-
"""Réglages: planification de l'import automatique + catégories d'âge."""
from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_session
from ..models import Settings, AgeCategoryRule
from ..schemas import SettingsOut, SettingsIn, CategoryRuleOut, CategoryRuleIn
from .. import scheduler

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("", response_model=SettingsOut)
def get_settings(session: Session = Depends(get_session)):
    return session.get(Settings, 1)


@router.put("", response_model=SettingsOut)
def update_settings(payload: SettingsIn, session: Session = Depends(get_session)):
    settings = session.get(Settings, 1)
    settings.schedule_enabled = payload.schedule_enabled
    settings.schedule_day_of_week = payload.schedule_day_of_week
    settings.schedule_hour = payload.schedule_hour
    settings.schedule_minute = payload.schedule_minute
    settings.timezone = payload.timezone
    settings.tracked_years = payload.tracked_years

    session.commit()
    session.refresh(settings)

    scheduler.apply_settings(settings)

    return settings


@router.get("/categories", response_model=List[CategoryRuleOut])
def get_categories(session: Session = Depends(get_session)):
    stmt = select(AgeCategoryRule).order_by(AgeCategoryRule.sort_order)
    return session.execute(stmt).scalars().all()


@router.put("/categories", response_model=List[CategoryRuleOut])
def replace_categories(payload: List[CategoryRuleIn], session: Session = Depends(get_session)):
    """Remplace entièrement les règles de catégories d'âge (édition depuis l'interface)."""
    session.query(AgeCategoryRule).delete()
    for rule in payload:
        session.add(AgeCategoryRule(label=rule.label, min_age=rule.min_age, max_age=rule.max_age, sort_order=rule.sort_order))
    session.commit()

    stmt = select(AgeCategoryRule).order_by(AgeCategoryRule.sort_order)
    return session.execute(stmt).scalars().all()
