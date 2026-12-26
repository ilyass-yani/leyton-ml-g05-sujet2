"""Fiche descriptive d'une opération de R&D, guide CIR 2025, annexe II."""

import re
from collections.abc import Sequence
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from src.models import EvidenceClaim, Passage, ProjectProfile, ReportSentence, Source
from src.search.rerank import Scorer, bm25_scores, source_passages

Cells = dict[str, list[ReportSentence]]
EMPTY = "à compléter par le consultant"
TEMPLATES = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "trame"), undefined=StrictUndefined
)
SECTIONS = {
    "operation": "Identification de l’opération",
    "resume": "Résumé scientifique",
    "contexte": "1. Contexte général",
    "verrou": "2. Verrou scientifique ou technique et justification",
    "demarche": "3. Démarche scientifique et travaux réalisés par année",
    "resultats": "4. Résultats et contribution scientifique par année",
    "indicateurs": "5. Indicateurs de recherche",
    "personnel": "Ressources humaines par année",
    "partenaires": "Travaux externalisés et partenariats par année",
}


def extract(
    profile: ProjectProfile,
    passages: Sequence[Passage],
    retained: Sequence[Source],
    scorer: Scorer = bm25_scores,
) -> Cells:
    documents = {
        (p.source_id, p.passage_id): p
        for p in passages
        if p.origin == "document" and p.page
    }

    def client(claims: Sequence[EvidenceClaim | None]) -> list[ReportSentence]:
        sentences = []
        for claim in claims:
            if not claim or claim.origin != "document":
                continue
            for ref in claim.evidence:
                p = documents.get((ref.doc_id, ref.passage_id))
                if (
                    not p
                    or p.page != ref.page
                    or p.offset != ref.offset
                    or claim.text not in p.text
                ):
                    continue
                for text in re.split(r"(?<=[.!?])\s+", claim.text.strip()):
                    if text:
                        sentences.append(
                            ReportSentence(
                                text=text,
                                source_id=p.source_id,
                                passage_id=p.passage_id,
                            )
                        )
                break
        return sentences

    query = " ".join(
        c.text
        for c in (
            *profile.verrous,
            profile.objective,
            *profile.mots_cles_fr,
            *profile.mots_cles_en,
        )
        if c
    )
    art = []
    for source in retained:
        candidates = [p for p in source_passages(source) if p.text.strip()]
        if not candidates:
            continue
        scores = bm25_scores(query, [p.text for p in candidates])
        shortlist = sorted(
            zip(scores, candidates, strict=True), key=lambda pair: -pair[0]
        )[:3]
        best = shortlist[0][1]
        if scorer is not bm25_scores and len(shortlist) > 1:
            scores = scorer(query, [p.text for _, p in shortlist])
            best = shortlist[max(range(len(shortlist)), key=scores.__getitem__)][1]
        for text in re.split(r"(?<=[.!?])\s+", best.text.strip()):
            art.append(
                ReportSentence(
                    text=text, source_id=source.source_id, passage_id=best.passage_id
                )
            )

    return {
        "objectif": client([profile.objective]),
        "initial": client([profile.etat_initial_technique]),
        "art": art,
        "verrous": client(profile.verrous),
        "incertitudes": client(profile.incertitudes),
        "tests": client(profile.hypotheses_testees),
        "resultats": client(profile.resultats_essais),
        **{
            key: []
            for key in (
                "identifiant",
                "annees",
                "debut",
                "fin",
                "heures",
                "transfert",
                "apport",
                "indicateurs",
                "personnel",
                "partenaires",
                "sous_traitance",
            )
        },
    }


def render_sections(cells: Cells, passages: Sequence[Passage]) -> list[tuple[str, str]]:
    pages = {
        (p.source_id, p.passage_id): p.page for p in passages if p.origin == "document"
    }

    def cell(key: str, limit: int | None = None) -> str:
        lines = []
        for sentence in cells[key][:limit]:
            page = pages.get((sentence.source_id, sentence.passage_id))
            location = f", p. {page}" if page else ""
            lines.append(
                f"[{sentence.source_id}] ({sentence.passage_id}{location}) « {sentence.text} »"
            )
        return "\n".join(lines) or EMPTY

    return [
        (title, TEMPLATES.get_template(name + ".j2").render(cell=cell))
        for name, title in SECTIONS.items()
    ]
