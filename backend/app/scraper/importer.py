# -*- coding: utf-8 -*-
"""Orchestration de l'import: club -> compétitions -> nageurs -> résultats.

Fonction principale: `run_import`. Conçue pour être appelée aussi bien par
le planificateur (APScheduler) que par les endpoints API (import manuel /
import ciblé sur une année).
"""
from __future__ import annotations

import logging
import datetime as dt
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Club, Swimmer, Competition, Result, AgeCategoryRule, ImportRun, Settings
from .ffn_client import FFNClient, FFNClientError
from . import parsing

logger = logging.getLogger("natation.scraper.importer")


def _find_or_create_swimmer(session: Session, club: Club, info: parsing.ParsedSwimmerInfo, sexe: Optional[str]) -> Swimmer:
    swimmer = None

    if info.iuf:
        swimmer = session.execute(select(Swimmer).where(Swimmer.iuf == info.iuf)).scalar_one_or_none()

    if swimmer is None:
        # Repli: rapprochement par nom complet + année de naissance dans le
        # même club (utile si l'IUF est absent sur une vieille compétition).
        stmt = select(Swimmer).where(
            Swimmer.club_id == club.id,
            Swimmer.full_name == info.full_name,
            Swimmer.year_of_birth == info.year_of_birth,
        )
        swimmer = session.execute(stmt).scalar_one_or_none()

    if swimmer is None:
        last_guess, first_guess = parsing.guess_name_parts(info.full_name)
        swimmer = Swimmer(
            iuf=info.iuf,
            full_name=info.full_name,
            last_name_guess=last_guess,
            first_name_guess=first_guess,
            sexe=sexe,
            year_of_birth=info.year_of_birth,
            nationality=info.nationality,
            club_id=club.id,
        )
        session.add(swimmer)
        session.flush()
    else:
        # Mise à jour douce d'informations manquantes (ex: IUF découvert plus tard).
        changed = False
        if swimmer.iuf is None and info.iuf:
            swimmer.iuf = info.iuf
            changed = True
        if swimmer.sexe is None and sexe:
            swimmer.sexe = sexe
            changed = True
        if changed:
            session.flush()

    return swimmer


def _build_split_times(raw_points: Optional[list]) -> Optional[list]:
    """Convertit les temps de passage bruts (chaînes) en JSON stockable, avec
    les centièmes de seconde calculés pour un usage éventuel côté graphique."""
    if not raw_points:
        return None
    result = []
    for p in raw_points:
        result.append({
            "distance": p["distance"],
            "cumulative_display": p["cumulative"],
            "cumulative_centiseconds": parsing.time_to_centiseconds(p["cumulative"]) if p["cumulative"] else None,
            "split_display": p["split"],
            "split_centiseconds": parsing.time_to_centiseconds(p["split"]) if p["split"] else None,
            "leg_display": p["leg_time"],
            "leg_centiseconds": parsing.time_to_centiseconds(p["leg_time"]) if p["leg_time"] else None,
        })
    return result


def _individual_relay_time(parsed_label, relay_position: Optional[int], split_times: Optional[list]):
    """Pour un relais, la cellule principale de la page FFN n'affiche que le
    temps TOTAL de l'équipe. Le temps INDIVIDUEL du nageur sur sa portion est
    encodé dans les temps de passage (valeur 'leg' entre crochets), au repère
    de distance correspondant à la fin de sa portion (position * distance
    d'une portion). Retourne (None, None) si non déterminable - on retombe
    alors sur le temps d'équipe plutôt que d'échouer l'import."""
    if not (parsed_label.is_relay and relay_position and parsed_label.distance and split_times):
        return None, None
    leg_checkpoint = relay_position * parsed_label.distance
    for point in split_times:
        if point["distance"] == leg_checkpoint and point["leg_centiseconds"] is not None:
            return point["leg_display"], point["leg_centiseconds"]
    return None, None


def _get_category_rules(session: Session) -> list:
    stmt = select(AgeCategoryRule).order_by(AgeCategoryRule.sort_order)
    return list(session.execute(stmt).scalars().all())


