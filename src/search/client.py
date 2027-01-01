"""Interface unifiée, cache disque et repli entre fournisseurs."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from dataclasses import asdict
from pathlib import Path
from typing import Callable, Sequence

from .providers import (
    ArxivProvider,
    CrossrefProvider,
    EpoOpsProvider,
    HalProvider,
    OpenAlexProvider,
    SearchError,
    SearchProvider,
    SearchResult,
    SemanticScholarProvider,
)


def _default_providers() -> tuple[SearchProvider, ...]:
    providers: list[SearchProvider] = [
        OpenAlexProvider(),
        CrossrefProvider(),
        SemanticScholarProvider(),
        ArxivProvider(),
        HalProvider(),
    ]
    epo = EpoOpsProvider()
    if epo.configured:
        providers.append(epo)
    return tuple(providers)


def _cache_path(cache_dir: Path, query: str, limit: int, names: tuple[str, ...]) -> Path:
    key = json.dumps(
        {"query": query.casefold(), "limit": limit, "providers": names},
        sort_keys=True,
        ensure_ascii=True,
    )
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return cache_dir / f"{digest}.json"


def _read_cache(path: Path) -> list[SearchResult] | None:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            raise ValueError("cache root is not a list")
        results = []
        for item in payload:
            if not isinstance(item, dict):
                raise ValueError("cache record is not an object")
            item["authors"] = tuple(item.get("authors", ()))
            results.append(SearchResult(**item))
        return results
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as error:
        raise SearchError(f"Invalid search cache {path}: {error}") from error


def _write_cache(path: Path, results: list[SearchResult]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f"{path.stem}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            json.dump([asdict(result) for result in results], temporary, ensure_ascii=True)
            temporary.write("\n")
        os.replace(temporary_path, path)
    except OSError as error:
        raise SearchError(f"Unable to write search cache {path}: {error}") from error
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def _deduplicate(results: Sequence[SearchResult]) -> list[SearchResult]:
    deduplicated: list[SearchResult] = []
    indexes: dict[str, int] = {}
    for result in results:
        identifier = result.identifier or ""
        doi_match = re.search(r"(10\.\d{4,9}/\S+)", identifier, re.IGNORECASE)
        if result.provider == "epo_ops" and identifier:
            key = f"patent:{identifier.casefold()}"
        elif doi_match:
            key = f"doi:{doi_match.group(1).rstrip('.,;)]}').casefold()}"
        elif result.title:
            normalized_title = " ".join(
                re.findall(r"\w+", result.title.casefold(), flags=re.UNICODE)
            )
            key = f"title:{normalized_title}" if normalized_title else ""
        elif identifier:
            key = f"id:{identifier.casefold()}"
        else:
            key = ""
        if key:
            existing_index = indexes.get(key)
            if existing_index is not None:
                first = deduplicated[existing_index]
                deduplicated[existing_index] = SearchResult(
                    provider=first.provider,
                    title=first.title or result.title,
                    abstract=first.abstract or result.abstract,
                    authors=tuple(dict.fromkeys((*first.authors, *result.authors))),
                    year=first.year or result.year,
                    identifier=first.identifier or result.identifier,
                    url=first.url or result.url,
                    published=first.published or result.published,
                )
                continue
            indexes[key] = len(deduplicated)
        deduplicated.append(result)
    return deduplicated


def search(
    query: str,
    limit: int = 10,
    providers: Sequence[SearchProvider] | None = None,
    cache_dir: str | Path = ".cache/search",
    attempts: int = 3,
    backoff_seconds: float = 1.0,
    sleep: Callable[[float], None] = time.sleep,
) -> list[SearchResult]:
    """Search providers in priority order, retrying throttling/server failures.

    The first provider returning results is used. Subsequent providers are
    fallbacks, not an implicit aggregation of potentially inconsistent records.
    """
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query must not be empty")
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
        raise ValueError("limit must be an integer between 1 and 100")
    if not isinstance(attempts, int) or isinstance(attempts, bool) or attempts < 1:
        raise ValueError("attempts must be a positive integer")
    if not isinstance(backoff_seconds, (int, float)) or backoff_seconds < 0:
        raise ValueError("backoff_seconds must not be negative")

    selected = tuple(providers) if providers is not None else _default_providers()
    if not selected:
        raise ValueError("at least one search provider is required")
    names = tuple(provider.name for provider in selected)
    cache_path = _cache_path(Path(cache_dir), query.strip(), limit, names)
    cached = _read_cache(cache_path)
    if cached is not None:
        return cached

    errors: list[str] = []
    for provider in selected:
        for attempt in range(attempts):
            try:
                results = provider.search(query.strip(), limit)
            except SearchError as error:
                errors.append(f"{provider.name}: {error}")
                if error.retryable and attempt + 1 < attempts:
                    sleep(backoff_seconds * (2**attempt))
                    continue
                break
            if results:
                deduplicated = _deduplicate(results)
                _write_cache(cache_path, deduplicated)
                return deduplicated
            break

    if errors:
        raise SearchError("All search providers failed: " + "; ".join(errors))
    _write_cache(cache_path, [])
    return []
