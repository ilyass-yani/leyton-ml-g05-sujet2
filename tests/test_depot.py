import html
import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from src.app import dossiers
from src.app.main import app

PDF = b"%PDF-1.7\n...contenu..."
DOCX = b"PK\x03\x04...contenu..."


class DepotTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.previous_root = app.state.dossiers_root
        app.state.dossiers_root = self.root
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.state.dossiers_root = self.previous_root
        self.tmp.cleanup()

    def create(self, client: str = "Entreprise Fictive") -> str:
        response = self.client.post("/dossiers", data={"client": client}, follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        return response.headers["location"].rsplit("/", 1)[1]

    def upload(self, dossier_id: str, *files: tuple[str, bytes]):
        return self.client.post(
            f"/dossiers/{dossier_id}/documents",
            files=[("files", (name, data, "application/octet-stream")) for name, data in files],
        )

    def stored(self, dossier_id: str) -> list[str]:
        return sorted(p.name for p in (self.root / dossier_id / "documents").iterdir())

    def test_create_dossier_keeps_client_and_date(self) -> None:
        dossier_id = self.create("  Entreprise Fictive  ")
        meta = json.loads((self.root / dossier_id / "dossier.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["client"], "Entreprise Fictive")
        self.assertIn("cree_le", meta)
        page = self.client.get(f"/dossiers/{dossier_id}")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Dossier Entreprise Fictive", page.text)

    def test_empty_client_name_is_refused(self) -> None:
        response = self.client.post("/dossiers", data={"client": "   "})
        self.assertEqual(response.status_code, 400)
        self.assertIn("obligatoire", response.text)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_several_pdf_and_docx_are_accepted_and_listed(self) -> None:
        dossier_id = self.create()
        response = self.upload(dossier_id, ("spec.pdf", PDF), ("compte-rendu.DOCX", DOCX))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.stored(dossier_id), ["compte-rendu.DOCX", "spec.pdf"])
        self.assertIn("Documents déposés (2)", response.text)
        self.assertNotIn('role="alert"', response.text)

    def test_unsupported_format_is_refused_by_name_and_others_kept(self) -> None:
        dossier_id = self.create()
        response = self.upload(dossier_id, ("notes.txt", b"texte"), ("spec.pdf", PDF))
        self.assertIn("notes.txt : format non pris en charge", response.text)
        self.assertEqual(self.stored(dossier_id), ["spec.pdf"])

    def test_fake_pdf_is_refused(self) -> None:
        dossier_id = self.create()
        response = self.upload(dossier_id, ("faux.pdf", b"MZ pas un pdf"))
        self.assertIn(
            "faux.pdf : le contenu n'est pas celui d'un fichier PDF", html.unescape(response.text)
        )
        self.assertEqual(self.stored(dossier_id), [])

    def test_path_in_filename_cannot_escape_the_dossier(self) -> None:
        dossier_id = self.create()
        self.upload(dossier_id, ("../../evil.pdf", PDF), ("..\\..\\autre.pdf", PDF))
        self.assertEqual(self.stored(dossier_id), ["autre.pdf", "evil.pdf"])
        self.assertFalse((self.root / "evil.pdf").exists())

    def test_names_the_disk_cannot_store_are_refused(self) -> None:
        dossier_id = self.create()
        # « : » est permis sur un Mac ; sous Windows, il cachait le contenu hors de la liste.
        for name in ("Rapport 12:30.pdf", "Bilan ?.pdf", "a" * 117 + ".pdf"):
            with self.subTest(name=name):
                response = self.upload(dossier_id, (name, PDF))
                self.assertEqual(response.status_code, 200)
                self.assertIn(f"{name} : nom de fichier invalide", html.unescape(response.text))
                self.assertEqual(self.stored(dossier_id), [])
        longest = "é" * 116 + ".pdf"
        self.upload(dossier_id, (longest, PDF))
        self.assertEqual(self.stored(dossier_id), [longest])

    def test_duplicate_is_refused_without_overwriting(self) -> None:
        dossier_id = self.create()
        self.upload(dossier_id, ("spec.pdf", PDF))
        response = self.upload(dossier_id, ("spec.pdf", PDF + b"version 2"))
        self.assertIn("spec.pdf : un document porte déjà ce nom", response.text)
        self.assertEqual((self.root / dossier_id / "documents" / "spec.pdf").read_bytes(), PDF)

    def test_empty_and_too_large_files_are_refused(self) -> None:
        dossier_id = self.create()
        too_large = PDF + b"0" * dossiers.MAX_BYTES
        response = self.upload(dossier_id, ("vide.pdf", b""), ("gros.pdf", too_large))
        self.assertIn("vide.pdf : fichier vide", response.text)
        self.assertIn("gros.pdf : fichier trop volumineux", response.text)
        self.assertEqual(self.stored(dossier_id), [])

    def test_unknown_or_invalid_dossier_is_404(self) -> None:
        for dossier_id in ("0" * 32, "pas-un-id"):
            self.assertEqual(self.client.get(f"/dossiers/{dossier_id}").status_code, 404)
            self.assertEqual(self.upload(dossier_id, ("spec.pdf", PDF)).status_code, 404)
        # « .. » est refusé par get_dossier même si le client HTTP ne le transmet jamais tel quel
        self.assertIsNone(dossiers.get_dossier(self.root, ".."))


if __name__ == "__main__":
    unittest.main()
