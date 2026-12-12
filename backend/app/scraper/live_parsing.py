# -*- coding: utf-8 -*-
"""Parsing HTML des pages liveffn.com (résultats EN DIRECT, avant publication
officielle sur ffn.extranat.fr/webffn).

liveffn.com tourne sur un logiciel FFN plus ancien ("extraNat-Pocket") dont
le balisage HTML est beaucoup plus simple et stable que celui de webffn
(tableau classique, classes CSS explicites par colonne) - ces fonctions
restent malgré tout tolérantes (toute cellule manquante retombe sur `None`
plutôt que de lever une exception), un live pouvant afficher des lignes
incomplètes (forfait, course pas encore courue, etc.)."""
from __future__ import annotations

import re
import datetime as dt
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from bs4 import BeautifulSoup

from .parsing import parse_nage_label, time_to_centiseconds

_ENGAGEMENTS_RE = re.compile(r"([\d\s]+)\s*engagements\s*/\s*([\d\s]+)\s*nageurs", re.IGNORECASE)
_DATE_TOKEN_RE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")
_POOL_SIZE_RE = re.compile(r"(25|50)")
_TITLE_POOL_RE = re.compile(r"-\s*(25|50)\s*m\s*$")
_HEADER_DATE_RE = re.compile(r"\((.*?)\)\s*$")


@dataclass
class LiveCompetition:
    id: str
    name: str
    city: Optional[str] = None
    pool_size: Optional[int] = None
    level: Optional[str] = None  # N (national) / R (régional) / D (départemental)
    date_text: Optional[str] = None
    date_start: Optional[dt.date] = None
    date_end: Optional[dt.date] = None
    engagements: Optional[int] = None
    swimmers_count: Optional[int] = None
    finished: bool = False


@dataclass
class LiveEvent:
    epreuve_id: str
    label: str
    group: str
    discipline: Optional[str] = None
    distance: Optional[int] = None
    is_relay: bool = False


@dataclass
class LiveResultRow:
    rank: Optional[str] = None
    swimmer_name: Optional[str] = None
    iuf: Optional[str] = None
    year_of_birth: Optional[int] = None
    nationality: Optional[str] = None
    club_name: Optional[str] = None
    club_structure_id: Optional[str] = None
    time_display: Optional[str] = None
    time_centiseconds: Optional[int] = None
    points: Optional[int] = None
    qualification: Optional[str] = None
    remark: Optional[str] = None


@dataclass
class LiveHeat:
    label: str
    full_label: str
    date_text: Optional[str] = None
    rows: List[LiveResultRow] = field(default_factory=list)


@dataclass
class LiveEventResults:
    competition_name: Optional[str] = None
    city: Optional[str] = None
    pool_size: Optional[int] = None
    event_label: Optional[str] = None
    discipline: Optional[str] = None
    distance: Optional[int] = None
    is_relay: bool = False
    heats: List[LiveHeat] = field(default_factory=list)


def _parse_date_range(text: Optional[str]) -> Tuple[Optional[dt.date], Optional[dt.date]]:
    """Extrait (date_début, date_fin) d'un texte libre contenant une ou deux
    dates 'JJ/MM/AAAA' (formats liveffn: 'Du ... au ...' ou une seule date)."""
    if not text:
        return None, None

    dates = []
    for d, m, y in _DATE_TOKEN_RE.findall(text):
        try:
            dates.append(dt.date(int(y), int(m), int(d)))
        except ValueError:
            continue

    if not dates:
        return None, None
    return dates[0], dates[-1]


