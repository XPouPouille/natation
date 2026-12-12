# -*- coding: utf-8 -*-
"""Parsing HTML des pages de résultats ffn.extranat.fr/webffn.

Ces fonctions sont volontairement "tolérantes" : plutôt que de supposer des
index de colonnes fixes (fragile - la moindre colonne ajoutée/retirée par la
FFN casse tout), on détecte les cellules par leur CONTENU (un temps
ressemble à "01:02.35", un classement à "1er"/"3e"/"12", etc.). Cela rend le
parsing plus robuste aux petites variations de mise en page, au prix d'un
peu plus de code.

Si la structure réelle du site s'avère trop différente de ce qui est
supposé ici, seules les fonctions de ce fichier ont besoin d'être ajustées
(le reste de l'application ne dépend que du résultat structuré qu'elles
retournent : `SwimmerBlock` / `ParsedNageRow`).
"""
from __future__ import annotations

import re
import logging
import datetime as dt
from dataclasses import dataclass, field
from typing import List, Optional

from bs4 import BeautifulSoup

from .parsing import parse_swimmer_info, ParsedSwimmerInfo, time_to_centiseconds

logger = logging.getLogger("natation.scraper.html")

_NAME_HEADER_RE = re.compile(r"^[A-ZÀ-Ü][A-ZÀ-Ü\-\' ]+\s+.+\(\s*\d{4}")
_TIME_TOKEN_RE = re.compile(r"^\d{1,3}[:]\d{1,2}[.,]\d{1,2}$|^\d{1,2}[.,]\d{1,2}$")
_NAGE_TOKEN_RE = re.compile(r"^\d+\s*[xX]?\s*\d*\s*(NL|Dos|Bra\.?|Pap\.?|4\s*N\.?|Nage Libre|Brasse|Papillon|4 Nages)", re.IGNORECASE)
_RANK_TOKEN_RE = re.compile(r"^(\d+)(er|ère|e|ème)?$", re.IGNORECASE)
_POOL_RE = re.compile(r"Bassin\s*[:\-]?\s*(25|50)\s*m?", re.IGNORECASE)
_RELAY_POSITION_RE = re.compile(r"(\d+)(?:er|ère|e|ème)?\s*Relayeur", re.IGNORECASE)
_CHECKPOINT_LABEL_RE = re.compile(r"^(\d+)\s*m\s*:?$")
# Une ligne de date FFN ("Lundi 25/05 - Samedi 30/05/2026" ou "Dimanche
# 07/06/2026") et RIEN d'autre dans l'élément - permet de la distinguer sans
# ambiguïté d'autres textes contenant incidemment un "/".
_COMP_DATE_LINE_RE = re.compile(
    r"^[A-Za-zÀ-ÿ]*\s*\d{1,2}/\d{1,2}(?:\s*-\s*[A-Za-zÀ-ÿ]*\s*\d{1,2}/\d{1,2})?/\d{4}$"
)
NON_TIME_CODES = {"DSQ", "NP", "ABS", "FOR", "DNS", "DNF", "NC", "REL"}


@dataclass
class ParsedNageRow:
    raw_label: str
    classement: Optional[str]
    temps: Optional[str]
    points: Optional[str]
    relay_position: Optional[int] = None
    split_points: Optional[List[dict]] = None


@dataclass
class SwimmerBlock:
    info: ParsedSwimmerInfo
    is_female: bool
    nages: List[ParsedNageRow] = field(default_factory=list)


def _cell_texts(tr) -> List[str]:
    cells = tr.find_all(["td", "th"])
    return [c.get_text(" ", strip=True) for c in cells]


def _looks_like_swimmer_header(row_text: str, cells: List[str]) -> bool:
    if not row_text:
        return False
    if "(" not in row_text or ")" not in row_text:
        return False
    # Une ligne d'en-tête nageur contient une année entre parenthèses et
    # généralement peu de cellules détaillées (nom / infos), contrairement
    # à une ligne de résultat qui contient un temps chronométré.
    return bool(_NAME_HEADER_RE.search(row_text)) and not any(_TIME_TOKEN_RE.match(c) for c in cells)


