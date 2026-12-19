# -*- coding: utf-8 -*-
"""Live FFN: compétitions en direct (liveffn.com), résultats temps réel, et
comparaison avec l'historique déjà importé du club pour les nageurs reconnus
(par IUF). Rien n'est stocké en base ici: tout est relu à chaque appel
(derrière un très court cache mémoire pour éviter de marteler liveffn.com
lors du polling "temps réel" depuis le frontend)."""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple, TypeVar

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_session
from ..models import Competition, Result, Swimmer
from ..schemas import (
    LiveClubResultRowOut,
    LiveClubResultsOut,
    LiveCompetitionOut,
    LiveComparisonOut,
    LiveEventOut,
    LiveEventResultsOut,
    LiveEventsOut,
    LiveHeatOut,
    LiveResultRowOut,
)
from ..scraper.live_client import LiveFFNClient, LiveFFNClientError
from ..scraper.live_parsing import LiveEventResults

logger = logging.getLogger("natation.live")
router = APIRouter(prefix="/api/live", tags=["live"])

_client = LiveFFNClient()

T = TypeVar("T")

# Cache mémoire très court: plusieurs onglets/clients peuvent interroger le
# même live en même temps, et le frontend poll la page de résultats pour
# simuler le "temps réel" - pas la peine de refaire une requête à liveffn.com
# à chaque appel.
_CACHE_TTL_SECONDS = {"competitions": 60.0, "events": 120.0, "results": 6.0}
_cache_lock = threading.Lock()
_cache: Dict[str, Tuple[float, object]] = {}


def _cached(key: str, kind: str, loader: Callable[[], T]) -> T:
    now = time.monotonic()
    with _cache_lock:
        entry = _cache.get(key)
        if entry is not None and (now - entry[0]) < _CACHE_TTL_SECONDS[kind]:
            return entry[1]  # type: ignore[return-value]

    value = loader()

    with _cache_lock:
        _cache[key] = (now, value)
    return value


@router.get("/competitions", response_model=List[LiveCompetitionOut])
def list_live_competitions(recently_finished: bool = False):
    key = f"competitions:{recently_finished}"
    try:
        competitions = _cached(key, "competitions", lambda: _client.list_competitions(recently_finished))
    except LiveFFNClientError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return [LiveCompetitionOut(**vars(c)) for c in competitions]


@router.get("/{competition_id}/events", response_model=LiveEventsOut)
def get_live_events(competition_id: str):
    key = f"events:{competition_id}"
    try:
        name, events = _cached(key, "events", lambda: _client.get_events(competition_id))
    except LiveFFNClientError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return LiveEventsOut(
        competition_name=name,
        events=[
            LiveEventOut(
                epreuve_id=e.epreuve_id,
                label=e.label,
                group=e.group,
                discipline=e.discipline,
                distance=e.distance,
                is_relay=e.is_relay,
            )
            for e in events
        ],
    )


@router.get("/{competition_id}/events/{epreuve_id}/results", response_model=LiveEventResultsOut)
def get_live_event_results(competition_id: str, epreuve_id: str, session: Session = Depends(get_session)):
    key = f"results:{competition_id}:{epreuve_id}"
    try:
        parsed: LiveEventResults = _cached(
            key, "results", lambda: _client.get_event_results(competition_id, epreuve_id)
        )
    except LiveFFNClientError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    heats_out = []
    for heat in parsed.heats:
        rows_out = []
        for row in heat.rows:
            comparison = None
            if row.iuf:
                comparison = _compute_comparison(
                    session=session,
                    iuf=row.iuf,
                    discipline=parsed.discipline,
                    distance=parsed.distance,
                    is_relay=parsed.is_relay,
                    live_time_centiseconds=row.time_centiseconds,
                )
            rows_out.append(
                LiveResultRowOut(
                    rank=row.rank,
                    swimmer_name=row.swimmer_name,
                    iuf=row.iuf,
                    year_of_birth=row.year_of_birth,
                    nationality=row.nationality,
                    club_name=row.club_name,
                    time_display=row.time_display,
                    time_centiseconds=row.time_centiseconds,
                    points=row.points,
                    qualification=row.qualification,
                    remark=row.remark,
                    comparison=comparison,
                )
            )
        heats_out.append(
            LiveHeatOut(label=heat.label, full_label=heat.full_label, date_text=heat.date_text, rows=rows_out)
        )

    return LiveEventResultsOut(
        competition_name=parsed.competition_name,
        city=parsed.city,
        pool_size=parsed.pool_size,
        event_label=parsed.event_label,
        discipline=parsed.discipline,
        distance=parsed.distance,
        is_relay=parsed.is_relay,
        heats=heats_out,
    )


