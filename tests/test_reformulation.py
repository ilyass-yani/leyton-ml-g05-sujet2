"""Reformulation de l'état de l'art par un LLM (US-21), sans réseau : les réponses du modèle sont simulées."""

import html
import http.client
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document
from fastapi.testclient import TestClient
from sample_files import pdf_bytes

from src import graph, llm
from src.app import dossiers
from src.app.main import app
from src.generation.rewriting import rewrite
from src.models import ConsultantText, GeneratedText, ReportSentence, Source
from src.search.collection import Candidate, CollectionResult
from src.search.providers import SearchError

LOCK = "Le bruit masque le signal utile."
PDF = pdf_bytes([["Date de début : 03/03/2025"], ["# Verrous", LOCK], ["Mots-clés : fissures"]])
PROFILE = {
    "objectif": "", "date_debut": "03/03/2025", "verrous": [LOCK], "mots_cles_fr": ["fissures"],
    "mots_cles_en": ["crack detection"],
}
EXTRACT = "We propose a crack detection network that reaches 94.2% accuracy."
FRENCH = "Les auteurs proposent un réseau de détection de fissures qui atteint 94,2 % d'exactitude."
MODEL = "modele-fictif"


def reply(*texts: str) -> bytes:
    content = json.dumps({"phrases": [{"numero": n, "texte": text} for n, text in enumerate(texts, start=1)]})
    return json.dumps({"choices": [{"message": {"content": content}}]}).encode()


def extract(text: str) -> ReportSentence:
    return ReportSentence(text=text, source_id="S1", passage_id="S1-p1")


