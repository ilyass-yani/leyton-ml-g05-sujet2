"""Collect and deduplicate bibliographic candidates for a project profile."""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Sequence

from src.ingestion.schemas import ProjectProfile

from .client import search
from .providers import SearchError, SearchProvider, SearchResult
from .queries import SearchQuery, generate_queries


@dataclass
class Candidate:
    source_id: str
    source: SearchResult
    query_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "source_id": self.source_id,
            "source": asdict(self.source),
            "query_ids": self.query_ids,
        }


@dataclass
class QueryStats:
    query_id: str
    query: str
    language: str
    lock_id: str
    count: int
    provider: str | None
    error: str | None = None


@dataclass
class CollectionResult:
    queries: list[SearchQuery]
    candidates: list[Candidate]
    stats: list[QueryStats]
    errors: list[str]


def _key(source: SearchResult) -> str:
    identifier = source.identifier or ""
    doi_match = re.search(r"(10\.\d{4,9}/\S+)", identifier, re.IGNORECASE)
    if doi_match:
        return "doi:" + doi_match.group(1).rstrip(".,;)]}").casefold()
    if source.title:
        normalized = " ".join(re.findall(r"\w+", source.title.casefold()))
        if normalized:
            return "title:" + normalized
    return f"id:{identifier.casefold()}" if identifier else ""


def collect_candidates(
    profile: ProjectProfile,
    providers: Sequence[SearchProvider],
    limit_per_query: int = 25,
    cache_dir: str | Path = ".cache/search",
    query_limit: int = 15,
) -> CollectionResult:
    """Search all generated queries; provider errors stay visible in the result."""
    queries = generate_queries(profile, query_limit)
    by_key: dict[str, Candidate] = {}
    stats: list[QueryStats] = []
    errors: list[str] = []
    for query in queries:
        try:
            results = search(
                query.query,
                limit=limit_per_query,
                providers=providers,
                cache_dir=cache_dir,
            )
        except SearchError as error:
            message = f"{query.query_id}: {error}"
            errors.append(message)
            stats.append(
                QueryStats(
                    query.query_id,
                    query.query,
                    query.language,
                    query.lock_id,
                    0,
                    None,
                    str(error),
                )
            )
            continue

        provider_name = results[0].provider if results else None
        stats.append(
            QueryStats(
                query.query_id,
                query.query,
                query.language,
                query.lock_id,
                len(results),
                provider_name,
            )
        )
        for result in results:
            key = _key(result)
            if not key:
                key = "record:" + hashlib.sha256(
                    repr(result).encode("utf-8")
                ).hexdigest()
            candidate = by_key.get(key)
            if candidate is None:
                candidate = Candidate(source_id="", source=result)
                by_key[key] = candidate
            if query.query_id not in candidate.query_ids:
                candidate.query_ids.append(query.query_id)

    candidates = list(by_key.values())[:300]
    for index, candidate in enumerate(candidates, start=1):
        candidate.source_id = f"S{index}"
    if not candidates and errors:
        raise SearchError("No candidates collected: " + "; ".join(errors))
    return CollectionResult(queries, candidates, stats, errors)


def write_candidates_jsonl(
    collection: CollectionResult, output_path: str | Path
) -> Path:
    """Persist real provider metadata and query provenance as JSON Lines."""
    import json

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as output:
        for candidate in collection.candidates:
            output.write(json.dumps(candidate.to_dict(), ensure_ascii=False) + "\n")
    return path
