"""Collect and deduplicate bibliographic candidates for a project profile."""

from __future__ import annotations

import hashlib
import operator
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Sequence, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from src.models import ProjectProfile, Source

from .client import search
from .providers import SearchError, SearchProvider, SearchResult
from .queries import SearchQuery, generate_queries


@dataclass
class Candidate:
    source_id: str
    source: Source
    query_ids: list[str] = field(default_factory=list)
    provider_identifier: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "source_id": self.source_id,
            "source": self.source.model_dump(mode="json"),
            "query_ids": self.query_ids,
            "provider_identifier": self.provider_identifier,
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


class _CollectionState(TypedDict, total=False):
    queries: list[SearchQuery]
    records: Annotated[list[tuple[int, int, SearchResult]], operator.add]
    outcomes: Annotated[list[tuple[int, int, str, str | None]], operator.add]


_DOI_PATTERN = re.compile(r"(10\.\d{4,9}/\S+)", re.IGNORECASE)


def _key(source: SearchResult) -> str:
    identifier = source.identifier or ""
    doi_match = _DOI_PATTERN.search(identifier)
    if doi_match:
        return "doi:" + doi_match.group(1).rstrip(".,;)]}").casefold()
    if source.title:
        normalized = " ".join(re.findall(r"\w+", source.title.casefold()))
        if normalized:
            return "title:" + normalized
    return f"id:{identifier.casefold()}" if identifier else ""


def _doi_key(source: SearchResult) -> str | None:
    match = _DOI_PATTERN.search(source.identifier or "")
    return "doi:" + match.group(1).rstrip(".,;)]}").casefold() if match else None


def _title_key(source: SearchResult) -> str | None:
    if not source.title:
        return None
    normalized = " ".join(re.findall(r"\w+", source.title.casefold()))
    return "title:" + normalized if normalized else None


def _merge_records(first: SearchResult, second: SearchResult) -> SearchResult:
    return SearchResult(
        provider=first.provider,
        title=first.title or second.title,
        abstract=first.abstract or second.abstract,
        authors=tuple(dict.fromkeys((*first.authors, *second.authors))),
        year=first.year or second.year,
        identifier=first.identifier or second.identifier,
        url=first.url or second.url,
        published=first.published or second.published,
    )


def _to_source(source_id: str, result: SearchResult) -> tuple[Source, str | None] | None:
    title = result.title.strip() if result.title else ""
    if not title:
        return None
    doi_match = _DOI_PATTERN.search(result.identifier or "")
    doi = doi_match.group(1).rstrip(".,;)]}").casefold() if doi_match else None
    published = result.published
    if not published and result.year is not None and 1000 <= result.year <= 9999:
        published = str(result.year)
    source = Source(
        source_id=source_id,
        provider=result.provider,
        title=title,
        authors=[author.strip() for author in result.authors if author.strip()],
        published=published,
        abstract=result.abstract.strip() if result.abstract and result.abstract.strip() else None,
        doi=doi,
        patent_number=result.identifier if result.provider == "epo_ops" else None,
        url=result.url or (f"https://doi.org/{doi}" if doi else None),
    )
    provider_identifier = (
        result.identifier
        if result.identifier and not doi and result.provider != "epo_ops"
        else None
    )
    return source, provider_identifier


def _provider_node(
    provider: SearchProvider,
    provider_index: int,
    cache_dir: Path,
    limit_per_query: int,
):
    def collect(state: _CollectionState) -> dict[str, object]:
        records: list[tuple[int, int, SearchResult]] = []
        outcomes: list[tuple[int, int, str, str | None]] = []
        for query_index, query in enumerate(state["queries"]):
            try:
                results = search(
                    query.query,
                    limit=limit_per_query,
                    providers=[provider],
                    cache_dir=cache_dir,
                )
            except SearchError as error:
                outcomes.append((query_index, provider_index, provider.name, str(error)))
                continue
            outcomes.append((query_index, provider_index, provider.name, None))
            records.extend((query_index, provider_index, result) for result in results)
        return {"records": records, "outcomes": outcomes}

    return collect


def _merge_node(_state: _CollectionState) -> dict[str, object]:
    return {}


