"""Graphe LangGraph d'un dossier : analyse des documents, puis pause jusqu'à la validation du profil (US-04).

L'état est sauvegardé dans la base de l'application : la pause survit à un redémarrage du serveur.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple, TypedDict

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command, interrupt

from src.ingestion import RuleBasedProfileExtractor, ingest_file
from src.models import DateClaim, DossierState, EvidenceClaim, PassageRef, ProjectProfile, Source
from src.search.collection import collect_candidates
from src.search.doi_check import verify_sources
from src.search.prior_art import filter_prior_art
from src.search.providers import (
    ArxivProvider,
    CrossrefProvider,
    EpoOpsProvider,
    HalProvider,
    OpenAlexProvider,
    SearchError,
    SearchProvider,
    SemanticScholarProvider,
)

# Seuls types de src/models.py que LangGraph a le droit de relire : à compléter quand l'état en contient d'autres.
_SERDE = JsonPlusSerializer(
    allowed_msgpack_modules=[ProjectProfile, EvidenceClaim, DateClaim, PassageRef, Source]
)


class Context(TypedDict):
    """Donné à chaque lancement, jamais sauvegardé."""

    documents: list[Path]
    database: Path


class ProfileReview(NamedTuple):
    profile: ProjectProfile | None  # None : analyse pas faite, ou échouée
    validated: bool


class SearchReview(NamedTuple):
    complete: bool
    sources: list[Source]
    errors: list[str]
    warnings: list[str]


def _research_providers() -> list[SearchProvider]:
    providers: list[SearchProvider] = [
        OpenAlexProvider(),
        SemanticScholarProvider(),
        ArxivProvider(),
        HalProvider(),
    ]
    epo = EpoOpsProvider()
    if epo.configured:
        providers.append(epo)
    return providers


def _analyze(state: DossierState, runtime: Runtime[Context]) -> DossierState:
    dossier_id = state["dossier_id"]
    documents = [ingest_file(path, dossier_id) for path in runtime.context["documents"]]
    return {"step": "analyse", "profile": RuleBasedProfileExtractor().extract(dossier_id, documents)}


def _wait_for_consultant(state: DossierState) -> DossierState:
    return {"profile": interrupt("profil à valider")}


def _search_sources(state: DossierState, runtime: Runtime[Context]) -> DossierState:
    profile = state.get("profile")
    if profile is None:
        raise ValueError("the profile must be validated before searching")
    database = runtime.context["database"]
    try:
        collection = collect_candidates(
            profile,
            providers=_research_providers(),
            cache_dir=database.parent / "search-cache",
            checkpoint_path=database,
        )
    except SearchError as error:
        return {
            "step": "sources_trouvees",
            "sources": [],
            "search_errors": [str(error)],
            "source_warnings": [],
        }
    prior_art = filter_prior_art(
        [candidate.source for candidate in collection.candidates],
        profile.date_debut.value if profile.date_debut else None,
    )
    doi_results = verify_sources(
        prior_art.eligible,
        CrossrefProvider(),
        database.parent / "search-cache" / "crossref",
    )
    warnings = [f"{item.source_id}: {item.reason}" for item in prior_art.excluded]
    warnings.extend(
        f"{item.source_id} ({item.status}): {item.reason}"
        for item in doi_results.excluded
    )
    return {
        "step": "sources_trouvees",
        "sources": doi_results.retained,
        "search_errors": collection.errors,
        "source_warnings": warnings,
    }


_BUILDER = StateGraph(DossierState, context_schema=Context)
_BUILDER.add_node("analyser", _analyze)
_BUILDER.add_node("valider_profil", _wait_for_consultant)
_BUILDER.add_node("chercher_sources", _search_sources)
_BUILDER.add_edge(START, "analyser")
_BUILDER.add_edge("analyser", "valider_profil")
_BUILDER.add_edge("valider_profil", "chercher_sources")
_BUILDER.add_edge("chercher_sources", END)


@contextmanager
def _open(database: Path) -> Iterator[CompiledStateGraph]:
    # LangGraph écrit depuis ses propres fils d'exécution ; SqliteSaver les fait passer un par un.
    db = sqlite3.connect(database, check_same_thread=False)
    try:
        yield _BUILDER.compile(checkpointer=SqliteSaver(db, serde=_SERDE))
    finally:
        db.close()


def _config(dossier_id: str) -> dict:
    return {"configurable": {"thread_id": dossier_id}}


def read_profile(database: Path, dossier_id: str) -> ProfileReview:
    with _open(database) as graph:
        state = graph.get_state(_config(dossier_id))
    profile = state.values.get("profile")
    return ProfileReview(profile, profile is not None and "valider_profil" not in state.next)


def read_search_results(database: Path, dossier_id: str) -> SearchReview:
    with _open(database) as graph:
        state = graph.get_state(_config(dossier_id))
    return SearchReview(
        state.values.get("step") == "sources_trouvees",
        state.values.get("sources", []),
        state.values.get("search_errors", []),
        state.values.get("source_warnings", []),
    )


def analyze(database: Path, dossier_id: str, documents: list[Path]) -> None:
    """Extrait le profil puis attend le consultant. Sans effet si le profil existe déjà."""
    if read_profile(database, dossier_id).profile is None:
        with _open(database) as graph:
            graph.invoke(
                {"dossier_id": dossier_id},
                _config(dossier_id),
                context={"documents": documents, "database": database},
            )


def validate_profile(database: Path, dossier_id: str, profile: ProjectProfile) -> None:
    """Reprend le graphe avec le profil du consultant ; le profil doit être en attente de validation."""
    with _open(database) as graph:
        graph.invoke(
            Command(resume=profile),
            _config(dossier_id),
            context={"documents": [], "database": database},
        )


def reopen_profile(database: Path, dossier_id: str) -> None:
    """Remet un profil validé en attente : le graphe repart juste après l'analyse, sans la refaire."""
    with _open(database) as graph:
        config = graph.update_state(
            _config(dossier_id),
            {
                "step": "analyse",
                "sources": [],
                "search_errors": [],
                "source_warnings": [],
            },
            as_node="analyser",
        )
        graph.invoke(None, config, context={"documents": [], "database": database})
