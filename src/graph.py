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
from src.models import DateClaim, DossierState, EvidenceClaim, PassageRef, ProjectProfile, Step

# Seuls types de src/models.py que LangGraph a le droit de relire : à compléter quand l'état en contient d'autres.
_SERDE = JsonPlusSerializer(allowed_msgpack_modules=[ProjectProfile, EvidenceClaim, DateClaim, PassageRef])


class Context(TypedDict):
    """Donné à chaque lancement, jamais sauvegardé."""

    documents: list[Path]


class Progress(NamedTuple):
    step: Step
    profile: ProjectProfile | None  # None : analyse pas finie, ou échouée
    validated: bool
    failed: bool
    updated_at: str | None  # None : analyse jamais lancée


def _analyze(state: DossierState, runtime: Runtime[Context]) -> DossierState:
    dossier_id = state["dossier_id"]
    documents = [ingest_file(path, dossier_id) for path in runtime.context["documents"]]
    return {"step": "analyse", "profile": RuleBasedProfileExtractor().extract(dossier_id, documents)}


def _wait_for_consultant(state: DossierState) -> DossierState:
    return {"profile": interrupt("profil à valider")}


_BUILDER = StateGraph(DossierState, context_schema=Context)
_BUILDER.add_node("analyser", _analyze)
_BUILDER.add_node("valider_profil", _wait_for_consultant)
_BUILDER.add_edge(START, "analyser")
_BUILDER.add_edge("analyser", "valider_profil")
_BUILDER.add_edge("valider_profil", END)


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


def read_progress(database: Path, dossier_id: str) -> Progress:
    with _open(database) as graph:
        state = graph.get_state(_config(dossier_id))
    profile = state.values.get("profile")
    return Progress(
        step=state.values.get("step", "depose"),
        profile=profile,
        validated=profile is not None and "valider_profil" not in state.next,
        failed=any(task.error for task in state.tasks),
        updated_at=state.created_at,
    )


def analyze(database: Path, dossier_id: str, documents: list[Path]) -> None:
    """Extrait le profil puis attend le consultant. Sans effet si le profil existe déjà."""
    if read_progress(database, dossier_id).profile is None:
        with _open(database) as graph:
            graph.invoke({"dossier_id": dossier_id}, _config(dossier_id), context={"documents": documents})


def validate_profile(database: Path, dossier_id: str, profile: ProjectProfile) -> None:
    """Reprend le graphe avec le profil du consultant ; le profil doit être en attente de validation."""
    with _open(database) as graph:
        graph.invoke(Command(resume=profile), _config(dossier_id))


def reopen_profile(database: Path, dossier_id: str) -> None:
    """Remet un profil validé en attente : le graphe repart juste après l'analyse, sans la refaire."""
    with _open(database) as graph:
        config = graph.update_state(_config(dossier_id), {"step": "analyse"}, as_node="analyser")
        graph.invoke(None, config)
