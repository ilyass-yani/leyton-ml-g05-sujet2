"""Conservative publication-date filtering for project prior art."""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from typing import Sequence

from src.models import Source


@dataclass(frozen=True)
class PriorArtExclusion:
    source_id: str
    reason: str


@dataclass(frozen=True)
class PriorArtResult:
    eligible: list[Source]
    excluded: list[PriorArtExclusion]


def _publication_interval(value: str | None) -> tuple[date, date] | None:
    if value is None:
        return None
    parts = value.split("-")
    if not 1 <= len(parts) <= 3:
        return None
    try:
        year = int(parts[0])
        month = int(parts[1]) if len(parts) >= 2 else None
        day = int(parts[2]) if len(parts) == 3 else None
        if month is None:
            return date(year, 1, 1), date(year, 12, 31)
        if day is None:
            return date(year, month, 1), date(year, month, monthrange(year, month)[1])
        published = date(year, month, day)
        return published, published
    except ValueError:
        return None


def filter_prior_art(sources: Sequence[Source], project_start: date | None) -> PriorArtResult:
    """Keep only sources whose publication interval is certainly on/before project start."""
    eligible = []
    excluded = []
    for source in sources:
        if project_start is None:
            excluded.append(
                PriorArtExclusion(source.source_id, "date de début du projet indisponible")
            )
            continue
        interval = _publication_interval(source.published)
        if interval is None:
            excluded.append(
                PriorArtExclusion(source.source_id, "date de publication absente ou invalide")
            )
            continue
        earliest, latest = interval
        if latest <= project_start:
            eligible.append(source)
        elif earliest > project_start:
            excluded.append(
                PriorArtExclusion(source.source_id, "publication postérieure au début du projet")
            )
        else:
            excluded.append(
                PriorArtExclusion(
                    source.source_id,
                    "précision de date insuffisante pour établir l'antériorité",
                )
            )
    return PriorArtResult(eligible, excluded)