def _looks_like_nage_row(cells: List[str]) -> bool:
    return any(_NAGE_TOKEN_RE.match(c) for c in cells)


def _parse_split_tooltip(tooltip_html: str) -> List[dict]:
    """Parse le contenu (HTML encodé dans l'attribut `data-tippy-content`) de
    l'infobulle des temps de passage d'un résultat.

    Contient, pour chaque repère de distance: le temps CUMULÉ de l'équipe à
    ce point (vert), le SPLIT depuis le repère précédent (rouge, entre
    parenthèses), et - uniquement aux points où se termine une portion
    individuelle (relais) ou une demi-longueur repère (solo) - le temps
    INDIVIDUEL de cette portion (violet, entre crochets). C'est cette
    dernière valeur qui donne le vrai temps d'un relayeur sur sa portion."""
    soup = BeautifulSoup(tooltip_html, "html.parser")
    cells = [c.get_text(strip=True) for c in soup.find_all("td")]

    points: List[dict] = []
    i = 0
    while i < len(cells):
        match = _CHECKPOINT_LABEL_RE.match(cells[i])
        if not match:
            i += 1
            continue
        distance = int(match.group(1))
        cumulative = cells[i + 1] if i + 1 < len(cells) else ""
        split_raw = cells[i + 2] if i + 2 < len(cells) else ""
        leg_raw = cells[i + 3] if i + 3 < len(cells) else ""
        points.append({
            "distance": distance,
            "cumulative": cumulative.strip() or None,
            "split": split_raw.strip().strip("()") or None,
            "leg_time": leg_raw.strip().strip("[]") or None,
        })
        i += 4

    points.sort(key=lambda p: p["distance"])
    return points


def _extract_row_fields(tr) -> ParsedNageRow:
    cell_tags = tr.find_all(["td", "th"])
    cells = [c.get_text(" ", strip=True) for c in cell_tags]

    nage_label = None
    temps = None
    points = None
    classement = None
    relay_position = None
    split_points = None

    for cell_tag, cell in zip(cell_tags, cells):
        if nage_label is None and _NAGE_TOKEN_RE.match(cell):
            nage_label = cell
            continue

        if relay_position is None:
            rel_match = _RELAY_POSITION_RE.search(cell)
            if rel_match:
                relay_position = int(rel_match.group(1))
                continue

        if temps is None:
            button = cell_tag.find("button", class_="tippy-button")
            tooltip_html = button.get("data-tippy-content") if button else None
            button_text = button.get_text(strip=True) if button else None
            if tooltip_html and button_text and (_TIME_TOKEN_RE.match(button_text) or button_text.upper() in NON_TIME_CODES):
                temps = button_text
                split_points = _parse_split_tooltip(tooltip_html)
                continue
            if _TIME_TOKEN_RE.match(cell) or cell.strip().upper() in NON_TIME_CODES:
                temps = cell
                continue

        if classement is None and _RANK_TOKEN_RE.match(cell.strip()):
            classement = cell
            continue

    # Les points sont en général le dernier token purement numérique de la
    # ligne (hors classement déjà consommé).
    numeric_cells = [c for c in cells if c.strip().isdigit()]
    if numeric_cells:
        points = numeric_cells[-1]
        if classement is None and len(numeric_cells) > 1:
            classement = numeric_cells[0]

    return ParsedNageRow(
        raw_label=nage_label or "",
        classement=classement,
        temps=temps,
        points=points,
        relay_position=relay_position,
        split_points=split_points,
    )


