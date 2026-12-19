# -*- coding: utf-8 -*-
"""Fonctions de parsing pures (sans réseau) pour les données FFN.

Isolées dans ce module pour être facilement testables unitairement.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from typing import Optional, List, Tuple

DISCIPLINE_MAP = {
    "NL": "Nage Libre",
    "Dos": "Dos",
    "Bra.": "Brasse",
    "Pap.": "Papillon",
    "4 N.": "4 Nages",
}

# Abréviations utilisées par l'affichage FFN pour normaliser un libellé brut
# (ex: "Nage Libre" -> "NL"), avant de tenter le découpage distance/nage.
# "Mixtes" (ex: "800 Nage Libre Mixtes") et "Individuel" (ex: "4x100 4 Nages
# Individuel Dames") sont de simples qualificatifs de catégorie, pas une
# nage: sans leur suppression ici ils restent collés à l'abréviation de nage
# (ex. discipline stockée "NL Mixtes" au lieu de "Nage Libre"), ce qui casse
# ensuite toute comparaison par discipline (live vs historique).
_RAW_REPLACEMENTS = [
    (" Dames", ""),
    (" Messieurs", ""),
    (" Mixtes", ""),
    (" Individuel", ""),
    ("Nage Libre", "NL"),
    ("Brasse", "Bra."),
    ("Papillon", "Pap."),
    ("4 Nages", "4 N."),
]

_LABEL_RE = re.compile(r"^\s*(\d+)(?:\s*[xX]\s*(\d+))?\s+(.+?)\s*$")

# Formats de temps rencontrés: "01:02.35" (mm:ss.cc), "58.32" (ss.cc),
# éventuellement "1:02:03.45" (h:mm:ss.cc, très rare en natation), ou des
# codes non numériques (disqualification, absence...).
_TIME_RE = re.compile(r"^(?:(\d+):)?(?:(\d+):)?(\d{1,2})[.,](\d{1,2})$")
NON_TIME_CODES = {"DSQ", "NP", "ABS", "FOR", "DNS", "DNF", "NC", "REL"}


@dataclass
class ParsedLabel:
    raw_label: str
    canonical_label: str
    discipline: Optional[str]
    discipline_abbr: Optional[str]
    distance: Optional[int]
    is_relay: bool
    relay_legs: Optional[int]


def canonicalize_label(raw: str) -> str:
    """Normalise un libellé d'épreuve vers la forme abrégée FFN (ex: '50 NL')."""
    text = raw.strip()
    for old, new in _RAW_REPLACEMENTS:
        text = text.replace(old, new)
    return re.sub(r"\s+", " ", text).strip()


def parse_nage_label(raw: str) -> ParsedLabel:
    """Découpe un libellé d'épreuve en distance / discipline / relais.

    Exemples gérés: "50 NL", "100 Dos", "200 Bra.", "100 4 N.",
    "4x100 NL", "4x50 4 N.", "10x50 NL".
    """
    canonical = canonicalize_label(raw)
    match = _LABEL_RE.match(canonical)

    if not match:
        return ParsedLabel(
            raw_label=raw,
            canonical_label=canonical,
            discipline=None,
            discipline_abbr=None,
            distance=None,
            is_relay=False,
            relay_legs=None,
        )

    first, second, abbr = match.groups()
    discipline_name = DISCIPLINE_MAP.get(abbr.strip(), abbr.strip())

    if second is not None:
        # Relais: "4x100 NL" -> 4 relayeurs, 100m chacun
        return ParsedLabel(
            raw_label=raw,
            canonical_label=canonical,
            discipline=discipline_name,
            discipline_abbr=abbr.strip(),
            distance=int(second),
            is_relay=True,
            relay_legs=int(first),
        )

    return ParsedLabel(
        raw_label=raw,
        canonical_label=canonical,
        discipline=discipline_name,
        discipline_abbr=abbr.strip(),
        distance=int(first),
        is_relay=False,
        relay_legs=None,
    )


def time_to_centiseconds(temps: str) -> Optional[int]:
    """Convertit un temps affiché FFN en centièmes de seconde.

    Retourne None si le texte n'est pas un temps chronométré exploitable
    (disqualification, absence, forfait...).
    """
    if not temps:
        return None

    text = temps.strip().upper()
    if not text:
        return None

    if any(code in text for code in NON_TIME_CODES):
        return None

    match = _TIME_RE.match(text.replace(",", "."))
    if not match:
        return None

    hours_or_none, minutes_or_none, seconds, centis = match.groups()

    # Le regex est écrit pour capturer jusqu'à deux groupes optionnels
    # "X:" avant "SS.cc". On les réaffecte selon ce qui a été trouvé.
    parts = [p for p in (hours_or_none, minutes_or_none) if p is not None]
    hours = 0
    minutes = 0
    if len(parts) == 2:
        hours, minutes = int(parts[0]), int(parts[1])
    elif len(parts) == 1:
        minutes = int(parts[0])

    centis_val = int(centis)
    if len(centis) == 1:
        centis_val *= 10

    total = ((hours * 60 + minutes) * 60 + int(seconds)) * 100 + centis_val
    return total


