# -*- coding: utf-8 -*-
"""Planification de l'import hebdomadaire automatique (APScheduler)."""
from __future__ import annotations

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from .db import session_scope
from .models import Settings
from . import import_manager

logger = logging.getLogger("natation.scheduler")

_scheduler = BackgroundScheduler()
_JOB_ID = "weekly_import"


def _scheduled_job() -> None:
    with session_scope() as session:
        settings = session.get(Settings, 1)
        years = list(settings.tracked_years) if settings and settings.tracked_years else []

    if not years:
        logger.warning("Import planifié ignoré: aucune année suivie configurée")
        return

    started = import_manager.start_import(season_years=years, trigger_type="scheduled")
    if not started:
        logger.warning("Import planifié ignoré: un import est déjà en cours")


def apply_settings(settings: Settings) -> None:
    """(Ré)installe le job cron d'après les réglages actuels."""
    if _scheduler.get_job(_JOB_ID):
        _scheduler.remove_job(_JOB_ID)

    if not settings.schedule_enabled:
        logger.info("Planification désactivée")
        return

    trigger = CronTrigger(
        day_of_week=settings.schedule_day_of_week,
        hour=settings.schedule_hour,
        minute=settings.schedule_minute,
        timezone=settings.timezone,
    )
    _scheduler.add_job(_scheduled_job, trigger=trigger, id=_JOB_ID, replace_existing=True)
    logger.info(
        "Import planifié: jour=%s heure=%02d:%02d fuseau=%s",
        settings.schedule_day_of_week,
        settings.schedule_hour,
        settings.schedule_minute,
        settings.timezone,
    )


def start() -> None:
    if not _scheduler.running:
        _scheduler.start()

    with session_scope() as session:
        settings = session.get(Settings, 1)
        if settings:
            apply_settings(settings)


def shutdown() -> None:
    if _scheduler.running:
        _scheduler.shutdown(wait=False)