class RewritingTest(unittest.TestCase):
    """Outils communs : modèle configuré, requêtes et vérificateur simulés."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        settings = {"LLM_BASE_URL": "https://llm.test/v1/", "LLM_MODEL": MODEL, "LLM_API_KEY": "secret"}
        self.start(patch.dict(os.environ, settings))
        self.post = self.start(patch("src.llm._http_post", return_value=reply(FRENCH)))
        self.check = self.start(patch("src.generation.rewriting.check", return_value="sans_alerte"))

    def start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()


class ModelCallTest(RewritingTest):
    def test_same_request_is_sent_once(self) -> None:
        for _ in range(2):
            sentences, refused = rewrite([extract(EXTRACT)], self.root)
            self.assertEqual(sentences, [GeneratedText(text=FRENCH, original=extract(EXTRACT), model=MODEL)])
            self.assertFalse(refused)
        self.post.assert_called_once()
        url, headers, body, _ = self.post.call_args.args
        self.assertEqual(url, "https://llm.test/v1/chat/completions")
        self.assertEqual(headers["Authorization"], "Bearer secret")
        self.assertEqual(json.loads(body)["model"], MODEL)

    def test_local_model_needs_no_key(self) -> None:
        with patch.dict(os.environ, {"LLM_API_KEY": ""}):
            rewrite([extract(EXTRACT)], self.root)
        self.assertNotIn("Authorization", self.post.call_args.args[1])

    def test_failures_are_explained_and_never_cached(self) -> None:
        cases = [
            (SearchError("HTTP 401", 401), "clé LLM_API_KEY est refusée"),
            (SearchError("HTTP 429", 429), "limite d'utilisation"),
            (SearchError("panne réseau"), "panne réseau"),
            (http.client.IncompleteRead(b"{"), "connexion au modèle a été coupée"),
            (ConnectionResetError(), "connexion au modèle a été coupée"),
            ([b"pas du JSON"], "inutilisable"),
            ([b'{"choices": []}'], "inutilisable"),
            ([json.dumps({"choices": [{"message": {"content": '{"phrases": [{"numero"'}}]}).encode()], "inutilisable"),
        ]
        for effect, message in cases:
            with self.subTest(message=message, effect=effect):
                self.post.side_effect = effect
                with self.assertRaisesRegex(llm.LLMError, message):
                    rewrite([extract(EXTRACT)], self.root)
                self.assertEqual(list(self.root.iterdir()), [])


class ControlsTest(RewritingTest):
    def refused(self, text: str, source: str = EXTRACT) -> dict[str, int]:
        with tempfile.TemporaryDirectory() as cache:
            self.post.return_value = reply(text)
            sentences, refused = rewrite([extract(source)], Path(cache))
        kept = [extract(source)] if refused else [GeneratedText(text=text, original=extract(source), model=MODEL)]
        self.assertEqual(sentences, kept)
        return dict(refused)

    def test_invented_number_is_refused(self) -> None:
        for number in ("95", "942", "9,42", "-94,2"):
            self.assertEqual(self.refused(f"Le réseau atteint {number} %."), {"nombre absent de l'extrait": 1}, number)
        self.assertEqual(self.refused("Une hausse de 3 %.", "A change of -3% is seen."), {"nombre absent de l'extrait": 1})
        for source, text in (
            ("The 1,200 images and 3.5 mm.", "Les 1 200 images et 3,5 mm."),
            ("From 2015-2022, 0.125 and 3.0 V.", "De 2015 à 2022, 0,125 et 3 V."),
        ):
            self.assertEqual(self.refused(text, source), {})

    def test_invented_name_or_added_sentence_is_refused(self) -> None:
        for text in (
            "Selon Dupont, un réseau détecte les fissures.",
            "Le réseau de Smith et al. détecte les fissures.",
            "Le réseau détecte les fissures avec ResNet.",
            "Un réseau détecte les fissures. Cette méthode est la meilleure.",
        ):
            self.assertEqual(self.refused(text), {"nom ou phrase absents de l'extrait": 1}, text)
        self.assertEqual(self.refused("Le réseau U-Net est testé sur NEU-DET.", "U-Net is tested on NEU-DET."), {})

    def test_authors_work_is_never_told_in_the_first_person(self) -> None:
        for text in ("Nous proposons un réseau.", "Notre réseau détecte les fissures.", "J'étudie les fissures.", "Mon équipe agit."):
            self.assertEqual(self.refused(text), {"écrite à la première personne": 1}, text)
        self.assertEqual(self.refused("Un courant de 20 mA suffit.", "A 20 mA current is enough."), {})

    def test_unsupported_or_unverified_sentence_is_refused(self) -> None:
        for status in ("alerte", "non_faite", "identique"):
            self.check.return_value = status
            self.assertEqual(sum(self.refused(FRENCH).values()), 1, status)

    def test_missing_answer_keeps_the_extract(self) -> None:
        self.post.return_value = reply(FRENCH)
        sentences, refused = rewrite([extract(EXTRACT), extract("Another result.")], self.root)
        self.assertEqual(sentences[1], extract("Another result."))
        self.assertEqual(dict(refused), {"phrase absente de la réponse": 1})

    def test_consultant_text_is_neither_sent_nor_changed(self) -> None:
        text = ConsultantText(text="Phrase du consultant.", original=extract("Old extract."))
        self.assertEqual(rewrite([text], self.root)[0], [text])
        self.post.assert_not_called()
        self.post.return_value = json.dumps(
            {"choices": [{"message": {"content": json.dumps({"phrases": [{"numero": 2, "texte": FRENCH}]})}}]}
        ).encode()
        sentences, _ = rewrite([text, extract(EXTRACT)], self.root)
        self.assertEqual(sentences, [text, GeneratedText(text=FRENCH, original=extract(EXTRACT), model=MODEL)])
        sent = self.post.call_args.args[2].decode()
        self.assertNotIn("consultant", sent)
        self.assertNotIn("Old extract", sent)


class RewritingPageTest(RewritingTest):
    def setUp(self) -> None:
        super().setUp()
        previous = app.state.dossiers_root
        self.addCleanup(setattr, app.state, "dossiers_root", previous)
        app.state.dossiers_root = self.root
        self.client = TestClient(app)
        paper = Source(source_id="S1", provider="fixture", title="Crack detection", abstract=EXTRACT, published="2020")
        found = CollectionResult([], [Candidate("S1", paper)], [], [])
        self.start(patch("src.graph.collect_candidates", return_value=found))
        self.dossier_id = dossiers.create_dossier(self.root, "Entreprise Fictive")
        self.assertIsNone(dossiers.save_document(self.root, self.dossier_id, "spec.pdf", PDF))
        self.client.post(f"/dossiers/{self.dossier_id}/envoi")
        self.client.post(f"/consultant/{self.dossier_id}/profil", data=PROFILE)
        self.assertEqual(self.art(), [extract(EXTRACT)])

    def review(self) -> graph.SearchReview:
        return graph.read_search_results(dossiers.database_path(self.root), self.dossier_id)

    def art(self) -> list:
        return self.review().report["art"]

    def page(self, path: str = "brouillon") -> str:
        return html.unescape(self.client.get(f"/consultant/{self.dossier_id}/{path}").text)

    def rewrite(self, version: str | None = None):
        data = {"version": self.review().version if version is None else version}
        return self.client.post(f"/consultant/{self.dossier_id}/reformulation", data=data, follow_redirects=False)

    def test_rewritten_sentence_keeps_its_source_and_is_marked_everywhere(self) -> None:
        self.assertIn("Reformuler l'état de l'art en français", self.page())
        self.assertEqual(self.rewrite().status_code, 303)
        self.assertEqual(self.art(), [GeneratedText(text=FRENCH, original=extract(EXTRACT), model=MODEL)])
        page = self.page()
        self.assertIn(f"{FRENCH}</a> (reformulé par {MODEL})", page)
        self.assertNotIn("Reformuler l'état de l'art en français", page)
        self.assertIn(f"<mark>{EXTRACT}</mark>", self.page("brouillon?phrase=verrou-art-1"))
        self.assertIn("État de l'art reformulé en français (phrases reformulées : 1, extraits gardés : 0)", self.page("historique"))
        exported = self.client.get(f"/consultant/{self.dossier_id}/rapport.docx").content
        lines = [paragraph.text for paragraph in Document(io.BytesIO(exported)).paragraphs]
        self.assertIn(f"[S1] (S1-p1, reformulé par {MODEL}) {FRENCH}", lines)

    def test_client_text_is_never_sent(self) -> None:
        self.rewrite()
        sent = json.dumps(json.loads(self.post.call_args.args[2]), ensure_ascii=False)
        self.assertIn(EXTRACT, sent)
        for private in (LOCK, "Entreprise Fictive", self.dossier_id):
            self.assertNotIn(private, sent)

    def test_validated_report_must_be_validated_again(self) -> None:
        self.assertTrue(dossiers.validate_report(self.root, self.dossier_id, self.review().version))
        self.rewrite()
        self.assertFalse(self.review().validated)
        self.assertIsNone(dossiers.get_dossier(self.root, self.dossier_id)["valide_le"])

    def test_failure_or_refusal_changes_nothing_and_says_why(self) -> None:
        before = self.review()
        self.check.return_value = "non_faite"
        refused = self.rewrite()
        self.post.side_effect = SearchError("HTTP 429", 429)
        (next((self.root / "llm-cache").iterdir())).unlink()
        failed = self.rewrite()
        for response, message in ((refused, "vérification impossible"), (failed, "limite d'utilisation")):
            self.assertEqual(response.status_code, 503)
            self.assertIn(message, html.unescape(response.text))
        self.assertEqual(self.review(), before)

    def test_report_changed_meanwhile_is_not_overwritten(self) -> None:
        self.assertEqual(self.rewrite("ancienne").status_code, 503)
        self.post.assert_not_called()

        def answer_late(*_):
            edited = dossiers.edit_report(self.root, self.dossier_id, self.review().version, "operation-heures", "120 h.")
            self.assertTrue(edited)
            return reply(FRENCH)

        self.post.side_effect = answer_late
        self.assertEqual(self.rewrite().status_code, 503)
        self.assertEqual(self.art(), [extract(EXTRACT)])
        self.assertEqual(self.review().report["heures"], [ConsultantText(text="120 h.")])

    def test_consultant_corrects_or_undoes_a_rewritten_sentence(self) -> None:
        self.rewrite()
        for text, expected in (
            (FRENCH, GeneratedText(text=FRENCH, original=extract(EXTRACT), model=MODEL)),
            ("Texte corrigé.", ConsultantText(text="Texte corrigé.", original=extract(EXTRACT))),
            (EXTRACT, extract(EXTRACT)),
        ):
            version = self.review().version
            self.assertTrue(dossiers.edit_report(self.root, self.dossier_id, version, "verrou-art-1", text))
            self.assertEqual(self.art(), [expected])

    def test_without_a_model_the_page_does_not_change(self) -> None:
        with patch.dict(os.environ, {"LLM_BASE_URL": ""}):
            self.assertNotIn("Reformuler", self.page())
            self.assertIn("aucun modèle n'est configuré", html.unescape(self.rewrite().text))


if __name__ == "__main__":
    unittest.main()