def centiseconds_to_display(value: Optional[int]) -> Optional[str]:
    """Formate des centièmes de seconde en chaîne lisible (mm:ss.cc)."""
    if value is None:
        return None

    minutes, remainder = divmod(value, 6000)
    seconds, centis = divmod(remainder, 100)

    if minutes > 0:
        return f"{minutes}:{seconds:02d}.{centis:02d}"
    return f"{seconds}.{centis:02d}"


_NAME_INFO_RE = re.compile(
    r"^(?P<name>.*?)\s*\(\s*(?P<year>\d{4})(?:\s*/\s*\d+\s*ans)?\s*\)\s*(?P<nat>[A-Za-zÀ-ÿ]*)\s*(?:\[(?P<iuf>\d+)\])?\s*$"
)


@dataclass
class ParsedSwimmerInfo:
    full_name: str
    year_of_birth: Optional[int]
    nationality: Optional[str]
    iuf: Optional[str]


def parse_swimmer_info(text: str) -> ParsedSwimmerInfo:
    """Parse une ligne du type 'NOM Prénom (1993) FRA [123456]'.

    Gère aussi la variante avec âge explicite '(1993/32 ans)'.
    Retombe sur le texte brut comme nom si le format n'est pas reconnu
    (mieux vaut un nom mal découpé qu'une exception qui casse tout l'import).
    """
    cleaned = " ".join(text.split())
    match = _NAME_INFO_RE.match(cleaned)

    if not match:
        return ParsedSwimmerInfo(full_name=cleaned, year_of_birth=None, nationality=None, iuf=None)

    year = match.group("year")
    return ParsedSwimmerInfo(
        full_name=match.group("name").strip(),
        year_of_birth=int(year) if year else None,
        nationality=(match.group("nat") or "").strip() or None,
        iuf=match.group("iuf"),
    )


def guess_name_parts(full_name: str):
    """Heuristique NOM/Prénom: en France les résultats FFN affichent
    'NOM Prénom' avec le nom de famille en majuscules. On prend les
    tokens de tête tout en majuscules (>=2 lettres) comme nom de famille.
    Retourne (last_name_guess, first_name_guess), les deux pouvant être None."""
    tokens = full_name.split()
    if not tokens:
        return None, None

    last_tokens: List[str] = []
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        letters = [c for c in tok if c.isalpha()]
        if letters and all(c == c.upper() for c in letters) and len(letters) >= 2:
            last_tokens.append(tok)
            idx += 1
        else:
            break

    if not last_tokens:
        return None, full_name

    last_name = " ".join(last_tokens)
    first_name = " ".join(tokens[idx:]) or None
    return last_name, first_name


_DATE_RANGE_RE = re.compile(
    r"(?:(?P<d1>\d{1,2})/(?P<m1>\d{1,2})\s*-\s*[^\d]*)?(?P<d2>\d{1,2})/(?P<m2>\d{1,2})/(?P<y>\d{4})"
)


def parse_date_range(date_text: Optional[str]) -> Tuple[Optional[dt.date], Optional[dt.date]]:
    """Parse un texte de date FFN, ex: '25/05 - 30/05/2026' ou '14/09/2026'.

    Retourne (date_debut, date_fin). Si un seul jour est présent, les deux
    valeurs retournées sont identiques. Retourne (None, None) si non parsable
    plutôt que de lever une exception (une date manquante ne doit pas faire
    échouer tout un import)."""
    if not date_text:
        return None, None

    match = _DATE_RANGE_RE.search(date_text)
    if not match:
        return None, None

    year = int(match.group("y"))

    try:
        date_end = dt.date(year, int(match.group("m2")), int(match.group("d2")))
    except ValueError:
        return None, None

    if match.group("d1") and match.group("m1"):
        try:
            date_start = dt.date(year, int(match.group("m1")), int(match.group("d1")))
        except ValueError:
            date_start = date_end
    else:
        date_start = date_end

    return date_start, date_end


def compute_age_and_category(year_of_birth: Optional[int], season_year: int, category_rules: list):
    """Calcule l'âge FFN (année de compétition - année de naissance) et la
    catégorie correspondante à partir des règles configurées.

    `category_rules` est une liste d'objets/dicts avec min_age/max_age/label,
    triés par sort_order (fournir la liste déjà triée)."""
    if year_of_birth is None:
        return None, None

    age = season_year - year_of_birth

    for rule in category_rules:
        min_age = rule["min_age"] if isinstance(rule, dict) else rule.min_age
        max_age = rule["max_age"] if isinstance(rule, dict) else rule.max_age
        label = rule["label"] if isinstance(rule, dict) else rule.label
        if min_age <= age <= max_age:
            return age, label

    return age, None
