"""Reproducible end-to-end report draft CLI."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import tempfile
import time
from pathlib import Path

from src.generation import create_report, write_docx, write_markdown
from src.generation.report import LLMReportWriter, TemplateReportWriter
from src.ingestion import RuleBasedProfileExtractor, ingest_directory
from src.ingestion.llm_profile import LLMProfileExtractor
from src.llm import LLMError, OpenAICompatibleClient
from src.search.collection import collect_candidates, write_candidates_jsonl
from src.search.providers import (
    ArxivProvider,
    CrossrefProvider,
    OpenAlexProvider,
    SearchError,
    SearchProvider,
    SemanticScholarProvider,
)
from src.search.queries import generate_queries
from src.search.rerank import RankedCandidate, rank_candidates


ROOT = Path(__file__).resolve().parents[1]
DOSSIERS = {
    "d1": ROOT / "data/dossiers/dev/d1-vision-industrielle",
    "d2": ROOT / "data/dossiers/dev/d2-composite-thermique",
    "d3": ROOT / "data/dossiers/dev/d3-planification",
}
PROVIDERS = {
    "openalex": OpenAlexProvider,
    "crossref": CrossrefProvider,
    "semantic_scholar": SemanticScholarProvider,
    "arxiv": ArxivProvider,
}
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
    parser.add_argument("--reranker", choices=("bm25", "none"), default="bm25")
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--out", type=Path, help="Markdown output file")
    parser.add_argument(
        "--provider",
        choices=tuple(PROVIDERS),
        default="openalex",
        help="preferred bibliographic provider; remaining providers are fallbacks",
    )
    parser.add_argument("--limit", type=int, default=25, help="maximum results per query (1-100)")
    parser.add_argument("--extractor", choices=("rules", "llm"), default="rules")
    parser.add_argument("--writer", choices=("template", "llm"), default="template")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--log-level", choices=("DEBUG", "INFO", "WARNING"), default="INFO")
    return parser.parse_args(argv)


def _provider_chain(primary: str) -> list[SearchProvider]:
    names = [primary] + [name for name in PROVIDERS if name != primary]
    return [PROVIDERS[name]() for name in names]


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _estimated_cost(input_tokens: int, output_tokens: int) -> float | None:
    try:
        input_rate = float(os.environ["LLM_INPUT_USD_PER_1M_TOKENS"])
        output_rate = float(os.environ["LLM_OUTPUT_USD_PER_1M_TOKENS"])
    except (KeyError, ValueError):
        return None if input_tokens or output_tokens else 0.0
    return (
        input_tokens * input_rate + output_tokens * output_rate
    ) / 1_000_000


def run_pipeline(
    dossier_id: str,
    providers: list[SearchProvider],
    cache_dir: str | Path,
    output_markdown: str | Path,
    reranker: str = "bm25",
    extractor_name: str = "rules",
    writer_name: str = "template",
    limit_per_query: int = 25,
    seed: int = 42,
    output_root: str | Path = ROOT,
) -> Path:
    """Run ingestion, profile, search, ranking, report, and audit for one dossier."""
    if dossier_id not in DOSSIERS:
        raise ValueError(f"Unknown development dossier: {dossier_id}")
    if reranker not in {"bm25", "none"}:
        raise ValueError(f"Unknown reranker: {reranker}")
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
    llm_profile_extractor = None
    if extractor_name == "llm":
        llm_profile_extractor = LLMProfileExtractor(
            OpenAICompatibleClient(cache_dir=cache_path / "llm")
        )
        profile = llm_profile_extractor.extract(ingestion)
    else:
        profile = RuleBasedProfileExtractor().extract(
            dossier_id, ingestion.documents
        )
    profile_path = artifact_root / "data/processed" / f"{dossier_id}-profile.json"
    _write_json(profile_path, profile.model_dump(mode="json"))
    profile_call_count = llm_profile_extractor.calls if llm_profile_extractor else 0
    profile_tokens = (
        (
            llm_profile_extractor.input_tokens,
            llm_profile_extractor.output_tokens,
        )
        if llm_profile_extractor
        else (0, 0)
    )
    _log_step(
        "profile",
        started,
        method=profile.extraction_method,
        locks=len(profile.verrous),
        llm_calls=profile_call_count,
        output=_display_path(profile_path, artifact_root),
    )

    started = time.perf_counter()
    query_specs = generate_queries(profile)
    collection = collect_candidates(
        profile,
        providers=providers,
        limit_per_query=limit_per_query,
        cache_dir=cache_path / "search",
    )
    candidates_path = artifact_root / "data/candidates" / f"{dossier_id}.jsonl"
    write_candidates_jsonl(collection, candidates_path)
    _log_step(
        "search",
        started,
        queries=len(query_specs),
        query_stats=[stats.__dict__ for stats in collection.stats],
        unique_candidates=len(collection.candidates),
        errors=collection.errors,
        output=_display_path(candidates_path, artifact_root),
    )

    started = time.perf_counter()
    ranked = (
        rank_candidates(collection.candidates, collection.queries, top_k=20)
        if reranker == "bm25"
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
        top_k=20 if reranker == "bm25" else 0,
    )

    writer = None
    llm_report_writer = None
    if writer_name == "llm":
        llm_report_writer = LLMReportWriter(
            OpenAICompatibleClient(cache_dir=cache_path / "llm")
        )
        writer = llm_report_writer
    elif writer_name != "template":
        raise ValueError(f"Unknown report writer: {writer_name}")
    title = dossier_dir.name.replace("-", " ").title()
    report = create_report(
        dossier_id=dossier_id,
        title=title,
        profile=profile,
        ranked_sources=ranked,
        writer=writer or TemplateReportWriter(),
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

    report_tokens = (
        (llm_report_writer.input_tokens, llm_report_writer.output_tokens)
        if llm_report_writer
        else (0, 0)
    )
    total_input_tokens = profile_tokens[0] + report_tokens[0]
    total_output_tokens = profile_tokens[1] + report_tokens[1]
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
            "llm_calls": profile_call_count
            + (llm_report_writer.calls if llm_report_writer else 0),
            "llm_input_tokens": total_input_tokens,
            "llm_output_tokens": total_output_tokens,
            "estimated_llm_cost_usd": _estimated_cost(
                total_input_tokens, total_output_tokens
            ),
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
        llm_calls=profile_call_count
        + (llm_report_writer.calls if llm_report_writer else 0),
        estimated_llm_cost_usd=_estimated_cost(total_input_tokens, total_output_tokens),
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
            extractor_name=args.extractor,
            writer_name=args.writer,
            limit_per_query=args.limit,
            seed=args.seed,
        )
    except (OSError, ValueError, SearchError, LLMError) as error:
        LOGGER.error("%s", error)
        return 1
    finally:
        if temporary_cache is not None:
            temporary_cache.cleanup()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
