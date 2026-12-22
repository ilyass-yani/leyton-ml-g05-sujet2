"""Reproducible BM25 baseline over retrieved source metadata."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Sequence

from rank_bm25 import BM25Okapi

from .collection import Candidate
from .queries import SearchQuery


@dataclass(frozen=True)
class RankedCandidate:
    candidate: Candidate
    score: float
    rank: int


def tokenize(text: str) -> list[str]:
    """Fixed Unicode alphanumeric tokenizer used by the frozen baseline."""
    return re.findall(r"[^\W_]+", text.casefold(), flags=re.UNICODE)


def rank_candidates(
    candidates: Sequence[Candidate],
    queries: Sequence[SearchQuery],
    top_k: int = 20,
) -> list[RankedCandidate]:
    if top_k < 1:
        raise ValueError("top_k must be positive")
    if not candidates or not queries:
        return []
    corpus = [
        tokenize(" ".join(filter(None, (item.source.title, item.source.abstract))))
        for item in candidates
    ]
    query_text = " ".join(query.query for query in queries)
    query_tokens = tokenize(query_text)
    if not query_tokens:
        return []
    scorer = BM25Okapi(corpus)
    scores = scorer.get_scores(query_tokens)
    ordered = sorted(
        enumerate(scores),
        key=lambda item: (-float(item[1]), item[0]),
    )[:top_k]
    return [
        RankedCandidate(candidates[index], float(score), rank)
        for rank, (index, score) in enumerate(ordered, start=1)
    ]
