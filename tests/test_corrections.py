import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from src import graph
from src.app import dossiers
from src.models import EvidenceClaim, ProjectProfile, Source
from src.training import export_corrections
from src.training.export_corrections import correction_pairs

PROFILE = ProjectProfile(dossier_id="d1", verrous=[EvidenceClaim(text="Fissures", origin="consultant")])


def source(name: str, source_id: str | None = None) -> Source:
    return Source(source_id=source_id or name, provider="x", title=f"Titre {name}", abstract="Résumé.")


def text(name: str) -> str:
    return f"Titre {name} Résumé."


def corrections(*items: tuple[str, str]) -> list[dict]:
    return [{"source": source(name), "action": action} for name, action in items]


class RecordTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dossier_id = dossiers.create_dossier(self.root, "Client Fictif")

    def test_correction_is_kept_with_its_dossier_source_action_and_date(self) -> None:
        other = dossiers.create_dossier(self.root, "Autre Fictif")
        dossiers.record_correction(self.root, self.dossier_id, source("A"), "retrait")
        dossiers.record_correction(self.root, self.dossier_id, source("B"), "ajout")
        found = dossiers.list_corrections(self.root, self.dossier_id)
        self.assertEqual([(c["source"], c["action"]) for c in found], [(source("A"), "retrait"), (source("B"), "ajout")])
        self.assertIsNotNone(datetime.fromisoformat(found[0]["faite_le"]).tzinfo)
        self.assertEqual(dossiers.list_corrections(self.root, other), [])
        with self.assertRaises(sqlite3.IntegrityError):
            dossiers.record_correction(self.root, "inconnu", source("A"), "retrait")

    def test_export_writes_training_lines(self) -> None:
        with dossiers._database(self.root) as db:
            db.execute("UPDATE dossiers SET envoye_le = cree_le")
        dossiers.record_correction(self.root, self.dossier_id, source("A"), "retrait")
        search = graph.SearchReview(True, [], [], [], [], False, [(source("A"), None), (source("B"), None)], [], "bm25")
        out = self.root / "export" / "corrections.jsonl"
        with (
            patch("sys.argv", ["export", "--dossiers", str(self.root), "--out", str(out)]),
            patch.object(graph, "read_profile", return_value=graph.ProfileReview(PROFILE, True)),
            patch.object(graph, "read_search_results", return_value=search),
            redirect_stdout(io.StringIO()),
        ):
            export_corrections.main()
        lines = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(lines, [{"query": "Fissures", "positive": text("B"), "negatives": [text("A")]}])


class PairsTest(unittest.TestCase):
    def pairs(self, *items: tuple[str, str], ranked: str = "", others: str = "") -> list[tuple[str, list[str]]]:
        found = correction_pairs(PROFILE, corrections(*items), [*map(source, ranked)], [*map(source, others)])
        return [(pair["positive"], pair["negatives"]) for pair in found]

    def test_added_sources_are_opposed_to_withdrawn_ones(self) -> None:
        self.assertEqual(
            self.pairs(("A", "ajout"), ("B", "ajout"), ("C", "retrait"), ranked="CD", others="E"),
            [(text("B"), [text("C")]), (text("A"), [text("C")])],
        )

    def test_every_withdrawal_is_used_with_the_best_kept_sources(self) -> None:
        pairs = self.pairs(*((name, "retrait") for name in "ABCDE"), ranked="AXYZ")
        self.assertEqual([positive for positive, _ in pairs], [text("X"), text("Y")])
        self.assertEqual(sorted(item for _, items in pairs for item in items), [text(name) for name in "ABCDE"])

    def test_additions_alone_use_sources_left_out_of_the_ranking(self) -> None:
        self.assertEqual(self.pairs(("A", "ajout"), ranked="AB", others="CA"), [(text("A"), [text("C")])])

    def test_last_decision_wins_even_if_the_source_was_renumbered(self) -> None:
        history = [*corrections(("A", "retrait")), {"source": source("A", "S9"), "action": "ajout"}]
        found = list(correction_pairs(PROFILE, history, [], [source("C")]))
        self.assertEqual([(p["positive"], p["negatives"]) for p in found], [(text("A"), [text("C")])])

    def test_nothing_to_oppose_gives_no_pair(self) -> None:
        self.assertEqual(self.pairs(ranked="AB", others="C"), [])
        self.assertEqual(self.pairs(("A", "retrait"), ranked="A"), [])
        self.assertEqual(self.pairs(("A", "ajout"), ranked="AB"), [])


if __name__ == "__main__":
    unittest.main()
