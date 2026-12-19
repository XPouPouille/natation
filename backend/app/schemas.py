# -*- coding: utf-8 -*-
"""Schémas Pydantic (validation / sérialisation API)."""
from __future__ import annotations

import datetime as dt
from typing import Optional, List

from pydantic import BaseModel, Field


class ClubOut(BaseModel):
    id: int
    ffn_idclub: str
    name: str
    departement: Optional[str] = None
    region: Optional[str] = None

    class Config:
        from_attributes = True


class ClubSearchResult(BaseModel):
    ffn_idclub: str
    name: str
    departement: Optional[str] = None
    region: Optional[str] = None


class ClubSetRequest(BaseModel):
    ffn_idclub: str
    name: str
    departement: Optional[str] = None
    region: Optional[str] = None


class SwimmerOut(BaseModel):
    id: int
    iuf: Optional[str]
    full_name: str
    sexe: Optional[str]
    year_of_birth: Optional[int]
    active: bool
    results_count: int = 0
    last_competition_date: Optional[dt.date] = None
    latest_category: Optional[str] = None

    class Config:
        from_attributes = True


class ResultOut(BaseModel):
    id: int
    competition_id: int
    competition_name: str
    competition_date: Optional[dt.date]
    discipline: Optional[str]
    distance: Optional[int]
    is_relay: bool
    relay_legs: Optional[int]
    relay_position: Optional[int]
    pool_size: Optional[int]
    time_display: Optional[str]
    time_centiseconds: Optional[int]
    split_times: Optional[List[dict]] = None
    rank: Optional[int]
    points: Optional[int]
    age_at_competition: Optional[int]
    category: Optional[str]

    class Config:
        from_attributes = True


class CategoryRuleOut(BaseModel):
    id: int
    label: str
    min_age: int
    max_age: int
    sort_order: int

    class Config:
        from_attributes = True


class CategoryRuleIn(BaseModel):
    label: str
    min_age: int
    max_age: int
    sort_order: int = 0


class SettingsOut(BaseModel):
    schedule_enabled: bool
    schedule_day_of_week: int
    schedule_hour: int
    schedule_minute: int
    timezone: str
    tracked_years: List[int]
    last_run_at: Optional[dt.datetime]
    last_run_status: Optional[str]
    last_run_summary: Optional[str]

    class Config:
        from_attributes = True


class SettingsIn(BaseModel):
    schedule_enabled: bool = True
    schedule_day_of_week: int = Field(ge=0, le=6, default=0)
    schedule_hour: int = Field(ge=0, le=23, default=7)
    schedule_minute: int = Field(ge=0, le=59, default=0)
    timezone: str = "Europe/Paris"
    tracked_years: List[int] = Field(default_factory=list)


class ImportRunOut(BaseModel):
    id: int
    started_at: dt.datetime
    finished_at: Optional[dt.datetime]
    trigger_type: str
    season_year: Optional[int]
    status: str
    new_competitions: int
    new_results: int
    duplicates_skipped: int = 0
    error_message: Optional[str]

    class Config:
        from_attributes = True


class ImportTriggerRequest(BaseModel):
    years: Optional[List[int]] = None


class ImportTargetedRequest(BaseModel):
    year: int


class ImportSwimmerByIufRequest(BaseModel):
    iuf: str


class ImportSwimmerByIufResponse(BaseModel):
    started: bool
    iuf: str
    swimmer_name: str
    performances_found: int


class ImportStatusOut(BaseModel):
    running: bool
    trigger_type: Optional[str]
    last_run: Optional[ImportRunOut] = None


# ---------------------------------------------------------------------------
# Live (liveffn.com) - résultats en direct, non stockés en base
# ---------------------------------------------------------------------------

class LiveCompetitionOut(BaseModel):
    id: str
    name: str
    city: Optional[str] = None
    pool_size: Optional[int] = None
    level: Optional[str] = None
    date_text: Optional[str] = None
    date_start: Optional[dt.date] = None
    date_end: Optional[dt.date] = None
    engagements: Optional[int] = None
    swimmers_count: Optional[int] = None
    finished: bool = False


class LiveEventOut(BaseModel):
    epreuve_id: str
    label: str
    group: str
    discipline: Optional[str] = None
    distance: Optional[int] = None
    is_relay: bool = False


class LiveEventsOut(BaseModel):
    competition_name: Optional[str] = None
    events: List[LiveEventOut]


class LiveComparisonOut(BaseModel):
    swimmer_id: int
    swimmer_full_name: str
    previous_best_time_display: Optional[str] = None
    previous_best_time_centiseconds: Optional[int] = None
    previous_best_date: Optional[dt.date] = None
    previous_best_competition_name: Optional[str] = None
    previous_results_count: int = 0
    delta_centiseconds: Optional[int] = None
    is_new_best: bool = False


class LiveResultRowOut(BaseModel):
    rank: Optional[str] = None
    swimmer_name: Optional[str] = None
    iuf: Optional[str] = None
    year_of_birth: Optional[int] = None
    nationality: Optional[str] = None
    club_name: Optional[str] = None
    time_display: Optional[str] = None
    time_centiseconds: Optional[int] = None
    points: Optional[int] = None
    qualification: Optional[str] = None
    remark: Optional[str] = None
    comparison: Optional[LiveComparisonOut] = None


class LiveHeatOut(BaseModel):
    label: str
    full_label: str
    date_text: Optional[str] = None
    rows: List[LiveResultRowOut]


class LiveEventResultsOut(BaseModel):
    competition_name: Optional[str] = None
    city: Optional[str] = None
    pool_size: Optional[int] = None
    event_label: Optional[str] = None
    discipline: Optional[str] = None
    distance: Optional[int] = None
    is_relay: bool = False
    heats: List[LiveHeatOut]


class LiveClubResultRowOut(BaseModel):
    epreuve_id: str
    event_label: str
    discipline: Optional[str] = None
    distance: Optional[int] = None
    is_relay: bool = False
    heat_label: Optional[str] = None
    rank: Optional[str] = None
    swimmer_name: Optional[str] = None
    time_display: Optional[str] = None
    time_centiseconds: Optional[int] = None
    comparison: Optional[LiveComparisonOut] = None


class LiveClubResultsOut(BaseModel):
    competition_name: Optional[str] = None
    events_checked: int = 0
    events_total: int = 0
    rows: List[LiveClubResultRowOut]
