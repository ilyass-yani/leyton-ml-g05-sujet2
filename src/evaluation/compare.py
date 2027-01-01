"""BM25 contre un ou plusieurs rerankers : Recall@10, nDCG@10, écart avec intervalle de confiance, temps (US-10).

    python -m src.evaluation.compare dossiers.jsonl --model models/reranker-base --model models/reranker

Une ligne JSON par dossier : `id`, `profile` (ProjectProfile) ou `query` (texte), `sources` (candidats, format
Source) et `relevant` (identifiants attendus). Un attendu absent des candidats compte comme manqué partout.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path
from statistics import fmean

from src.models import ProjectProfile, Source
from src.search.rerank import CrossEncoder, Scorer, bm25_scores, order_sources, ranking_query

from .metrics import bootstrap_ci, ndcg_at_k, recall_at_k

K = 10


def evaluate(dossiers: list[dict], method: str, scorer: Scorer) -> dict[str, list[float]]:
    results: dict[str, list[float]] = {"recall": [], "ndcg": [], "seconds": []}
    for dossier in dossiers:
        query = (
            ranking_query(ProjectProfile.model_validate(dossier["profile"]), method)
            if "profile" in dossier
            else dossier["query"]
        )
        sources = [Source.model_validate(source) for source in dossier["sources"]]
        started = time.perf_counter()
        ranked = [source.source_id for source, _ in order_sources(query, sources, scorer)]
        results["seconds"].append(time.perf_counter() - started)
        results["recall"].append(recall_at_k(ranked, dossier["relevant"], K))
        results["ndcg"].append(ndcg_at_k(ranked, dossier["relevant"], K))
    return results


def _gain(name: str, new: list[float], old: list[float]) -> str:
    gains = [100 * (after - before) for after, before in zip(new, old, strict=True)]
    low, high = bootstrap_ci(gains)
    return f"{name} {fmean(gains):+.1f} points [{low:+.1f} ; {high:+.1f}]"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dossiers", type=Path)
    parser.add_argument("--model", type=Path, action="append", default=[], help="dossier d'un reranker, répétable")
    parser.add_argument("--sample", type=int, help="tirage de N dossiers (graine fixe), pour un essai rapide")
    args = parser.parse_args()
    dossiers = [json.loads(line) for line in args.dossiers.read_text(encoding="utf-8").splitlines() if line.strip()]
    if args.sample and args.sample < len(dossiers):
        dossiers = random.Random(0).sample(dossiers, args.sample)
    results = {"BM25": evaluate(dossiers, "bm25", bm25_scores)}
    for model in args.model:
        results[str(model)] = evaluate(dossiers, "bge", CrossEncoder(model))
    print(f"{len(dossiers)} dossiers, {fmean(len(item['sources']) for item in dossiers):.0f} candidats en moyenne")
    print(f"\n| Classement | Recall@{K} | nDCG@{K} | Secondes par dossier |\n|---|---|---|---|")
    for name, result in results.items():
        print(f"| {name} | {fmean(result['recall']):.3f} | {fmean(result['ndcg']):.3f} | {fmean(result['seconds']):.2f} |")
    names = list(results)
    print("\nÉcarts, intervalle de confiance à 95 % (bootstrap sur les dossiers) :")
    for index, name in enumerate(names):
        for before in names[:index]:
            gains = [_gain(metric, results[name][metric], results[before][metric]) for metric in ("recall", "ndcg")]
            print(f"- {name} contre {before} : {', '.join(gains)}")


if __name__ == "__main__":
    main()
