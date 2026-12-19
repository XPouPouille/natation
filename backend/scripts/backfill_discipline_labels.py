# -*- coding: utf-8 -*-
"""Recalcule `discipline` (et, par prudence, `distance`/`is_relay`/
`relay_legs`) de chaque `Result` à partir de son `raw_label`.

Nécessaire après la correction de `parsing._RAW_REPLACEMENTS` (qui ne
retirait pas les suffixes de catégorie " Mixtes" / " Individuel" avant
extraction de la nage): des lignes historiques portent encore une
discipline mal normalisée (ex: "NL Mixtes" au lieu de "Nage Libre"), ce qui
empêche la comparaison en mode compétition (live) de retrouver le meilleur
temps déjà en base pour ces épreuves.

Usage (depuis le conteneur backend ou un environnement avec les mêmes
dépendances): `python -m scripts.backfill_discipline_labels`
"""
from __future__ import annotations

from app.db import session_scope
from app.models import Result
from app.scraper.parsing import parse_nage_label


def main() -> None:
    updated = 0
    with session_scope() as session:
        results = session.query(Result).filter(Result.raw_label.is_not(None)).all()
        for result in results:
            parsed = parse_nage_label(result.raw_label)
            if (
                parsed.discipline != result.discipline
                or parsed.distance != result.distance
                or parsed.is_relay != result.is_relay
                or parsed.relay_legs != result.relay_legs
            ):
                result.discipline = parsed.discipline
                result.distance = parsed.distance
                result.is_relay = parsed.is_relay
                result.relay_legs = parsed.relay_legs
                updated += 1

    print(f"{updated} résultat(s) mis à jour sur {len(results)} analysé(s).")


if __name__ == "__main__":
    main()
