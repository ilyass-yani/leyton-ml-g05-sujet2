"""Connecteurs de recherche et modèle de résultat commun."""

from .client import search
from .providers import (
    ArxivProvider,
    CrossrefProvider,
    OpenAlexProvider,
    SearchError,
    SearchProvider,
    SearchResult,
    SemanticScholarProvider,
)

__all__ = [
    "ArxivProvider",
    "CrossrefProvider",
    "OpenAlexProvider",
    "SearchError",
    "SearchProvider",
    "SearchResult",
    "SemanticScholarProvider",
    "search",
]
