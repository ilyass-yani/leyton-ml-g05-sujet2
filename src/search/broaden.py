"""Relance d'une recherche trop pauvre : quand élargir, et avec quelles requêtes (US-09)."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from itertools import chain, zip_longest

from src.ingestion.profile import _GENERIC_WORDS, _STOPWORDS
from src.models import ProjectProfile, Source

from .queries import SearchQuery, _normalize
from .rerank import tokenize

# Choix de départ validés le 25/12/2026, pas des mesures.
MIN_RELEVANT_SOURCES = 10
MAX_BROADENINGS = 2
# Les appels à arXiv sont espacés de 3 secondes : chaque requête compte.
MAX_QUERIES = 8

_ENGLISH_STOPWORDS = frozenset(
    """about after also among based been being between both could different during each from have however into more
    most other over paper proposed results show shown shows some study such than that their them then there these they
    this those through under used using various very were when where which while will with within without""".split()
)


def _fold(text: str) -> str:
    """Sans accent ni majuscule, et sans « s » final : « Fissures » et « fissure » se valent."""
    return re.sub(r"s\b", "", _normalize(text))


def _text(source: Source) -> str:
    return f"{source.title} {source.abstract or ''}"


def _keywords(profile: ProjectProfile) -> dict[str, str]:
    """Forme comparable -> mot-clé tel que validé ; le même mot en français et en anglais compte une fois."""
    keywords: dict[str, str] = {}
    for claim in (*profile.mots_cles_fr, *profile.mots_cles_en):
        keywords.setdefault(_fold(claim.text), claim.text)
    keywords.pop("", None)
    return keywords


def _found(source: Source, keywords: dict[str, str]) -> list[str]:
    text = f" {_fold(_text(source))} "
    return [keyword for folded, keyword in keywords.items() if f" {folded} " in text]


def relevant_sources(profile: ProjectProfile, sources: Sequence[Source]) -> list[Source]:
    """Sources dont le titre ou le résumé contient au moins deux mots-clés du profil."""
    # shortcut: présence de mots-clés, à remplacer par le score du reranker quand un seuil sera calé sur le dossier pilote.
    keywords = _keywords(profile)
    needed = min(2, len(keywords))
    return [source for source in sources if needed and len(_found(source, keywords)) >= needed]


def _keyword_pairs(profile: ProjectProfile) -> list[str]:
    by_language = []
    for claims in (profile.mots_cles_en, profile.mots_cles_fr):
        words = [claim.text for claim in claims]
        by_language.append([" ".join(pair) for pair in zip(words, words[1:])] or words)
    return [query for query in chain(*zip_longest(*by_language)) if query]


def _terms_from_results(profile: ProjectProfile, relevant: Sequence[Source]) -> list[str]:
    """Mot-clé du projet + terme fréquent des sources pertinentes qui contiennent ce mot-clé."""
    keywords = _keywords(profile)
    ignored = _STOPWORDS | _GENERIC_WORDS | _ENGLISH_STOPWORDS
    keyword_words = {word for folded in keywords for word in folded.split()}
    pairs: Counter[tuple[str, str]] = Counter()
    for source in relevant:
        terms = [
            term
            for term in dict.fromkeys(tokenize(_text(source)))
            if len(term) >= 4 and not term.isdigit() and term not in ignored and _fold(term) not in keyword_words
        ]
        pairs.update((keyword, term) for keyword in _found(source, keywords) for term in terms)
    queries: dict[str, str] = {}
    for (keyword, term), _ in pairs.most_common():
        queries.setdefault(_fold(term), f"{keyword} {term}")
    return list(queries.values())


def broader_queries(profile: ProjectProfile, relevant: Sequence[Source], attempt: int) -> list[SearchQuery]:
    """Relance 1 : paires de mots-clés. Relance 2 : termes des résultats, ou à défaut chaque mot-clé seul."""
    if attempt == 1:
        texts, kind = _keyword_pairs(profile), "relance_mots_cles"
    else:
        texts, kind = _terms_from_results(profile, relevant), "relance_resultats"
        if not texts:
            texts, kind = list(_keywords(profile).values()), "relance_mot_cle_seul"
    english = tuple(f"{claim.text} " for claim in profile.mots_cles_en)
    return [
        SearchQuery(
            query_id=f"{profile.dossier_id}-r{attempt}q{index:02d}",
            dossier_id=profile.dossier_id,
            query=text,
            language="en" if f"{text} ".startswith(english) else "fr",
            lock_id=f"{profile.dossier_id}-profil",
            reformulation_type=kind,
        )
        for index, text in enumerate(dict.fromkeys(texts[:MAX_QUERIES]), start=1)
    ]


def new_sources(known: Sequence[Source], found: Sequence[Source]) -> list[Source]:
    """Sources pas encore retenues ; mêmes règles que la collecte (brevet, DOI, puis titre)."""
    patents = {source.patent_number for source in known if source.patent_number}
    dois = {source.doi for source in known if source.doi}
    titles = {_normalize(source.title): source.doi for source in known if not source.patent_number}

    def is_known(source: Source) -> bool:
        if source.patent_number:
            return source.patent_number in patents
        if source.doi in dois:
            return True
        title = _normalize(source.title)
        # Deux DOI différents restent deux publications, même sous le même titre.
        return bool(title) and title in titles and not (source.doi and titles[title])

    return [source for source in found if not is_known(source)]