def _result_already_exists(session: Session, swimmer_id: int, competition_id: int, raw_label: str, time_display: Optional[str]) -> bool:
    """Détecte un doublon avant insertion d'un résultat.

    Clé de doublon: même nageur, même compétition, même libellé d'épreuve
    ET même temps affiché. On inclut volontairement le temps dans la clé
    plutôt que de se limiter à (nageur, compétition, épreuve): une série et
    une finale du même 50 NL, par exemple, ont des temps différents et ne
    doivent pas être confondues avec un doublon - seule une ré-importation
    de la même ligne (import relancé, compétition déjà partiellement
    traitée...) doit être ignorée."""
    stmt = select(Result.id).where(
        Result.swimmer_id == swimmer_id,
        Result.competition_id == competition_id,
        Result.raw_label == raw_label,
        Result.time_display == time_display,
    ).limit(1)
    return session.execute(stmt).first() is not None


def _import_competition(
    session: Session,
    client: FFNClient,
    club: Club,
    idcpt: str,
    name_hint: str,
    date_text: Optional[str],
    season_year: int,
    category_rules: list,
) -> tuple:
    """Importe une compétition (déjà connue comme incluant le club) et ses
    résultats club-only. Retourne (résultats_créés, doublons_ignorés)."""

    date_start, date_end = parsing.parse_date_range(date_text)

    # Réutilise la compétition si elle existe déjà (cas d'un ré-essai après
    # échec précédent) plutôt que d'en recréer une - `ffn_idcpt` est unique
    # en base, une seconde insertion échouerait de toute façon.
    competition = session.execute(select(Competition).where(Competition.ffn_idcpt == idcpt)).scalar_one_or_none()

    if competition is None:
        competition = Competition(
            ffn_idcpt=idcpt,
            name=name_hint,
            date_text=date_text,
            date_start=date_start,
            date_end=date_end,
            season_year=season_year,
            club_id=club.id,
            club_participated=True,
        )
        session.add(competition)
        session.flush()

    try:
        detail = client.get_club_results_for_competition(idcpt=idcpt, idclub=club.ffn_idclub)
    except FFNClientError as exc:
        logger.warning("Echec récupération résultats compétition %s: %s", idcpt, exc)
        competition.results_imported = False
        session.flush()
        return 0, 0

    if detail.name:
        competition.name = detail.name
    if detail.pool_size:
        competition.pool_size = detail.pool_size

    results_created = 0
    duplicates_skipped = 0
    # L'année utilisée pour le calcul d'âge FFN est l'année de la compétition
    # (date_start si connue, sinon l'année de recherche).
    age_ref_year = date_start.year if date_start else season_year

    for block in detail.swimmers:
        sexe = "F" if block.is_female else "M"
        swimmer = _find_or_create_swimmer(session, club, block.info, sexe)

        for nage_row in block.nages:
            if not nage_row.raw_label:
                continue

            # Vérification de doublon: si ce résultat (même nageur, même
            # compétition, même épreuve, même temps) existe déjà en base -
            # typiquement parce que cette compétition avait été partiellement
            # importée lors d'un essai précédent - on l'ignore et on passe à
            # l'entrée suivante plutôt que de l'insérer une deuxième fois.
            if _result_already_exists(session, swimmer.id, competition.id, nage_row.raw_label, nage_row.temps):
                duplicates_skipped += 1
                continue

            parsed_label = parsing.parse_nage_label(nage_row.raw_label)
            split_times = _build_split_times(nage_row.split_points)

            # Sur un relais, la page FFN n'affiche que le temps TOTAL de
            # l'équipe dans la cellule principale - on retrouve le temps
            # INDIVIDUEL du nageur sur sa portion dans les temps de passage
            # (voir _individual_relay_time). Pour une épreuve individuelle,
            # le temps affiché est déjà celui du nageur.
            indiv_display, indiv_centis = _individual_relay_time(parsed_label, nage_row.relay_position, split_times)
            time_display = indiv_display if indiv_display is not None else nage_row.temps
            time_centis = indiv_centis if indiv_centis is not None else (
                parsing.time_to_centiseconds(nage_row.temps) if nage_row.temps else None
            )

            age, category = parsing.compute_age_and_category(swimmer.year_of_birth, age_ref_year, category_rules)

            rank_value = None
            if nage_row.classement:
                digits = "".join(c for c in nage_row.classement if c.isdigit())
                rank_value = int(digits) if digits else None

            points_value = int(nage_row.points) if nage_row.points and nage_row.points.isdigit() else None

            result = Result(
                swimmer_id=swimmer.id,
                competition_id=competition.id,
                discipline=parsed_label.discipline,
                distance=parsed_label.distance,
                is_relay=parsed_label.is_relay,
                relay_legs=parsed_label.relay_legs,
                relay_position=nage_row.relay_position,
                raw_label=nage_row.raw_label,
                pool_size=detail.pool_size,
                time_display=time_display,
                time_centiseconds=time_centis,
                split_times=split_times,
                rank=rank_value,
                points=points_value,
                age_at_competition=age,
                category=category,
            )
            session.add(result)
            results_created += 1

    competition.results_imported = True
    session.flush()
    return results_created, duplicates_skipped


