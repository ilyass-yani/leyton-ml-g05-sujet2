"""Command-line entry point for querying configured public scholarly APIs."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict

from . import (
    ArxivProvider,
    CrossrefProvider,
    EpoOpsProvider,
    HalProvider,
    OpenAlexProvider,
    SearchError,
    SemanticScholarProvider,
    search,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Search public scholarly APIs")
    parser.add_argument("query", help="terms describing the technical question")
    parser.add_argument(
        "--provider",
        choices=("all", "openalex", "crossref", "semantic_scholar", "arxiv", "hal", "epo_ops"),
        default="all",
        help="preferred provider; other providers are fallbacks (default: all)",
    )
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()

    providers = {
        "openalex": OpenAlexProvider(),
        "crossref": CrossrefProvider(),
        "epo_ops": EpoOpsProvider(),
        "semantic_scholar": SemanticScholarProvider(),
        "arxiv": ArxivProvider(),
        "hal": HalProvider(),
    }
    default_order = tuple(
        provider
        for provider in providers.values()
        if provider.name != "epo_ops" or provider.configured
    )
    selected = (
        default_order
        if args.provider == "all"
        else (providers[args.provider],)
        + tuple(provider for provider in default_order if provider.name != args.provider)
    )
    try:
        results = search(args.query, args.limit, providers=selected)
    except (SearchError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 1
    print(json.dumps([asdict(result) for result in results], ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
