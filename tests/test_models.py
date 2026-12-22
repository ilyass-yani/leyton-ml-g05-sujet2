import sqlite3
import unittest
from datetime import date
from pathlib import Path

from pydantic import ValidationError

from src.ingestion import RuleBasedProfileExtractor, ingest_directory
from src.models import DateClaim, EvidenceClaim, PassageRef, ProjectProfile, ReportSentence, Source

ROOT = Path(__file__).resolve().parents[1]
REF = PassageRef(passage_id="d1-p0001", doc_id="d1-notes", page=2, offset=10)


class ProfileContractTests(unittest.TestCase):
    def test_document_claim_needs_its_passage(self) -> None:
        self.assertEqual(EvidenceClaim(text="Verrou", evidence=[REF]).evidence[0].page, 2)
        with self.assertRaises(ValidationError):
            EvidenceClaim(text="Verrou")
        with self.assertRaises(ValidationError):
            DateClaim(value="2024-03-01")

    def test_consultant_claim_has_no_passage(self) -> None:
        self.assertEqual(EvidenceClaim(text="defect detection", origin="consultant").evidence, [])
        claim = DateClaim(value="2024-03-01", origin="consultant")
        self.assertEqual(claim.value, date(2024, 3, 1))
        self.assertEqual(claim.model_dump(mode="json")["value"], "2024-03-01")

    def test_missing_element_is_none_never_an_empty_string(self) -> None:
        profile = ProjectProfile(dossier_id="d1")
        self.assertIsNone(profile.objective)
        self.assertIsNone(profile.date_debut)
        with self.assertRaises(ValidationError):
            EvidenceClaim(text="  ", evidence=[REF])

    def test_passages_and_profile_survive_a_json_round_trip(self) -> None:
        ingestion = ingest_directory(ROOT / "data/dossiers/dev/d1-vision-industrielle", "d1")
        profile = RuleBasedProfileExtractor().extract("d1", ingestion.documents)
        self.assertEqual(ProjectProfile.model_validate_json(profile.model_dump_json()), profile)
        for document in ingestion.documents:
            for passage in document.passages:
                self.assertEqual(passage.source_id, document.doc_id)
                self.assertEqual(document.text[passage.offset : passage.end], passage.text)


class SourceContractTests(unittest.TestCase):
    @staticmethod
    def _source(**fields: object) -> Source:
        return Source(source_id="S1", provider="openalex", title="Titre", **fields)

    def test_published_keeps_only_what_the_database_gives(self) -> None:
        for value in ("2021", "2021-03", "2021-03-15", None):
            self.assertEqual(self._source(published=value).published, value)
        for value in ("", "15/03/2021", "2021-13", "2021-3", "2021-03-32"):
            with self.subTest(value), self.assertRaises(ValidationError):
                self._source(published=value)

    def test_doi_has_a_single_form(self) -> None:
        self.assertEqual(self._source(doi="10.1000/ABC.Def").doi, "10.1000/abc.def")
        with self.assertRaises(ValidationError):
            self._source(doi="https://doi.org/10.1000/abc")

    def test_report_sentence_needs_source_and_passage(self) -> None:
        sentence = {"text": "Phrase.", "source_id": "S1", "passage_id": "S1-p0001"}
        self.assertEqual(ReportSentence(**sentence).source_id, "S1")
        for field in ("source_id", "passage_id"):
            with self.subTest(field), self.assertRaises(ValidationError):
                ReportSentence(**{**sentence, field: ""})
            with self.subTest(field), self.assertRaises(ValidationError):
                ReportSentence(**{key: value for key, value in sentence.items() if key != field})


class SchemaTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("PRAGMA foreign_keys = ON")
        schema = (ROOT / "src/schema.sql").read_text(encoding="utf-8")
        self.db.executescript(schema)
        # L'application le rejoue à chaque démarrage.
        self.db.executescript(schema)
        self.db.execute("INSERT INTO dossiers (id, client, cree_le) VALUES ('d1', 'Client', '2026-12-22')")

    def test_defaults(self) -> None:
        self.db.execute("INSERT INTO documents (dossier_id, nom) VALUES ('d1', 'a.pdf')")
        self.assertEqual(
            self.db.execute("SELECT envoye_le, valide_le, pages_vides, confirme FROM dossiers, documents").fetchall(),
            [(None, None, "[]", 0)],
        )

    def test_invalid_rows_are_refused(self) -> None:
        self.db.execute("INSERT INTO documents (dossier_id, nom) VALUES ('d1', 'a.pdf')")
        correction = "INSERT INTO corrections (dossier_id, source, action, faite_le) VALUES "
        self.db.execute(correction + "('d1', '{}', 'retrait', '2026-12-22')")
        for statement in (
            "INSERT INTO dossiers (id, client, cree_le) VALUES ('d2', ' ', '2026-12-22')",
            "INSERT INTO documents (dossier_id, nom) VALUES ('d1', 'a.pdf')",
            "INSERT INTO documents (dossier_id, nom) VALUES ('inconnu', 'a.pdf')",
            correction + "('inconnu', '{}', 'ajout', '2026-12-22')",
            correction + "('d1', '{}', 'autre', '2026-12-22')",
            correction + "('d1', 'pas du JSON', 'ajout', '2026-12-22')",
        ):
            with self.subTest(statement), self.assertRaises(sqlite3.IntegrityError):
                self.db.execute(statement)


if __name__ == "__main__":
    unittest.main()
