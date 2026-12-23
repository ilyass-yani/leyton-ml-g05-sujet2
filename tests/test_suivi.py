import html
import re
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sample_files import pdf_bytes

from src.app import dossiers
from src.app.main import app


class SuiviTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.previous_root = app.state.dossiers_root
        app.state.dossiers_root = self.root
        self.client = TestClient(app)
        self.dossier_id = dossiers.create_dossier(self.root, "Entreprise Fictive")
        dossiers.save_document(self.root, self.dossier_id, "spec.pdf", pdf_bytes([["Verrou : le bruit."]]))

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
        return re.findall(r"<li[^>]*>\s*([^<]+ : (?:fait|à venir))\s*</li>", page)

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
