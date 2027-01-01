"""Graphe LangGraph d'un dossier : analyse, recherche et brouillon, avec deux pauses pour le consultant.

Le graphe attend la validation du profil (US-04), puis celle du rapport (US-18).

L'état est sauvegardé dans la base de l'application : la pause survit à un redémarrage du serveur.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Literal, NamedTuple, TypedDict

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command, interrupt

from src.generation.cir import Cells, DraftSection, build_draft, edit_cells, extract
from src.generation.rewriting import rewrite
from src.ingestion import RuleBasedProfileExtractor, ingest_file, understand
from src.llm import LLMError
from src.models import (
    ConsultantText,
    DateClaim,
    DossierState,
    EvidenceClaim,
    GeneratedText,
    Passage,
    PassageRef,
    ProjectProfile,
    RankedSource,
    ReportSentence,
    Source,
    Step,
)
from src.search.broaden import (
    MAX_BROADENINGS,
    MIN_RELEVANT_SOURCES,
    broader_queries,
    new_sources,
    relevant_sources,
)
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
from src.search.rerank import TOP_K, get_scorer, justify, order_sources, ranking_query

LOGGER = logging.getLogger(__name__)
# Une analyse relancée pendant que la première tourne encore effacerait le profil validé entre-temps.
# shortcut: un seul verrou pour tous les dossiers ; un verrou par dossier si plusieurs clients envoient en même temps.
_ANALYSIS_LOCK = threading.Lock()

# Seuls types de src/models.py que LangGraph a le droit de relire : à compléter quand l'état en contient d'autres.
_SERDE = JsonPlusSerializer(
    allowed_msgpack_modules=[
        ProjectProfile, EvidenceClaim, DateClaim, PassageRef, Source, RankedSource, Passage, ReportSentence, ConsultantText,
        GeneratedText,
    ]
)


class Context(TypedDict):
    """Donné à chaque lancement, jamais sauvegardé."""

    documents: list[Path]
    database: Path


class ProfileReview(NamedTuple):
    profile: ProjectProfile | None  # None : analyse pas finie, ou échouée
    validated: bool


class Progress(NamedTuple):
    """Avancement d'un dossier (US-03)."""

    step: Step  # dernière étape terminée
    review: ProfileReview
    has_sources: bool
    failed: bool
    updated_at: str | None  # None : analyse jamais lancée


class SearchReview(NamedTuple):
    complete: bool
    sources: list[Source]
    errors: list[str]
    warnings: list[str]
    relevant_counts: list[int]  # une valeur par recherche : la première, puis chaque relance
    too_few: bool
    ranking: list[tuple[Source, RankedSource]]  # sources retenues, la plus proche du verrou en tête
    others: list[Source]
    ranking_method: str
    draft: list[DraftSection] | None = None
    passages: Sequence[Passage] = ()  # ceux des documents du client
    validated: bool = False  # rapport validé par le consultant
    report: Cells | None = None  # contenu de `draft`, tel qu'enregistré
    version: str = ""  # change à chaque modification du dossier : dit si une page ouverte est à jour


class ReportVersion(NamedTuple):
    """Version du rapport (US-19) : un point de sauvegarde de LangGraph où le rapport a changé."""

    version: str
    number: int  # 1 : la plus ancienne ; ne change jamais, rien n'est effacé
    created_at: str  # ISO 8601 UTC
    change: str
    validated: bool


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
    profile = RuleBasedProfileExtractor().extract(dossier_id, documents)
    return {
        "step": "analyse",
        "passages": [passage for document in documents for passage in document.passages],
        "profile": understand(profile, documents, runtime.context["database"].parent / "llm-cache"),
    }


def _wait_for_consultant(state: DossierState) -> DossierState:
    return {"profile": interrupt("profil à valider")}


def _wait_for_report_validation(state: DossierState) -> DossierState:
    interrupt("rapport à valider")
    return {"step": "valide", "report_change": "Rapport validé"}


