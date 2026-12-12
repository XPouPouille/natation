# -*- coding: utf-8 -*-
"""Client HTTP pour ffn.extranat.fr/webffn (base de résultats officielle FFN).

Points d'entrée utilisés:
- _recherche.php?go=resultsClub&idrch=TEXTE
                                -> recherche live d'un club par nom (autocomplete du site FFN)
- competitions.php?idrch=str|IDCLUB&idann=ANNEE
                                -> compétitions où le club a été trouvé pour une année
- resultats.php?idcpt=IDCPT&go=res&idclb=IDCLUB
                                -> résultats du club uniquement, pour une compétition
- nat_recherche.php?idact=nat (POST idrch_id=IUF)
                                -> meilleures performances personnelles (MPP)
                                   d'UN nageur, par IUF - import "par numéro
                                   unique" indépendant du club
- resultats.php?idact=nat&idcpt=IDCPT
                                -> titre d'une compétition (sert à nommer les
                                   compétitions découvertes via le MPP)

Toute la logique de "est-ce que le club a participé" est déléguée au moteur
de recherche FFN lui-même: `competitions.php` filtré par `idrch=str|IDCLUB`
ne renvoie QUE les compétitions où ce club a des nageurs engagés / classés.
Pas besoin de parcourir le calendrier complet puis de croiser les
participants: on interroge directement "les compétitions de ce club".
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import List, Optional
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup

from .html_parsing import (
    parse_club_results_page,
    detect_pool_size,
    extract_competitions_from_search,
    parse_personal_bests_page,
    AthletePersonalBests,
    SwimmerBlock,
)

logger = logging.getLogger("natation.scraper.ffn")

BASE_URL = "https://ffn.extranat.fr/webffn"
USER_AGENT = "natation-app/1.0 (+usage personnel club - import resultats hebdomadaire)"
REQUEST_TIMEOUT = 20
# Délai entre requêtes pour rester courtois vis-à-vis du serveur FFN.
REQUEST_DELAY_SECONDS = 1.0


class FFNClientError(Exception):
    """Erreur lors d'un appel au site FFN."""


@dataclass
class FFNClub:
    idclub: str
    name: str
    departement: Optional[str] = None
    region: Optional[str] = None


@dataclass
class FFNCompetitionResult:
    idcpt: str
    name: str
    date_text: Optional[str]
    pool_size: Optional[int]
    swimmers: List[SwimmerBlock] = field(default_factory=list)