def import_swimmer_best_performances(
    session: Session,
    club: Club,
    iuf: str,
    client: Optional[FFNClient] = None,
) -> ImportRun:
    """Importe les Meilleures Performances Personnelles (MPP) d'UN nageur,
    retrouvé par son IUF (numéro de licence FFN unique) plutôt que via la
    recherche habituelle "compétitions du club".

    Chaque compétition découverte via le MPP est créée avec
    `results_imported=False`: elle n'est donc PAS considérée comme déjà
    traitée par l'import habituel (`run_import`), qui pourra toujours la
    reparcourir plus tard pour y importer les résultats de TOUT le club
    (le MPP ne donne que le meilleur temps de ce nageur sur chaque
    épreuve, pas la liste complète des engagés)."""
    client = client or FFNClient()

    run = ImportRun(trigger_type="swimmer_iuf", season_year=None)
    session.add(run)
    session.flush()

    category_rules = _get_category_rules(session)

    try:
        bests_data = client.get_athlete_personal_bests(iuf)
    except FFNClientError as exc:
        run.status = "error"
        run.error_message = f"Erreur réseau FFN: {exc}"
        run.finished_at = dt.datetime.now(dt.timezone.utc)
        session.commit()
        return run

    if bests_data is None:
        run.status = "error"
        run.error_message = f"Aucun nageur trouvé pour l'IUF {iuf}."
        run.finished_at = dt.datetime.now(dt.timezone.utc)
        session.commit()
        return run

    info = parsing.ParsedSwimmerInfo(
        full_name=bests_data.full_name,
        year_of_birth=bests_data.year_of_birth,
        nationality=bests_data.nationality,
        iuf=bests_data.iuf,
    )
    swimmer = _find_or_create_swimmer(session, club, info, bests_data.sexe)
    session.commit()

    competitions_cache: dict = {}
    new_competitions = 0
    new_results = 0
    duplicates_skipped = 0
    errors: List[str] = []

    for best in bests_data.bests:
        if not best.ffn_idcpt or not best.time_display:
            continue

        try:
            competition = competitions_cache.get(best.ffn_idcpt)
            if competition is None:
                competition = session.execute(
                    select(Competition).where(Competition.ffn_idcpt == best.ffn_idcpt)
                ).scalar_one_or_none()

            if competition is None:
                try:
                    comp_name = client.get_competition_title(best.ffn_idcpt)
                except FFNClientError:
                    comp_name = None

                competition = Competition(
                    ffn_idcpt=best.ffn_idcpt,
                    name=comp_name or f"Compétition {best.ffn_idcpt}",
                    city=best.city,
                    pool_size=best.pool_size,
                    date_text=best.date.strftime("%d/%m/%Y") if best.date else None,
                    date_start=best.date,
                    date_end=best.date,
                    season_year=best.date.year if best.date else dt.datetime.now().year,
                    club_id=club.id,
                    club_participated=True,
                    results_imported=False,
                )
                session.add(competition)
                session.flush()
                new_competitions += 1

            competitions_cache[best.ffn_idcpt] = competition

            if _result_already_exists(session, swimmer.id, competition.id, best.raw_label, best.time_display):
                duplicates_skipped += 1
                continue

            parsed_label = parsing.parse_nage_label(best.raw_label)
            age_ref_year = competition.date_start.year if competition.date_start else dt.datetime.now().year
            age, category = parsing.compute_age_and_category(swimmer.year_of_birth, age_ref_year, category_rules)

            result = Result(
                swimmer_id=swimmer.id,
                competition_id=competition.id,
                discipline=parsed_label.discipline,
                distance=parsed_label.distance,
                is_relay=parsed_label.is_relay,
                relay_legs=parsed_label.relay_legs,
                raw_label=best.raw_label,
                pool_size=best.pool_size,
                time_display=best.time_display,
                time_centiseconds=best.time_centiseconds,
                points=best.points,
                age_at_competition=age,
                category=category,
            )
            session.add(result)
            new_results += 1
            session.commit()
        except Exception as exc:  # noqa: BLE001 - on isole les erreurs par performance
            session.rollback()
            msg = f"Compétition {best.ffn_idcpt} ({best.raw_label}): {exc}"
            logger.exception(msg)
            errors.append(msg)

    run.status = "success" if not errors else "success_with_errors"
    run.new_competitions = new_competitions
    run.new_results = new_results
    run.duplicates_skipped = duplicates_skipped
    run.error_message = "\n".join(errors) if errors else None
    run.finished_at = dt.datetime.now(dt.timezone.utc)
    session.commit()
    return run


