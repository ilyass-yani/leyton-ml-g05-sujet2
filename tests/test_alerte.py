import hashlib
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

from src.verification import alerte, pairs
from src.verification.measure import Scored, alerts, best_threshold, f1
from src.verification.pairs import Pair

PASSAGE = "La normalisation locale réduit les faux rejets. Son effet sur les fissures reste à mesurer."
ORIGINAL = "La normalisation locale réduit les faux rejets."


class CheckTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.model_dir = Path(self.tmp.name)
        for patcher in (
            patch.object(alerte, "MODEL_DIR", self.model_dir),
            patch.object(alerte, "Tokenizer"),
            patch.object(alerte.onnxruntime, "InferenceSession"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(alerte._load.cache_clear)
        alerte._load.cache_clear()

    def install(self, logits: list[float], tokens: int = 5, threshold: object = 0.4) -> None:
        for name in ("model.onnx", "tokenizer.json"):
            (self.model_dir / name).touch()
        (self.model_dir / "seuil.json").write_text(json.dumps({"seuil": threshold}), encoding="utf-8")
        alerte.Tokenizer.from_file.return_value.encode.return_value = Mock(ids=[1] * tokens)
        alerte.onnxruntime.InferenceSession.return_value.run.return_value = [np.array([logits])]

    def check(self, sentence: str = "La normalisation augmente les faux rejets.") -> str:
        return alerte.check(PASSAGE, ORIGINAL, sentence)

    def test_score_under_the_threshold_raises_an_alert(self) -> None:
        # Probabilités de soutien : 0,33 puis 0,50, pour un seuil de 0,40.
        for logits, status in (([0.0, 0.0, 0.0], "alerte"), ([0.7, 0.0, 0.0], "sans_alerte")):
            with self.subTest(status):
                alerte._load.cache_clear()
                self.install(logits)
                self.assertEqual(self.check(), status)

    def test_passage_is_the_premise_and_the_sentence_the_hypothesis(self) -> None:
        self.install([3.0, 0.0, 0.0])
        self.check("Phrase reformulée.")
        alerte.Tokenizer.from_file.return_value.encode.assert_called_once_with(PASSAGE, "Phrase reformulée.")

    def test_unchanged_sentence_needs_no_model(self) -> None:
        self.assertEqual(self.check(f"  {ORIGINAL.replace(' ', chr(10))} "), "identique")
        alerte.onnxruntime.InferenceSession.assert_not_called()

    def test_a_piece_of_the_passage_is_not_treated_as_unchanged(self) -> None:
        # « Son effet […] reste à mesurer » : couper la fin d'une phrase peut en changer le sens.
        self.install([0.0, 5.0, 0.0])
        self.assertEqual(self.check("Son effet sur les fissures"), "alerte")

    def test_missing_file_is_never_reported_as_no_alert(self) -> None:
        for name in ("model.onnx", "tokenizer.json", "seuil.json"):
            with self.subTest(name):
                self.install([5.0, 0.0, 0.0])
                (self.model_dir / name).unlink()
                with self.assertLogs(alerte.LOGGER, "WARNING"):
                    self.assertEqual(self.check(), "non_faite")

    def test_unusable_model_or_text_is_never_reported_as_no_alert(self) -> None:
        nan = float("nan")
        for case in (
            {"logits": [nan, nan, nan]},
            {"logits": [5.0]},
            {"logits": [5.0, 0.0, 0.0], "tokens": alerte.MAX_TOKENS + 1},
            {"logits": [5.0, 0.0, 0.0], "threshold": 0},
            {"logits": [5.0, 0.0, 0.0], "threshold": nan},
            {"logits": [5.0, 0.0, 0.0], "threshold": "0,4"},
        ):
            with self.subTest(case):
                alerte._load.cache_clear()
                self.install(**case)
                with self.assertLogs(alerte.LOGGER, "WARNING"):
                    self.assertEqual(self.check(), "non_faite")

    def test_log_never_contains_the_text_of_the_client(self) -> None:
        self.install([5.0, 0.0, 0.0])
        alerte.onnxruntime.InferenceSession.return_value.run.side_effect = RuntimeError(PASSAGE)
        with self.assertLogs(alerte.LOGGER, "WARNING") as logs:
            self.assertEqual(self.check(), "non_faite")
        self.assertNotIn("normalisation", "".join(logs.output))

    def test_model_installed_later_is_used_without_restarting(self) -> None:
        with self.assertLogs(alerte.LOGGER, "WARNING"):
            self.assertEqual(self.check(), "non_faite")
        self.install([5.0, 0.0, 0.0])
        self.assertEqual(self.check(), "sans_alerte")


class MeasureTest(unittest.TestCase):
    def scored(self, *items: tuple[bool, float]) -> list[Scored]:
        return [Scored(Pair("p", "s", "SUPPORT" if ok else "NOINFO", "g"), score) for ok, score in items]

    def test_precision_counts_alerts_and_recall_counts_unsupported_sentences(self) -> None:
        scored = self.scored((False, 0.1), (True, 0.2), (False, 0.3), (False, 0.8), (True, 0.9))
        right, found = alerts(scored, 0.5)
        self.assertEqual((sum(right), len(right)), (2, 3))
        self.assertEqual((sum(found), len(found)), (2, 3))
        self.assertAlmostEqual(f1(scored, 0.5), 2 / 3)

    def test_score_equal_to_the_threshold_is_not_an_alert(self) -> None:
        self.assertEqual(alerts(self.scored((False, 0.5)), 0.5), ([], [False]))

    def test_threshold_separates_both_sets_when_it_can(self) -> None:
        first = self.scored((False, 0.1), (True, 0.6))
        second = self.scored((False, 0.4), (True, 0.9))
        self.assertAlmostEqual(best_threshold([first, second]), 0.5)

    def test_small_set_weighs_as_much_as_the_large_one(self) -> None:
        large = self.scored(*[(False, 0.1)] * 50, *[(True, 0.3)] * 50)
        small = self.scored((False, 0.5), (False, 0.6), (True, 0.8))
        # À 0,2 le grand jeu est parfait et le petit rate tout ; à 0,7 le petit est parfait.
        self.assertAlmostEqual(best_threshold([large, small]), 0.7)


def claim(number: int, docs: list[int], text: str, label: str | None = None) -> dict:
    evidence = {str(docs[0]): [{"sentences": [1], "label": label}]} if label else {}
    return {"id": number, "claim": text, "cited_doc_ids": docs, "evidence": evidence}


class PairsTest(unittest.TestCase):
    def archive(self, train: list[dict], held_out: list[dict], docs: range) -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "data.tar.gz"
        corpus = [{"doc_id": n, "abstract": [f"Contexte {n}. ", f"Preuve {n}.", f"Suite {n}."]} for n in docs]
        with tarfile.open(path, "w:gz") as tar:
            for name, rows in (("corpus", corpus), ("claims_train", train), ("claims_dev", held_out)):
                data = "\n".join(map(json.dumps, rows)).encode()
                info = tarfile.TarInfo(f"data/{name}.jsonl")
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
        return path

    def test_no_abstract_or_claim_is_shared_between_the_sets(self) -> None:
        train = [claim(n, [n, n + 1], f"Affirmation {n}", "SUPPORT") for n in range(60)]
        held_out = [claim(100, [10], "Autre"), claim(101, [70], "Affirmation 40")]
        found = pairs.scifact(self.archive(train, held_out, range(71)))
        groups = {name: {pair.group for pair in items} for name, items in found.items()}
        for first, second in (("train", "dev"), ("train", "test"), ("dev", "test")):
            self.assertFalse(groups[first] & groups[second])
        self.assertTrue(all(groups.values()))
        self.assertNotIn("Affirmation 40", {pair.sentence for pair in found["train"] + found["dev"]})
        self.assertEqual(len(found["test"]), 2)

    def test_label_comes_from_the_evidence_and_training_also_sees_short_passages(self) -> None:
        train = [claim(n, [n], f"Affirmation {n}", "CONTRADICT" if n % 2 else None) for n in range(20)]
        found = pairs.scifact(self.archive(train, [claim(100, [20], "Autre", "SUPPORT")], range(21)))
        short = {pair.group: pair for pair in found["train"] if len(pair.passage.split(". ")) < 3}
        for pair in found["train"] + found["dev"]:
            self.assertEqual(pair.label, "CONTRADICT" if int(pair.group) % 2 else "NOINFO")
        contradicted = next(pair for group, pair in short.items() if int(group) % 2)
        self.assertEqual(contradicted.passage, f"Preuve {contradicted.group}.")
        self.assertEqual(len(found["train"]), 2 * len(short))
        self.assertEqual(found["test"], [Pair("Contexte 20. Preuve 20. Suite 20.", "Autre", "SUPPORT", "20")])

    def test_unexpected_version_of_scifact_is_refused(self) -> None:
        path = self.archive([], [], range(0))
        with self.assertRaisesRegex(ValueError, "version attendue"):
            pairs.download(path)
        with patch.object(pairs, "SHA256", hashlib.sha256(path.read_bytes()).hexdigest()):
            self.assertEqual(pairs.download(path), path)

    def test_french_set_is_balanced_and_split_by_passage(self) -> None:
        rows = [json.loads(line) for line in pairs.FRENCH.read_text(encoding="utf-8").splitlines()]
        by_passage: dict[str, list[dict]] = {}
        for row in rows:
            by_passage.setdefault(row["passage"], []).append(row)
            self.assertNotIn(row["phrase"], row["passage"])
        for items in by_passage.values():
            self.assertEqual(sorted(row["soutenue"] for row in items), [False, False, True, True])
            self.assertEqual(len({row["jeu"] for row in items}), 1)
        self.assertEqual((len(pairs.french("dev")), len(pairs.french("test"))), (32, 48))
        self.assertEqual(len({row["id"] for row in rows}), len(rows))


if __name__ == "__main__":
    unittest.main()