@router.get("/{competition_id}/club-results", response_model=LiveClubResultsOut)
def get_live_club_results(competition_id: str, session: Session = Depends(get_session)):
    """Parcourt TOUTES les épreuves de la compétition et ne retourne que les
    lignes des nageurs déjà présents dans la base nageur (reconnus par IUF),
    toutes disciplines confondues - pour suivre d'un coup d'œil tous les
    passages du club sur un meeting, sans naviguer épreuve par épreuve.

    Plus coûteux qu'un simple affichage d'épreuve (une requête liveffn.com
    par épreuve, au même débit limité que le reste du client): à n'appeler
    qu'à la demande, pas en polling automatique."""
    known_iufs = set(session.execute(select(Swimmer.iuf)).scalars().all())
    known_iufs.discard(None)

    events_key = f"events:{competition_id}"
    try:
        competition_name, events = _cached(events_key, "events", lambda: _client.get_events(competition_id))
    except LiveFFNClientError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    rows_out: List[LiveClubResultRowOut] = []
    events_checked = 0

    for event in events:
        results_key = f"results:{competition_id}:{event.epreuve_id}"
        try:
            parsed: LiveEventResults = _cached(
                results_key, "results", lambda eid=event.epreuve_id: _client.get_event_results(competition_id, eid)
            )
        except LiveFFNClientError as exc:
            logger.warning("Épreuve %s ignorée (club-results): %s", event.epreuve_id, exc)
            continue
        events_checked += 1

        for heat in parsed.heats:
            for row in heat.rows:
                if not row.iuf or row.iuf not in known_iufs:
                    continue
                comparison = _compute_comparison(
                    session=session,
                    iuf=row.iuf,
                    discipline=parsed.discipline,
                    distance=parsed.distance,
                    is_relay=parsed.is_relay,
                    live_time_centiseconds=row.time_centiseconds,
                )
                rows_out.append(
                    LiveClubResultRowOut(
                        epreuve_id=event.epreuve_id,
                        event_label=event.label,
                        discipline=parsed.discipline,
                        distance=parsed.distance,
                        is_relay=parsed.is_relay,
                        heat_label=heat.label,
                        rank=row.rank,
                        swimmer_name=row.swimmer_name,
                        time_display=row.time_display,
                        time_centiseconds=row.time_centiseconds,
                        comparison=comparison,
                    )
                )

    return LiveClubResultsOut(
        competition_name=competition_name,
        events_checked=events_checked,
        events_total=len(events),
        rows=rows_out,
    )


def _compute_comparison(
    session: Session,
    iuf: str,
    discipline: Optional[str],
    distance: Optional[int],
    is_relay: bool,
    live_time_centiseconds: Optional[int],
) -> Optional[LiveComparisonOut]:
    """Compare le temps du live à l'historique déjà importé pour ce nageur
    (reconnu par IUF, peu importe son club actuel: l'IUF est un identifiant
    FFN global), sur la même épreuve.

    `pool_size` n'est volontairement PAS utilisé pour filtrer: cette colonne
    n'est jamais renseignée par les imports actuels (ni sur `results`, ni sur
    `competitions`), un filtre dessus exclurait donc tout l'historique sans
    exception dès que le live détecte une taille de bassin - l'onglet nageur
    calcule d'ailleurs déjà le meilleur temps tous bassins confondus, c'est
    cette même référence qu'on veut retrouver ici."""
    if discipline is None or distance is None:
        return None

    swimmer = session.execute(select(Swimmer).where(Swimmer.iuf == iuf)).scalar_one_or_none()
    if swimmer is None:
        return None

    stmt = (
        select(Result, Competition)
        .join(Competition, Result.competition_id == Competition.id)
        .where(
            Result.swimmer_id == swimmer.id,
            Result.discipline == discipline,
            Result.distance == distance,
            Result.is_relay.is_(is_relay),
            Result.time_centiseconds.is_not(None),
        )
    )

    rows = session.execute(stmt).all()

    previous_best_time_display = None
    previous_best_time_centiseconds = None
    previous_best_date = None
    previous_best_competition_name = None

    if rows:
        best_result, best_competition = min(rows, key=lambda pair: pair[0].time_centiseconds)
        previous_best_time_display = best_result.time_display
        previous_best_time_centiseconds = best_result.time_centiseconds
        previous_best_date = best_competition.date_start
        previous_best_competition_name = best_competition.name

    delta_centiseconds = None
    is_new_best = False
    if live_time_centiseconds is not None:
        if previous_best_time_centiseconds is not None:
            delta_centiseconds = live_time_centiseconds - previous_best_time_centiseconds
            is_new_best = delta_centiseconds < 0
        else:
            # Pas d'historique sur cette épreuve pour ce nageur: tout temps
            # chronométré au live est donc sa première référence.
            is_new_best = True

    return LiveComparisonOut(
        swimmer_id=swimmer.id,
        swimmer_full_name=swimmer.full_name,
        previous_best_time_display=previous_best_time_display,
        previous_best_time_centiseconds=previous_best_time_centiseconds,
        previous_best_date=previous_best_date,
        previous_best_competition_name=previous_best_competition_name,
        previous_results_count=len(rows),
        delta_centiseconds=delta_centiseconds,
        is_new_best=is_new_best,
    )
