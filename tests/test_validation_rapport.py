"""Pause du graphe jusqu'à la validation du rapport (US-18) et versions du rapport (US-19)."""

import tempfile
import unittest
from datetime import datetime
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
        self.assertIsNone(dossiers.analyze_dossier(self.root, self.dossier_id))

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

    def edit(self, target: str, text: str) -> None:
        self.assertTrue(dossiers.edit_report(self.root, self.dossier_id, self.report().version, target, text))

    def confirm(self) -> None:
        self.assertTrue(dossiers.validate_report(self.root, self.dossier_id, self.report().version))

    def restore(self, restored: str) -> bool:
        return dossiers.restore_version(self.root, self.dossier_id, self.report().version, restored)

    def versions(self) -> list[graph.ReportVersion]:
        return graph.list_versions(self.database, self.dossier_id)

    def test_each_correction_or_validation_creates_a_dated_version(self) -> None:
        self.assertEqual(self.versions(), [])
        self.validate_profile()
        self.edit("verrou-verrous-1", "Verrou corrigé.")
        self.edit("operation-heures", "120 heures.")
        self.edit("verrou-verrous-1", "Verrou corrigé.")  # rien ne change : pas de version
        self.confirm()
        self.edit("operation-heures-1", "")
        versions = self.versions()
        self.assertEqual(
            [(item.number, item.change, item.validated) for item in versions],
            [
                (5, "Phrase retirée", False),
                (4, "Rapport validé", True),
                (3, "Case complétée", False),
                (2, "Phrase modifiée", False),
                (1, "Brouillon généré", False),
            ],
        )
        self.assertEqual(versions[0].version, self.report().version)
        dates = [datetime.fromisoformat(item.created_at) for item in versions]
        self.assertEqual(dates, sorted(dates, reverse=True))
        self.assertIsNotNone(dates[0].tzinfo)

    def test_old_version_is_read_then_restored_without_erasing_anything(self) -> None:
        self.validate_profile()
        first = self.report()
        self.edit("verrou-verrous-1", "Verrou corrigé.")
        self.confirm()
        before = self.versions()
        self.assertEqual(graph.read_search_results(self.database, self.dossier_id, first.version).draft, first.draft)

        self.assertTrue(self.restore(first.version))
        restored = self.report()
        self.assertEqual(restored.draft, first.draft)
        # Une version restaurée est à valider, et l'historique précédent est intact.
        self.assertFalse(restored.validated)
        self.assertIsNone(self.validation_date())
        self.assertEqual(self.next_steps(), ("valider_rapport",))
        self.assertEqual(self.versions()[0].change, "Version 1 restaurée")
        self.assertEqual(self.versions()[1:], before)
        self.assertTrue(self.restore(before[0].version))
        self.assertFalse(self.report().validated)
        self.confirm()

    def test_version_from_before_a_reopened_profile_comes_back_with_its_profile(self) -> None:
        self.validate_profile()
        self.edit("verrou-verrous-1", "Verrou corrigé.")
        edited = self.report()
        profile = graph.read_profile(self.database, self.dossier_id)
        dossiers.reopen_profile(self.root, self.dossier_id)
        # Profil encore ouvert : la restauration annule la réouverture.
        self.assertTrue(self.restore(edited.version))
        self.assertEqual(self.report().draft, edited.draft)
        self.assertEqual(graph.read_profile(self.database, self.dossier_id), profile)
        self.confirm()

    def test_only_a_known_version_is_restored_from_an_up_to_date_page(self) -> None:
        self.validate_profile()
        first = self.report().version
        self.edit("verrou-verrous-1", "Verrou corrigé.")
        before = self.versions()
        self.assertFalse(self.restore("inconnue"))
        self.assertFalse(self.restore(before[0].version))
        self.assertFalse(dossiers.restore_version(self.root, self.dossier_id, first, first))
        self.assertFalse(dossiers.restore_version(self.root, self.dossier_id, "ancienne", first))
        self.assertEqual(self.versions(), before)

    def test_nothing_is_restored_during_a_search(self) -> None:
        self.validate_profile()
        first = self.report().version
        dossiers.reopen_profile(self.root, self.dossier_id)
        self.search.side_effect = RuntimeError("arrêt")
        with self.assertRaises(RuntimeError):
            self.validate_profile()
        self.assertFalse(self.restore(first))


if __name__ == "__main__":
    unittest.main()
