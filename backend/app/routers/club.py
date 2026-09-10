# -*- coding: utf-8 -*-
"""Configuration du club suivi + recherche live dans l'annuaire FFN."""
from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_session
from ..models import Club
from ..schemas import ClubOut, ClubSearchResult, ClubSetRequest
from ..scraper.ffn_client import FFNClient, FFNClientError

router = APIRouter(prefix="/api/club", tags=["club"])


@router.get("", response_model=Optional[ClubOut])
def get_current_club(session: Session = Depends(get_session)):
    return session.query(Club).filter(Club.is_tracked.is_(True)).first()


@router.post("", response_model=ClubOut)
def set_club(payload: ClubSetRequest, session: Session = Depends(get_session)):
    # Un seul club "suivi" actif à la fois dans cette v1.
    session.query(Club).update({Club.is_tracked: False})

    existing = session.execute(select(Club).where(Club.ffn_idclub == payload.ffn_idclub)).scalar_one_or_none()
    if existing:
        existing.is_tracked = True
        existing.name = payload.name
        existing.departement = payload.departement
        existing.region = payload.region
        session.commit()
        session.refresh(existing)
        return existing

    club = Club(
        ffn_idclub=payload.ffn_idclub,
        name=payload.name,
        departement=payload.departement,
        region=payload.region,
        is_tracked=True,
    )
    session.add(club)
    session.commit()
    session.refresh(club)
    return club


@router.get("/ffn-search", response_model=List[ClubSearchResult])
def search_ffn_clubs(q: str = ""):
    """Recherche live d'un club dans l'annuaire FFN (autocomplete officiel)."""
    q = q.strip()
    if len(q) < 3:
        return []
    try:
        clubs = FFNClient().search_clubs(q)
    except FFNClientError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return [ClubSearchResult(ffn_idclub=c.idclub, name=c.name) for c in clubs]
