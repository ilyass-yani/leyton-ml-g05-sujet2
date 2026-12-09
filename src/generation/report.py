"""Build traceable report drafts and generate Markdown/DOCX exports."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, Sequence

from docx import Document
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.ingestion.schemas import ProjectProfile
from src.llm.client import ChatCompletion
from src.search.rerank import RankedCandidate

PROMPT_PATH = Path(__file__).parents[1] / "prompts" / "report_v1.txt"


class ReportSections(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contexte: str = Field(min_length=1)
    etat_de_l_art: str = Field(min_length=1)
    verrous: str = Field(min_length=1)
    travaux_realises: str = Field(min_length=1)
    incertitudes_levees: str = Field(min_length=1)


@dataclass(frozen=True)
class Report:
    dossier_id: str
    title: str
    sections: ReportSections
    ranked_sources: list[RankedCandidate]
    disclaimer: str = (
        "Brouillon généré automatiquement, à valider par un consultant. "
        "Ce document ne constitue pas un avis fiscal ou juridique."
    )
    writer: str = "template-v1"


class ReportWriter(Protocol):
    name: str

    def write(
        self,
        profile: ProjectProfile,
        ranked_sources: Sequence[RankedCandidate],
        dossier_title: str,
    ) -> ReportSections:
        ...


class JSONCompletionClient(Protocol):
    def complete_json(
        self, system_prompt: str, user_prompt: str
    ) -> ChatCompletion:
        ...


class TemplateReportWriter:
    """Deterministic fallback that describes evidence without adding facts."""

    name = "template-v1"

    def write(
        self,
        profile: ProjectProfile,
        ranked_sources: Sequence[RankedCandidate],
        dossier_title: str,
    ) -> ReportSections:
        objective = _claim_text(profile.objective)
        context = (
            f"Projet étudié : {dossier_title}.\n\n{objective}"
            if objective
            else f"Projet étudié : {dossier_title}. Aucun contexte technique n'a été extrait."
        )
        state_of_art: list[str] = []
        if not ranked_sources:
            state_of_art.append(
                "Aucune source n'a été récupérée. Relancer la recherche et vérifier "
                "les requêtes avant toute analyse de l'état de l'art."
            )
        for item in ranked_sources:
            source = item.candidate.source
            title = source.title or "[titre absent des métadonnées]"
            abstract = source.abstract or "[aucun résumé disponible]"
            abstract = _truncate(abstract, 700)
            state_of_art.append(
                f"- [{item.candidate.source_id}] **{title}** "
                f"({source.year or 'année inconnue'}; {source.provider}; "
                f"identifiant : {source.identifier or 'absent'}). "
                f"Résumé fourni par la base : {abstract} "
                "Candidat bibliographique à vérifier; sa pertinence n'est pas "
                "établie par le seul classement BM25."
            )
        locks = _claim_list(profile.verrous)
        uncertainties = _claim_list(profile.incertitudes)
        tested_hypotheses = _claim_list(profile.hypotheses_testees)
        proposed_hypotheses = _claim_list(profile.hypotheses_proposees)
        results = _claim_list(profile.resultats_essais)
        performed = (
            "Les pièces fournies décrivent les éléments suivants; aucun résultat "
            "expérimental réel n'est établi par ce prototype:\n\n" + results
            if results
            else "Aucun travail expérimental ni résultat mesuré n'est établi par "
            "les pièces fournies. Les protocoles éventuels sont des propositions "
            "synthétiques et doivent être distingués des travaux réellement menés."
        )
        resolved = "Aucune incertitude levée n'est documentée dans les pièces fournies."
        if uncertainties:
            resolved += "\n\nPoints ouverts à vérifier :\n\n" + uncertainties
        if tested_hypotheses:
            performed += "\n\nHypothèses explicitement testées dans les pièces :\n\n" + tested_hypotheses
        if proposed_hypotheses:
            performed += "\n\nHypothèses ou essais envisagés (non présentés comme réalisés) :\n\n" + proposed_hypotheses
        return ReportSections(
            contexte=context,
            etat_de_l_art="\n\n".join(state_of_art),
            verrous=locks or "Aucun verrou technique n'a pu être extrait.",
            travaux_realises=performed,
            incertitudes_levees=resolved,
        )


class LLMReportWriter:
    """Use only the project profile and retrieved abstracts as generation context."""

    name = "openai-compatible-v1"

    def __init__(self, client: JSONCompletionClient) -> None:
        self.client = client
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0

    def write(
        self,
        profile: ProjectProfile,
        ranked_sources: Sequence[RankedCandidate],
        dossier_title: str,
    ) -> ReportSections:
        allowed_ids = {
            item.candidate.source_id
            for item in ranked_sources
        }
        sources = [
            {
                "source_id": item.candidate.source_id,
                "title": item.candidate.source.title,
                "abstract_excerpt": _truncate(item.candidate.source.abstract or "", 1200),
                "authors": item.candidate.source.authors,
                "year": item.candidate.source.year,
                "provider": item.candidate.source.provider,
            }
            for item in ranked_sources
        ]
        user_prompt = json.dumps(
            {
                "dossier_title": dossier_title,
                "project_facts": profile.model_dump(mode="json"),
                "source_excerpts": sources,
            },
            ensure_ascii=False,
        )
        system_prompt = PROMPT_PATH.read_text(encoding="utf-8")
        previous_error = ""
        for _ in range(2):
            completion = self.client.complete_json(
                system_prompt,
                user_prompt
                + (
                    "\n\nCorrect your previous JSON response. Validation error: "
                    + previous_error
                    if previous_error
                    else ""
                ),
            )
            if not completion.cached:
                self.calls += 1
                self.input_tokens += completion.input_tokens
                self.output_tokens += completion.output_tokens
            try:
                sections = ReportSections.model_validate_json(completion.content)
                citations = set(re.findall(r"\[(S\d+)\]", sections.model_dump_json()))
                unknown = citations - allowed_ids
                if unknown:
                    raise ValueError(f"unknown source citations: {sorted(unknown)}")
                return sections
            except (ValidationError, ValueError) as error:
                previous_error = str(error)
        raise ValueError(f"LLM report failed validation twice: {previous_error}")


def _claim_text(claim) -> str:
    if claim is None:
        return ""
    refs = ", ".join(
        f"{reference.doc_id}:{reference.offset}" for reference in claim.evidence
    )
    return f"{claim.text} [Dossier: {refs}]"


def _claim_list(claims) -> str:
    if not claims:
        return ""
    return "\n".join(f"- {_claim_text(claim)}" for claim in claims)


def _truncate(value: str, max_chars: int) -> str:
    compact = " ".join(value.split())
    return compact if len(compact) <= max_chars else compact[: max_chars - 1] + "…"


def create_report(
    dossier_id: str,
    title: str,
    profile: ProjectProfile,
    ranked_sources: list[RankedCandidate],
    writer: ReportWriter | None = None,
) -> Report:
    selected_writer = writer or TemplateReportWriter()
    sections = selected_writer.write(profile, ranked_sources, title)
    return Report(
        dossier_id=dossier_id,
        title=title,
        sections=sections,
        ranked_sources=ranked_sources,
        writer=selected_writer.name,
    )


def _bibliography(ranked_sources: Sequence[RankedCandidate]) -> str:
    if not ranked_sources:
        return "Aucune référence bibliographique récupérée."
    entries = []
    for item in ranked_sources:
        source = item.candidate.source
        authors = ", ".join(source.authors) if source.authors else "auteurs absents"
        title = source.title or "titre absent"
        year = str(source.year) if source.year else "année inconnue"
        link = source.url or source.identifier or "identifiant/URL absent"
        entries.append(
            f"[{item.candidate.source_id}] {authors} ({year}). {title}. "
            f"{source.provider}. {link}"
        )
    return "\n".join(f"{index}. {entry}" for index, entry in enumerate(entries, start=1))


def render_markdown(report: Report) -> str:
    lines = [
        f"# {report.title}",
        "",
        f"> **{report.disclaimer}**",
        "",
        f"Identifiant du dossier : `{report.dossier_id}`  ",
        f"Rédaction : `{report.writer}`",
        "",
        "## Contexte",
        "",
        report.sections.contexte,
        "",
        "## État de l'art — candidats à vérifier",
        "",
        report.sections.etat_de_l_art,
        "",
        "## Verrous techniques",
        "",
        report.sections.verrous,
        "",
        "## Travaux réalisés",
        "",
        report.sections.travaux_realises,
        "",
        "## Incertitudes levées et points ouverts",
        "",
        report.sections.incertitudes_levees,
        "",
        "## Bibliographie",
        "",
        _bibliography(report.ranked_sources),
        "",
    ]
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
    section_map = (
        ("Contexte", report.sections.contexte),
        ("État de l'art — candidats à vérifier", report.sections.etat_de_l_art),
        ("Verrous techniques", report.sections.verrous),
        ("Travaux réalisés", report.sections.travaux_realises),
        ("Incertitudes levées et points ouverts", report.sections.incertitudes_levees),
        ("Bibliographie", _bibliography(report.ranked_sources)),
    )
    for title, body in section_map:
        document.add_heading(title, level=1)
        for paragraph in body.split("\n"):
            if paragraph.strip():
                document.add_paragraph(paragraph)
    document.save(path)
    return path