def _search_sources(
    state: DossierState, runtime: Runtime[Context]
) -> Command[Literal["chercher_sources", "classer_sources"]]:
    """Une recherche ; le nœud se rappelle lui-même tant qu'il y a trop peu de sources pertinentes (US-09)."""
    profile = state.get("profile")
    if profile is None:
        raise ValueError("the profile must be validated before searching")
    database = runtime.context["database"]
    counts = state.get("relevant_counts", [])
    attempt = len(counts)  # 0 : première recherche ; ensuite, numéro de la relance
    known = state.get("sources", []) if attempt else []
    errors = state.get("search_errors", []) if attempt else []
    warnings = state.get("source_warnings", []) if attempt else []
    try:
        collection = collect_candidates(
            profile,
            providers=_research_providers(),
            cache_dir=database.parent / "search-cache",
            checkpoint_path=database,
            queries=broader_queries(profile, relevant_sources(profile, known), attempt) if attempt else None,
        )
    except SearchError as error:
        # Toutes les bases sont en panne : relancer n'apporterait rien, on garde ce qui est déjà trouvé.
        return Command(
            update={
                "step": "sources_trouvees",
                "sources": known,
                "search_errors": [*errors, str(error)],
                "source_warnings": warnings,
                "relevant_counts": [*counts, counts[-1] if counts else 0],
            },
            goto="classer_sources",
        )
    found = new_sources(known, [candidate.source for candidate in collection.candidates])
    if attempt:
        # Chaque collecte numérote à partir de S1 : le préfixe évite deux sources avec le même identifiant.
        found = [source.model_copy(update={"source_id": f"R{attempt}-{source.source_id}"}) for source in found]
    prior_art = filter_prior_art(found, profile.date_debut.value if profile.date_debut else None)
    doi_results = verify_sources(
        prior_art.eligible,
        CrossrefProvider(),
        database.parent / "search-cache" / "crossref",
    )
    sources = [*known, *doi_results.retained]
    counts = [*counts, len(relevant_sources(profile, sources))]
    return Command(
        update={
            "step": "sources_trouvees",
            "sources": sources,
            "search_errors": [*errors, *collection.errors],
            "source_warnings": [
                *warnings,
                *(f"{item.source_id}: {item.reason}" for item in prior_art.excluded),
                *(f"{item.source_id} ({item.status}): {item.reason}" for item in doi_results.excluded),
            ],
            "relevant_counts": counts,
        },
        goto="chercher_sources" if counts[-1] < MIN_RELEVANT_SOURCES and attempt < MAX_BROADENINGS
        else "classer_sources",
    )


def _rank_sources(state: DossierState) -> DossierState:
    """Classe les sources avec la méthode choisie par RERANKER ; BM25 prend le relais si le reranker échoue."""
    profile, sources = state["profile"], state.get("sources", [])
    method = os.getenv("RERANKER") or "bm25"
    errors = state.get("search_errors", [])

    def rank(method: str) -> DossierState:
        scorer, query = get_scorer(method), ranking_query(profile, method)
        ordered = order_sources(query, sources, scorer)
        return {
            "sources": [source for source, _ in ordered],
            "ranking": justify(query, ordered[:TOP_K], scorer),
            "ranking_method": method,
            "step": "rapport_pret",
            "report_change": "Brouillon généré",
            "report": extract(profile, state.get("passages", []), [s for s, _ in ordered[:TOP_K]], scorer),
        }

    try:
        return rank(method)
    except Exception as error:  # modèle absent ou abîmé : la recherche déjà faite ne doit pas être perdue
        if method == "bm25":
            raise
        LOGGER.exception("classement %s impossible", method)
        return {
            **rank("bm25"),
            "search_errors": [*errors, f"Classement « {method} » impossible, BM25 utilisé à la place : {error}"],
        }


_BUILDER = StateGraph(DossierState, context_schema=Context)
_BUILDER.add_node("analyser", _analyze)
_BUILDER.add_node("valider_profil", _wait_for_consultant)
_BUILDER.add_node("chercher_sources", _search_sources)
_BUILDER.add_node("classer_sources", _rank_sources)
_BUILDER.add_node("valider_rapport", _wait_for_report_validation)
_BUILDER.add_edge(START, "analyser")
_BUILDER.add_edge("analyser", "valider_profil")
_BUILDER.add_edge("valider_profil", "chercher_sources")
_BUILDER.add_edge("classer_sources", "valider_rapport")
_BUILDER.add_edge("valider_rapport", END)


