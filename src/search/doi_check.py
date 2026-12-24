"""Crossref verification for DOI-bearing sources."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Sequence

from src.models import Source

from .providers import CrossrefProvider, SearchError, SearchResult


@dataclass(frozen=True)
class DoiExclusion:
    source_id: str
    status: Literal["inconnu", "incoherent"]
    reason: str


@dataclass(frozen=True)
class DoiVerificationResult:
    retained: list[Source]
    excluded: list[DoiExclusion]


_CACHE_MISS = object()


def _cache_path(cache_dir: Path, doi: str) -> Path:
    key = hashlib.sha256(doi.casefold().encode("utf-8")).hexdigest()
    return cache_dir / f"{key}.json"


def _read_cache(path: Path) -> SearchResult | None | object:
    if not path.exists():
        return _CACHE_MISS
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload is None:
            return None
        if not isinstance(payload, dict):
            raise ValueError("cache root is not a record or null")
        payload["authors"] = tuple(payload.get("authors", ()))
        return SearchResult(**payload)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as error:
        raise SearchError(f"Invalid Crossref DOI cache {path}: {error}") from error


def _write_cache(path: Path, record: SearchResult | None) -> None:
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
            json.dump(record.__dict__ if record else None, temporary, ensure_ascii=True)
            temporary.write("\n")
        os.replace(temporary_path, path)
    except OSError as error:
        raise SearchError(f"Unable to write Crossref DOI cache {path}: {error}") from error
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def _normalized_title(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(re.findall(r"[^\W_]+", normalized, flags=re.UNICODE))


def _lookup(
    doi: str,
    provider: CrossrefProvider,
    cache_dir: Path,
) -> SearchResult | None:
    path = _cache_path(cache_dir, doi)
    cached = _read_cache(path)
    if cached is not _CACHE_MISS:
        return cached
    record = provider.lookup_doi(doi)
    _write_cache(path, record)
    return record


def verify_sources(
    sources: Sequence[Source],
    provider: CrossrefProvider,
    cache_dir: str | Path,
) -> DoiVerificationResult:
    """Retain no-DOI sources and DOI sources whose Crossref title/year match."""
    retained: list[Source] = []
    excluded: list[DoiExclusion] = []
    lookups: dict[str, SearchResult | None | SearchError] = {}
    for source in sources:
        if source.doi is None:
            retained.append(source)
            continue
        doi = source.doi.casefold()
        if doi not in lookups:
            try:
                lookups[doi] = _lookup(doi, provider, Path(cache_dir))
            except SearchError as error:
                lookups[doi] = error
        record = lookups[doi]
        if isinstance(record, SearchError):
            excluded.append(
                DoiExclusion(
                    source.source_id,
                    "inconnu",
                    f"vérification Crossref indisponible : {record}",
                )
            )
            continue
        if record is None:
            excluded.append(
                DoiExclusion(source.source_id, "inconnu", "DOI absent du registre Crossref")
            )
            continue
        if not record.identifier or record.identifier.casefold() != doi:
            excluded.append(
                DoiExclusion(
                    source.source_id,
                    "incoherent",
                    "le DOI retourné par Crossref ne correspond pas",
                )
            )
            continue
        if not record.title or record.year is None or source.published is None:
            excluded.append(
                DoiExclusion(
                    source.source_id,
                    "inconnu",
                    "titre ou année insuffisants pour vérifier le DOI",
                )
            )
            continue
        if _normalized_title(source.title) != _normalized_title(record.title):
            excluded.append(
                DoiExclusion(source.source_id, "incoherent", "le titre ne correspond pas à Crossref")
            )
            continue
        if int(source.published[:4]) != record.year:
            excluded.append(
                DoiExclusion(
                    source.source_id,
                    "incoherent",
                    "l'année de publication ne correspond pas à Crossref",
                )
            )
            continue
        retained.append(source.model_copy(update={"crossref_status": "verifie"}))
    return DoiVerificationResult(retained, excluded)
