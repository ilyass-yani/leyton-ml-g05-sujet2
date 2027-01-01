"""Corrections de sources du consultant, exportées en paires d'entraînement du reranker (US-11).

    python -m src.training.export_corrections --out data/private/corrections.jsonl

Même format que le train.jsonl de src.training.build_pairs. Les requêtes contiennent les verrous des clients :
le fichier reste sous data/private/, voir docs/reranker.md.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterator
from pathlib import Path

from src import graph
from src.app import dossiers
from src.models import ProjectProfile, Source
from src.search.broaden import new_sources
from src.search.rerank import ranking_query, source_text

from .build_pairs import NEGATIVES

DOSSIERS_ROOT = Path(__file__).resolve().parents[2] / "data" / "private" / "dossiers"


def correction_pairs(
    profile: ProjectProfile, corrections: list[dict], ranked: list[Source], others: list[Source]
) -> Iterator[dict]:
    """Source ajoutée : texte pertinent ; source retirée : négatif.

    S'il n'y a que des retraits, les sources les mieux classées et laissées en place servent de textes pertinents ;
    s'il n'y a que des ajouts, les sources non retenues par le classement servent de négatifs.
    """
    latest: dict[str, list[Source]] = {"ajout": [], "retrait": []}
    for correction in reversed(corrections):
        # Seule la dernière décision sur une source compte ; S1 peut désigner une autre source après une relance.
        if new_sources([*latest["ajout"], *latest["retrait"]], [correction["source"]]):
            latest[correction["action"]].append(correction["source"])
    corrected = [*latest["ajout"], *latest["retrait"]]
    if not corrected:
        return
    negatives = latest["retrait"] or new_sources(corrected, others)[:NEGATIVES]
    groups = [negatives[start : start + NEGATIVES] for start in range(0, len(negatives), NEGATIVES)]
    positives = latest["ajout"] or new_sources(corrected, ranked)[: len(groups)]
    if not positives or not groups:
        return
    query = ranking_query(profile, "bge")
    # Chaque ajout et chaque retrait sert au moins une fois.
    for index in range(max(len(positives), len(groups))):
        yield {
            "query": query,
            "positive": source_text(positives[index % len(positives)]),
            "negatives": [source_text(source) for source in groups[index % len(groups)]],
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dossiers", type=Path, default=DOSSIERS_ROOT, help="dossier qui contient base.sqlite")
    parser.add_argument("--out", type=Path, default=Path("data/private/corrections.jsonl"))
    args = parser.parse_args()
    database = dossiers.database_path(args.dossiers)
    if not database.is_file():
        parser.error(f"base introuvable : {database}")
    count = 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="\n") as out:
        for dossier in dossiers.list_sent_dossiers(args.dossiers):
            corrections = dossiers.list_corrections(args.dossiers, dossier["id"])
            if not corrections:
                continue
            profile = graph.read_profile(database, dossier["id"]).profile
            search = graph.read_search_results(database, dossier["id"])
            ranked = [source for source, _ in search.ranking]
            pairs = list(correction_pairs(profile, corrections, ranked, search.others)) if profile else []
            if not pairs:
                print(f"{dossier['id']} : corrections ignorées, pas de source à leur opposer")
            for pair in pairs:
                out.write(json.dumps(pair, ensure_ascii=False) + "\n")
            count += len(pairs)
    print(f"{count} exemples écrits dans {args.out}")


if __name__ == "__main__":
    main()