@contextmanager
def _open(database: Path) -> Iterator[CompiledStateGraph]:
    # LangGraph écrit depuis ses propres fils d'exécution ; SqliteSaver les fait passer un par un.
    db = sqlite3.connect(database, check_same_thread=False)
    try:
        yield _BUILDER.compile(checkpointer=SqliteSaver(db, serde=_SERDE))
    finally:
        db.close()


def _config(dossier_id: str, version: str | None = None) -> dict:
    return {"configurable": {"thread_id": dossier_id} | ({"checkpoint_id": version} if version else {})}


def read_progress(database: Path, dossier_id: str) -> Progress:
    with _open(database) as graph:
        state = graph.get_state(_config(dossier_id))
    profile = state.values.get("profile")
    return Progress(
        # Le nœud de recherche écrit son étape avant chaque relance (US-09) : elle n'est pas encore terminée.
        step="analyse" if "chercher_sources" in state.next else state.values.get("step", "depose"),
        review=ProfileReview(profile, profile is not None and "valider_profil" not in state.next),
        has_sources=bool(state.values.get("sources")),
        failed=any(task.error for task in state.tasks),
        updated_at=state.created_at,
    )


def read_profile(database: Path, dossier_id: str) -> ProfileReview:
    return read_progress(database, dossier_id).review


def read_search_results(database: Path, dossier_id: str, version: str | None = None) -> SearchReview:
    """État actuel, ou celui d'une ancienne `version` donnée par `list_versions`."""
    with _open(database) as graph:
        state = graph.get_state(_config(dossier_id, version))
    counts = state.values.get("relevant_counts", [])
    sources = state.values.get("sources", [])
    passages = state.values.get("passages", [])
    by_id = {source.source_id: source for source in sources}
    # Vide pour un dossier cherché avant US-10 : toutes ses sources restent affichées, sans score.
    ranking = [(by_id[item.source_id], item) for item in state.values.get("ranking", [])]
    ranked_ids = {item.source_id for _, item in ranking}
    return SearchReview(
        # Entre deux relances ou avant le classement, les résultats sont encore partiels.
        # Sans pause : rapport validé, ou dossier cherché avant US-18.
        state.values.get("step") in {"sources_trouvees", "rapport_pret", "valide"}
        and state.next in {(), ("valider_rapport",)},
        sources,
        state.values.get("search_errors", []),
        state.values.get("source_warnings", []),
        counts,
        bool(counts) and counts[-1] < MIN_RELEVANT_SOURCES,
        ranking,
        [source for source in sources if source.source_id not in ranked_ids],
        state.values.get("ranking_method", ""),
        build_draft(state.values["report"], passages, sources) if state.values.get("report") else None,
        passages,
        state.values.get("step") == "valide",
        state.values.get("report") or None,
        state.config["configurable"].get("checkpoint_id", ""),
    )


def analyze(database: Path, dossier_id: str, documents: list[Path]) -> None:
    """Extrait le profil puis attend le consultant. Sans effet si le profil existe déjà."""
    with _ANALYSIS_LOCK:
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


def _wait_again(graph: CompiledStateGraph, database: Path, dossier_id: str, values: DossierState) -> None:
    """Enregistre `values` et remet le rapport en attente de validation, sans refaire la recherche."""
    config = graph.update_state(_config(dossier_id), {**values, "step": "rapport_pret"}, as_node="classer_sources")
    graph.invoke(None, config, context={"documents": [], "database": database})


def edit_report(database: Path, dossier_id: str, version: str, target: str, text: str) -> bool:
    """Modifie une phrase ou une case (voir `edit_cells`) ; un rapport validé redevient un brouillon.

    Renvoie False, sans rien changer, si `version` n'est plus la dernière ou si `target` n'existe pas.
    """
    review = read_search_results(database, dossier_id)
    if not review.complete or review.draft is None or version != review.version:
        return False
    with _open(database) as graph:
        report = graph.get_state(_config(dossier_id)).values["report"]
        edited = edit_cells(report, target, text)
        if edited is None:
            return False
        if edited != report:
            before, after = (sum(map(len, cells.values())) for cells in (report, edited))
            change = "Phrase modifiée" if before == after else "Phrase retirée" if after < before else "Case complétée"
            _wait_again(graph, database, dossier_id, {"report": edited, "report_change": change})
    return True


