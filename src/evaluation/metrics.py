"""Métriques de classement pour comparer BM25 et le reranker (EN-05, US-10).

La pertinence est binaire : une source est dans la vérité terrain d'un dossier ou non.
`math.fsum` et non `sum` : l'arrondi de `sum` change entre Python 3.11 et 3.12, donc les scores aussi.
"""

from __future__ import annotations

import math
import random
from collections.abc import Collection, Sequence


def _check(ranked: Sequence[str], relevant: Collection[str], k: int) -> None:
    if k < 1:
        raise ValueError("k doit être au moins 1")
    if not relevant:
        raise ValueError("vérité terrain vide : la métrique n'a pas de sens")
    if len(set(ranked)) != len(ranked):
        raise ValueError("le classement contient des doublons")


def recall_at_k(ranked: Sequence[str], relevant: Collection[str], k: int) -> float:
    """Part des sources pertinentes retrouvées dans les k premiers résultats."""
    _check(ranked, relevant, k)
    relevant = set(relevant)
    return len(relevant.intersection(ranked[:k])) / len(relevant)


def ndcg_at_k(ranked: Sequence[str], relevant: Collection[str], k: int) -> float:
    """nDCG@k binaire : 1 si le classement met toutes les sources pertinentes en tête."""
    _check(ranked, relevant, k)
    relevant = set(relevant)
    dcg = math.fsum(1 / math.log2(i + 2) for i, item in enumerate(ranked[:k]) if item in relevant)
    ideal = math.fsum(1 / math.log2(i + 2) for i in range(min(k, len(relevant))))
    return dcg / ideal


def bootstrap_ci(
    values: Sequence[float],
    confidence: float = 0.95,
    n_resamples: int = 10_000,
    seed: int = 0,
) -> tuple[float, float]:
    """Intervalle de confiance de la moyenne par bootstrap (rééchantillonnage des dossiers).

    Exemple : `values` = écart de nDCG@10 (reranker moins BM25) pour chaque dossier.
    """
    if not values:
        raise ValueError("aucune valeur")
    if not 0 < confidence < 1:
        raise ValueError("confidence doit être entre 0 et 1")
    rng = random.Random(seed)
    n = len(values)
    means = sorted(math.fsum(rng.choices(values, k=n)) / n for _ in range(n_resamples))
    alpha = (1 - confidence) / 2
    return means[int(alpha * (n_resamples - 1))], means[int((1 - alpha) * (n_resamples - 1))]
