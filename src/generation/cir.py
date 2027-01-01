"""Fiche descriptive d'une opération de R&D, guide CIR 2025, annexe II."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from src.models import (
    ConsultantText,
    EvidenceClaim,
    GeneratedText,
    Passage,
    ProjectProfile,
    ReportSentence,
    Source,
)
from src.search.rerank import Scorer, bm25_scores, source_passages

CellText = ReportSentence | ConsultantText | GeneratedText
Cells = dict[str, list[CellText]]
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


@dataclass(frozen=True)
class DraftSentence:
    sentence_id: str  # unique dans le brouillon : rubrique-case-numéro
    text: str
    source_id: str
    passage_id: str
    # Donne la page ou la section, et la position. None : introuvable, ou ne contient pas ce texte.
    passage: Passage | None
    # Écrite par le consultant (US-18) ou par un LLM (US-21, nom du modèle) ; `original` : la phrase extraite
    # qu'elle remplace, s'il y en a une.
    by_consultant: bool = False
    original: str | None = None
    model: str | None = None

    @property
    def quote(self) -> str:
        """Texte exact du passage."""
        return self.original or self.text

    @property
    def needs_source(self) -> bool:
        return not self.by_consultant or self.original is not None


@dataclass(frozen=True)
class DraftCell:
    label: str
    sentences: list[DraftSentence]  # vide : à compléter par le consultant
    cell_id: str = ""  # rubrique-case


@dataclass(frozen=True)
class DraftSection:
    title: str
    cells: list[DraftCell]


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


def _extract_of(sentence: CellText) -> ReportSentence | None:
    """Phrase extraite d'un passage : la phrase elle-même, ou celle qui a été remplacée."""
    return sentence if isinstance(sentence, ReportSentence) else sentence.original


def edit_cells(cells: Cells, target: str, text: str) -> Cells | None:
    """Copie de `cells` où `target` contient `text` (US-18) ; None si `target` n'existe pas.

    `target` : une phrase (`sentence_id`), retirée si `text` est vide, ou une case (`cell_id`), où il s'ajoute.
    """
    _, _, place = target.partition("-")
    key, _, number = place.partition("-")
    if key not in cells:
        return None
    sentences = list(cells[key])
    if not number:
        return {**cells, key: [*sentences, ConsultantText(text=text)]} if text else None
    index = int(number) - 1 if number.isdecimal() else -1
    if not 0 <= index < len(sentences):
        return None
    original = _extract_of(sentences[index])
    if not text:
        del sentences[index]
    elif original and original.text.split() == text.split():
        sentences[index] = original  # retour à l'extrait : il redevient une citation
    elif sentences[index].text.split() != text.split():
        sentences[index] = ConsultantText(text=text, original=original)
    return {**cells, key: sentences}


def build_draft(
    cells: Cells, passages: Sequence[Passage], sources: Sequence[Source]
) -> list[DraftSection]:
    """Structure unique du brouillon, pour la page web, le Markdown et le Word (US-16).

    `passages` : ceux des documents client. Ceux des sources citées sont recalculés, pas stockés.
    """
    extracts = [_extract_of(sentence) for found in cells.values() for sentence in found]
    cited = {extract.source_id for extract in extracts if extract}
    known = {(p.source_id, p.passage_id): p for p in passages}
    for source in sources:
        if source.source_id in cited:
            known |= {(p.source_id, p.passage_id): p for p in source_passages(source)}

    def section(name: str, title: str) -> DraftSection:
        found = []

        def cell(key: str, limit: int | None = None) -> str:
            sentences = []
            for number, sentence in enumerate(cells[key][:limit], start=1):
                extract = _extract_of(sentence)
                passage = known.get((extract.source_id, extract.passage_id)) if extract else None
                if passage and extract.text not in passage.text:
                    passage = None
                by_consultant = isinstance(sentence, ConsultantText)
                sentences.append(
                    DraftSentence(
                        f"{name}-{key}-{number}",
                        sentence.text,
                        extract.source_id if extract else "",
                        extract.passage_id if extract else "",
                        passage,
                        by_consultant,
                        extract.text if extract and extract is not sentence else None,
                        sentence.model if isinstance(sentence, GeneratedText) else None,
                    )
                )
            found.append((f"{name}-{key}", sentences))
            return "\0"  # repère de la case : le texte du gabarit qui la précède est son libellé

        labels = TEMPLATES.get_template(name + ".j2").render(cell=cell).split("\0")
        return DraftSection(
            title,
            [
                DraftCell(label.strip(), sentences, cell_id)
                for label, (cell_id, sentences) in zip(labels, found)
            ],
        )

    return [section(name, title) for name, title in SECTIONS.items()]


@dataclass(frozen=True)
class CellChange:
    title: str  # rubrique
    label: str  # case
    removed: list[str]
    added: list[str]


def compare_drafts(before: Sequence[DraftSection], after: Sequence[DraftSection]) -> list[CellChange]:
    """Cases dont le texte diffère entre deux versions du même rapport (US-19)."""
    old = {cell.cell_id: [s.text for s in cell.sentences] for section in before for cell in section.cells}
    changes = []
    for section in after:
        for cell in section.cells:
            texts, previous = [s.text for s in cell.sentences], old.get(cell.cell_id, [])
            if texts != previous:
                removed = [text for text in previous if text not in texts]
                changes.append(CellChange(section.title, cell.label, removed, [t for t in texts if t not in previous]))
    return changes


def sentence_line(sentence: DraftSentence, hidden_prefix: str = "") -> str:
    """Phrase avec sa référence ; `hidden_prefix` : début des identifiants à ne pas afficher."""
    if not sentence.needs_source:
        return sentence.text
    passage, location = sentence.passage, ""
    if passage is None:
        location = ", passage introuvable"
    elif passage.origin == "document":
        if passage.page:
            location = f", p. {passage.page}"
        elif passage.section:
            location = f", section « {passage.section} »"
    source_id, passage_id = (i.removeprefix(hidden_prefix) for i in (sentence.source_id, sentence.passage_id))
    reference = f"[{source_id}] ({passage_id}{location}"
    if sentence.by_consultant:  # pas de guillemets : ce n'est plus une citation
        return f"{reference}, reformulé par le consultant) {sentence.text}"
    if sentence.model:
        return f"{reference}, reformulé par {sentence.model}) {sentence.text}"
    return f"{reference}) « {sentence.text} »"


def render_sections(draft: Sequence[DraftSection]) -> list[tuple[str, str]]:
    """Texte de l'export Markdown : (titre, contenu) par rubrique."""
    return [
        (
            section.title,
            "\n\n".join(
                f"{cell.label}\n" + ("\n".join(map(sentence_line, cell.sentences)) or EMPTY)
                for cell in section.cells
            ),
        )
        for section in draft
    ]