class FFNClient:
    def __init__(self, session: Optional[requests.Session] = None, delay: float = REQUEST_DELAY_SECONDS):
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        self.delay = delay
        self._last_request_ts = 0.0

    # ------------------------------------------------------------------
    # Bas niveau
    # ------------------------------------------------------------------
    def _get(self, url: str) -> str:
        elapsed = time.monotonic() - self._last_request_ts
        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)

        try:
            resp = self.session.get(url, timeout=REQUEST_TIMEOUT)
            self._last_request_ts = time.monotonic()
        except requests.RequestException as exc:
            raise FFNClientError(f"Erreur réseau sur {url}: {exc}") from exc

        if resp.status_code != 200:
            raise FFNClientError(f"Statut HTTP {resp.status_code} sur {url}")

        resp.encoding = resp.apparent_encoding or "utf-8"
        return resp.text

    def _post(self, url: str, data: dict) -> str:
        elapsed = time.monotonic() - self._last_request_ts
        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)

        try:
            resp = self.session.post(url, data=data, timeout=REQUEST_TIMEOUT)
            self._last_request_ts = time.monotonic()
        except requests.RequestException as exc:
            raise FFNClientError(f"Erreur réseau sur {url}: {exc}") from exc

        if resp.status_code != 200:
            raise FFNClientError(f"Statut HTTP {resp.status_code} sur {url}")

        resp.encoding = resp.apparent_encoding or "utf-8"
        return resp.text

    # ------------------------------------------------------------------
    # Clubs (utilisé pour la recherche/sélection du club lors du réglage)
    # ------------------------------------------------------------------
    def search_clubs(self, query: str) -> List[FFNClub]:
        """Recherche live dans l'annuaire des clubs FFN (autocomplete du site
        officiel: `_recherche.php?go=resultsClub`). Remplace l'ancien
        `structures.php` (parcours région/département), qui n'existe plus
        sur le site FFN redesigné."""
        url = f"{BASE_URL}/_recherche.php?go=resultsClub&idrch={quote(query)}"
        html = self._get(url)
        try:
            data = json.loads(html)
        except ValueError as exc:
            raise FFNClientError(f"Réponse inattendue (pas du JSON) sur {url}") from exc

        results: List[FFNClub] = []
        for item in data:
            raw_id = item.get("id", "")
            idclub = raw_id.split("|", 1)[1] if "|" in raw_id else raw_id
            label = item.get("label", "")
            name = re.sub(r"\s*\(\d+\)\s*$", "", label).strip()
            if idclub and name:
                results.append(FFNClub(idclub=idclub, name=name))
        return results

    # ------------------------------------------------------------------
    # Compétitions d'un club pour une année
    # ------------------------------------------------------------------
    def get_club_competitions(self, idclub: str, annee: int) -> List[dict]:
        """Retourne la liste des compétitions (idcpt/name/date_text) où le
        club a été détecté par le moteur de recherche FFN pour cette année."""
        url = f"{BASE_URL}/competitions.php?idact=nat&idrch=str%7C{quote(str(idclub))}&idann={annee}"
        html = self._get(url)
        return extract_competitions_from_search(html)

    def get_club_results_for_competition(self, idcpt: str, idclub: str) -> FFNCompetitionResult:
        """Récupère les résultats d'UNE compétition, filtrés sur le club."""
        url = f"{BASE_URL}/resultats.php?idact=nat&idcpt={idcpt}&go=res&idclb={idclub}"
        html = self._get(url)

        swimmers = parse_club_results_page(html)
        pool_size = detect_pool_size(html)

        title = None
        soup = BeautifulSoup(html, "html.parser")
        title_tag = soup.find(["h1", "h2", "h3"])
        if title_tag:
            title = title_tag.get_text(" ", strip=True)

        return FFNCompetitionResult(
            idcpt=idcpt,
            name=title or f"Compétition {idcpt}",
            date_text=None,
            pool_size=pool_size,
            swimmers=swimmers,
        )

    # ------------------------------------------------------------------
    # Nageur par IUF (import "meilleures performances" indépendant du club)
    # ------------------------------------------------------------------
    def get_athlete_personal_bests(self, iuf: str) -> Optional[AthletePersonalBests]:
        """Récupère les Meilleures Performances Personnelles (MPP) d'un
        nageur à partir de son IUF, via le formulaire de recherche
        'nat_recherche.php' (onglet affiché par défaut: MPP). Retourne
        `None` si cet IUF ne correspond à aucun nageur dans la base FFN."""
        url = f"{BASE_URL}/nat_recherche.php?idact=nat"
        html = self._post(url, data={"idrch": "", "idrch_id": iuf})
        return parse_personal_bests_page(html)

    def get_competition_title(self, idcpt: str) -> Optional[str]:
        """Titre d'une compétition (utilisé pour nommer une compétition
        découverte via le MPP d'un nageur, plutôt que via la recherche par
        club qui fournit déjà son nom)."""
        url = f"{BASE_URL}/resultats.php?idact=nat&idcpt={idcpt}"
        html = self._get(url)
        soup = BeautifulSoup(html, "html.parser")
        title_tag = soup.find("h3", class_=re.compile(r"text-lg font-bold text-gray-900")) or soup.find(
            ["h1", "h2", "h3"]
        )
        return title_tag.get_text(" ", strip=True) if title_tag else None
