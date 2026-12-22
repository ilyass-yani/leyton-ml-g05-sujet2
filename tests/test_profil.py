"""US-04 : le profil est tiré des documents, chaque élément avec sa vraie source, jamais deviné."""

import tempfile
import unittest
from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from sample_files import docx_bytes, pdf_bytes

from src.ingestion import RuleBasedProfileExtractor, ingest_directory, ingest_file
from src.models import ProjectProfile

D1 = Path(__file__).parents[1] / "data/dossiers/dev/d1-vision-industrielle"


class ProfileTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def profile(self, *names: str) -> ProjectProfile:
        documents = [ingest_file(self.root / name, "d") for name in names]
        self.passages = {passage.passage_id: passage for document in documents for passage in document.passages}
        return RuleBasedProfileExtractor().extract("d", documents)

    def word(self, *paragraphs: str) -> ProjectProfile:
        (self.root / "note.docx").write_bytes(docx_bytes(*paragraphs))
        return self.profile("note.docx")

    def pdf(self, *pages: list[str]) -> ProjectProfile:
        (self.root / "note.pdf").write_bytes(pdf_bytes(list(pages)))
        return self.profile("note.pdf")

    def test_word_sections_come_from_styles_or_bold(self) -> None:
        source = Document()
        source.styles.add_style("Titre maison", WD_STYLE_TYPE.PARAGRAPH).base_style = source.styles["Heading 1"]
        source.add_paragraph("Avant tout titre.")
        source.add_paragraph("Verrous", style="Titre maison")
        source.add_heading("Reflets", 2)
        source.add_paragraph("Premier point.", style="List Number")
        source.add_paragraph().add_run("Essais menés").bold = True
        source.add_paragraph().add_run("Une phrase entière en gras reste du texte.").bold = True
        link = source.add_paragraph("Lien seul")
        link._p.append(OxmlElement("w:hyperlink"))
        link._p[-1].append(link.runs[0]._r)
        source.save(self.root / "note.docx")
        document = ingest_file(self.root / "note.docx", "d")
        self.assertEqual(
            [(passage.page, passage.section, passage.text) for passage in document.passages],
            [
                (None, None, "Avant tout titre."),
                (None, "Verrous", "Verrous"),
                (None, "Verrous > Reflets", "Reflets\n- Premier point."),
                (
                    None,
                    "Verrous > Reflets > Essais menés",
                    "Essais menés\nUne phrase entière en gras reste du texte.\nLien seul",
                ),
            ],
        )
        for passage in document.passages:
            self.assertEqual(document.text[passage.offset : passage.end], passage.text)

    def test_pdf_sections_come_from_size_or_bold_and_run_over_pages(self) -> None:
        wrapped = "Les reflets saturés ressemblent à des fissures et masquent"
        (self.root / "note.pdf").write_bytes(
            pdf_bytes(
                [
                    ["# Verrous techniques", f"1. {wrapped}", "parfois de vrais défauts.", "2. Second verrou."],
                    ["Suite sur la page deux.", "**Détail", "Texte du détail."],
                ]
            )
        )
        document = ingest_file(self.root / "note.pdf", "d")
        self.assertEqual(
            [(passage.page, passage.section) for passage in document.passages],
            [(1, "Verrous techniques"), (2, "Verrous techniques"), (2, "Verrous techniques > Détail")],
        )
        locks = self.profile("note.pdf").verrous
        self.assertEqual(
            [(lock.text, lock.evidence[0].page) for lock in locks],
            [(f"{wrapped} parfois de vrais défauts.", 1), ("Second verrou.", 1)],
        )

    def test_same_name_with_two_formats_gives_two_documents(self) -> None:
        (self.root / "spec.pdf").write_bytes(pdf_bytes([["Texte du PDF"]]))
        (self.root / "spec.docx").write_bytes(docx_bytes("Texte du Word"))
        documents = ingest_directory(self.root, "d").documents
        ids = [passage.passage_id for document in documents for passage in document.passages]
        self.assertEqual(ids, ["d-spec.docx-p0001", "d-spec.pdf-p0001"])

    def test_locks_are_found_whatever_their_form(self) -> None:
        for paragraphs, expected in (
            (("Verrou : tenir la cadence",), ["tenir la cadence"]),
            (("Verrou technique n° 1 – reflets", "Détail.", "Verrou 2 : lots"), ["reflets", "lots"]),
            (("Verrous :", "Deux points :", "La cadence.", "Les lots."), ["La cadence.", "Les lots."]),
            (("Le verrou principal est la cadence.",), ["Le verrou principal est la cadence."]),
            (("Incertitude de mesure : 2 %.", "Rien d'autre."), []),
        ):
            with self.subTest(paragraphs):
                self.assertEqual([lock.text for lock in self.word(*paragraphs).verrous], expected)

    def test_a_mention_does_not_add_to_the_locks_of_another_document(self) -> None:
        (self.root / "a.docx").write_bytes(docx_bytes("Verrou 1 : reflets"))
        (self.root / "b.docx").write_bytes(docx_bytes("Le verrou 1 sera revu en juin."))
        self.assertEqual([lock.text for lock in self.profile("a.docx", "b.docx").verrous], ["reflets"])

    def test_section_title_alone_is_never_a_lock(self) -> None:
        profile = self.pdf(["# Verrou technique", "# Contexte", "Le projet surveille - en continu - 2 lignes."])
        self.assertEqual(profile.verrous, [])
        self.assertEqual(profile.objective.text, "Le projet surveille - en continu - 2 lignes.")

    def test_written_objective_wins_over_context(self) -> None:
        profile = self.word("Contexte : une ligne d'usinage", "Objectif : repérer les fissures")
        self.assertEqual(profile.objective.text, "repérer les fissures")

    def test_start_date_formats(self) -> None:
        for text in (
            "Date de début : 03/03/2025",
            "Date de début du projet : 3 mars 2025 (date fictive)",
            "DÉBUT DU PROJET\u00a0: 3.3.2025",
            "Les travaux ont débuté le 3 mars 2025.",
            # Accents séparés de leur lettre, comme dans certains PDF.
            "Date de de\u0301but : 3 mars 2025",
        ):
            with self.subTest(text):
                self.assertEqual(self.word(text).date_debut.value, date(2025, 3, 3))
        self.assertEqual(self.word("Date de démarrage : 1er août 2024").date_debut.value, date(2024, 8, 1))

    def test_uncertain_start_date_stays_empty(self) -> None:
        for paragraphs in (
            ("Date de début : mars 2025",),
            ("Date de début : mars 2025, livraison le 15/06/2025",),
            ("Date de début non fixée, fin prévue le 31/12/2025",),
            ("Date de début des essais : 12/05/2025",),
            ("Date de début : 31/02/2025",),
            ("Réunion du 03/03/2025",),
            ("Date de début : 03/03/2025", "Le projet a démarré le 10 mars 2025"),
        ):
            with self.subTest(paragraphs):
                self.assertIsNone(self.word(*paragraphs).date_debut)

    def test_start_date_keeps_every_passage_that_confirms_it(self) -> None:
        (self.root / "a.docx").write_bytes(docx_bytes("Date de début : 03/03/2025"))
        (self.root / "b.pdf").write_bytes(pdf_bytes([["Garde"], ["Le projet a démarré le 3 mars 2025."]]))
        evidence = self.profile("a.docx", "b.pdf").date_debut.evidence
        self.assertEqual([(ref.doc_id, ref.page) for ref in evidence], [("d-a.docx", None), ("d-b.pdf", 2)])

    def test_keywords_listed_by_the_client_win(self) -> None:
        profile = self.word("Mots-clés : vision ; fissure, lot.", "Contexte : la cadence et la cadence")
        self.assertEqual([keyword.text for keyword in profile.mots_cles_fr], ["vision", "fissure", "lot"])

    def test_keywords_come_from_the_text_with_their_own_passage(self) -> None:
        profile = self.pdf(
            ["# Contexte", "Le degré de cure varie dans le panneau."],
            ["# Verrou", "Estimer le degré de cure par des capteurs de surface.", "Ces capteurs dérivent."],
            ["# Budget", "Le comité valide. Le comité signe."],
        )
        found = {keyword.text: keyword.evidence[0] for keyword in profile.mots_cles_fr}
        self.assertEqual({text: ref.page for text, ref in found.items()}, {"degré de cure": 1, "capteurs": 2})
        for text, reference in found.items():
            self.assertIn(text, self.passages[reference.passage_id].text)
        self.assertEqual(profile.mots_cles_en, [])

    def test_a_copied_sentence_gives_no_keyword(self) -> None:
        profile = self.word("Contexte :", "Le four chauffe la charge.", "Le four chauffe la charge.")
        self.assertEqual(profile.mots_cles_fr, [])

    def test_nothing_found_stays_empty(self) -> None:
        profile = self.word("Compte rendu de la réunion.")
        self.assertIsNone(profile.objective)
        self.assertIsNone(profile.date_debut)
        self.assertEqual((profile.verrous, profile.mots_cles_fr, profile.resultats_essais), ([], [], []))

    def test_d1_in_word_and_pdf(self) -> None:
        documents = ingest_directory(D1, "d1").documents
        self.assertEqual({document.format for document in documents}, {"docx", "pdf"})
        profile = RuleBasedProfileExtractor().extract("d1", documents)
        self.assertEqual(profile.date_debut.value, date(2025, 3, 3))
        self.assertEqual(len(profile.verrous), 2)
        self.assertEqual({lock.evidence[0].section for lock in profile.verrous}, {"Verrou technique allégué (à discuter)"})
        self.assertIn("faux rejets", [keyword.text for keyword in profile.mots_cles_fr])


if __name__ == "__main__":
    unittest.main()
