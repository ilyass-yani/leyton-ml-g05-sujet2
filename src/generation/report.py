"""Build traceable report drafts and generate Markdown/DOCX exports."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, Sequence

from docx import Document

from src.models import Passage, ProjectProfile
from src.search.rerank import RankedCandidate, Scorer, bm25_scores

from .cir import EMPTY, Cells, DraftSection, build_draft, extract, render_sections, sentence_line

DRAFT_NOTICE = (
    "Brouillon généré automatiquement, à valider par un consultant. "
    "Ce document ne constitue pas un avis fiscal ou juridique."
)
VALIDATED_NOTICE = (
    "Rapport validé par le consultant. Ce document ne constitue pas un avis fiscal ou juridique."
)
# Interdits dans un fichier Word, mais possibles dans le texte tiré d'un PDF.
_NOT_XML = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


@dataclass(frozen=True)
class Report:
    dossier_id: str
    title: str
    sections: Cells
    passages: Sequence[Passage]
    ranked_sources: list[RankedCandidate]
    writer: str = "cir-2025"
    validated: bool = False

    @property
    def disclaimer(self) -> str:
        return VALIDATED_NOTICE if self.validated else DRAFT_NOTICE


class ReportWriter(Protocol):
    name: str

    def write(
        self,
        profile: ProjectProfile,
        ranked_sources: Sequence[RankedCandidate],
        dossier_title: str,
        *,
        passages: Sequence[Passage],
        scorer: Scorer,
    ) -> Cells: ...


class TemplateReportWriter:
    name = "cir-2025"

    def write(
        self,
        profile: ProjectProfile,
        ranked_sources: Sequence[RankedCandidate],
        dossier_title: str,
        *,
        passages: Sequence[Passage],
        scorer: Scorer,
    ) -> Cells:
        return extract(
            profile,
            passages,
            [item.candidate.source for item in ranked_sources],
            scorer,
        )


def create_report(
    dossier_id: str,
    title: str,
    profile: ProjectProfile,
    ranked_sources: list[RankedCandidate],
    writer: ReportWriter | None = None,
    *,
    passages: Sequence[Passage] = (),
    scorer: Scorer = bm25_scores,
) -> Report:
    selected_writer = writer or TemplateReportWriter()
    sections = selected_writer.write(
        profile, ranked_sources, title, passages=passages, scorer=scorer
    )
    return Report(
        dossier_id=dossier_id,
        title=title,
        sections=sections,
        passages=passages,
        ranked_sources=ranked_sources,
        writer=selected_writer.name,
    )


def _bibliography(ranked_sources: Sequence[RankedCandidate]) -> str:
    if not ranked_sources:
        return EMPTY
    entries = []
    for item in ranked_sources:
        source = item.candidate.source
        authors = ", ".join(source.authors) if source.authors else "auteurs absents"
        title = source.title
        year = source.published[:4] if source.published else "année inconnue"
        if source.patent_number:
            identifier = f"Brevet {source.patent_number}"
        else:
            identifier = f"DOI : {source.doi}" if source.doi else "DOI non indiqué"
        link = source.url or item.candidate.provider_identifier or "URL absente"
        entries.append(
            f"[{item.candidate.source_id}] {authors} ({year}). {title}. "
            f"{source.provider}. {identifier}. {link}"
        )
    return "\n".join(
        f"{index}. {entry}" for index, entry in enumerate(entries, start=1)
    )


def _draft(report: Report) -> list[DraftSection]:
    sources = [item.candidate.source for item in report.ranked_sources]
    return build_draft(report.sections, report.passages, sources)


def render_markdown(report: Report) -> str:
    lines = [
        f"# {report.title}",
        "",
        f"> **{report.disclaimer}**",
        "",
        f"Identifiant du dossier : `{report.dossier_id}`  ",
        f"Rédaction : `{report.writer}`",
        "",
    ]
    for title, body in render_sections(_draft(report)):
        lines.extend([f"## {title}", "", body, ""])
    lines.extend(["## Bibliographie", "", _bibliography(report.ranked_sources), ""])
    return "\n".join(lines)


def write_markdown(report: Report, output_path: str | Path) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_markdown(report), encoding="utf-8")
    return path


def write_docx(report: Report, output_path: str | Path) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    document = Document()

    def clean(text: str) -> str:
        return _NOT_XML.sub("", text)

    if not report.validated:
        # Répété en haut de chaque page, y compris une fois imprimée.
        document.sections[0].header.paragraphs[0].add_run("BROUILLON, non validé par le consultant").bold = True
    document.add_heading(clean(report.title), level=0)
    notice = document.add_paragraph()
    notice.add_run(report.disclaimer).bold = True
    document.add_paragraph(f"Dossier : {report.dossier_id}")
    document.add_paragraph(f"Rédaction : {report.writer}")
    for section in _draft(report):
        document.add_heading(section.title, level=1)
        for cell in section.cells:
            document.add_heading(cell.label, level=2)
            # Les documents du client sont nommés sans l'identifiant du dossier, déjà indiqué plus haut.
            lines = [sentence_line(sentence, f"{report.dossier_id}-") for sentence in cell.sentences]
            for line in lines or [EMPTY]:
                document.add_paragraph(clean(line))
    document.add_heading("Bibliographie", level=1)
    for entry in _bibliography(report.ranked_sources).split("\n"):
        document.add_paragraph(clean(entry))
    document.save(path)
    return path
