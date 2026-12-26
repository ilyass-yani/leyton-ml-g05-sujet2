"""Build traceable report drafts and generate Markdown/DOCX exports."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, Sequence

from docx import Document

from src.models import Passage, ProjectProfile
from src.search.rerank import RankedCandidate, Scorer, bm25_scores

from .cir import EMPTY, Cells, build_draft, extract, render_sections


@dataclass(frozen=True)
class Report:
    dossier_id: str
    title: str
    sections: Cells
    passages: Sequence[Passage]
    ranked_sources: list[RankedCandidate]
    disclaimer: str = (
        "Brouillon généré automatiquement, à valider par un consultant. "
        "Ce document ne constitue pas un avis fiscal ou juridique."
    )
    writer: str = "cir-2025"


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
        year = source.published or "année inconnue"
        link = (
            source.url
            or source.doi
            or source.patent_number
            or item.candidate.provider_identifier
            or "identifiant/URL absent"
        )
        entries.append(
            f"[{item.candidate.source_id}] {authors} ({year}). {title}. "
            f"{source.provider}. {link}"
        )
    return "\n".join(
        f"{index}. {entry}" for index, entry in enumerate(entries, start=1)
    )


def _body(report: Report) -> list[tuple[str, str]]:
    sources = [item.candidate.source for item in report.ranked_sources]
    return render_sections(build_draft(report.sections, report.passages, sources))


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
    for title, body in _body(report):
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
    document.add_heading(report.title, level=0)
    notice = document.add_paragraph()
    notice.add_run(report.disclaimer).bold = True
    document.add_paragraph(f"Dossier : {report.dossier_id}")
    document.add_paragraph(f"Rédaction : {report.writer}")
    section_map = _body(report)
    section_map.append(("Bibliographie", _bibliography(report.ranked_sources)))
    for title, body in section_map:
        document.add_heading(title, level=1)
        for paragraph in body.split("\n"):
            if paragraph.strip():
                document.add_paragraph(paragraph)
    document.save(path)
    return path