def parse_club_results_page(html: str) -> List[SwimmerBlock]:
    """Parse la page 'resultats.php?...&go=res&idclb=IDCLUB' en blocs par nageur.

    Détecte les lignes d'en-tête nageur par leur contenu (nom + année entre
    parenthèses) plutôt que par une position fixe dans le tableau, afin de
    gérer correctement plusieurs nageurs du club sur la même page.
    """
    soup = BeautifulSoup(html, "html.parser")
    rows = soup.find_all("tr")

    blocks: List[SwimmerBlock] = []
    current: Optional[SwimmerBlock] = None

    for row in rows:
        cells = _cell_texts(row)
        if not cells:
            continue
        row_text = " ".join(cells)

        if _looks_like_swimmer_header(row_text, cells):
            info = parse_swimmer_info(row_text)
            is_female = row.find("i", {"class": re.compile("venus")}) is not None
            current = SwimmerBlock(info=info, is_female=is_female)
            blocks.append(current)
            continue

        if current is not None and _looks_like_nage_row(cells):
            current.nages.append(_extract_row_fields(row))

    return blocks


def detect_pool_size(html: str) -> Optional[int]:
    """Best-effort: cherche une mention 'Bassin : 25/50' dans la page."""
    match = _POOL_RE.search(html)
    if match:
        return int(match.group(1))
    return None


def extract_competitions_from_search(html: str) -> List[dict]:
    """Parse la page 'competitions.php?idact=nat&idrch=str|IDCLUB&idann=ANNEE'.

    Retourne une liste de dicts {idcpt, name, date_text} pour chaque
    compétition trouvée (déjà filtrée côté FFN par club et année)."""
    soup = BeautifulSoup(html, "html.parser")
    results = []

    for link in soup.find_all("a"):
        href = link.get("href", "")
        if "resultats.php" not in href:
            continue

        idcpt_match = re.search(r"idcpt=(\d+)", href)
        if not idcpt_match:
            continue

        idcpt = idcpt_match.group(1)
        name = link.get_text(" ", strip=True)

        # La date de la compétition est affichée dans un élément voisin (pas
        # un parent direct du lien), quelques niveaux plus haut dans le DOM:
        # on remonte jusqu'à trouver un ancêtre contenant un descendant dont
        # le texte EST une date (rien d'autre), chaque compétition étant un
        # bloc auto-contenu dans son propre conteneur.
        date_text = None
        container = link
        for _ in range(6):
            if container is None:
                break
            container = container.parent
            if container is None:
                break
            for el in container.find_all(True):
                text = el.get_text(" ", strip=True)
                if _COMP_DATE_LINE_RE.match(text):
                    date_text = text
                    break
            if date_text:
                break

        results.append({"idcpt": idcpt, "name": name, "date_text": date_text})

    # Dédoublonnage (un idcpt peut apparaître plusieurs fois: lien "résultats"
    # + lien "programme" pointant vers la même compétition).
    seen = set()
    unique = []
    for item in results:
        if item["idcpt"] in seen:
            continue
        seen.add(item["idcpt"])
        unique.append(item)

    return unique


# ---------------------------------------------------------------------------
# Meilleures Performances Personnelles (MPP) d'un nageur, par IUF
# ---------------------------------------------------------------------------
# Page 'nat_recherche.php?idact=nat' (soumission POST du formulaire de
# recherche d'un individu, avec idrch_id=IUF): affiche par défaut (idopt=mpp)
# le record personnel du nageur pour chaque épreuve, par taille de bassin -
# exactement ce qu'il faut pour importer "les meilleures performances d'un
# nageur par son numéro unique" sans avoir à parcourir chaque compétition.

_SIMPLE_DATE_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_NATION_SUFFIX_RE = re.compile(r"\(([A-Za-zÀ-ÿ]+)\)\s*$")


@dataclass
class AthletePersonalBest:
    raw_label: str
    pool_size: Optional[int]
    time_display: Optional[str]
    time_centiseconds: Optional[int]
    date: Optional[dt.date]
    city: Optional[str]
    nation: Optional[str]
    points: Optional[int]
    club_name: Optional[str]
    ffn_idcpt: Optional[str]
    ffn_idepr: Optional[str]


