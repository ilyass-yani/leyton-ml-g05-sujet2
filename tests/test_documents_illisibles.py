"""US-02 : un document illisible est refusé avec un message précis, jamais traité en silence."""

import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from docx import Document
from pypdf import PdfReader, PdfWriter
from pypdf.errors import DependencyError
from sample_files import docx_bytes, pdf_bytes

from src.ingestion import UnreadableDocumentError, ingest_directory, ingest_file
from src.ingestion.documents import _has_text


def protected_pdf() -> bytes:
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf_bytes([["Texte secret."]]))))
    writer.encrypt("mot-de-passe", algorithm="RC4-128")
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


class UnreadableDocumentsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def write(self, name: str, data: bytes) -> Path:
        path = self.root / name
        path.write_bytes(data)
        return path

    def assert_refused(self, name: str, data: bytes, reason: str) -> None:
        path = self.write(name, data)
        with self.assertRaisesRegex(UnreadableDocumentError, f"^{name} : {reason}"):
            ingest_file(path, "d")
        # Sous Windows, échoue si le fichier est resté ouvert.
        path.unlink()

    def test_scanned_documents_have_no_text(self) -> None:
        self.assert_refused("scan.pdf", pdf_bytes([[], []]), "aucun texte lisible")
        self.assert_refused("scan.pdf", pdf_bytes([["Page 1 / 2"], ["Page 2 / 2"]]), "aucun texte")
        self.assert_refused("scan.docx", docx_bytes("", "  "), "aucun texte lisible")

    def test_protected_pdf(self) -> None:
        self.assert_refused("secret.pdf", protected_pdf(), "document protégé")
        with patch("src.ingestion.documents.PdfReader", side_effect=DependencyError("AES")):
            self.assert_refused("aes.pdf", pdf_bytes([["Texte"]]), "document protégé")

    def test_damaged_documents(self) -> None:
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("autre.txt", "pas un document Word")
        with self.assertLogs("src.ingestion.documents", "WARNING"):
            self.assert_refused("coupe.pdf", b"%PDF-1.7\n...contenu...", "document abîmé")
            self.assert_refused("coupe.docx", docx_bytes("Texte")[:500], "document abîmé")
            self.assert_refused("faux.docx", archive.getvalue(), "document abîmé")
            with patch("src.ingestion.documents.MAX_DOCX_UNPACKED_BYTES", 100):
                self.assert_refused("bombe.docx", docx_bytes("Texte"), "document abîmé")

    def test_pages_without_text_are_listed(self) -> None:
        pages = [["Premier essai."], [], ["Annexe"], ["- 4 -"]]
        document = ingest_file(self.write("mixte.pdf", pdf_bytes(pages)), "d")
        self.assertEqual(document.empty_pages, [2, 4])
        self.assertEqual({passage.page for passage in document.passages}, {1, 3, 4})

    def test_only_page_numbers_do_not_count_as_text(self) -> None:
        for page in ("", "3", "- 3 -", "Page 3", "page 3/12", "Page 3 sur 12\n\n"):
            self.assertFalse(_has_text(page), page)
        for page in ("Annexe 2", "12,5 13,6 14,2", "12\n13\n14", "Pages jaunes"):
            self.assertTrue(_has_text(page), page)

    def test_word_tables_are_read_in_order(self) -> None:
        source = Document()
        source.add_paragraph("Avant")
        table = source.add_table(rows=2, cols=2)
        table.cell(0, 0).merge(table.cell(0, 1)).text = "Essais"
        table.cell(1, 0).text, table.cell(1, 1).text = "Lot A", "12 %"
        source.add_paragraph("Après")
        source.save(self.root / "tableau.docx")
        document = ingest_file(self.root / "tableau.docx", "d")
        self.assertEqual(document.text, "Avant\nEssais\nLot A | 12 %\nAprès")

    def test_one_unreadable_document_stops_the_dossier(self) -> None:
        self.write("notes.txt", b"Un texte lisible.")
        self.write("scan.pdf", pdf_bytes([[]]))
        with self.assertRaisesRegex(UnreadableDocumentError, "scan.pdf"):
            ingest_directory(self.root)


if __name__ == "__main__":
    unittest.main()