def run_import(
    session: Session,
    club: Club,
    season_years: List[int],
    trigger_type: str,
    client: Optional[FFNClient] = None,
) -> ImportRun:
    """Lance un import pour un club sur une liste d'années.

    Une compétition dont les résultats ont déjà été intégralement importés
    (`results_imported=True`) est considérée "déjà analysée" et n'est jamais
    re-téléchargée, conformément au besoin exprimé. En revanche, une
    compétition connue mais dont l'import avait échoué la fois précédente
    (`results_imported=False`) est automatiquement retentée.

    À l'intérieur d'une compétition, chaque résultat est vérifié
    individuellement avant insertion (voir `_result_already_exists`) : s'il
    s'agit d'un doublon (déjà en base), on l'ignore et on passe à l'entrée
    suivante plutôt que de le réinsérer. Cela rend un ré-essai sûr (aucun
    résultat en double) sans avoir à tout supprimer au préalable.
    """
    client = client or FFNClient()

    run = ImportRun(trigger_type=trigger_type, season_year=season_years[0] if len(season_years) == 1 else None)
    session.add(run)
    session.flush()

    category_rules = _get_category_rules(session)

    total_processed_competitions = 0
    total_new_results = 0
    total_duplicates_skipped = 0
    errors: List[str] = []

    try:
        for year in season_years:
            try:
                found = client.get_club_competitions(club.ffn_idclub, year)
            except FFNClientError as exc:
                msg = f"Année {year}: échec de la recherche de compétitions ({exc})"
                logger.error(msg)
                errors.append(msg)
                continue

            # Seules les compétitions déjà entièrement importées sont
            # considérées "déjà analysées" et ignorées d'emblée. Une
            # compétition connue mais restée en échec (résultats non
            # importés) est retentée ci-dessous.
            already_done_ids = set(
                session.execute(
                    select(Competition.ffn_idcpt).where(
                        Competition.season_year == year,
                        Competition.results_imported.is_(True),
                    )
                ).scalars().all()
            )

            for comp in found:
                if comp["idcpt"] in already_done_ids:
                    continue  # déjà analysée, on passe à l'entrée suivante

                try:
                    created, duplicates = _import_competition(
                        session=session,
                        client=client,
                        club=club,
                        idcpt=comp["idcpt"],
                        name_hint=comp["name"],
                        date_text=comp.get("date_text"),
                        season_year=year,
                        category_rules=category_rules,
                    )
                    total_processed_competitions += 1
                    total_new_results += created
                    total_duplicates_skipped += duplicates
                    session.commit()
                except Exception as exc:  # noqa: BLE001 - on isole les erreurs par compétition
                    session.rollback()
                    msg = f"Compétition {comp['idcpt']} ({comp.get('name')}): {exc}"
                    logger.exception(msg)
                    errors.append(msg)

        run.status = "success" if not errors else "success_with_errors"
        run.new_competitions = total_processed_competitions
        run.new_results = total_new_results
        run.duplicates_skipped = total_duplicates_skipped
        run.error_message = "\n".join(errors) if errors else None

    except Exception as exc:  # noqa: BLE001
        session.rollback()
        run.status = "error"
        run.error_message = str(exc)
        logger.exception("Echec de l'import")

    run.finished_at = dt.datetime.now(dt.timezone.utc)
    session.add(run)

    settings = session.get(Settings, 1)
    if settings:
        settings.last_run_at = run.finished_at
        settings.last_run_status = run.status
        settings.last_run_summary = (
            f"{total_processed_competitions} compétition(s) traitée(s), "
            f"{total_new_results} résultat(s) importé(s)"
            + (f", {total_duplicates_skipped} doublon(s) ignoré(s)" if total_duplicates_skipped else "")
            + "."
            + (f" {len(errors)} erreur(s)." if errors else "")
        )
        session.add(settings)

    session.commit()
    return run
