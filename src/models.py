"""Contrats de données partagés par toute l'application (EN-10).

Un élément introuvable vaut None (ou une liste vide), jamais une chaîne vide.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Passage(StrictModel):
    """Extrait d'un document client ou d'une source, avec sa position dans le texte d'origine."""

    passage_id: str = Field(min_length=1)
    origin: Literal["document", "source"]
    # IngestedDocument.doc_id ou Source.source_id, selon `origin`.
    source_id: str = Field(min_length=1)
    # Origine affichée au consultant : la page pour un PDF, le titre de section pour un Word.
    page: int | None = Field(default=None, ge=1)
    section: str | None = Field(default=None, min_length=1)
    offset: int = Field(ge=0)
    text: str = Field(min_length=1)

    @property
    def end(self) -> int:
        return self.offset + len(self.text)


class PassageRef(StrictModel):
    """Renvoi vers un passage d'un document client."""

    passage_id: str = Field(min_length=1)
    doc_id: str = Field(min_length=1)
    page: int | None = Field(default=None, ge=1)
    section: str | None = Field(default=None, min_length=1)
    offset: int = Field(ge=0)


class IngestedDocument(StrictModel):
    doc_id: str = Field(min_length=1)
    path: str = Field(min_length=1)
    format: str = Field(min_length=1)
    page_count: int = Field(ge=1)
    empty_pages: list[int] = Field(default_factory=list)
    text: str
    passages: list[Passage]


class IngestionResult(StrictModel):
    dossier_id: str = Field(min_length=1)
    documents: list[IngestedDocument]


class _Claim(StrictModel):
    """Élément du profil : trouvé dans un document client, traduit d'un mot du document, ou saisi par le consultant."""

    # « traduction » : mot-clé anglais proposé par un LLM (US-04) ; son passage est celui du mot français.
    origin: Literal["document", "traduction", "consultant"] = "document"
    evidence: list[PassageRef] = Field(default_factory=list)

    @model_validator(mode="after")
    def _document_needs_evidence(self) -> _Claim:
        if self.origin != "consultant" and not self.evidence:
            raise ValueError("un élément tiré d'un document doit indiquer son passage d'origine")
        return self


class EvidenceClaim(_Claim):
    text: str = Field(min_length=1)


class DateClaim(_Claim):
    value: date


class ProjectProfile(StrictModel):
    dossier_id: str = Field(min_length=1)
    objective: EvidenceClaim | None = None
    date_debut: DateClaim | None = None
    etat_initial_technique: EvidenceClaim | None = None
    verrous: list[EvidenceClaim] = Field(default_factory=list)
    incertitudes: list[EvidenceClaim] = Field(default_factory=list)
    hypotheses_testees: list[EvidenceClaim] = Field(default_factory=list)
    hypotheses_proposees: list[EvidenceClaim] = Field(default_factory=list)
    resultats_essais: list[EvidenceClaim] = Field(default_factory=list)
    mots_cles_fr: list[EvidenceClaim] = Field(default_factory=list)
    mots_cles_en: list[EvidenceClaim] = Field(default_factory=list)
    extraction_method: str = "rules-v1"
    # Ce que le consultant doit savoir de l'extraction : LLM en panne, propositions écartées (US-04).
    extraction_warning: str | None = Field(default=None, min_length=1)


class Source(StrictModel):
    """Publication ou brevet, sous la même forme quelle que soit la base d'origine."""

    source_id: str = Field(min_length=1)
    provider: str = Field(min_length=1)
    title: str = Field(min_length=1)
    authors: list[str] = Field(default_factory=list)
    # AAAA, AAAA-MM ou AAAA-MM-JJ : seulement ce que la base donne, jamais complété.
    published: str | None = Field(
        default=None,
        pattern=r"^\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?)?$",
    )
    abstract: str | None = Field(default=None, min_length=1)
    # Sans « https://doi.org/ » et en minuscules : deux bases donnent ainsi le même DOI.
    doi: Annotated[str, StringConstraints(to_lower=True, pattern=r"^10\.\d{4,9}/\S+$")] | None = None
    crossref_status: Literal["non_verifie", "verifie", "inconnu", "incoherent"] = "non_verifie"
    patent_number: str | None = Field(default=None, min_length=1)
    # Pour un brevet : le lien Espacenet.
    url: str | None = Field(default=None, min_length=1)


class RankedSource(StrictModel):
    """Source retenue par le classement (US-10), avec la phrase qui justifie sa place."""

    source_id: str = Field(min_length=1)
    # Comparable seulement dans un même classement : BM25 n'a pas de maximum, le reranker va de 0 à 1.
    score: float
    passage: Passage


class ReportSentence(StrictModel):
    """Phrase du rapport généré : elle ne peut pas exister sans sa source et son passage."""

    text: str = Field(min_length=1)
    # Les mêmes que ceux du Passage cité, qui dit s'il vient d'un document client ou d'une source.
    source_id: str = Field(min_length=1)
    passage_id: str = Field(min_length=1)


class ConsultantText(StrictModel):
    """Texte du rapport écrit par le consultant (US-18), jamais présenté comme un extrait."""

    text: str = Field(min_length=1)
    # Phrase extraite que ce texte remplace ; None s'il remplit une case vide.
    original: ReportSentence | None = None


class GeneratedText(StrictModel):
    """Reformulation d'un extrait par un LLM (US-21), jamais présentée comme une citation."""

    text: str = Field(min_length=1)
    original: ReportSentence
    # Nom du modèle, affiché au consultant.
    model: str = Field(min_length=1)


Step = Literal["depose", "analyse", "sources_trouvees", "rapport_pret", "valide"]


class DossierState(TypedDict, total=False):
    """État LangGraph d'un dossier ; `thread_id` = identifiant du dossier."""

    dossier_id: str
    step: Step
    profile: ProjectProfile
    passages: list[Passage]
    # Les plus proches du verrou en tête une fois le classement fait.
    sources: list[Source]
    # Les premières de `sources`, avec score et passage.
    ranking: list[RankedSource]
    ranking_method: str
    search_errors: list[str]
    source_warnings: list[str]
    # Sources pertinentes après la première recherche, puis après chaque relance (US-09).
    relevant_counts: list[int]
    # Rubrique de la trame -> phrases ; liste vide = « à compléter par le consultant ».
    report: dict[str, list[ReportSentence | ConsultantText | GeneratedText]]
    # Ce qui a créé cette version du rapport, affiché dans l'historique (US-19).
    report_change: str
