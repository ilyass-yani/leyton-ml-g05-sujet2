"""Generate deterministic, traceable French and English search queries."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from src.models import ProjectProfile


# Chaque verrou a au moins une requête française et une anglaise, dans la limite de 15 requêtes.
MAX_LOCKS = 7


@dataclass(frozen=True)
class SearchQuery:
    query_id: str
    dossier_id: str
    query: str
    language: str
    lock_id: str
    reformulation_type: str


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    ascii_text = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", ascii_text))


def generate_queries(profile: ProjectProfile, limit: int = 15) -> list[SearchQuery]:
    """Create up to 15 bilingual variants, retaining each originating lock."""
    if limit < 1:
        raise ValueError("limit must be positive")
    locks = list(profile.verrous)
    if not locks and profile.objective is not None:
        locks = [profile.objective]
    if not locks:
        raise ValueError("profile must contain at least one technical lock")

    keywords_fr = [claim.text for claim in profile.mots_cles_fr]
    keywords_en = [claim.text for claim in profile.mots_cles_en]
    if not keywords_fr:
        keywords_fr = ["incertitude technique", "démarche expérimentale"]
    if not keywords_en:
        keywords_en = ["technical uncertainty", "experimental evaluation"]

    proposals_by_lock: list[tuple[str, list[tuple[str, str, str]]]] = []
    for lock_index, lock in enumerate(locks, start=1):
        fr_terms = keywords_fr[(lock_index - 1) * 2 : lock_index * 2] or keywords_fr[:2]
        en_terms = keywords_en[(lock_index - 1) * 2 : lock_index * 2] or keywords_en[:2]
        proposals = (
            (lock.text, "fr", "verrou_original"),
            (" ".join([*en_terms[:2], "technical uncertainty", "evaluation"]), "en", "reformulation"),
            (" ".join([lock.text, *fr_terms[:2], "essais"]), "fr", "synonymes"),
            (" ".join(["methods for", *en_terms[:2], "under domain shift"]), "en", "technical_method"),
            (" ".join(["évaluation expérimentale", *fr_terms[:2], "robustesse"]), "fr", "evaluation"),
        )
        proposals_by_lock.append(
            (f"{profile.dossier_id}-lock{lock_index:02d}", list(proposals))
        )

    required_locks = min(len(proposals_by_lock), 15)
    if required_locks > MAX_LOCKS:
        raise ValueError(f"cannot cover more than {MAX_LOCKS} locks within the 15-query limit")

    queries: list[SearchQuery] = []
    seen: set[tuple[str, str]] = set()
    variant_index = 1
    max_variants = max(len(proposals) for _, proposals in proposals_by_lock)
    for proposal_index in range(max_variants):
        for lock_id, proposals in proposals_by_lock:
            if proposal_index >= len(proposals):
                continue
            text, language, reformulation = proposals[proposal_index]
            normalized = _normalize(text)
            if not normalized or (normalized, language) in seen:
                continue
            if len(queries) >= min(limit, 15):
                return queries
            seen.add((normalized, language))
            queries.append(
                SearchQuery(
                    query_id=f"{profile.dossier_id}-q{variant_index:02d}",
                    dossier_id=profile.dossier_id,
                    query=text,
                    language=language,
                    lock_id=lock_id,
                    reformulation_type=reformulation,
                )
            )
            variant_index += 1
    return queries
