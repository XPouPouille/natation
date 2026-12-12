# -*- coding: utf-8 -*-
"""Métadonnées pour peupler les filtres du frontend (disciplines, distances, catégories)."""
from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_session
from ..models import Result, AgeCategoryRule, Competition
from ..schemas import CategoryRuleOut

router = APIRouter(prefix="/api/meta", tags=["meta"])


@router.get("/disciplines", response_model=List[str])
def list_disciplines(session: Session = Depends(get_session)):
    stmt = select(Result.discipline).where(Result.discipline.is_not(None)).distinct().order_by(Result.discipline)
    return [row[0] for row in session.execute(stmt).all()]


@router.get("/distances", response_model=List[int])
def list_distances(session: Session = Depends(get_session)):
    stmt = select(Result.distance).where(Result.distance.is_not(None)).distinct().order_by(Result.distance)
    return [row[0] for row in session.execute(stmt).all()]


@router.get("/categories", response_model=List[CategoryRuleOut])
def list_categories(session: Session = Depends(get_session)):
    stmt = select(AgeCategoryRule).order_by(AgeCategoryRule.sort_order)
    return session.execute(stmt).scalars().all()


@router.get("/imported-years", response_model=List[int])
def list_imported_years(session: Session = Depends(get_session)):
    """Années de saison déjà importées en base (compétitions), pour éviter
    de relancer un import sur une année déjà couverte."""
    stmt = select(Competition.season_year).distinct().order_by(Competition.season_year)
    return [row[0] for row in session.execute(stmt).all()]