def rewrite_report(database: Path, dossier_id: str, version: str) -> str | None:
    """Reformule l'état de l'art en français avec un LLM (US-21). Renvoie None si c'est enregistré, sinon le message d'échec."""
    stale = "le rapport a changé depuis l'ouverture de cette page. Voici sa dernière version."
    review = read_search_results(database, dossier_id)
    if not review.complete or review.report is None or version != review.version:
        return stale
    before = review.report["art"]
    try:
        after, refused = rewrite(before, database.parent / "llm-cache")
    except LLMError as error:
        return str(error)
    done = sum(old != new for old, new in zip(before, after, strict=True))
    if not done:
        reasons = ", ".join(f"{reason} ({count})" for reason, count in refused.items())
        return f"aucune reformulation n'a passé les contrôles : {reasons or 'aucun extrait à reformuler'}."
    LOGGER.info("reformulation : %d phrases enregistrées, extraits gardés : %s", done, dict(refused))
    # Le modèle a pu répondre en plusieurs minutes : le rapport ne doit pas avoir changé entre-temps.
    if read_search_results(database, dossier_id).version != version:
        return stale
    with _open(database) as graph:
        change = f"État de l'art reformulé en français (phrases reformulées : {done}, extraits gardés : {sum(refused.values())})"
        _wait_again(graph, database, dossier_id, {"report": {**review.report, "art": after}, "report_change": change})
    return None


def list_versions(database: Path, dossier_id: str) -> list[ReportVersion]:
    """Versions du rapport, la plus récente d'abord : brouillons générés, corrections, validations, restaurations."""
    with _open(database) as graph:
        states = [
            state
            for state in graph.get_state_history(_config(dossier_id))
            if state.values.get("step") in {"rapport_pret", "valide"} and state.values.get("report")
        ]
    return [
        ReportVersion(
            state.config["configurable"]["checkpoint_id"],
            number,
            state.created_at,
            # Absent des rapports enregistrés avant US-19.
            state.values.get("report_change", "Brouillon généré"),
            state.values["step"] == "valide",
        )
        for number, state in zip(range(len(states), 0, -1), states, strict=True)
    ]


def restore_version(database: Path, dossier_id: str, version: str, restored: str) -> bool:
    """Crée une version, à valider, identique à `restored` : profil, sources et rapport restent cohérents.

    Renvoie False, sans rien changer, si `version` n'est plus la dernière, si `restored` n'est pas une
    ancienne version, ou si une recherche est en cours.
    """
    found = next((item for item in list_versions(database, dossier_id) if item.version == restored), None)
    if found is None or restored == version:
        return False
    with _open(database) as graph:
        current = graph.get_state(_config(dossier_id))
        if current.config["configurable"]["checkpoint_id"] != version or current.next not in {
            (), ("valider_rapport",), ("valider_profil",)
        }:
            return False
        values = graph.get_state(_config(dossier_id, restored)).values
        _wait_again(graph, database, dossier_id, {**values, "report_change": f"Version {found.number} restaurée"})
    return True


def validate_report(database: Path, dossier_id: str, version: str) -> bool:
    """Reprend le graphe : le rapport est validé.

    Renvoie False, sans rien changer, s'il n'y a pas de rapport à valider ou si `version`, celle que le
    consultant a sous les yeux, n'est plus la dernière.
    """
    review = read_search_results(database, dossier_id)
    if not review.complete or review.draft is None or review.validated or version != review.version:
        return False
    with _open(database) as graph:
        if not graph.get_state(_config(dossier_id)).next:  # dossier cherché avant US-18 : pas encore de pause
            _wait_again(graph, database, dossier_id, {})
        graph.invoke(Command(resume=True), _config(dossier_id), context={"documents": [], "database": database})
    return True


def reopen_profile(database: Path, dossier_id: str) -> None:
    """Remet un profil validé en attente : le graphe repart juste après l'analyse, sans la refaire."""
    with _open(database) as graph:
        config = graph.update_state(
            _config(dossier_id),
            {
                "step": "analyse",
                "sources": [],
                "report": {},
                "ranking": [],
                "ranking_method": "",
                "search_errors": [],
                "source_warnings": [],
                "relevant_counts": [],
            },
            as_node="analyser",
        )
        graph.invoke(None, config, context={"documents": [], "database": database})
