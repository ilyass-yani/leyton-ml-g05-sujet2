"""Classement des sources : BM25 (référence figée) ou reranker, avec le passage qui justifie le score (US-10)."""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import onnxruntime
from rank_bm25 import BM25Okapi
from tokenizers import Tokenizer

from src.models import Passage, ProjectProfile, RankedSource, Source

from .collection import Candidate
from .queries import generate_queries

METHODS = ("bm25", "bge")
TOP_K = 20
# Hors du dépôt (.gitignore) : model.onnx et tokenizer.json, voir docs/reranker.md.
MODEL_DIR = Path(__file__).resolve().parents[2] / "models" / "reranker"
MAX_TOKENS = 512
# Laisse au moins la moitié de l'entrée au titre et au résumé.
MAX_QUERY_TOKENS = 256

# (requête, textes) -> un score par texte, le plus grand en tête.
Scorer = Callable[[str, Sequence[str]], list[float]]


@dataclass(frozen=True)
class RankedCandidate:
    candidate: Candidate
    score: float
    rank: int
    passage: Passage | None = None


def tokenize(text: str) -> list[str]:
    """Fixed Unicode alphanumeric tokenizer used by the frozen baseline."""
    return re.findall(r"[^\W_]+", text.casefold(), flags=re.UNICODE)


def bm25_scores(query: str, texts: Sequence[str]) -> list[float]:
    corpus = [tokenize(text) for text in texts]
    if not any(corpus):
        return [0.0] * len(corpus)
    return [float(score) for score in BM25Okapi(corpus).get_scores(tokenize(query))]


class CrossEncoder:
    """bge-reranker-v2-m3 au format ONNX, sur CPU ; score entre 0 et 1."""

    def __init__(self, model_dir: Path) -> None:
        missing = [name for name in ("model.onnx", "tokenizer.json") if not (model_dir / name).is_file()]
        if missing:
            raise FileNotFoundError(f"reranker absent : {', '.join(missing)} introuvable dans {model_dir}")
        self._tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self._tokenizer.no_padding()
        self._session = onnxruntime.InferenceSession(
            str(model_dir / "model.onnx"), providers=["CPUExecutionProvider"]
        )

    def __call__(self, query: str, texts: Sequence[str]) -> list[float]:
        self._tokenizer.no_truncation()
        offsets = self._tokenizer.encode(query, add_special_tokens=False).offsets
        if len(offsets) > MAX_QUERY_TOKENS:
            query = query[: offsets[MAX_QUERY_TOKENS - 1][1]]
        self._tokenizer.enable_truncation(MAX_TOKENS, strategy="only_second")
        scores = []
        # Un texte à la fois : en int8, le score d'un texte dépendrait sinon des autres textes du lot.
        for text in texts:
            ids = np.array([self._tokenizer.encode(query, text).ids])
            inputs = {"input_ids": ids.astype(np.int64), "attention_mask": np.ones_like(ids, dtype=np.int64)}
            logit = float(self._session.run(None, inputs)[0][0][0])
            scores.append(1 / (1 + math.exp(-logit)))
        return scores


@lru_cache(maxsize=1)
def _cross_encoder(model_dir: Path) -> CrossEncoder:
    return CrossEncoder(model_dir)


def get_scorer(method: str) -> Scorer:
    if method not in METHODS:
        raise ValueError(f"classement inconnu : {method} (choix : {', '.join(METHODS)})")
    return bm25_scores if method == "bm25" else _cross_encoder(MODEL_DIR)


def ranking_query(profile: ProjectProfile, method: str) -> str:
    """Côté projet. Pour le reranker, entrée figée avant l'entraînement : verrous puis mots-clés."""
    if method == "bm25":
        return " ".join(query.query for query in generate_queries(profile))
    locks = profile.verrous or ([profile.objective] if profile.objective else [])
    return "\n".join(claim.text for claim in (*locks, *profile.mots_cles_fr, *profile.mots_cles_en))


def source_text(source: Source) -> str:
    """Côté source, entrée figée avant l'entraînement : titre puis résumé."""
    return " ".join(filter(None, (source.title, source.abstract)))


def source_passages(source: Source) -> list[Passage]:
    """Phrases du résumé, ou le titre s'il n'y a pas de résumé ; `offset` est la position dans ce champ."""
    section, text = ("résumé", source.abstract) if source.abstract else ("titre", source.title)
    # 20 caractères au moins et une majuscule ou un chiffre après le point : « et al. (2019) » ne coupe pas.
    sentences = re.finditer(r"\S.{19,}?(?:[.!?](?=\s+[^\W_a-zß-ÿ])|\Z)", text, flags=re.DOTALL)
    found = [(match.start(), match.group()) for match in sentences] or [(0, text)]
    return [
        Passage(
            passage_id=f"{source.source_id}-p{number}",
            origin="source",
            source_id=source.source_id,
            section=section,
            offset=offset,
            text=sentence,
        )
        for number, (offset, sentence) in enumerate(found, start=1)
    ]


def order_sources(query: str, sources: Sequence[Source], scorer: Scorer) -> list[tuple[Source, float]]:
    """Toutes les sources, la plus proche en tête ; à égalité, l'ordre d'entrée est gardé."""
    if not sources:
        return []
    scores = scorer(query, [source_text(source) for source in sources])
    return sorted(zip(sources, scores), key=lambda item: -item[1])


def justify(query: str, ordered: Sequence[tuple[Source, float]], scorer: Scorer) -> list[RankedSource]:
    """Ajoute à chaque source la phrase la mieux notée par le même classement."""
    passages = [passage for source, _ in ordered for passage in source_passages(source)]
    if not passages:
        return []
    best: dict[str, tuple[float, Passage]] = {}
    for passage, score in zip(passages, scorer(query, [passage.text for passage in passages])):
        if passage.source_id not in best or score > best[passage.source_id][0]:
            best[passage.source_id] = (score, passage)
    return [
        RankedSource(source_id=source.source_id, score=score, passage=best[source.source_id][1])
        for source, score in ordered
    ]


def rank_candidates(
    candidates: Sequence[Candidate], query: str, top_k: int = TOP_K, scorer: Scorer = bm25_scores
) -> list[RankedCandidate]:
    if top_k < 1:
        raise ValueError("top_k must be positive")
    by_id = {candidate.source_id: candidate for candidate in candidates}
    ordered = order_sources(query, [candidate.source for candidate in candidates], scorer)[:top_k]
    return [
        RankedCandidate(by_id[item.source_id], item.score, rank, item.passage)
        for rank, item in enumerate(justify(query, ordered, scorer), start=1)
    ]
