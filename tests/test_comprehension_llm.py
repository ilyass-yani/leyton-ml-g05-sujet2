"""Lecture des documents par un LLM (US-04), sans réseau : les réponses du modèle sont simulées."""

import html
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import ValidationError
from sample_files import pdf_bytes

from src import graph
from src.app import dossiers
from src.app.main import app
from src.app.profil import correct_profile
from src.ingestion import RuleBasedProfileExtractor, ingest_file, understand
from src.ingestion.understanding import FAILED
from src.models import EvidenceClaim, ProjectProfile
from src.search.providers import SearchError
from src.search.queries import generate_queries

CONTEXT = "Une ligne usine des pièces. L'équipe veut repérer des microfissures."
LOCK = "Les reflets saturés masquent parfois de vrais défauts."
SECOND = "La normalisation locale peut amplifier les faux rejets."
PDF = pdf_bytes([["# Contexte", CONTEXT], ["# Verrous", f"- {LOCK}", f"- {SECOND}"], ["Le pilote tourne à 40 mA."]])
MODEL = "modele-fictif"


def answer(objective: str | None, *locks: tuple[str, list[tuple[str, str]]]) -> bytes:
    found = [
        {"phrase": lock, "mots_cles": [{"fr": french, "en": english} for french, english in keywords]}
        for lock, keywords in locks
    ]
    content = json.dumps({"objectif": objective, "verrous": found})
    return json.dumps({"choices": [{"message": {"content": content}}]}).encode()


GOOD = answer(
    "L’équipe veut repérer des microfissures.",
    (LOCK, [("reflets saturés", "specular reflection"), ("microfissures", "microcrack"), ("vrais défauts", "defect")]),
    (SECOND, [("normalisation locale", "local normalization"), ("faux rejets", "false rejection")]),
)


