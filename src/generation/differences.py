"""Notions du client absentes des sources retenues : des points de différence possibles, jamais affirmés (US-13)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from src.models import Passage, ProjectProfile, Source
from src.search.broaden import _fold, _found

from .cir import DraftSentence


@dataclass(frozen=True)
class Notion:
    # La notion et son passage d'origine, sous la même forme qu'une phrase du brouillon (US-16).
    sentence: DraftSentence
    english: list[str]
    status: Literal["possible", "non_verifiable", "presente"]
    retained: int  # sources retenues qui la contiennent
    others: int  # sources trouvées mais non retenues qui la contiennent


def compare_notions(
    profile: ProjectProfile,
    passages: Sequence[Passage],
    retained: Sequence[Source],
    others: Sequence[Source],
    english: Mapping[str, Sequence[str]],
) -> list[Notion]:
    """Cherche chaque notion, et ses équivalents anglais, dans les titres et résumés des sources.

    `passages` : ceux des documents client. `english` : notion -> équivalents saisis par le consultant.
    """
    known = {(p.source_id, p.passage_id): p for p in passages}
    # Une notion saisie par le consultant n'a pas de passage : elle n'est pas proposée.
    claims = [claim for claim in profile.mots_cles_fr if claim.origin == "document"]
    # Sans lettre latine ni chiffre, un terme est vide une fois normalisé : il ne se compare pas.
    translations = [[term for term in english.get(claim.text, ()) if _fold(term)] for claim in claims]
    forms = [
        {_fold(term) for term in (claim.text, *terms)} - {""} for claim, terms in zip(claims, translations, strict=True)
    ]
    wanted = {form: form for group in forms for form in group}
    in_retained = [set(_found(source, wanted)) for source in retained]
    in_others = [set(_found(source, wanted)) for source in others]

    notions = []
    for number, (claim, terms, group) in enumerate(zip(claims, translations, forms, strict=True), start=1):
        reference = claim.evidence[0]
        passage = known.get((reference.doc_id, reference.passage_id))
        if passage and claim.text not in passage.text:
            passage = None
        count = sum(bool(group & found) for found in in_retained)
        notions.append(
            Notion(
                DraftSentence(f"notion-{number}", claim.text, reference.doc_id, reference.passage_id, passage),
                terms,
                # Un mot français ne se retrouve pas dans un résumé anglais : son absence seule ne dit rien.
                "presente" if count else "possible" if terms and retained else "non_verifiable",
                count,
                sum(bool(group & found) for found in in_others),
            )
        )
    return notions
