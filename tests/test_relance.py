import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from src import graph
from src.models import DateClaim, EvidenceClaim, ProjectProfile, Source
from src.search.broaden import MAX_QUERIES, broader_queries, new_sources, relevant_sources
from src.search.providers import SearchError, SearchResult


def claims(*texts: str) -> list[EvidenceClaim]:
    return [EvidenceClaim(text=text, origin="consultant") for text in texts]


PROFILE = ProjectProfile(
    dossier_id="d-test",
    date_debut=DateClaim(value=date(2025, 3, 3), origin="consultant"),
    verrous=claims("Le bruit masque le signal utile."),
    mots_cles_fr=claims("fissures", "éclairage"),
    mots_cles_en=claims("crack detection", "lighting"),
)


def source(title: str, abstract: str | None = None, **fields) -> Source:
    return Source(source_id="S1", provider="fake", title=title, abstract=abstract, **fields)


class Provider:
    """Base fictive : `answer` donne les titres trouvés pour une requête."""

    name = "fake"

    def __init__(self, answer) -> None:
        self.answer = answer
        self.queries: list[str] = []

    def search(self, query: str, limit: int = 10) -> list[SearchResult]:
        self.queries.append(query)
        return [
            SearchResult(self.name, title, None, (), 2020, None, None) for title in self.answer(query)
        ]


class BroadenTest(unittest.TestCase):
    def test_relevant_means_two_distinct_keywords_whatever_accents_and_plurals(self) -> None:
        sources = [
            source("Fissure et eclairages"),
            source("Crack detection", "Effect of lighting."),
            source("Fissures, fissures"),
            source("Highlighting crack detection"),
        ]
        self.assertEqual(relevant_sources(PROFILE, sources), sources[:2])

    def test_a_single_keyword_is_enough_when_the_profile_has_only_one(self) -> None:
        profile = PROFILE.model_copy(update={"mots_cles_fr": claims("images"), "mots_cles_en": claims("image")})
        self.assertEqual(len(relevant_sources(profile, [source("Image")])), 1)
        empty = PROFILE.model_copy(update={"mots_cles_fr": [], "mots_cles_en": []})
        self.assertEqual(relevant_sources(empty, [source("Image")]), [])

    def test_first_broadening_uses_short_keyword_queries(self) -> None:
        queries = broader_queries(PROFILE, [], 1)
        self.assertEqual([q.query for q in queries], ["crack detection lighting", "fissures éclairage"])
        self.assertEqual([q.language for q in queries], ["en", "fr"])

    def test_second_broadening_combines_keywords_with_terms_of_relevant_sources(self) -> None:
        relevant = [
            source("Crack detection with thermography", "Lighting and thermography."),
            source("Thermography for crack detection under lighting"),
        ]
        queries = [q.query for q in broader_queries(PROFILE, relevant, 2)]
        self.assertEqual(queries, ["crack detection thermography"])

    def test_second_broadening_without_relevant_source_uses_each_keyword_alone(self) -> None:
        self.assertEqual(
            [q.query for q in broader_queries(PROFILE, [], 2)],
            ["fissures", "éclairage", "crack detection", "lighting"],
        )

    def test_queries_are_limited(self) -> None:
        profile = PROFILE.model_copy(update={"mots_cles_fr": claims(*(f"mot{i}" for i in range(30)))})
        self.assertEqual(len(broader_queries(profile, [], 1)), MAX_QUERIES)

    def test_new_sources_follow_the_collection_duplicate_rules(self) -> None:
        known = [source("Titre A", doi="10.1234/a"), source("Titre B"), source("Brevet", patent_number="EP1")]
        fresh = [source("Titre A", doi="10.1234/z"), source("Brevet", patent_number="EP2"), source("Titre C")]
        duplicates = [
            source("Autre titre", doi="10.1234/A"),
            source("TITRE A."),
            source("Titre B", doi="10.1234/b"),
            source("Brevet", patent_number="EP1"),
        ]
        self.assertEqual(new_sources(known, [*duplicates, *fresh]), fresh)


class LoopTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.database = Path(self.tmp.name) / "base.sqlite"

    def run_search(self, provider: Provider, reopen: bool = False) -> graph.SearchReview:
        with (
            patch("src.graph._research_providers", return_value=[provider]),
            patch("src.graph.RuleBasedProfileExtractor") as extractor,
        ):
            extractor.return_value.extract.return_value = PROFILE
            if reopen:
                graph.reopen_profile(self.database, "d-test")
            else:
                graph.analyze(self.database, "d-test", [])
            graph.validate_profile(self.database, "d-test", PROFILE)
        return graph.read_search_results(self.database, "d-test")

    def test_enough_sources_means_no_broadening(self) -> None:
        review = self.run_search(Provider(lambda _: [f"Crack detection lighting {i}" for i in range(10)]))
        self.assertEqual(review.relevant_counts, [10])
        self.assertFalse(review.too_few)

    def test_broadening_adds_sources_and_stops_once_the_threshold_is_reached(self) -> None:
        def answer(query: str) -> list[str]:
            size = 12 if query == "crack detection lighting" else 3
            return [f"Crack detection lighting {i}" for i in range(size)]

        review = self.run_search(Provider(answer))
        self.assertTrue(review.complete)
        self.assertEqual(review.relevant_counts, [3, 12])
        self.assertFalse(review.too_few)
        self.assertEqual(len({item.source_id for item in review.sources}), 12)
        self.assertEqual(len({item.title for item in review.sources}), 12)

    def test_broadening_is_limited_to_two(self) -> None:
        provider = Provider(lambda _: [])
        review = self.run_search(provider)
        self.assertTrue(review.complete)
        self.assertEqual(review.relevant_counts, [0, 0, 0])
        self.assertTrue(review.too_few)
        self.assertEqual(provider.queries[-4:], ["fissures", "éclairage", "crack detection", "lighting"])

    def test_failed_broadening_keeps_the_first_results_and_stops(self) -> None:
        def answer(query: str) -> list[str]:
            if query == "crack detection lighting" or query == "fissures éclairage":
                raise SearchError("base en panne")
            return ["Crack detection lighting"]

        review = self.run_search(Provider(answer))
        self.assertEqual(review.relevant_counts, [1, 1])
        self.assertEqual(len(review.sources), 1)
        self.assertTrue(any("base en panne" in error for error in review.errors))

    def test_reopened_profile_is_searched_again_from_scratch(self) -> None:
        self.run_search(Provider(lambda _: ["Crack detection lighting"]))
        review = self.run_search(Provider(lambda _: ["Crack detection lighting"]), reopen=True)
        self.assertEqual(review.relevant_counts, [1, 1, 1])
        self.assertEqual([item.source_id for item in review.sources], ["S1"])


if __name__ == "__main__":
    unittest.main()
