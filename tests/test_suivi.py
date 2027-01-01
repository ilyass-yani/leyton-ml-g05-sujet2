import html
import re
import tempfile
import threading
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sample_files import pdf_bytes

from src import graph
from src.app import dossiers
from src.app.main import app
from src.models import Source
from src.search.collection import Candidate, CollectionResult

PDF = pdf_bytes([["Date de début : 03/03/2025", "Verrou : le bruit."]])
FOUND = CollectionResult([], [Candidate("c1", Source(source_id="S1", provider="hal", title="Bruit", published="2020"))], [], [])
NOTHING = CollectionResult([], [], [], [])


class SuiviTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.previous_root = app.state.dossiers_root
        app.state.dossiers_root = self.root
        self.client = TestClient(app)
        self.dossier_id = dossiers.create_dossier(self.root, "Entreprise Fictive")
        dossiers.save_document(self.root, self.dossier_id, "spec.pdf", PDF)

    def tearDown(self) -> None:
        app.state.dossiers_root = self.previous_root
        self.tmp.cleanup()

    def send(self) -> str:
        """Envoie le dossier ; le client de test attend la fin de la tâche d'arrière-plan."""
        return html.unescape(self.client.post(f"/dossiers/{self.dossier_id}/envoi").text)

    def follow(self, page: str):
        """Rejoue la requête que HTMX lance toutes les 3 secondes."""
        return self.client.get(re.search(r'hx-get="(/dossiers/\w+/suivi\?vu=[\w-]+)"', page)[1])

    def steps(self, page: str) -> list[str]:
        return re.findall(r"<li[^>]*>\s*([^<]+ : (?:fait|aucune|à venir))\s*</li>", page)

    def search(self, *results) -> None:
        """Valide le profil : une collecte par résultat ; une exception coupe la recherche."""
        database = dossiers.database_path(self.root)
        profile = graph.read_profile(database, self.dossier_id).profile
        with patch("src.graph.collect_candidates", side_effect=results):
            graph.validate_profile(database, self.dossier_id, profile)

    def test_page_follows_the_report_until_its_validation(self) -> None:
        page = self.send()
        self.search(FOUND, NOTHING, NOTHING)
        page = self.follow(page).text
        self.assertEqual(self.steps(page)[2:], ["Sources trouvées : fait", "Rapport prêt : fait", "Validé : à venir"])
        self.assertIn("doit encore le relire", page)

        review = graph.read_search_results(dossiers.database_path(self.root), self.dossier_id)
        self.assertTrue(dossiers.validate_report(self.root, self.dossier_id, review.version))
        page = self.follow(page).text
        self.assertEqual(self.steps(page)[-1], "Validé : fait")
        self.assertEqual(self.follow(page).status_code, 204)

        # Le profil rouvert annule la validation : la page ne doit pas rester sur « Validé ».
        dossiers.reopen_profile(self.root, self.dossier_id)
        self.assertEqual(self.steps(self.follow(page).text)[1:3], ["Analysé : fait", "Sources trouvées : à venir"])

    def test_search_without_result_is_not_shown_as_sources_found(self) -> None:
        page = self.send()
        self.search(NOTHING, NOTHING, NOTHING)
        self.assertEqual(
            self.steps(self.follow(page).text)[2:], ["Sources trouvées : aucune", "Rapport prêt : fait", "Validé : à venir"]
        )

    def test_search_interrupted_while_broadening_is_not_finished(self) -> None:
        self.send()
        with self.assertRaises(RuntimeError):
            self.search(FOUND, RuntimeError("arrêt"))
        self.assertEqual(self.steps(self.client.get(f"/dossiers/{self.dossier_id}").text)[2], "Sources trouvées : à venir")

    def test_two_analyses_at_once_read_the_documents_only_once(self) -> None:
        with patch("src.app.dossiers.analyze_dossier"):
            self.send()
        reading, resume = threading.Event(), threading.Event()
        real_ingest = graph.ingest_file

        def slow_ingest(*args):
            reading.set()
            self.assertTrue(resume.wait(10))
            return real_ingest(*args)

        with patch("src.graph.ingest_file", side_effect=slow_ingest) as ingest:
            threads = [
                threading.Thread(target=dossiers.analyze_dossier, args=(self.root, self.dossier_id)) for _ in range(2)
            ]
            threads[0].start()
            self.assertTrue(reading.wait(10))
            threads[1].start()
            threads[1].join(0.5)  # sans verrou, il a le temps d'arriver à la lecture
            resume.set()
            for thread in threads:
                thread.join(10)
        self.assertEqual(ingest.call_count, 1)

    def test_page_follows_the_analysis_then_stays_quiet(self) -> None:
        with patch("src.app.dossiers.analyze_dossier"):
            page = self.send()
        self.assertEqual(
            self.steps(page),
            ["Déposé : fait", "Analysé : à venir", "Sources trouvées : à venir", "Rapport prêt : à venir", "Validé : à venir"],
        )
        self.assertIn("Analyse de vos documents en cours", page)
        # Rien de neuf : la page n'est pas touchée.
        self.assertEqual(self.follow(page).status_code, 204)

        dossiers.analyze_dossier(self.root, self.dossier_id)
        response = self.follow(page)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("<html", response.text)
        self.assertEqual(self.steps(response.text)[:3], ["Déposé : fait", "Analysé : fait", "Sources trouvées : à venir"])
        self.assertIn("Votre consultant prend la suite", response.text)
        self.assertEqual(self.follow(response.text).status_code, 204)

    def test_slow_or_interrupted_analysis_tells_the_client_to_come_back_later(self) -> None:
        with patch("src.app.dossiers.analyze_dossier"):
            page = self.send()
        consultant = f"/consultant/{self.dossier_id}"
        self.assertNotIn("<button", self.client.get(consultant).text)
        self.assertIn("Analyse en cours", self.client.get("/consultant").text)
        with patch("src.app.dossiers.ANALYSIS_DELAY", timedelta(0)):
            self.assertIn("revenir plus tard", self.follow(page).text)
            self.assertIn("Analyse en retard", self.client.get("/consultant").text)
            self.assertIn("Relancer l'analyse", self.client.get(consultant).text)
        self.client.post(f"{consultant}/analyse")
        self.assertIn("Vos documents sont analysés", self.follow(page).text)

    def test_failed_analysis_is_shown_without_technical_detail(self) -> None:
        with (
            patch("src.graph.ingest_file", side_effect=OSError("disque D: plein")),
            self.assertLogs("src.app.dossiers", "ERROR"),
        ):
            page = self.send()
        self.assertIn("a rencontré un problème", page)
        self.assertIn("revenir plus tard", page)
        self.assertNotIn("disque", page)
        # La page reste à l'écoute : elle change dès que le consultant relance.
        self.client.post(f"/consultant/{self.dossier_id}/analyse")
        self.assertIn("Analysé : fait", self.follow(page).text)

    def test_refused_sending_does_not_start_the_analysis(self) -> None:
        dossiers.remove_document(self.root, self.dossier_id, "spec.pdf")
        with patch("src.app.dossiers.analyze_dossier") as analyze:
            self.assertNotIn("Avancement", self.send())
        analyze.assert_not_called()

    def test_dossier_not_sent_has_no_progress(self) -> None:
        self.assertNotIn("Avancement", self.client.get(f"/dossiers/{self.dossier_id}").text)
        for dossier_id in (self.dossier_id, "0" * 32):
            self.assertEqual(self.client.get(f"/dossiers/{dossier_id}/suivi").status_code, 404)


if __name__ == "__main__":
    unittest.main()
