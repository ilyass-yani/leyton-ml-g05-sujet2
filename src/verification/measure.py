"""Fixe le seuil de l'alerte, puis mesure la précision et le rappel des alertes (US-14), sur CPU.

    python -m src.verification.measure models/alerte          # données de développement : écrit seuil.json
    python -m src.verification.measure models/alerte --test   # données séparées, avec le seuil déjà fixé

Une alerte est juste si la phrase n'est pas soutenue par son passage, d'après les étiquettes du jeu.
"""

from __future__ import annotations

import argparse
import json
import time
from collections import defaultdict
from collections.abc import Sequence
from itertools import pairwise
from pathlib import Path
from statistics import fmean
from typing import NamedTuple

from src.evaluation.metrics import bootstrap_ci

from .alerte import THRESHOLD_FILE, Verifier, read_threshold
from .pairs import Pair, download, french, scifact

ARCHIVE = Path("data/raw/scifact/data.tar.gz")


class Scored(NamedTuple):
    pair: Pair
    score: float


def alerts(scored: Sequence[Scored], threshold: float) -> tuple[list[bool], list[bool]]:
    """Pour chaque alerte : est-elle juste ? Pour chaque phrase non soutenue : est-elle signalée ?"""
    right = [not item.pair.supported for item in scored if item.score < threshold]
    found = [item.score < threshold for item in scored if not item.pair.supported]
    return right, found


def f1(scored: Sequence[Scored], threshold: float) -> float:
    right, found = alerts(scored, threshold)
    return 2 * sum(right) / (len(right) + len(found))


def best_threshold(datasets: Sequence[Sequence[Scored]]) -> float:
    """Seuil commun qui donne la meilleure moyenne des F1 ; à égalité, le plus bas (moins d'alertes)."""
    scores = sorted({item.score for scored in datasets for item in scored})
    candidates = [(low + high) / 2 for low, high in pairwise(scores)]
    return max(candidates, key=lambda threshold: fmean(f1(scored, threshold) for scored in datasets))


def _rate(values: Sequence[bool]) -> str:
    if not values:
        return "sans objet"
    low, high = bootstrap_ci([float(value) for value in values])
    return f"{fmean(values):.2f} [{low:.2f} ; {high:.2f}]"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("model", type=Path, help="dossier de model.onnx et tokenizer.json")
    parser.add_argument("--test", action="store_true", help="mesure finale, sans toucher au seuil")
    parser.add_argument("--archive", type=Path, default=ARCHIVE, help="SciFact, téléchargé s'il manque")
    args = parser.parse_args()
    split = "test" if args.test else "dev"
    verifier = Verifier(args.model)
    datasets, lines = {}, []
    for name, pairs in (("SciFact (anglais)", scifact(download(args.archive))[split]), ("Français", french(split))):
        scored, too_long, started = [], 0, time.perf_counter()
        for pair in pairs:
            try:
                scored.append(Scored(pair, verifier.support(pair.passage, pair.sentence)))
            except ValueError:  # comme dans l'application : vérification non faite
                too_long += 1
        milliseconds = 1000 * (time.perf_counter() - started) / len(pairs)
        datasets[name] = scored
        lines.append((name, scored, too_long, milliseconds))
    if args.test:
        threshold = read_threshold(args.model)
    else:
        threshold = best_threshold(list(datasets.values()))
        (args.model / THRESHOLD_FILE).write_text(json.dumps({"seuil": threshold}) + "\n", encoding="utf-8")
    print(f"{args.model}, données {split}, seuil {threshold:.3f}\n")
    print("| Données | Paires | Trop longues | Non soutenues | Alertes | Précision | Rappel | F1 | ms par paire |")
    print("|---|---|---|---|---|---|---|---|---|")
    for name, scored, too_long, milliseconds in lines:
        right, found = alerts(scored, threshold)
        print(
            f"| {name} | {len(scored)} | {too_long} | {len(found)} | {len(right)} | {_rate(right)} "
            f"| {_rate(found)} | {f1(scored, threshold):.2f} | {milliseconds:.0f} |"
        )
    print(f"\nMoyenne des F1 (le modèle se choisit sur les données dev) : {fmean(f1(s, threshold) for s in datasets.values()):.3f}")
    kinds = defaultdict(list)
    for item in datasets["Français"]:
        kinds[item.pair.group].append(item.score < threshold)
    print("\nFrançais, phrases signalées par type de modification :")
    for kind, flags in kinds.items():
        print(f"- {kind} : {sum(flags)} sur {len(flags)}")


if __name__ == "__main__":
    main()
