"""Connecteurs de recherche et modèle de résultat commun."""

from .client import search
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

__all__ = [
    "ArxivProvider",
    "CrossrefProvider",
    "EpoOpsProvider",
    "HalProvider",
    "OpenAlexProvider",
    "SearchError",
    "SearchProvider",
    "SearchResult",
    "SemanticScholarProvider",
    "search",
]
