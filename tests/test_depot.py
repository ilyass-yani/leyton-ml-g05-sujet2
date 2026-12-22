import html
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sample_files import docx_bytes, pdf_bytes

from src.app import dossiers
from src.app.main import app

PDF = pdf_bytes([["Contenu du projet."]])
DOCX = docx_bytes("Compte rendu des essais.")
PDF_WITH_SCAN = pdf_bytes([["Contenu du projet."], [], []])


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
        """Documents de la base ; vérifie que le disque contient les mêmes, et aucun fichier provisoire."""
        names = [document["nom"] for document in dossiers.list_documents(self.root, dossier_id)]
        folder = self.root / dossier_id
        self.assertEqual(sorted(p.name for p in (folder / "documents").iterdir()), names)
        self.assertEqual([p.name for p in folder.iterdir()], ["documents"])
        return names

    def test_create_dossier_keeps_client_and_date(self) -> None:
        dossier_id = self.create("  Entreprise Fictive  ")
        self.assertEqual(dossiers.get_dossier(self.root, dossier_id)["client"], "Entreprise Fictive")
        page = self.client.get(f"/dossiers/{dossier_id}")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Dossier Entreprise Fictive", page.text)
        self.assertRegex(page.text, r"Créé le \d{2}/\d{2}/\d{4}<")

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

    def test_name_differing_only_by_case_is_refused(self) -> None:
        # Windows et macOS y voient le même fichier : le second remplacerait le premier.
        dossier_id = self.create()
        self.upload(dossier_id, ("Été.pdf", PDF))
        for name in ("été.PDF", "E\u0301te\u0301.pdf"):
            with self.subTest(name=name):
                response = self.upload(dossier_id, (name, PDF_WITH_SCAN))
                self.assertIn("un document porte déjà ce nom", response.text)
                self.assertEqual(self.stored(dossier_id), ["Été.pdf"])
        self.assertEqual((self.root / dossier_id / "documents" / "Été.pdf").read_bytes(), PDF)

    def test_leftover_of_an_interrupted_upload_does_not_block_its_name(self) -> None:
        dossier_id = self.create()
        path = self.root / dossier_id / "documents" / "spec.pdf"
        path.write_bytes(b"reste")
        self.upload(dossier_id, ("spec.pdf", PDF))
        self.assertEqual(self.stored(dossier_id), ["spec.pdf"])
        self.assertEqual(path.read_bytes(), PDF)

    def test_failed_move_does_not_list_the_document(self) -> None:
        dossier_id = self.create()
        with patch("pathlib.Path.replace", side_effect=OSError("disque plein")), self.assertRaises(OSError):
            dossiers.save_document(self.root, dossier_id, "spec.pdf", PDF)
        self.assertEqual(self.stored(dossier_id), [])

    def test_empty_and_too_large_files_are_refused(self) -> None:
        dossier_id = self.create()
        too_large = PDF + b"0" * dossiers.MAX_BYTES
        response = self.upload(dossier_id, ("vide.pdf", b""), ("gros.pdf", too_large))
        self.assertIn("vide.pdf : fichier vide", response.text)
        self.assertIn("gros.pdf : fichier trop volumineux", response.text)
        self.assertEqual(self.stored(dossier_id), [])

    def post(self, dossier_id: str, action: str, **data: str):
        return self.client.post(f"/dossiers/{dossier_id}/{action}", data=data, follow_redirects=False)

    def test_unreadable_documents_are_refused_and_not_kept(self) -> None:
        dossier_id = self.create()
        with self.assertLogs("src.ingestion.documents", "WARNING"):
            response = self.upload(
                dossier_id,
                ("scan.pdf", pdf_bytes([[]])),
                ("abime.pdf", b"%PDF-1.7\n...contenu..."),
                ("faux.docx", b"PK\x03\x04...contenu..."),
                ("secret.docx", b"\xd0\xcf\x11\xe0...contenu..."),
                ("spec.pdf", PDF),
            )
        self.assertIn("scan.pdf : aucun texte lisible", response.text)
        self.assertIn("abime.pdf : document abîmé", response.text)
        self.assertIn("faux.docx : document abîmé", response.text)
        self.assertIn("secret.docx : document protégé par mot de passe", response.text)
        self.assertEqual(self.stored(dossier_id), ["spec.pdf"])

    def test_pages_without_text_block_sending_until_confirmed(self) -> None:
        dossier_id = self.create()
        response = self.upload(dossier_id, ("mixte.pdf", PDF_WITH_SCAN))
        self.assertIn("2, 3. Leur contenu", response.text)
        self.assertRegex(response.text, r"disabled>\s*Envoyer mon dossier")

        refused = self.post(dossier_id, "envoi")
        self.assertEqual(refused.status_code, 400)
        self.assertIn("mixte.pdf : confirmez les pages sans texte", refused.text)

        self.post(dossier_id, "documents/confirmer", nom="mixte.pdf", confirme="true")
        self.assertIsNone(dossiers.get_dossier(self.root, dossier_id)["envoye_le"])
        # Case décochée : le navigateur n'envoie plus « confirme ».
        self.post(dossier_id, "documents/confirmer", nom="mixte.pdf")
        self.assertEqual(self.post(dossier_id, "envoi").status_code, 400)

        response = self.post(dossier_id, "documents/confirmer", nom="mixte.pdf", confirme="true")
        self.assertNotIn("disabled", response.text)
        self.assertEqual(self.post(dossier_id, "envoi").status_code, 303)

    def test_replaced_document_must_be_confirmed_again(self) -> None:
        dossier_id = self.create()
        self.upload(dossier_id, ("mixte.pdf", PDF_WITH_SCAN))
        self.post(dossier_id, "documents/confirmer", nom="mixte.pdf", confirme="true")
        self.post(dossier_id, "documents/retirer", nom="mixte.pdf")
        self.assertEqual(self.stored(dossier_id), [])
        self.upload(dossier_id, ("mixte.pdf", PDF_WITH_SCAN))
        self.assertEqual(self.post(dossier_id, "envoi").status_code, 400)

    def test_sending_reads_documents_again(self) -> None:
        dossier_id = self.create()
        self.assertEqual(self.post(dossier_id, "envoi").status_code, 400)
        self.upload(dossier_id, ("spec.pdf", PDF))
        # Document remplacé sur le disque sans passer par le dépôt.
        (self.root / dossier_id / "documents" / "spec.pdf").write_bytes(pdf_bytes([[]]))
        response = self.post(dossier_id, "envoi")
        self.assertEqual(response.status_code, 400)
        self.assertIn("spec.pdf : aucun texte lisible", response.text)

    def test_confirmation_only_covers_the_pages_seen_by_the_client(self) -> None:
        dossier_id = self.create()
        self.upload(dossier_id, ("mixte.pdf", PDF_WITH_SCAN))
        self.post(dossier_id, "documents/confirmer", nom="mixte.pdf", confirme="true")
        changed = pdf_bytes([[], ["Contenu du projet."]])
        (self.root / dossier_id / "documents" / "mixte.pdf").write_bytes(changed)
        self.assertEqual(self.post(dossier_id, "envoi").status_code, 400)
        self.assertEqual(
            dossiers.list_documents(self.root, dossier_id),
            [{"nom": "mixte.pdf", "pages_vides": [1], "confirme": False}],
        )

    def test_sent_dossier_is_closed(self) -> None:
        dossier_id = self.create()
        self.upload(dossier_id, ("spec.pdf", PDF))
        self.assertEqual(self.post(dossier_id, "envoi").status_code, 303)
        sent = dossiers.get_dossier(self.root, dossier_id)["envoye_le"]
        page = self.client.get(f"/dossiers/{dossier_id}").text
        self.assertRegex(page, r"Dossier envoyé le \d{2}/\d{2}/\d{4}\.")
        self.assertNotIn("<form", page)
        for response in (
            self.upload(dossier_id, ("autre.pdf", PDF)),
            self.post(dossier_id, "documents/retirer", nom="spec.pdf"),
            self.post(dossier_id, "documents/confirmer", nom="spec.pdf"),
        ):
            self.assertIn("déjà envoyé", response.text)
        self.assertEqual(self.stored(dossier_id), ["spec.pdf"])
        self.assertEqual(self.post(dossier_id, "envoi").status_code, 303)
        self.assertEqual(dossiers.get_dossier(self.root, dossier_id)["envoye_le"], sent)
        # Dépôt commencé avant l'envoi et terminé après.
        self.assertEqual(dossiers.save_document(self.root, dossier_id, "autre.pdf", PDF), dossiers.CLOSED)
        self.assertEqual(self.stored(dossier_id), ["spec.pdf"])

    def test_only_listed_documents_can_be_removed_or_confirmed(self) -> None:
        dossier_id = self.create()
        for name in ("../../base.sqlite", "absent.pdf"):
            for action in ("documents/retirer", "documents/confirmer"):
                self.assertEqual(self.post(dossier_id, action, nom=name).status_code, 404)
        self.assertIsNotNone(dossiers.get_dossier(self.root, dossier_id))

    def test_unknown_or_invalid_dossier_is_404(self) -> None:
        for dossier_id in ("0" * 32, "pas-un-id"):
            self.assertEqual(self.client.get(f"/dossiers/{dossier_id}").status_code, 404)
            self.assertEqual(self.upload(dossier_id, ("spec.pdf", PDF)).status_code, 404)
            for action in ("envoi", "documents/retirer", "documents/confirmer"):
                self.assertEqual(self.post(dossier_id, action, nom="spec.pdf").status_code, 404)
        # « .. » est refusé même si le client HTTP ne le transmet jamais tel quel.
        self.assertIsNone(dossiers.get_dossier(self.root, ".."))


if __name__ == "__main__":
    unittest.main()