def parse_liste_live(html: str, finished: bool = False) -> List[LiveCompetition]:
    """Parse 'cgi-bin/liste_live.php' (et sa variante '?page=recemment_termine'):
    une liste de compétitions groupées par niveau (National/Régional/Départemental)."""
    soup = BeautifulSoup(html, "html.parser")
    results: List[LiveCompetition] = []
    seen_ids = set()

    for level in ("N", "R", "D"):
        for block in soup.find_all("div", class_=f"containeur_niveau{level}"):
            link = block.find("a", href=re.compile(r"competition=\d+"))
            if not link:
                continue
            id_match = re.search(r"competition=(\d+)", link["href"])
            if not id_match:
                continue
            comp_id = id_match.group(1)
            if comp_id in seen_ids:
                continue
            seen_ids.add(comp_id)

            name_el = block.find("div", class_=f"competition_nom{level}")
            name = name_el.get_text(" ", strip=True) if name_el else None
            if not name:
                name = link.get_text(" ", strip=True) or f"Compétition {comp_id}"

            city_el = block.find("div", class_=f"competition_lieu{level}")
            city = city_el.get_text(" ", strip=True) if city_el else None

            pool_el = block.find("div", class_=f"bassin{level}")
            pool_size = None
            if pool_el:
                pool_match = _POOL_SIZE_RE.search(pool_el.get_text())
                if pool_match:
                    pool_size = int(pool_match.group(1))

            date_el = block.find("div", class_=f"date{level}")
            date_text = date_start = date_end = None
            engagements = swimmers_count = None
            if date_el:
                date_text = re.sub(r"\s+", " ", date_el.get_text(" ", strip=True)).strip()
                date_start, date_end = _parse_date_range(date_text)
                eng_match = _ENGAGEMENTS_RE.search(date_text)
                if eng_match:
                    engagements = int(eng_match.group(1).replace(" ", "").replace("\xa0", ""))
                    swimmers_count = int(eng_match.group(2).replace(" ", "").replace("\xa0", ""))

            results.append(
                LiveCompetition(
                    id=comp_id,
                    name=name,
                    city=city,
                    pool_size=pool_size,
                    level=level,
                    date_text=date_text,
                    date_start=date_start,
                    date_end=date_end,
                    engagements=engagements,
                    swimmers_count=swimmers_count,
                    finished=finished,
                )
            )

    return results


def parse_events_page(html: str) -> Tuple[Optional[str], List[LiveEvent]]:
    """Parse 'resultats.php?competition=ID&go=epreuve' (sans paramètre
    `epreuve`): retourne (nom_competition, liste_des_epreuves) à partir des
    menus déroulants <select class="epreuve"> (un par catégorie: Dames,
    Messieurs, Relais...)."""
    soup = BeautifulSoup(html, "html.parser")

    title_tag = soup.find("title")
    name = None
    if title_tag:
        name = re.sub(r"^liveffn\.com\s*-\s*", "", title_tag.get_text(strip=True)).strip() or None

    events: List[LiveEvent] = []
    seen_ids = set()

    for options_div in soup.find_all("div", class_="options"):
        select = options_div.find("select")
        if select is None:
            continue
        group_label = next(options_div.stripped_strings, "") or ""

        for option in select.find_all("option"):
            value = option.get("value", "")
            id_match = re.search(r"epreuve=(\d+)", value)
            if not id_match:
                continue
            epreuve_id = id_match.group(1)
            if epreuve_id in seen_ids:
                continue
            seen_ids.add(epreuve_id)

            label = option.get_text(strip=True)
            parsed = parse_nage_label(label) if label else None

            events.append(
                LiveEvent(
                    epreuve_id=epreuve_id,
                    label=label,
                    group=group_label,
                    discipline=parsed.discipline if parsed else None,
                    distance=parsed.distance if parsed else None,
                    is_relay=parsed.is_relay if parsed else False,
                )
            )

    return name, events


def _extract_time_text(time_cell) -> Optional[str]:
    """Le temps final d'une ligne est le texte de tête de la cellule - mais
    quand l'épreuve a des temps de passage, liveffn les incruste dans la
    MÊME cellule (`<a class="tooltip">02:15.35<b id="splitAutre"><table
    class="split">...</table></b></a>`, la table n'étant affichée qu'au
    survol en CSS). `get_text()` sur toute la cellule concatènerait donc le
    temps final et tous les temps de passage - il faut s'arrêter au premier
    noeud texte direct."""
    if time_cell is None:
        return None

    tooltip_link = time_cell.find("a", class_="tooltip")
    container = tooltip_link if tooltip_link is not None else time_cell
    direct_text = container.find(string=True, recursive=False)
    if direct_text and direct_text.strip():
        return direct_text.strip()

    # Repli (structure inattendue, pas de lien tooltip ni de texte direct en
    # tête): on retire toute table de temps de passage imbriquée avant de
    # retomber sur le texte restant de la cellule.
    clone = BeautifulSoup(str(time_cell), "html.parser")
    for nested in clone.find_all("table"):
        nested.decompose()
    text = clone.get_text(" ", strip=True)
    return text or None


