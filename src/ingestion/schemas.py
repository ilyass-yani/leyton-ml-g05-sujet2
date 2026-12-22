"""Validated data contracts for ingested text and project facts."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PassageRef(StrictModel):
    passage_id: str = Field(min_length=1)
    doc_id: str = Field(min_length=1)
    page: int | None = Field(default=None, ge=1)
    offset: int = Field(ge=0)


class Passage(StrictModel):
    passage_id: str = Field(min_length=1)
    doc_id: str = Field(min_length=1)
    page: int | None = Field(default=None, ge=1)
    offset: int = Field(ge=0)
    text: str = Field(min_length=1)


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


class EvidenceClaim(StrictModel):
    text: str = Field(min_length=1)
    evidence: list[PassageRef] = Field(min_length=1)


class ProjectProfile(StrictModel):
    dossier_id: str = Field(min_length=1)
    objective: EvidenceClaim | None = None
    etat_initial_technique: EvidenceClaim | None = None
    verrous: list[EvidenceClaim] = Field(default_factory=list)
    incertitudes: list[EvidenceClaim] = Field(default_factory=list)
    hypotheses_testees: list[EvidenceClaim] = Field(default_factory=list)
    hypotheses_proposees: list[EvidenceClaim] = Field(default_factory=list)
    resultats_essais: list[EvidenceClaim] = Field(default_factory=list)
    mots_cles_fr: list[EvidenceClaim] = Field(default_factory=list)
    mots_cles_en: list[EvidenceClaim] = Field(default_factory=list)
    extraction_method: str = "rules-v1"
