"""Schema-validated, source-linked project profile extraction via an LLM."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Protocol

from pydantic import ValidationError

from src.llm.client import ChatCompletion

from .schemas import IngestionResult, ProjectProfile

LOGGER = logging.getLogger(__name__)
PROMPT_PATH = Path(__file__).parents[1] / "prompts" / "project_profile_v1.txt"


class JSONCompletionClient(Protocol):
    def complete_json(
        self, system_prompt: str, user_prompt: str
    ) -> ChatCompletion:
        ...


class LLMProfileExtractor:
    def __init__(self, client: JSONCompletionClient) -> None:
        self.client = client
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0

    def extract(self, ingestion: IngestionResult) -> ProjectProfile:
        system_prompt = PROMPT_PATH.read_text(encoding="utf-8")
        passages = [
            passage.model_dump()
            for document in ingestion.documents
            for passage in document.passages
        ]
        known_passages = {passage["passage_id"]: passage for passage in passages}
        user_prompt = json.dumps(
            {"dossier_id": ingestion.dossier_id, "passages": passages},
            ensure_ascii=False,
        )
        validation_feedback = ""
        for attempt in range(2):
            completion = self.client.complete_json(
                system_prompt,
                user_prompt
                + (
                    "\n\nYour previous response failed validation. Correct it using "
                    f"this error: {validation_feedback}"
                    if validation_feedback
                    else ""
                ),
            )
            if not completion.cached:
                self.calls += 1
                self.input_tokens += completion.input_tokens
                self.output_tokens += completion.output_tokens
            try:
                profile = ProjectProfile.model_validate_json(completion.content)
                if profile.dossier_id != ingestion.dossier_id:
                    raise ValueError("profile dossier_id does not match input dossier")
                for claim in _claims(profile):
                    for reference in claim.evidence:
                        source = known_passages.get(reference.passage_id)
                        if source is None:
                            raise ValueError(
                                f"unknown evidence passage id: {reference.passage_id}"
                            )
                        if any(
                            getattr(reference, field) != source[field]
                            for field in ("doc_id", "page", "offset")
                        ):
                            raise ValueError(
                                f"evidence metadata does not match passage "
                                f"{reference.passage_id}"
                            )
                profile.extraction_method = "openai-compatible"
                return profile
            except (ValidationError, ValueError) as error:
                validation_feedback = str(error)
                LOGGER.warning(
                    "LLM profile response validation failed for %s (attempt %s/2): %s",
                    ingestion.dossier_id,
                    attempt + 1,
                    error,
                )
        raise ValueError(
            f"LLM profile extraction failed validation twice for {ingestion.dossier_id}"
        )


def _claims(profile: ProjectProfile):
    for field in (
        "verrous",
        "incertitudes",
        "hypotheses_testees",
        "hypotheses_proposees",
        "resultats_essais",
        "mots_cles_fr",
        "mots_cles_en",
    ):
        yield from getattr(profile, field)
    if profile.objective is not None:
        yield profile.objective
    if profile.etat_initial_technique is not None:
        yield profile.etat_initial_technique