def parse_event_results(html: str) -> LiveEventResults:
    """Parse 'resultats.php?competition=ID&go=epreuve&epreuve=N': les
    résultats (une ou plusieurs manches: séries / finale) d'UNE épreuve."""
    soup = BeautifulSoup(html, "html.parser")

    title_tag = soup.find("title")
    competition_name = None
    if title_tag:
        competition_name = re.sub(r"^liveffn\.com\s*-\s*", "", title_tag.get_text(strip=True)).strip() or None

    city_el = soup.find("div", class_="lieu")
    city = city_el.get_text(strip=True) if city_el else None

    pool_size = None
    titre_el = soup.find("div", class_="titre")
    if titre_el:
        titre_text = titre_el.get_text(" ", strip=True)
        pool_match = _TITLE_POOL_RE.search(titre_text)
        if pool_match:
            pool_size = int(pool_match.group(1))

    event_label = None
    discipline = None
    distance = None
    is_relay = False
    selected_option = soup.find("option", attrs={"selected": True})
    if selected_option:
        event_label = selected_option.get_text(strip=True)
        parsed = parse_nage_label(event_label)
        discipline = parsed.discipline
        distance = parsed.distance
        is_relay = parsed.is_relay

    heats: List[LiveHeat] = []
    current: Optional[LiveHeat] = None

    table = soup.find("table", class_="tableau")
    if table is not None:
        for row in table.find_all("tr"):
            header_cell = row.find("td", class_="epreuve")
            if header_cell is not None:
                full_text = header_cell.get_text(" ", strip=True)
                date_match = _HEADER_DATE_RE.search(full_text)
                heat_date_text = date_match.group(1) if date_match else None
                full_label = _HEADER_DATE_RE.sub("", full_text).strip()
                heat_label = full_label.split(" - ")[-1].strip() if " - " in full_label else full_label
                current = LiveHeat(label=heat_label, full_label=full_label, date_text=heat_date_text)
                heats.append(current)
                continue

            place_cell = row.find("td", class_="place")
            if current is None or place_cell is None:
                continue

            cells = row.find_all("td")
            texts = [c.get_text(" ", strip=True) for c in cells]

            name_link = row.find("a", href=re.compile(r"action=participant"))
            structure_link = row.find("a", href=re.compile(r"action=structure"))
            iuf_match = re.search(r"iuf=(\d+)", name_link["href"]) if name_link else None
            structure_match = re.search(r"structure=(\d+)", structure_link["href"]) if structure_link else None

            time_cell = row.find("td", class_=re.compile(r"^temps($|_)"))
            points_cell = row.find("td", class_="points")
            qualif_cell = row.find("td", class_="qualification")
            rem_cell = row.find("td", class_="rem")

            year_text = texts[2] if len(texts) > 2 else None
            nation_text = texts[3] if len(texts) > 3 else None

            time_text = _extract_time_text(time_cell)
            points_text = points_cell.get_text(strip=True) if points_cell else None
            points_val = None
            if points_text:
                points_match = re.search(r"\d+", points_text)
                if points_match:
                    points_val = int(points_match.group())

            current.rows.append(
                LiveResultRow(
                    rank=(place_cell.get_text(strip=True).rstrip(".") or None),
                    swimmer_name=name_link.get_text(strip=True) if name_link else None,
                    iuf=iuf_match.group(1) if iuf_match else None,
                    year_of_birth=int(year_text) if year_text and year_text.isdigit() else None,
                    nationality=nation_text or None,
                    club_name=structure_link.get_text(strip=True) if structure_link else None,
                    club_structure_id=structure_match.group(1) if structure_match else None,
                    time_display=time_text or None,
                    time_centiseconds=time_to_centiseconds(time_text) if time_text else None,
                    points=points_val,
                    qualification=(qualif_cell.get_text(strip=True) if qualif_cell else None) or None,
                    remark=(rem_cell.get_text(strip=True) if rem_cell else None) or None,
                )
            )

    return LiveEventResults(
        competition_name=competition_name,
        city=city,
        pool_size=pool_size,
        event_label=event_label,
        discipline=discipline,
        distance=distance,
        is_relay=is_relay,
        heats=heats,
    )