@dataclass
class AthletePersonalBests:
    iuf: str
    full_name: str
    year_of_birth: Optional[int]
    nationality: Optional[str]
    sexe: Optional[str]
    bests: List[AthletePersonalBest] = field(default_factory=list)


def parse_personal_bests_page(html: str) -> Optional[AthletePersonalBests]:
    """Parse 'nat_recherche.php?idact=nat' (soumis avec idrch_id=IUF).

    Retourne `None` si l'IUF ne correspond à aucun nageur connu de la base
    FFN (la page reste à 200 OK mais l'en-tête nageur et le tableau MPP sont
    alors vides - c'est ce vide qui signale l'absence de résultat, il n'y a
    pas de code d'erreur HTTP dédié)."""
    soup = BeautifulSoup(html, "html.parser")

    header = soup.find("h5", class_=re.compile(r"text-2xl font-bold tracking-tight"))
    header_text = header.get_text(" ", strip=True) if header else ""
    info = parse_swimmer_info(header_text)

    if not info.iuf:
        return None

    sexe = None
    if header is not None:
        if header.find("i", class_=re.compile("mars")):
            sexe = "M"
        elif header.find("i", class_=re.compile("venus")):
            sexe = "F"

    bests: List[AthletePersonalBest] = []
    current_pool: Optional[int] = None

    table = soup.find("table", class_=re.compile(r"w-full text-sm text-left text-gray-500"))
    if table is not None:
        for row in table.find_all("tr"):
            pool_header = row.find("th", attrs={"colspan": True})
            if pool_header is not None:
                pool_match = re.search(r"Bassin\s*:\s*(25|50)", pool_header.get_text(" ", strip=True))
                if pool_match:
                    current_pool = int(pool_match.group(1))
                continue

            label_cell = row.find("th", scope="row")
            if label_cell is None:
                continue

            cells = row.find_all("td")
            if len(cells) < 8:
                continue

            raw_label = label_cell.get_text(strip=True)
            time_text = cells[0].get_text(strip=True) or None
            location_text = cells[3].get_text(" ", strip=True)
            date_text = cells[4].get_text(strip=True) or None
            club_text = cells[7].get_text(strip=True) or None

            points_match = re.search(r"\d+", cells[2].get_text(strip=True))
            points_value = int(points_match.group()) if points_match else None

            nation_match = _NATION_SUFFIX_RE.search(location_text)
            nation = nation_match.group(1) if nation_match else None
            city = (_NATION_SUFFIX_RE.sub("", location_text)).strip() or None

            link = cells[6].find("a", href=True) if len(cells) > 6 else None
            idcpt = idepr = None
            if link:
                idcpt_match = re.search(r"idcpt=(\d+)", link["href"])
                idepr_match = re.search(r"idepr=(\d+)", link["href"])
                idcpt = idcpt_match.group(1) if idcpt_match else None
                idepr = idepr_match.group(1) if idepr_match else None

            date_value = None
            if date_text:
                date_match = _SIMPLE_DATE_RE.match(date_text)
                if date_match:
                    day, month, year = date_match.groups()
                    try:
                        date_value = dt.date(int(year), int(month), int(day))
                    except ValueError:
                        date_value = None

            bests.append(
                AthletePersonalBest(
                    raw_label=raw_label,
                    pool_size=current_pool,
                    time_display=time_text,
                    time_centiseconds=time_to_centiseconds(time_text) if time_text else None,
                    date=date_value,
                    city=city,
                    nation=nation,
                    points=points_value,
                    club_name=club_text,
                    ffn_idcpt=idcpt,
                    ffn_idepr=idepr,
                )
            )

    return AthletePersonalBests(
        iuf=info.iuf,
        full_name=info.full_name,
        year_of_birth=info.year_of_birth,
        nationality=info.nationality,
        sexe=sexe,
        bests=bests,
    )