def _collect_in_parallel(
    queries: list[SearchQuery],
    providers: Sequence[SearchProvider],
    limit_per_query: int,
    cache_dir: Path,
    checkpoint_path: Path,
    thread_id: str,
) -> _CollectionState:
    builder = StateGraph(_CollectionState)
    provider_nodes = []
    for index, provider in enumerate(providers):
        name = f"provider_{index}"
        provider_nodes.append(name)
        builder.add_node(name, _provider_node(provider, index, cache_dir, limit_per_query))
        builder.add_edge(START, name)
    builder.add_node("merge", _merge_node)
    builder.add_edge(provider_nodes, "merge")
    builder.add_edge("merge", END)

    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    with SqliteSaver.from_conn_string(str(checkpoint_path)) as checkpointer:
        # Sans cela, une nouvelle collecte du même dossier reprendrait les résultats de la précédente.
        checkpointer.delete_thread(thread_id)
        graph = builder.compile(checkpointer=checkpointer)
        return graph.invoke(
            {"queries": queries},
            config={"configurable": {"thread_id": thread_id}},
        )


def collect_candidates(
    profile: ProjectProfile,
    providers: Sequence[SearchProvider],
    limit_per_query: int = 25,
    cache_dir: str | Path = ".cache/search",
    query_limit: int = 15,
    checkpoint_path: str | Path | None = None,
    queries: list[SearchQuery] | None = None,
) -> CollectionResult:
    """Search providers concurrently, isolate failures, normalize and merge records.

    `queries` replaces the queries generated from the profile (US-09 broadening).
    """
    if not providers:
        raise ValueError("at least one search provider is required")
    if not isinstance(limit_per_query, int) or isinstance(limit_per_query, bool) or not 1 <= limit_per_query <= 100:
        raise ValueError("limit_per_query must be between 1 and 100")
    if queries is None:
        queries = generate_queries(profile, query_limit)
    cache_path = Path(cache_dir)
    state = _collect_in_parallel(
        queries,
        providers,
        limit_per_query,
        cache_path,
        Path(checkpoint_path) if checkpoint_path else cache_path / "collection-checkpoints.sqlite",
        f"{profile.dossier_id}:search",
    )
    outcomes = sorted(state["outcomes"], key=lambda item: (item[0], item[1]))
    records = sorted(state["records"], key=lambda item: (item[1], item[0]))
    by_query: dict[int, list[tuple[str, str | None]]] = {}
    errors: list[str] = []
    for query_index, _, provider_name, error in outcomes:
        by_query.setdefault(query_index, []).append((provider_name, error))
        if error is not None:
            errors.append(f"{queries[query_index].query_id}: {provider_name}: {error}")
    if outcomes and not any(error is None for _, _, _, error in outcomes):
        raise SearchError("No candidates collected: " + "; ".join(errors))

    stats = []
    for query_index, query in enumerate(queries):
        query_outcomes = by_query.get(query_index, [])
        successful = [name for name, error in query_outcomes if error is None]
        failures = [f"{name}: {error}" for name, error in query_outcomes if error is not None]
        count = sum(record_query == query_index for record_query, _, _ in records)
        stats.append(
            QueryStats(
                query_id=query.query_id,
                query=query.query,
                language=query.language,
                lock_id=query.lock_id,
                count=count,
                provider=", ".join(successful) if successful else None,
                error="; ".join(failures) if failures else None,
            )
        )

    merged: dict[str, tuple[SearchResult, list[str]]] = {}
    by_doi: dict[str, str] = {}
    by_title: dict[str, str] = {}
    for query_index, _, result in records:
        doi_key = _doi_key(result)
        patent_key = (
            f"patent:{result.identifier.casefold()}"
            if result.provider == "epo_ops" and result.identifier
            else None
        )
        title_key = _title_key(result)
        key = by_doi.get(doi_key) if doi_key else patent_key
        if key is None and title_key:
            title_match = by_title.get(title_key)
            if title_match:
                existing_doi = _doi_key(merged[title_match][0])
                if not doi_key or not existing_doi or doi_key == existing_doi:
                    key = title_match
        if key is None:
            key = doi_key or patent_key or title_key or _key(result)
        if not key:
            key = "record:" + hashlib.sha256(repr(result).encode("utf-8")).hexdigest()
        current = merged.get(key)
        if current is None:
            merged[key] = (result, [queries[query_index].query_id])
            if doi_key:
                by_doi[doi_key] = key
            if title_key and result.provider != "epo_ops":
                by_title[title_key] = key
            continue
        previous, query_ids = current
        merged[key] = (
            _merge_records(previous, result),
            list(dict.fromkeys((*query_ids, queries[query_index].query_id))),
        )
        if doi_key:
            by_doi[doi_key] = key
        if title_key and result.provider != "epo_ops":
            by_title[title_key] = key

    candidates = []
    for result, query_ids in list(merged.values())[:300]:
        normalized = _to_source(f"S{len(candidates) + 1}", result)
        if normalized is None:
            continue
        source, provider_identifier = normalized
        candidates.append(
            Candidate(
                source_id=source.source_id,
                source=source,
                query_ids=query_ids,
                provider_identifier=provider_identifier,
            )
        )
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
