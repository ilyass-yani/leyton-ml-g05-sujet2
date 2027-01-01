"""Reproducible end-to-end report draft CLI."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import tempfile
import time
from pathlib import Path

from src.generation import create_report, write_docx, write_markdown
from src.ingestion import RuleBasedProfileExtractor, ingest_directory
from src.search.collection import collect_candidates, write_candidates_jsonl
from src.search.doi_check import verify_sources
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
from src.search.prior_art import filter_prior_art
from src.search.queries import generate_queries
from src.search.rerank import METHODS, RankedCandidate, get_scorer, rank_candidates, ranking_query


ROOT = Path(__file__).resolve().parents[1]
DOSSIERS = {
    "d1": ROOT / "data/dossiers/dev/d1-vision-industrielle",
    "d2": ROOT / "data/dossiers/dev/d2-composite-thermique",
    "d3": ROOT / "data/dossiers/dev/d3-planification",
}
PROVIDERS = {
    "openalex": OpenAlexProvider,
    "crossref": CrossrefProvider,
    "epo_ops": EpoOpsProvider,
    "semantic_scholar": SemanticScholarProvider,
    "arxiv": ArxivProvider,
    "hal": HalProvider,
}
RESEARCH_PROVIDERS = ("openalex", "semantic_scholar", "arxiv", "hal")
LOGGER = logging.getLogger("src.run")


def _log_step(step: str, started: float, **fields: object) -> None:
    LOGGER.info(
        json.dumps(
            {"step": step, "duration_seconds": round(time.perf_counter() - started, 3), **fields},
            ensure_ascii=True,
            sort_keys=True,
        )
    )


def _display_path(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a traceable technical report draft")
    parser.add_argument("--dossier", required=True, choices=tuple(DOSSIERS))
    parser.add_argument("--reranker", choices=(*METHODS, "none"), default="bm25")
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--out", type=Path, help="Markdown output file")
    parser.add_argument(
        "--provider",
        choices=tuple(PROVIDERS),
        default="openalex",
        help="provider listed first; all research providers are queried",
    )
    parser.add_argument("--limit", type=int, default=25, help="maximum results per query (1-100)")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--log-level", choices=("DEBUG", "INFO", "WARNING"), default="INFO")
    return parser.parse_args(argv)


def _provider_chain(primary: str) -> list[SearchProvider]:
    names = [primary] + [name for name in RESEARCH_PROVIDERS if name != primary]
    providers = [PROVIDERS[name]() for name in names]
    epo = EpoOpsProvider()
    if primary != "epo_ops" and epo.configured:
        providers.append(epo)
    return providers


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def run_pipeline(
    dossier_id: str,
    providers: list[SearchProvider],
    cache_dir: str | Path,
    output_markdown: str | Path,
    reranker: str = "bm25",
    limit_per_query: int = 25,
    seed: int = 42,
    output_root: str | Path = ROOT,
) -> Path:
    """Run ingestion, profile, search, ranking, report, and audit for one dossier."""
    if dossier_id not in DOSSIERS:
        raise ValueError(f"Unknown development dossier: {dossier_id}")
    if reranker not in {*METHODS, "none"}:
        raise ValueError(f"Unknown reranker: {reranker}")
    # Avant la recherche : un modèle absent doit se voir tout de suite.
    scorer = None if reranker == "none" else get_scorer(reranker)
    dossier_dir = DOSSIERS[dossier_id]
    cache_path = Path(cache_dir)
    artifact_root = Path(output_root)
    total_started = time.perf_counter()

    started = time.perf_counter()
    ingestion = ingest_directory(dossier_dir, dossier_id=dossier_id)
    processed_path = artifact_root / "data/processed" / f"{dossier_id}.json"
    _write_json(processed_path, ingestion.model_dump(mode="json"))
    _log_step(
        "ingestion",
        started,
        documents=len(ingestion.documents),
        passages=sum(len(document.passages) for document in ingestion.documents),
        output=_display_path(processed_path, artifact_root),
    )

    started = time.perf_counter()
    profile = RuleBasedProfileExtractor().extract(dossier_id, ingestion.documents)
    profile_path = artifact_root / "data/processed" / f"{dossier_id}-profile.json"
    _write_json(profile_path, profile.model_dump(mode="json"))
    _log_step(
        "profile",
        started,
        method=profile.extraction_method,
        locks=len(profile.verrous),
        output=_display_path(profile_path, artifact_root),
    )

    started = time.perf_counter()
    query_specs = generate_queries(profile)
    collection = collect_candidates(
        profile,
        providers=providers,
        limit_per_query=limit_per_query,
        cache_dir=cache_path / "search",
        checkpoint_path=artifact_root / "data/private/dossiers/base.sqlite",
    )
    prior_art = filter_prior_art(
        [candidate.source for candidate in collection.candidates],
        profile.date_debut.value if profile.date_debut else None,
    )
    doi_results = verify_sources(
        prior_art.eligible,
        CrossrefProvider(),
        cache_path / "crossref",
    )
    retained_sources = {source.source_id: source for source in doi_results.retained}
    collection.candidates = [
        candidate
        for candidate in collection.candidates
        if candidate.source_id in retained_sources
    ]
    for candidate in collection.candidates:
        candidate.source = retained_sources[candidate.source_id]
    candidates_path = artifact_root / "data/candidates" / f"{dossier_id}.jsonl"
    write_candidates_jsonl(collection, candidates_path)
    _log_step(
        "search",
        started,
        queries=len(query_specs),
        query_stats=[stats.__dict__ for stats in collection.stats],
        unique_candidates=len(collection.candidates),
        errors=collection.errors,
        prior_art_exclusions=[item.__dict__ for item in prior_art.excluded],
        doi_exclusions=[item.__dict__ for item in doi_results.excluded],
        output=_display_path(candidates_path, artifact_root),
    )

    started = time.perf_counter()
    ranked = (
        rank_candidates(collection.candidates, ranking_query(profile, reranker), scorer=scorer)
        if scorer
        else [
            RankedCandidate(candidate, 0.0, rank)
            for rank, candidate in enumerate(collection.candidates[:20], start=1)
        ]
    )
    _log_step(
        "ranking",
        started,
        method=reranker,
        candidates_ranked=len(ranked),
        top_k=20 if scorer else 0,
    )

    title = dossier_dir.name.replace("-", " ").title()
    report = create_report(
        dossier_id=dossier_id,
        title=title,
        profile=profile,
        ranked_sources=ranked,
        passages=[p for doc in ingestion.documents for p in doc.passages],
        scorer=scorer or get_scorer("bm25"),
    )
    markdown_path = Path(output_markdown)
    if not markdown_path.is_absolute():
        markdown_path = ROOT / markdown_path
    started = time.perf_counter()
    write_markdown(report, markdown_path)
    docx_path = markdown_path.with_suffix(".docx")
    write_docx(report, docx_path)
    _log_step(
        "export",
        started,
        markdown=str(markdown_path),
        docx=str(docx_path),
        writer=report.writer,
    )

    audit_path = artifact_root / "reports/generated" / f"{dossier_id}-audit.json"
    _write_json(
        audit_path,
        {
            "dossier_id": dossier_id,
            "seed": seed,
            "profile_method": profile.extraction_method,
            "report_writer": report.writer,
            "query_count": len(collection.queries),
            "candidate_count": len(collection.candidates),
            "ranked_count": len(ranked),
            "errors": collection.errors,
            "prior_art_exclusions": [item.__dict__ for item in prior_art.excluded],
            "doi_exclusions": [item.__dict__ for item in doi_results.excluded],
            "query_stats": [stats.__dict__ for stats in collection.stats],
            "citations": {
                item.candidate.source_id: item.candidate.query_ids for item in ranked
            },
        },
    )
    _log_step(
        "complete",
        total_started,
        markdown=str(markdown_path),
        audit=_display_path(audit_path, artifact_root),
    )
    return markdown_path


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(message)s",
        stream=sys.stderr,
    )
    if args.limit < 1 or args.limit > 100:
        LOGGER.error("--limit must be between 1 and 100")
        return 2
    primary = args.provider
    providers = _provider_chain(primary)
    cache_dir: Path
    temporary_cache = None
    if args.no_cache:
        temporary_cache = tempfile.TemporaryDirectory(prefix="sujet2-no-cache-")
        cache_dir = Path(temporary_cache.name)
    else:
        cache_dir = ROOT / ".cache"
    output = args.out or Path("reports/generated") / f"{args.dossier}.md"
    try:
        run_pipeline(
            dossier_id=args.dossier,
            providers=providers,
            cache_dir=cache_dir,
            output_markdown=output,
            reranker=args.reranker,
            limit_per_query=args.limit,
            seed=args.seed,
        )
    except (OSError, ValueError, SearchError) as error:
        LOGGER.error("%s", error)
        return 1
    finally:
        if temporary_cache is not None:
            temporary_cache.cleanup()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
