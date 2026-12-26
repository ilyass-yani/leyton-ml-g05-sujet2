import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from tokenizers import Tokenizer, models, pre_tokenizers

from src import graph
from src.models import DateClaim, EvidenceClaim, ProjectProfile, Source
from src.search import rerank
from src.search.providers import SearchResult


def claims(*texts: str) -> list[EvidenceClaim]:
    return [EvidenceClaim(text=text, origin="consultant") for text in texts]


PROFILE = ProjectProfile(
    dossier_id="d-test",
    date_debut=DateClaim(value=date(2025, 3, 3), origin="consultant"),
    verrous=claims("Détecter une fissure malgré le bruit."),
    mots_cles_fr=claims("fissure"),
    mots_cles_en=claims("crack"),
)


def source(source_id: str, title: str, abstract: str | None = None) -> Source:
    return Source(source_id=source_id, provider="fake", title=title, abstract=abstract)


def count_crack(_query: str, texts) -> list[float]:
    return [float(text.casefold().count("crack")) for text in texts]


class RankingTest(unittest.TestCase):
    def rank(self, *sources: Source, scorer=count_crack):
        return rerank.justify("q", rerank.order_sources("q", sources, scorer), scorer)

    def test_closest_source_first_and_ties_keep_the_input_order(self) -> None:
        ranked = self.rank(source("S1", "Weather"), source("S2", "Crack crack"), source("S3", "Soil"))
        self.assertEqual([item.source_id for item in ranked], ["S2", "S1", "S3"])
        self.assertEqual([item.score for item in ranked], [2, 0, 0])
        self.assertEqual(self.rank(), [])

    def test_passage_is_the_best_sentence_and_can_be_found_again_in_the_abstract(self) -> None:
        abstract = "We study old bridges, see Li et al. (2019). A crack is found by its echo. Costs are given at the end."
        (ranked,) = self.rank(source("S1", "Bridges", abstract))
        passage = ranked.passage
        self.assertEqual((passage.origin, passage.section), ("source", "résumé"))
        self.assertEqual(passage.text, "A crack is found by its echo.")
        self.assertEqual(abstract[passage.offset : passage.end], passage.text)

    def test_without_abstract_the_title_is_the_passage(self) -> None:
        (ranked,) = self.rank(source("S1", "Crack"))
        self.assertEqual((ranked.passage.section, ranked.passage.text), ("titre", "Crack"))

    def test_bm25_survives_texts_without_any_word(self) -> None:
        self.assertEqual(rerank.bm25_scores("fissure", ["…", "?"]), [0, 0])

    def test_reranker_input_is_frozen(self) -> None:
        self.assertEqual(
            rerank.ranking_query(PROFILE, "bge"), "Détecter une fissure malgré le bruit.\nfissure\ncrack"
        )
        self.assertEqual(rerank.source_text(source("S1", "Titre", "Résumé.")), "Titre Résumé.")

    def test_unknown_method_is_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "classement inconnu"):
            rerank.get_scorer("magique")


class CrossEncoderTest(unittest.TestCase):
    def test_long_query_leaves_room_for_the_source(self) -> None:
        class Session:
            def run(self, _outputs, inputs):
                seen.append(list(inputs["input_ids"][0]))
                return [[[0.0]]]

        seen: list[list[int]] = []
        with tempfile.TemporaryDirectory() as directory:
            tokenizer = Tokenizer(models.WordLevel({"[UNK]": 0, "q": 1, "d": 2}, unk_token="[UNK]"))
            tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
            tokenizer.save(str(Path(directory) / "tokenizer.json"))
            (Path(directory) / "model.onnx").touch()
            with patch("src.search.rerank.onnxruntime.InferenceSession", return_value=Session()):
                encoder = rerank.CrossEncoder(Path(directory))
            self.assertEqual(encoder("q " * 1000, ["d " * 1000, "d"]), [0.5, 0.5])
        self.assertEqual([(ids.count(1), ids.count(2)) for ids in seen], [(256, 256), (256, 1)])

    def test_missing_model_is_named(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(FileNotFoundError, "model.onnx, tokenizer.json"):
                rerank.CrossEncoder(Path(directory))


class GraphRankingTest(unittest.TestCase):
    def search(self, method: str, scorer=None) -> graph.SearchReview:
        class Provider:
            name = "fake"

            def search(self, _query: str, _limit: int = 10) -> list[SearchResult]:
                titles = [f"Fissure et crack, essai {i}" for i in range(24)] + ["Crack crack crack fissure"]
                return [SearchResult("fake", title, None, (), 2020, None, None) for title in titles]

        with (
            tempfile.TemporaryDirectory() as directory,
            patch("src.graph._research_providers", return_value=[Provider()]),
            patch("src.graph.RuleBasedProfileExtractor") as extractor,
            patch.dict(os.environ, {"RERANKER": method}),
            patch("src.search.rerank._cross_encoder", side_effect=scorer or FileNotFoundError("reranker absent")),
        ):
            extractor.return_value.extract.return_value = PROFILE
            database = Path(directory) / "base.sqlite"
            graph.analyze(database, "d-test", [])
            graph.validate_profile(database, "d-test", PROFILE)
            return graph.read_search_results(database, "d-test")

    def test_the_twenty_closest_are_kept_and_the_others_stay_visible(self) -> None:
        review = self.search("bge", scorer=lambda _: count_crack)
        self.assertTrue(review.complete)
        self.assertEqual(review.ranking_method, "bge")
        self.assertEqual(review.ranking[0][0].title, "Crack crack crack fissure")
        self.assertEqual((len(review.ranking), len(review.others)), (rerank.TOP_K, 5))
        self.assertEqual(review.errors, [])

    def test_missing_model_falls_back_to_bm25_and_says_so(self) -> None:
        with self.assertLogs("src.graph", "ERROR"):
            review = self.search("bge")
        self.assertEqual(review.ranking_method, "bm25")
        self.assertEqual(len(review.ranking), rerank.TOP_K)
        self.assertTrue(any("BM25 utilisé à la place" in error for error in review.errors))

    def test_bm25_is_the_default(self) -> None:
        self.assertEqual(self.search("").ranking_method, "bm25")


if __name__ == "__main__":
    unittest.main()
