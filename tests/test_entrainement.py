import json
import unittest

from src.evaluation.compare import evaluate
from src.models import Source
from src.training.build_pairs import NEGATIVES, _is_dev, citation_queries, make_examples


def line(text: str, label: str, marker: str = "[1]") -> bytes:
    start = text.index(marker)
    row = {"text": text, "marker": marker, "marker_offsets": [[start, start + len(marker)]], "label": label}
    return json.dumps(row).encode()


class PairsTest(unittest.TestCase):
    def test_citing_sentence_is_isolated_and_cleaned(self) -> None:
        text = "First one [2]}. Crack detection under changing light was studied in many plants [1]}, [3]}. Last."
        self.assertEqual(
            citation_queries([line(text, "https://openalex.org/W1")], 5),
            [("Crack detection under changing light was studied in many plants.", ["W1"])],
        )

    def test_short_formula_and_repeated_paragraphs_are_skipped(self) -> None:
        good = "Crack detection under changing light was studied in many plants [1]}."
        lines = [
            line("See [1]}.", "W1"),
            line("The value of \\(x\\) under changing light was studied in many plants [1]}.", "W2"),
            line(good, "W3"),
            line(good, "W4"),
        ]
        self.assertEqual([ids for _, ids in citation_queries(lines, 5)], [["W3"]])

    def test_dev_articles_never_appear_in_training(self) -> None:
        sources = [
            Source(source_id=f"W{i}", provider="x", title=f"Crack w{i}", abstract="crack light") for i in range(60)
        ]
        queries = [(f"crack w{i}", [f"W{i}"]) for i in range(60)]
        examples = list(make_examples(queries, sources * 2, "x"))
        dev = [item for is_dev, item in examples if is_dev]
        train = [item for is_dev, item in examples if not is_dev]
        self.assertTrue(dev and train)
        for item in dev:
            ids = [source["source_id"] for source in item["sources"]]
            self.assertEqual(len(ids), len(set(ids)))
        dev_texts = {f"Crack w{i} crack light" for i in range(60) if _is_dev([f"W{i}"])}
        for item in train:
            texts = {item["positive"], *item["negatives"]}
            self.assertEqual(len(texts), NEGATIVES + 1)
            self.assertFalse(texts & dev_texts)


class CompareTest(unittest.TestCase):
    def test_missing_source_counts_as_missed_and_profile_gives_the_query(self) -> None:
        seen = []

        def scorer(query: str, texts) -> list[float]:
            seen.append(query)
            return [float("crack" in text) for text in texts]

        sources = [{"source_id": "S1", "provider": "x", "title": "soil"}, {"source_id": "S2", "provider": "x", "title": "crack"}]
        claim = [{"text": "Fissures", "origin": "consultant"}]
        dossiers = [
            {"id": "a", "query": "q", "sources": sources, "relevant": ["S2", "absent"]},
            {"id": "b", "profile": {"dossier_id": "b", "verrous": claim}, "sources": sources, "relevant": ["S2"]},
        ]
        results = evaluate(dossiers, "bge", scorer)
        self.assertEqual(results["recall"], [0.5, 1.0])
        self.assertEqual(results["ndcg"][1], 1.0)
        self.assertEqual(seen, ["q", "Fissures"])


if __name__ == "__main__":
    unittest.main()
