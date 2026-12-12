# -*- coding: utf-8 -*-
"""Point d'entrée FastAPI: API uniquement.

Le frontend est un service Docker séparé (nginx statique, voir
`frontend/Dockerfile`) qui reverse-proxy les appels `/api/*` vers ce
service. Ce backend ne sert donc plus aucun fichier statique — il ne
connaît que l'API et la base SQLite (volume dédié, jamais partagé avec le
conteneur frontend)."""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .db import init_db
from . import scheduler
from .routers import club, swimmers, meta, imports, settings as settings_router, backup, live

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger("natation")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initialisation de la base de données...")
    init_db()
    logger.info("Démarrage du planificateur...")
    scheduler.start()
    yield
    scheduler.shutdown()


app = FastAPI(title="Natation - API", lifespan=lifespan)

# CORS ouvert: le backend n'est pas exposé directement à l'extérieur (seul le
# service frontend l'est, via un reverse-proxy nginx sur le même réseau
# Docker interne). Si vous exposez malgré tout ce service directement,
# restreignez `allow_origins` à votre domaine.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(club.router)
app.include_router(swimmers.router)
app.include_router(meta.router)
app.include_router(imports.router)
app.include_router(settings_router.router)
app.include_router(backup.router)
app.include_router(live.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}
