# -*- coding: utf-8 -*-
"""Modèles de données SQLAlchemy pour l'application Natation."""
from __future__ import annotations

import datetime as dt
from typing import Optional, List

from sqlalchemy import (
    String,
    Integer,
    Boolean,
    DateTime,
    ForeignKey,
    JSON,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


class Club(Base):
    """Un club FFN. Un seul club est en général marqué `is_tracked=True`
    (le club de l'utilisateur), mais le modèle autorise plusieurs clubs
    au cas où l'utilisateur voudrait suivre plusieurs structures."""

    __tablename__ = "clubs"

    id: Mapped[int] = mapped_column(primary_key=True)
    ffn_idclub: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    departement: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    region: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    is_tracked: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    swimmers: Mapped[List["Swimmer"]] = relationship(back_populates="club", cascade="all, delete-orphan")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Club {self.name} ({self.ffn_idclub})>"


class Swimmer(Base):
    """Un nageur du club suivi."""

    __tablename__ = "swimmers"
    __table_args__ = (UniqueConstraint("iuf", name="uq_swimmer_iuf"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    iuf: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    full_name: Mapped[str] = mapped_column(String(255), index=True)
    last_name_guess: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    first_name_guess: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    sexe: Mapped[Optional[str]] = mapped_column(String(1), nullable=True)  # 'M' / 'F'
    year_of_birth: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    nationality: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    club: Mapped["Club"] = relationship(back_populates="swimmers")
    results: Mapped[List["Result"]] = relationship(back_populates="swimmer", cascade="all, delete-orphan")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Swimmer {self.full_name} ({self.iuf})>"


class Competition(Base):
    """Une compétition FFN dans laquelle le club suivi a été détecté."""

    __tablename__ = "competitions"
    __table_args__ = (UniqueConstraint("ffn_idcpt", name="uq_competition_idcpt"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    ffn_idcpt: Mapped[str] = mapped_column(String(32), index=True)
    name: Mapped[str] = mapped_column(String(500))
    date_text: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    date_start: Mapped[Optional[dt.date]] = mapped_column(nullable=True)
    date_end: Mapped[Optional[dt.date]] = mapped_column(nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    pool_size: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # 25 ou 50
    season_year: Mapped[int] = mapped_column(Integer, index=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"))
    club_participated: Mapped[bool] = mapped_column(Boolean, default=True)
    results_imported: Mapped[bool] = mapped_column(Boolean, default=False)
    imported_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    results: Mapped[List["Result"]] = relationship(back_populates="competition", cascade="all, delete-orphan")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Competition {self.name} ({self.ffn_idcpt})>"


class Result(Base):
    """Une performance (une épreuve nagée) d'un nageur dans une compétition."""

    __tablename__ = "results"

    id: Mapped[int] = mapped_column(primary_key=True)
    swimmer_id: Mapped[int] = mapped_column(ForeignKey("swimmers.id"), index=True)
    competition_id: Mapped[int] = mapped_column(ForeignKey("competitions.id"), index=True)

    discipline: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)  # Nage Libre / Dos / Brasse / Papillon / 4 Nages
    distance: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)  # mètres
    is_relay: Mapped[bool] = mapped_column(Boolean, default=False)
    relay_legs: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # ex: 4 pour 4x100
    relay_position: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # position du nageur dans le relais (1er, 2e...)
    raw_label: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)  # libellé brut FFN, ex "100 4 N."

    pool_size: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # 25 ou 50 (repli sur celui de la compétition si absent)

    # Pour un relais: temps INDIVIDUEL du nageur sur sa portion (pas le temps
    # total de l'équipe) - voir split_times pour le détail des temps de passage.
    time_display: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)  # ex "01:02.35"
    time_centiseconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)  # pour tri/graph

    split_times: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)  # temps de passage (liste de repères distance/cumulé/split)

    rank: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    points: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    age_at_competition: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    category: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)

    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    swimmer: Mapped["Swimmer"] = relationship(back_populates="results")
    competition: Mapped["Competition"] = relationship(back_populates="results")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Result {self.swimmer_id} {self.raw_label} {self.time_display}>"


class AgeCategoryRule(Base):
    """Règle de catégorie d'âge, éditable depuis l'interface.

    La catégorie FFN "jeunes" évolue selon les saisons ; ces règles sont donc
    configurables plutôt que codées en dur. `min_age`/`max_age` sont inclusifs
    et évalués sur l'âge FFN (année de compétition - année de naissance)."""

    __tablename__ = "age_category_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    label: Mapped[str] = mapped_column(String(64))
    min_age: Mapped[int] = mapped_column(Integer)
    max_age: Mapped[int] = mapped_column(Integer)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class Settings(Base):
    """Table à une seule ligne (id=1) pour les réglages globaux."""

    __tablename__ = "settings"

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    schedule_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    schedule_day_of_week: Mapped[int] = mapped_column(Integer, default=0)  # 0=lundi ... 6=dimanche
    schedule_hour: Mapped[int] = mapped_column(Integer, default=7)
    schedule_minute: Mapped[int] = mapped_column(Integer, default=0)
    timezone: Mapped[str] = mapped_column(String(64), default="Europe/Paris")
    tracked_years: Mapped[list] = mapped_column(JSON, default=list)  # ex [2025, 2026]
    last_run_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_run_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    last_run_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class ImportRun(Base):
    """Historique des exécutions d'import (planifiées, manuelles ou ciblées)."""

    __tablename__ = "import_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    finished_at: Mapped[Optional[dt.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    trigger_type: Mapped[str] = mapped_column(String(32))  # scheduled | manual | targeted_year
    season_year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="running")  # running | success | error
    new_competitions: Mapped[int] = mapped_column(Integer, default=0)
    competitions_without_club: Mapped[int] = mapped_column(Integer, default=0)
    new_results: Mapped[int] = mapped_column(Integer, default=0)
    duplicates_skipped: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