class UnderstandingTest(unittest.TestCase):
    """Outils communs : modèle configuré et autorisé, réponses simulées."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        settings = {"LLM_BASE_URL": "https://llm.test/v1", "LLM_MODEL": MODEL, "LLM_READ_DOCUMENTS": "oui"}
        self.start(patch.dict(os.environ, settings))
        self.post = self.start(patch("src.llm._http_post", return_value=GOOD))
        (self.root / "note.pdf").write_bytes(PDF)
        self.document = ingest_file(self.root / "note.pdf", "d")
        self.rules = RuleBasedProfileExtractor().extract("d", [self.document])

    def start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()


class ReadingTest(UnderstandingTest):
    def read(self, reply: bytes = GOOD) -> ProjectProfile:
        self.post.return_value = reply
        with tempfile.TemporaryDirectory() as cache:
            return understand(self.rules, [self.document], Path(cache))

    def test_nothing_is_sent_without_the_exact_setting(self) -> None:
        for value in ("", "non", "1", "true"):
            with self.subTest(value), patch.dict(os.environ, {"LLM_READ_DOCUMENTS": value}):
                self.assertEqual(self.read(), self.rules)
        del os.environ["LLM_READ_DOCUMENTS"]
        self.assertEqual(self.read(), self.rules)
        self.post.assert_not_called()

    def test_choices_are_the_exact_text_of_a_passage(self) -> None:
        self.assertEqual(self.rules.objective.text, CONTEXT)
        profile = self.read()
        # Le modèle a écrit une apostrophe courbe : c'est le texte du document qui est gardé.
        self.assertEqual(profile.objective.text, "L'équipe veut repérer des microfissures.")
        self.assertEqual([lock.text for lock in profile.verrous], [LOCK, SECOND])
        self.assertEqual([lock.evidence[0].page for lock in (profile.objective, *profile.verrous)], [1, 2, 2])
        passages = {passage.passage_id: passage.text for passage in self.document.passages}
        for claim in (profile.objective, *profile.verrous, *profile.mots_cles_fr):
            self.assertEqual(claim.origin, "document")
            self.assertIn(claim.text, passages[claim.evidence[0].passage_id])
        self.assertEqual(profile.extraction_method, f"rules-v2+{MODEL}")
        self.assertIsNone(profile.extraction_warning)
        self.assertEqual(profile.incertitudes, self.rules.incertitudes)

    def test_each_lock_is_searched_with_its_own_keywords(self) -> None:
        profile = self.read()
        french = ["reflets saturés", "microfissures", "normalisation locale", "faux rejets", "vrais défauts"]
        self.assertEqual([keyword.text for keyword in profile.mots_cles_fr], french)
        queries = {query.query: query.lock_id for query in generate_queries(profile)}
        self.assertEqual(queries["local normalization false rejection technical uncertainty evaluation"], "d-lock02")

    def test_invented_text_is_refused_and_the_rules_stay(self) -> None:
        for invented in ("Réduire les coûts.", "Une ligne usine des microfissures.", "…", "pièces. Les reflets"):
            with self.subTest(invented):
                profile = self.read(answer(invented, (invented, [(invented, "crack")])))
                self.assertEqual(profile, self.rules.model_copy(update={"extraction_warning": profile.extraction_warning}))
                self.assertIn("introuvables dans les documents : 3.", profile.extraction_warning)

    def test_part_of_a_word_or_two_paragraphs_are_not_a_quote(self) -> None:
        # « pilot » est dans « pilote », « fissures » dans « microfissures », et les deux verrous se suivent.
        for invented in ("pilot", "fissures", "de vrais défauts. La normalisation locale"):
            self.assertEqual(self.read(answer(None, (LOCK, [(invented, "x")]))).mots_cles_fr, self.rules.mots_cles_fr)

    def test_no_objective_keeps_the_proposal_of_the_rules(self) -> None:
        profile = self.read(answer(None, (LOCK, [("microfissures", "")])))
        self.assertEqual(profile.objective, self.rules.objective)
        self.assertEqual(([k.text for k in profile.mots_cles_fr], profile.mots_cles_en), (["microfissures"], []))
        self.assertIsNone(profile.extraction_warning)

    def test_english_keyword_is_a_translation_until_the_consultant_changes_it(self) -> None:
        profile = self.read()
        first = profile.mots_cles_en[0]
        self.assertEqual((first.text, first.origin), ("specular reflection", "traduction"))
        self.assertEqual(first.evidence, profile.mots_cles_fr[0].evidence)
        corrected, _ = correct_profile(profile, "", "", [LOCK], ["microfissures"], ["specular reflection", "glare"])
        self.assertEqual([keyword.origin for keyword in corrected.mots_cles_en], ["traduction", "consultant"])
        with self.assertRaises(ValidationError):
            EvidenceClaim(text="crack", origin="traduction")

    def test_failure_keeps_the_rules_and_is_told(self) -> None:
        for effect in (SearchError("HTTP 429", 429), ConnectionResetError(), [b"pas du JSON"]):
            with self.subTest(effect), self.assertLogs("src.ingestion.understanding", "WARNING"):
                self.post.side_effect = effect
                self.assertEqual(self.read(), self.rules.model_copy(update={"extraction_warning": FAILED}))
        with patch.dict(os.environ, {"LLM_MODEL": ""}), self.assertLogs("src.ingestion.understanding", "WARNING"):
            self.assertEqual(self.read().extraction_warning, FAILED)


class PageTest(UnderstandingTest):
    def page(self) -> str:
        self.addCleanup(setattr, app.state, "dossiers_root", app.state.dossiers_root)
        app.state.dossiers_root = self.root
        self.dossier_id = dossiers.create_dossier(self.root, "Client Secret SARL")
        self.assertIsNone(dossiers.save_document(self.root, self.dossier_id, "note.pdf", PDF))
        self.assertEqual(dossiers.send_dossier(self.root, self.dossier_id), [])
        self.assertIsNone(dossiers.analyze_dossier(self.root, self.dossier_id))
        return " ".join(html.unescape(TestClient(app).get(f"/consultant/{self.dossier_id}").text).split())

    def test_consultant_sees_who_proposed_what(self) -> None:
        page = self.page()
        self.assertIn(f"Le modèle {MODEL} a lu les documents", page)
        self.assertIn("Traduction proposée par le modèle. Origine du mot français : note.pdf, page 2", page)
        self.assertEqual(graph.read_profile(dossiers.database_path(self.root), self.dossier_id).profile.verrous[0].text, LOCK)

    def test_only_the_text_of_the_documents_is_sent(self) -> None:
        self.page()
        body = self.post.call_args.args[2].decode()
        self.assertIn("microfissures", body)
        for private in ("Client Secret", self.dossier_id, "note.pdf"):
            self.assertNotIn(private, body)

    def test_consultant_sees_that_the_model_failed(self) -> None:
        self.post.side_effect = SearchError("HTTP 429", 429)
        with self.assertLogs("src.ingestion.understanding", "WARNING"):
            page = self.page()
        self.assertIn(FAILED, page)
        self.assertNotIn(MODEL, page)


if __name__ == "__main__":
    unittest.main()
