# -*- coding: utf-8 -*-
"""Client HTTP pour liveffn.com (résultats EN DIRECT d'une compétition, avant
leur publication officielle sur ffn.extranat.fr/webffn).

Points d'entrée utilisés:
- cgi-bin/liste_live.php[?page=recemment_termine]
                                -> compétitions actuellement en direct / à venir
                                   (ou récemment terminées)
- cgi-bin/resultats.php?competition=IDCPT&langue=fra&go=epreuve
                                -> liste des épreuves de la compétition
- cgi-bin/resultats.php?competition=IDCPT&langue=fra&go=epreuve&epreuve=IDEPR
                                -> résultats d'UNE épreuve (mis à jour au fil
                                   de la compétition: c'est cette page qu'il
                                   faut re-interroger pour suivre un live)
"""
from __future__ import annotations

import logging
import time
from typing import List, Optional, Tuple

import requests

from .live_parsing import (
    LiveCompetition,
    LiveEvent,
    LiveEventResults,
    parse_event_results,
    parse_events_page,
    parse_liste_live,
)

logger = logging.getLogger("natation.scraper.liveffn")

BASE_URL = "https://www.liveffn.com/cgi-bin"
USER_AGENT = "natation-app/1.0 (+usage personnel club - suivi de live FFN)"
REQUEST_TIMEOUT = 15
# liveffn.com est interrogé en polling depuis le frontend (résultats "temps
# réel") - on reste courtois envers le serveur FFN malgré tout.
REQUEST_DELAY_SECONDS = 1.0


class LiveFFNClientError(Exception):
    """Erreur lors d'un appel à liveffn.com."""


class LiveFFNClient:
    def __init__(self, session: Optional[requests.Session] = None, delay: float = REQUEST_DELAY_SECONDS):
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        self.delay = delay
        self._last_request_ts = 0.0

    def _get(self, url: str) -> str:
        elapsed = time.monotonic() - self._last_request_ts
        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)

        try:
            resp = self.session.get(url, timeout=REQUEST_TIMEOUT)
            self._last_request_ts = time.monotonic()
        except requests.RequestException as exc:
            raise LiveFFNClientError(f"Erreur réseau sur {url}: {exc}") from exc

        if resp.status_code != 200:
            raise LiveFFNClientError(f"Statut HTTP {resp.status_code} sur {url}")

        resp.encoding = resp.apparent_encoding or "utf-8"
        return resp.text

    def list_competitions(self, recently_finished: bool = False) -> List[LiveCompetition]:
        url = f"{BASE_URL}/liste_live.php"
        if recently_finished:
            url += "?page=recemment_termine"
        html = self._get(url)
        return parse_liste_live(html, finished=recently_finished)

    def get_events(self, competition_id: str) -> Tuple[Optional[str], List[LiveEvent]]:
        url = f"{BASE_URL}/resultats.php?competition={competition_id}&langue=fra&go=epreuve"
        html = self._get(url)
        return parse_events_page(html)

    def get_event_results(self, competition_id: str, epreuve_id: str) -> LiveEventResults:
        url = f"{BASE_URL}/resultats.php?competition={competition_id}&langue=fra&go=epreuve&epreuve={epreuve_id}"
        html = self._get(url)
        return parse_event_results(html)
