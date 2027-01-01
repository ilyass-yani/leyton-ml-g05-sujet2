"""Paires d'entraînement du reranker tirées de LitSearch et d'unarXive_citrec (US-10).

    python -m src.training.build_pairs --out data/processed/reranker

Écrit train.jsonl (requête, texte pertinent, négatifs difficiles) et dev.jsonl (format de src.evaluation.compare).
"""

from __future__ import annotations

import argparse
import json
import re
import urllib.parse
import urllib.request
import zlib
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from itertools import islice
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

from src.models import Source
from src.search.providers import OpenAlexProvider, _openalex_abstract
from src.search.rerank import source_text, tokenize

# Versions figées : relancer le script donne les mêmes lignes (sauf notices modifiées entre-temps par OpenAlex).
LITSEARCH = "datasets/princeton-nlp/LitSearch@9573fb284a1026c998df47024b888a163f0f0e25"
UNARXIVE = (
    "https://huggingface.co/datasets/saier/unarXive_citrec/resolve/"
    "df769ff9525094b4fe6700582805a856f5b21256/data/train.jsonl"
)
NEGATIVES = 4
DEV_CANDIDATES = 50
DEV_PERCENT = 10

# (requête, identifiants pertinents)
Query = tuple[str, list[str]]


def load_litsearch() -> tuple[list[Query], list[Source]]:
    import pyarrow.parquet as pq
    from huggingface_hub import HfFileSystem

    fs = HfFileSystem()

    def read(path: str) -> list[dict]:
        # Lecture par colonnes : le texte intégral des articles (1,2 Go) n'est pas téléchargé.
        with fs.open(path) as file:
            return pq.read_table(file, columns=["corpusid", "title", "abstract"]).to_pylist()

    with ThreadPoolExecutor() as pool:
        parts = pool.map(read, sorted(fs.glob(f"{LITSEARCH}/corpus_clean/*.parquet")))
        corpus = [row for part in parts for row in part]
    with fs.open(f"{LITSEARCH}/query/full-00000-of-00001.parquet") as file:
        queries = pq.read_table(file).to_pylist()
    sources = [
        Source(source_id=str(row["corpusid"]), provider="litsearch", title=title, abstract=abstract)
        for row in corpus
        if (title := (row["title"] or "").strip()) and (abstract := (row["abstract"] or "").strip())
    ]
    return [(row["query"], [str(item) for item in row["corpusids"]]) for row in queries], sources


def citing_sentence(row: dict) -> str | None:
    """Phrase qui contient l'appel de citation, sans les marques du jeu ([1]}, REF, <FIGURE>) ; None si inutilisable."""
    text, position = row["text"], row["marker_offsets"][0][0]
    start = max(text.rfind(". ", 0, position) + 1, text.rfind("\n", 0, position) + 1)
    ends = [end for mark in (". ", ".\n", "\n") if (end := text.find(mark, position)) >= 0]
    sentence = text[start : min(ends, default=len(text)) + 1]
    sentence = re.sub(r"\[\d+\]\}?|<[A-Z]+>|\b(?:REF|FORMULA)\b", " ", sentence)
    sentence = re.sub(r"\s+([.,;:)])", r"\1", " ".join(sentence.split()))
    # Les citations retirées laissent « ,,, » derrière elles.
    sentence = re.sub(r"[,;]+(?=[.,;:])", "", sentence)
    # Une phrase de formules ne ressemble pas à un verrou.
    return sentence if len(tokenize(sentence)) >= 8 and "\\" not in sentence else None


def citation_queries(lines: Iterable[bytes], limit: int) -> list[Query]:
    """Une phrase par article cité et par article citant connu, pour ne pas répéter les mêmes exemples."""
    queries: dict[str, str] = {}
    paragraphs = set()
    for line in lines:
        row = json.loads(line)
        label = row["label"].rsplit("/", 1)[-1]
        if label in queries or row["text"] in paragraphs or not (sentence := citing_sentence(row)):
            continue
        paragraphs.add(row["text"])
        queries[label] = sentence
        if len(queries) == limit:
            break
    return [(sentence, [label]) for label, sentence in queries.items()]


