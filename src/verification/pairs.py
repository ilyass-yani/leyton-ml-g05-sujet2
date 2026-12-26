"""Paires (passage, phrase, soutenue ou non) pour entraîner et mesurer l'alerte (US-14).

SciFact (Wadden et al., 2020) : des affirmations scientifiques en anglais et les résumés qu'elles citent.
"""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
import urllib.request
import zlib
from pathlib import Path
from typing import Literal, NamedTuple

from src.search.rerank import bm25_scores

URL = "https://scifact.s3-us-west-2.amazonaws.com/release/latest/data.tar.gz"
# Version figée : l'adresse ne porte pas de numéro.
SHA256 = "11c621288d41ac144d29b13b0f8503b3820b7d6e8b1f6ff24dff335c196d76be"
FRENCH = Path(__file__).resolve().parents[2] / "data" / "evaluation" / "alertes_fr.jsonl"
DEV_PERCENT = 20


class Pair(NamedTuple):
    passage: str
    sentence: str
    label: Literal["SUPPORT", "NOINFO", "CONTRADICT"]
    group: str  # passage d'origine, ou type de modification pour le jeu français

    @property
    def supported(self) -> bool:
        return self.label == "SUPPORT"


def download(path: Path) -> Path:
    if not path.is_file():
        with urllib.request.urlopen(URL, timeout=60) as response:
            data = response.read()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA256:
        raise ValueError(f"{path} : ce n'est pas la version attendue de SciFact")
    return path


def _claims(claims: list[dict], corpus: dict[int, list[str]], extracts: bool) -> list[Pair]:
    pairs = []
    for claim in claims:
        for doc in claim["cited_doc_ids"]:
            abstract = corpus[doc]
            evidence = claim["evidence"].get(str(doc), [])
            label = evidence[0]["label"] if evidence else "NOINFO"
            pairs.append(Pair(" ".join(abstract), claim["claim"], label, str(doc)))
            if extracts:
                # Dans l'application, le passage d'une publication est court : l'entraînement voit les deux tailles.
                if evidence:
                    chosen = sorted({number for item in evidence for number in item["sentences"]})
                else:
                    scores = bm25_scores(claim["claim"], abstract)
                    chosen = sorted(sorted(range(len(abstract)), key=lambda index: -scores[index])[:2])
                pairs.append(Pair(" ".join(abstract[number] for number in chosen), claim["claim"], label, str(doc)))
    return pairs


def scifact(archive: Path) -> dict[str, list[Pair]]:
    """`train`, `dev` (seuil) et `test` (mesure) ; aucun résumé n'est dans deux jeux.

    Le `dev` officiel de SciFact sert de test : les réponses du test officiel ne sont pas publiées.
    """
    with tarfile.open(archive) as tar:

        def rows(name: str) -> list[dict]:
            return [json.loads(line) for line in io.TextIOWrapper(tar.extractfile(f"data/{name}.jsonl"), "utf-8")]

        corpus = {row["doc_id"]: [sentence.strip() for sentence in row["abstract"]] for row in rows("corpus")}
        known, held_out = rows("claims_train"), rows("claims_dev")
    test_docs = {doc for claim in held_out for doc in claim["cited_doc_ids"]}
    test_claims = {claim["claim"] for claim in held_out}

    def is_dev(claim: dict) -> bool:
        return any(zlib.crc32(str(doc).encode()) % 100 < DEV_PERCENT for doc in claim["cited_doc_ids"])

    known = [c for c in known if c["claim"] not in test_claims and not test_docs.intersection(c["cited_doc_ids"])]
    dev = [claim for claim in known if is_dev(claim)]
    dev_docs = {doc for claim in dev for doc in claim["cited_doc_ids"]}
    train = [claim for claim in known if not dev_docs.intersection(claim["cited_doc_ids"])]
    return {
        "train": _claims(train, corpus, extracts=True),
        "dev": _claims(dev, corpus, extracts=False),
        "test": _claims(held_out, corpus, extracts=False),
    }


def french(split: Literal["dev", "test"], path: Path = FRENCH) -> list[Pair]:
    """Petit jeu français : phrases modifiées comme le ferait un consultant, passages français ou anglais."""
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return [
        # Le jeu dit seulement « soutenue ou non » : NOINFO et CONTRADICT déclenchent la même alerte.
        Pair(row["passage"], row["phrase"], "SUPPORT" if row["soutenue"] else "NOINFO", row["modification"])
        for row in rows
        if row["jeu"] == split
    ]
