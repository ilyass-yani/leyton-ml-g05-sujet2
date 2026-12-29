"""Pause du graphe jusqu'à la validation du rapport (US-18)."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sample_files import pdf_bytes

from src import graph
from src.app import dossiers
from src.search.collection import CollectionResult

LOCK = "Le bruit masque le signal utile."
PDF = pdf_bytes([["Date de début : 03/03/2025"], ["# Verrous", LOCK]])


class ReportValidationTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.database = dossiers.database_path(self.root)
        search = patch("src.graph.collect_candidates", return_value=CollectionResult([], [], [], []))
        self.search = search.start()
        self.addCleanup(search.stop)
        self.dossier_id = dossiers.create_dossier(self.root, "Entreprise Fictive")
        self.assertIsNone(dossiers.save_document(self.root, self.dossier_id, "spec.pdf", PDF))
        self.assertEqual(dossiers.send_dossier(self.root, self.dossier_id), [])

    def validate_profile(self) -> None:
        profile = graph.read_profile(self.database, self.dossier_id).profile
        graph.validate_profile(self.database, self.dossier_id, profile)

    def report(self) -> graph.SearchReview:
        return graph.read_search_results(self.database, self.dossier_id)

    def next_steps(self) -> tuple[str, ...]:
        with graph._open(self.database) as compiled:
            return compiled.get_state(graph._config(self.dossier_id)).next

    def validation_date(self) -> str | None:
        return dossiers.get_dossier(self.root, self.dossier_id)["valide_le"]

    def test_graph_waits_until_the_report_is_validated(self) -> None:
        self.validate_profile()
        # Chaque lecture rouvre la base, comme après un redémarrage du serveur.
        self.assertEqual(self.next_steps(), ("valider_rapport",))
        waiting = self.report()
        self.assertTrue(waiting.complete)
        self.assertFalse(waiting.validated)
        self.assertIsNone(self.validation_date())

        searches = self.search.call_count
        self.assertTrue(dossiers.validate_report(self.root, self.dossier_id, waiting.version))
        self.assertEqual(self.next_steps(), ())
        validated = self.report()
        self.assertTrue(validated.complete)
        self.assertTrue(validated.validated)
        self.assertEqual(validated.draft, waiting.draft)
        self.assertIsNotNone(self.validation_date())
        self.assertEqual(self.search.call_count, searches)

    def test_nothing_is_validated_without_a_draft_or_with_an_old_page(self) -> None:
        self.assertFalse(dossiers.validate_report(self.root, self.dossier_id, self.report().version))
        self.assertFalse(graph.read_profile(self.database, self.dossier_id).validated)
        self.validate_profile()
        for version in ("", "ancienne"):
            with self.subTest(version):
                self.assertFalse(dossiers.validate_report(self.root, self.dossier_id, version))
        self.assertFalse(self.report().validated)
        self.assertIsNone(self.validation_date())

    def test_reopened_profile_asks_for_a_new_validation(self) -> None:
        self.validate_profile()
        old = self.report().version
        dossiers.validate_report(self.root, self.dossier_id, old)
        dossiers.reopen_profile(self.root, self.dossier_id)
        self.assertFalse(self.report().complete)
        self.assertFalse(self.report().validated)
        self.assertIsNone(self.validation_date())
        self.validate_profile()
        self.assertEqual(self.next_steps(), ("valider_rapport",))
        self.assertFalse(dossiers.validate_report(self.root, self.dossier_id, old))
        self.assertTrue(dossiers.validate_report(self.root, self.dossier_id, self.report().version))

    def test_dossier_searched_before_the_pause_can_be_validated(self) -> None:
        self.validate_profile()
        with graph._open(self.database) as compiled:
            compiled.update_state(graph._config(self.dossier_id), {"step": "rapport_pret"}, as_node="valider_rapport")
        self.assertEqual(self.next_steps(), ())
        self.assertTrue(self.report().complete)
        self.assertTrue(dossiers.validate_report(self.root, self.dossier_id, self.report().version))
        self.assertTrue(self.report().validated)


if __name__ == "__main__":
    unittest.main()