def _openalex_sources(ids: list[str], cache: Path) -> list[Source]:
    """Titre et résumé des articles cités, par lots de 100 ; le cache évite de redépenser le quota."""
    cache.mkdir(parents=True, exist_ok=True)
    provider = OpenAlexProvider()
    sources = []
    for start in range(0, len(ids), 100):
        batch = ids[start : start + 100]
        path = cache / f"{zlib.crc32('|'.join(batch).encode()):08x}.json"
        if not path.exists():
            params = {
                "filter": f"openalex:{'|'.join(batch)}",
                "per-page": 100,
                "select": "id,title,abstract_inverted_index",
            }
            if provider._api_key:
                params["api_key"] = provider._api_key
            results = provider._json(f"{provider.endpoint}?{urllib.parse.urlencode(params)}")["results"]
            path.write_text(json.dumps(results), encoding="utf-8")
        for item in json.loads(path.read_text(encoding="utf-8")):
            title, abstract = item["title"], _openalex_abstract(item["abstract_inverted_index"])
            if title and title.strip() and abstract:
                sources.append(
                    Source(source_id=item["id"].rsplit("/", 1)[-1], provider="openalex", title=title, abstract=abstract)
                )
    return sources


def load_unarxive(limit: int, cache: Path) -> tuple[list[Query], list[Source]]:
    # Les lignes du fichier sont déjà mélangées : le début suffit, sans télécharger 5,8 Go.
    with urllib.request.urlopen(UNARXIVE, timeout=60) as response:
        queries = citation_queries(response, limit)
    return queries, _openalex_sources([ids[0] for _, ids in queries], cache)


def _is_dev(relevant: list[str]) -> bool:
    """Réparti selon l'article pertinent : deux requêtes sur le même article restent du même côté."""
    return zlib.crc32(min(relevant).encode()) % 100 < DEV_PERCENT


def make_examples(
    queries: list[Query], sources: list[Source], name: str
) -> Iterator[tuple[bool, dict]]:
    """(vrai si dev, exemple). Négatifs difficiles : les premiers résultats BM25 qui ne sont pas pertinents."""
    by_id = {source.source_id: source for source in sources}
    sources = list(by_id.values())  # les jeux contiennent des doublons
    texts = [source_text(source) for source in sources]
    bm25 = BM25Okapi([tokenize(text) for text in texts])

    # Le score BM25 est une somme sur les mots : garder les plus courants évite de relire tout le corpus.
    @lru_cache(maxsize=500)
    def word_scores(word: str) -> np.ndarray:
        return bm25.get_scores([word])

    dev_articles = {item for _, relevant in queries if _is_dev(relevant) for item in relevant}
    for number, (query, relevant) in enumerate(queries):
        known = [item for item in relevant if item in by_id]
        if not known:
            continue
        scores = sum(map(word_scores, tokenize(query)), start=np.zeros(len(sources)))
        ordered = np.argsort(-scores, kind="stable")[: DEV_CANDIDATES + len(relevant)]
        if _is_dev(relevant):
            # Un article pertinent absent des 50 candidats compte comme manqué, pour tous les classements.
            candidates = [sources[index].model_dump(exclude_defaults=True) for index in ordered[:DEV_CANDIDATES]]
            yield True, {"id": f"{name}-{number}", "query": query, "sources": candidates, "relevant": known}
            continue
        # Les articles pertinents du jeu dev ne servent jamais à l'entraînement, même comme négatifs.
        excluded = dev_articles.union(relevant)
        negatives = [texts[index] for index in ordered if sources[index].source_id not in excluded][:NEGATIVES]
        if len(negatives) < NEGATIVES:
            continue
        for item in known:
            if item not in dev_articles:
                yield False, {"query": query, "positive": source_text(by_id[item]), "negatives": negatives}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path("data/processed/reranker"))
    parser.add_argument("--unarxive", type=int, default=3000, help="nombre de phrases citantes (0 : aucune)")
    parser.add_argument("--litsearch", type=int, default=None, help="nombre de requêtes (défaut : toutes)")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    loaders: dict[str, Callable[[], tuple[list[Query], list[Source]]]] = {"litsearch": load_litsearch}
    if args.unarxive:
        loaders["unarxive"] = lambda: load_unarxive(args.unarxive, args.out / "openalex")
    with (
        (args.out / "train.jsonl").open("w", encoding="utf-8", newline="\n") as train,
        (args.out / "dev.jsonl").open("w", encoding="utf-8", newline="\n") as dev,
    ):
        for name, load in loaders.items():
            queries, sources = load()
            if name == "litsearch":
                queries = list(islice(queries, args.litsearch))
            counts = {True: 0, False: 0}
            for is_dev, example in make_examples(queries, sources, name):
                (dev if is_dev else train).write(json.dumps(example, ensure_ascii=False) + "\n")
                counts[is_dev] += 1
            print(f"{name} : {len(sources)} articles, {counts[False]} exemples train, {counts[True]} requêtes dev")


if __name__ == "__main__":
    main()
