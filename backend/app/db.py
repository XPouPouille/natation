# -*- coding: utf-8 -*-
"""Initialisation de la base de données SQLite."""
import os
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

from .models import Base, AgeCategoryRule, Settings

DB_PATH = os.environ.get("NATATION_DB_PATH", "/data/natation.db")
DB_URL = f"sqlite:///{DB_PATH}"

# check_same_thread=False : nécessaire car FastAPI + APScheduler utilisent des threads différents.
engine = create_engine(DB_URL, connect_args={"check_same_thread": False}, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


# Catégories d'âge par défaut (saison FFN "jeunes" usuelle). Modifiable ensuite
# depuis l'interface (table age_category_rules).
DEFAULT_AGE_CATEGORIES = [
    ("Avenirs", 0, 10, 0),
    ("Poussins", 11, 12, 1),
    ("Benjamins", 13, 14, 2),
    ("Minimes", 15, 16, 3),
    ("Juniors", 17, 18, 4),
    ("Seniors", 19, 200, 5),
]


def _ensure_column(table: str, column: str, ddl_type: str) -> None:
    """Ajoute une colonne à une table existante si elle n'y est pas déjà.

    `Base.metadata.create_all` ne crée que les tables manquantes, jamais les
    colonnes ajoutées après coup à une table existante - ce petit complément
    évite d'avoir à mettre en place un système de migration complet (Alembic)
    pour ce projet mono-fichier SQLite."""
    with engine.connect() as conn:
        cols = [row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")]
        if column not in cols:
            conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {ddl_type}")
            conn.commit()


def init_db() -> None:
    """Crée les tables si nécessaire et initialise les données par défaut."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    Base.metadata.create_all(engine)
    _ensure_column("results", "relay_position", "INTEGER")

    with SessionLocal() as session:
        if session.query(AgeCategoryRule).count() == 0:
            for label, min_age, max_age, order in DEFAULT_AGE_CATEGORIES:
                session.add(AgeCategoryRule(label=label, min_age=min_age, max_age=max_age, sort_order=order))

        if session.get(Settings, 1) is None:
            from datetime import datetime
            session.add(Settings(id=1, tracked_years=[datetime.now().year, datetime.now().year + 1]))

        session.commit()


def get_session() -> Session:
    """Dépendance FastAPI: fournit une session DB et la ferme après usage."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@contextmanager
def session_scope():
    """Context manager pour du code hors requêtes FastAPI (scheduler, scripts)."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
