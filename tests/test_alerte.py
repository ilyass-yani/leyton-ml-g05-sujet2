import hashlib
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.verification import pairs
from src.verification.pairs import Pair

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
