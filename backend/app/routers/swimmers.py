# -*- coding: utf-8 -*-
"""Nageurs: liste, détail, historique de performances filtrable."""
from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from ..db import get_session
from ..models import Swimmer, Result, Competition
from ..schemas import SwimmerOut, ResultOut

router = APIRouter(prefix="/api/swimmers", tags=["swimmers"])


@router.get("", response_model=List[SwimmerOut])
def list_swimmers(
    category: Optional[str] = None,
    active_only: bool = True,
    q: Optional[str] = None,
    session: Session = Depends(get_session),
):
    stmt = select(Swimmer)
    if active_only:
        stmt = stmt.where(Swimmer.active.is_(True))
    if q:
        stmt = stmt.where(Swimmer.full_name.ilike(f"%{q}%"))

    swimmers = session.execute(stmt.order_by(Swimmer.full_name)).scalars().all()

    out = []
    for s in swimmers:
        count_stmt = select(func.count()).select_from(Result).where(Result.swimmer_id == s.id)
        results_count = session.execute(count_stmt).scalar_one()

        last_date_stmt = (
            select(func.max(Competition.date_start))
            .select_from(Result)
            .join(Competition, Result.competition_id == Competition.id)
            .where(Result.swimmer_id == s.id)
        )
        last_date = session.execute(last_date_stmt).scalar_one()

        latest_cat_stmt = (
            select(Result.category)
            .where(Result.swimmer_id == s.id, Result.category.is_not(None))
            .order_by(Result.created_at.desc())
            .limit(1)
        )
        latest_cat = session.execute(latest_cat_stmt).scalar_one_or_none()

        if category and latest_cat != category:
            continue

        out.append(
            SwimmerOut(
                id=s.id,
                iuf=s.iuf,
                full_name=s.full_name,
                sexe=s.sexe,
                year_of_birth=s.year_of_birth,
                active=s.active,
                results_count=results_count,
                last_competition_date=last_date,
                latest_category=latest_cat,
            )
        )

    return out


@router.get("/{swimmer_id}", response_model=SwimmerOut)
def get_swimmer(swimmer_id: int, session: Session = Depends(get_session)):
    s = session.get(Swimmer, swimmer_id)
    if not s:
        raise HTTPException(status_code=404, detail="Nageur introuvable")

    results_count = session.execute(
        select(func.count()).select_from(Result).where(Result.swimmer_id == s.id)
    ).scalar_one()

    return SwimmerOut(
        id=s.id,
        iuf=s.iuf,
        full_name=s.full_name,
        sexe=s.sexe,
        year_of_birth=s.year_of_birth,
        active=s.active,
        results_count=results_count,
    )


@router.get("/{swimmer_id}/results", response_model=List[ResultOut])
def get_swimmer_results(
    swimmer_id: int,
    discipline: Optional[str] = None,
    distance: Optional[int] = None,
    pool_size: Optional[int] = None,
    include_relays: bool = True,
    session: Session = Depends(get_session),
):
    swimmer = session.get(Swimmer, swimmer_id)
    if not swimmer:
        raise HTTPException(status_code=404, detail="Nageur introuvable")

    stmt = (
        select(Result, Competition)
        .join(Competition, Result.competition_id == Competition.id)
        .where(Result.swimmer_id == swimmer_id)
    )

    if discipline:
        stmt = stmt.where(Result.discipline == discipline)
    if distance:
        stmt = stmt.where(Result.distance == distance)
    if pool_size:
        stmt = stmt.where(Result.pool_size == pool_size)
    if not include_relays:
        stmt = stmt.where(Result.is_relay.is_(False))

    stmt = stmt.order_by(Competition.date_start.asc().nulls_last())

    rows = session.execute(stmt).all()

    out = []
    for result, competition in rows:
        out.append(
            ResultOut(
                id=result.id,
                competition_id=competition.id,
                competition_name=competition.name,
                competition_date=competition.date_start,
                discipline=result.discipline,
                distance=result.distance,
                is_relay=result.is_relay,
                relay_legs=result.relay_legs,
                relay_position=result.relay_position,
                pool_size=result.pool_size,
                time_display=result.time_display,
                time_centiseconds=result.time_centiseconds,
                split_times=result.split_times,
                rank=result.rank,
                points=result.points,
                age_at_competition=result.age_at_competition,
                category=result.category,
            )
        )

    return out
