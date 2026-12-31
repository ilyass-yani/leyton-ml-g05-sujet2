import html
import io
import re
import shutil
import sqlite3
import tempfile
import time
import unittest
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import unquote

from docx import Document
from fastapi.testclient import TestClient
from sample_files import docx_bytes, pdf_bytes

from src import graph
from src.app import dossiers
from src.app.main import app
from src.generation.cir import DraftCell, DraftSection, DraftSentence
from src.generation.differences import compare_notions
from src.models import Passage, RankedSource, Source
from src.search.collection import Candidate, CollectionResult
from src.search.providers import SearchError, SearchResult
from src.search.rerank import source_passages
from src.verification import alerte

LOCK = "Le bruit masque le signal utile."
PDF = pdf_bytes(
    [
        ["Date de début : 03/03/2025"],
        ["# Verrous", LOCK, "# Objectif", "Détecter les fissures plus tôt."],
        ["Mots-clés : fissures, bruit de mesure"],
    ]
)
VALID = {
    "objectif": "Détecter les fissures plus tôt.",
    "date_debut": "03/03/2025",
    "verrous": [LOCK],
    "mots_cles_fr": ["fissures"],
    "mots_cles_en": ["crack detection"],
}


class ConsultantTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.previous_root = app.state.dossiers_root
        app.state.dossiers_root = self.root
        self.client = TestClient(app)
        self.search_patcher = patch(
            "src.graph.collect_candidates",
            return_value=CollectionResult([], [], [], []),
        )
        self.search_patcher.start()

    def tearDown(self) -> None:
        self.search_patcher.stop()
        app.state.dossiers_root = self.previous_root
        self.tmp.cleanup()

    def send(self, name: str = "spec.pdf", data: bytes = PDF, client: str = "Entreprise Fictive") -> str:
        dossier_id = dossiers.create_dossier(self.root, client)
        self.assertIsNone(dossiers.save_document(self.root, dossier_id, name, data))
        response = self.client.post(f"/dossiers/{dossier_id}/envoi", follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        return dossier_id

    def page(self, dossier_id: str, path: str = "") -> str:
        response = self.client.get(f"/consultant/{dossier_id}{path}")
        self.assertEqual(response.status_code, 200)
        return html.unescape(response.text)

    def validate(self, dossier_id: str, **changes):
        return self.client.post(f"/consultant/{dossier_id}/profil", data=VALID | changes, follow_redirects=False)

    def listed(self, client: str) -> str:
        """Ligne du dossier de ce client dans la liste du consultant."""
        response = self.client.get("/consultant")
        self.assertEqual(response.status_code, 200)
        rows = [row for row in html.unescape(response.text).split("<tr>") if f">{client}</a>" in row]
        self.assertEqual(len(rows), 1)
        return rows[0]

    def review(self, dossier_id: str) -> graph.ProfileReview:
        return graph.read_profile(dossiers.database_path(self.root), dossier_id)

    def test_each_element_shows_its_document_and_page(self) -> None:
        page = self.page(self.send())
        self.assertIn(f">{LOCK}</textarea>", page)
        self.assertIn('value="03/03/2025"', page)
        self.assertIn('value="bruit de mesure"', page)
        for page_number in (1, 2, 3):
            self.assertRegex(page, rf"Origine :\s+spec\.pdf, page {page_number}\b")

    def test_word_document_shows_its_section(self) -> None:
        page = self.page(self.send("note.docx", docx_bytes("Verrou : le bruit masque le signal.")))
        self.assertRegex(page, r"Origine :\s+note\.docx\s")
        self.assertNotIn("note.docx, page", page)

    def test_missing_elements_are_empty_and_marked(self) -> None:
        page = self.page(self.send(data=pdf_bytes([["Compte rendu de la visite."]])))
        self.assertIn('name="date_debut" value=""', page)
        # Objectif, date, verrous, mots-clés français et anglais.
        self.assertEqual(page.count("<strong>Vide</strong>"), 5)
        self.assertNotIn("Origine :", page)

    def test_corrected_text_loses_its_reference_and_the_rest_keeps_it(self) -> None:
        dossier_id = self.send()
        response = self.validate(
            dossier_id, date_debut="04/03/2025", verrous=[LOCK, "Verrou ajouté.", "", " Verrou  ajouté. "]
        )
        self.assertEqual(response.status_code, 303)
        profile, validated = self.review(dossier_id)
        self.assertTrue(validated)
        self.assertEqual(
            [(claim.text, claim.origin, len(claim.evidence)) for claim in profile.verrous],
            [(LOCK, "document", 1), ("Verrou ajouté.", "consultant", 0)],
        )
        self.assertEqual((profile.date_debut.value, profile.date_debut.origin), (date(2025, 3, 4), "consultant"))
        self.assertEqual(profile.objective.origin, "document")
        self.assertEqual([claim.text for claim in profile.mots_cles_fr], ["fissures"])
        self.assertEqual([claim.text for claim in profile.mots_cles_en], ["crack detection"])

    def test_incomplete_profile_is_refused_and_the_input_is_kept(self) -> None:
        dossier_id = self.send()
        tomorrow = (date.today() + timedelta(days=1)).strftime("%d/%m/%Y")
        for changes, message in (
            ({"date_debut": ""}, "Date de début : indiquez"),
            ({"date_debut": "31/02/2025"}, "Date de début : indiquez"),
            ({"date_debut": "03/03/0205"}, "Date de début : indiquez"),
            ({"date_debut": tomorrow}, "Date de début : indiquez"),
            ({"verrous": ["", "  "]}, "Verrous : gardez-en entre 1 et 7 (actuellement 0)"),
            ({"verrous": [f"Verrou {n}" for n in range(8)]}, "Verrous : gardez-en entre 1 et 7 (actuellement 8)"),
            ({"mots_cles_fr": []}, "Mots-clés français : indiquez-en"),
            ({"mots_cles_en": [""]}, "Mots-clés anglais : indiquez-en"),
        ):
            with self.subTest(changes=changes):
                response = self.validate(dossier_id, objectif="Objectif réécrit.", **changes)
                page = html.unescape(response.text)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(page.count("<li>"), 1)
                self.assertIn(message, page)
                self.assertIn(">Objectif réécrit.</textarea>", page)
                self.assertIn(f'name="date_debut" value="{changes.get("date_debut", VALID["date_debut"])}"', page)
                self.assertFalse(self.review(dossier_id).validated)
        self.assertEqual(self.review(dossier_id).profile.objective.text, VALID["objectif"])

    def test_validated_profile_only_changes_once_reopened(self) -> None:
        dossier_id = self.send()
        self.validate(dossier_id)
        page = self.page(dossier_id)
        self.assertIn("<fieldset disabled>", page)
        self.assertNotIn("Valider le profil", page)

        self.assertEqual(self.validate(dossier_id, objectif="Trop tard.").status_code, 303)
        self.assertEqual(self.review(dossier_id).profile.objective.text, VALID["objectif"])

        self.client.post(f"/consultant/{dossier_id}/profil/rouvrir")
        profile, validated = self.review(dossier_id)
        self.assertFalse(validated)
        # Les corrections déjà validées sont gardées.
        self.assertEqual([claim.text for claim in profile.mots_cles_en], ["crack detection"])
        self.validate(dossier_id, objectif="Objectif corrigé.")
        profile, validated = self.review(dossier_id)
        self.assertTrue(validated)
        self.assertEqual(profile.objective.text, "Objectif corrigé.")

    def test_profile_validation_runs_parallel_search_and_persists_sources(self) -> None:
        class Provider:
            def __init__(self, name: str) -> None:
                self.name = name

            def search(self, query: str, limit: int = 10) -> list[SearchResult]:
                if self.name == "hal":
                    raise SearchError("HTTP 503")
                return [
                    SearchResult(
                        provider=self.name,
                        title="Publication fictive commune",
                        abstract="Résumé d'exemple.",
                        authors=("A. Exemple",),
                        year=2024,
                        identifier="10.1234/example",
                        url="https://doi.org/10.1234/example",
                    )
                ]

        self.search_patcher.stop()
        providers = [Provider(name) for name in ("openalex", "semantic_scholar", "arxiv", "hal")]
        crossref = Mock()
        crossref.lookup_doi.return_value = SearchResult(
            provider="crossref",
            title="Publication fictive commune",
            abstract=None,
            authors=(),
            year=2024,
            identifier="10.1234/example",
            url="https://doi.org/10.1234/example",
        )
        with (
            patch("src.graph._research_providers", return_value=providers),
            patch("src.graph.CrossrefProvider", return_value=crossref),
        ):
            dossier_id = self.send()
            self.validate(dossier_id)

        database = dossiers.database_path(self.root)
        search = graph.read_search_results(database, dossier_id)
        self.assertTrue(search.complete)
        self.assertEqual(len(search.sources), 1)
        self.assertEqual(search.sources[0].doi, "10.1234/example")
        self.assertTrue(any(": hal: HTTP 503" in error for error in search.errors))
        profile, validated = graph.read_profile(database, dossier_id)
        self.assertTrue(validated)
        self.assertEqual(profile.dossier_id, dossier_id)
        page = self.page(dossier_id)
        self.assertIn("Publication fictive commune", page)
        self.assertIn("hal: HTTP 503", page)

    def test_broadened_search_is_shown_and_survives_reopening(self) -> None:
        self.search_patcher.stop()
        provider = Mock()
        provider.name = "openalex"
        provider.search.return_value = [
            SearchResult("openalex", "Crack detection: fissures", None, (), 2020, None, None)
        ]
        with patch("src.graph._research_providers", return_value=[provider]):
            dossier_id = self.send()
            self.validate(dossier_id)
            page = self.page(dossier_id)
            self.assertIn("recherche élargie 2 fois", page)
            self.assertIn("1 → 1 → 1 sources pertinentes", page)
            self.assertIn("Peu de sources pertinentes", page)
            self.client.post(f"/consultant/{dossier_id}/profil/rouvrir")
            self.assertEqual(self.validate(dossier_id).status_code, 303)
        self.assertIn("1 → 1 → 1 sources pertinentes", self.page(dossier_id))

    def test_epo_provider_joins_search_fanout_only_when_configured(self) -> None:
        with patch("src.graph.EpoOpsProvider") as provider:
            provider.return_value.name = "epo_ops"
            provider.return_value.configured = False
            without_credentials = graph._research_providers()
            provider.return_value.configured = True
            with_credentials = graph._research_providers()

        self.assertNotIn("epo_ops", [item.name for item in without_credentials])
        self.assertIn("epo_ops", [item.name for item in with_credentials])

    def test_unknown_doi_is_excluded_and_explained_to_consultant(self) -> None:
        class Provider:
            name = "openalex"

            def search(self, _query: str, _limit: int = 10) -> list[SearchResult]:
                return [
                    SearchResult(
                        provider=self.name,
                        title="Référence inventée",
                        abstract="Résumé.",
                        authors=(),
                        year=2024,
                        identifier="10.9999/inexistant",
                        url=None,
                    )
                ]

        self.search_patcher.stop()
        crossref = Mock()
        crossref.lookup_doi.return_value = None
        with (
            patch("src.graph._research_providers", return_value=[Provider()]),
            patch("src.graph.CrossrefProvider", return_value=crossref),
        ):
            dossier_id = self.send()
            self.validate(dossier_id)

        search = graph.read_search_results(dossiers.database_path(self.root), dossier_id)
        self.assertEqual(search.sources, [])
        self.assertTrue(any("absent du registre Crossref" in item for item in search.warnings))
        self.assertIn("absent du registre Crossref", self.page(dossier_id))

    def test_patent_result_shows_number_abstract_and_espacenet_link(self) -> None:
        class PatentProvider:
            name = "epo_ops"

            def search(self, _query: str, _limit: int = 10) -> list[SearchResult]:
                return [
                    SearchResult(
                        provider=self.name,
                        title="Imaging for inspection",
                        abstract="Résumé du brevet.",
                        authors=(),
                        year=2022,
                        identifier="EP1234567A1",
                        url="https://worldwide.espacenet.com/patent/search?q=pn%3DEP1234567A1",
                        published="2022-03-17",
                    )
                ]

        self.search_patcher.stop()
        with patch("src.graph._research_providers", return_value=[PatentProvider()]):
            dossier_id = self.send()
            self.validate(dossier_id)

        page = self.page(dossier_id)
        self.assertIn("Brouillon CIR 2025", page)
        self.assertIn("EP1234567A1", page)
        self.assertIn("2022-03-17", page)
        self.assertIn("Sources retenues, les plus proches du verrou en tête", page)
        self.assertRegex(page, r"(?s)Score : -?\d+\.\d{3}</strong>.*?Passage \(résumé\) : <q>Résumé du brevet\.</q>")
        self.assertIn("Résumé du brevet.", page)
        self.assertIn("Voir sur Espacenet", page)
        self.assertIn("worldwide.espacenet.com", page)

    def test_future_search_source_is_excluded_and_explained_to_consultant(self) -> None:
        class Provider:
            def __init__(self, name: str) -> None:
                self.name = name

            def search(self, _query: str, _limit: int = 10) -> list[SearchResult]:
                return [
                    SearchResult(
                        provider=self.name,
                        title="Publication future fictive",
                        abstract="Résumé.",
                        authors=(),
                        year=2026,
                        identifier="10.1234/future",
                        url=None,
                    )
                ]

        self.search_patcher.stop()
        providers = [Provider(name) for name in ("openalex", "semantic_scholar", "arxiv", "hal")]
        with patch("src.graph._research_providers", return_value=providers):
            dossier_id = self.send()
            self.validate(dossier_id)

        search = graph.read_search_results(dossiers.database_path(self.root), dossier_id)
        self.assertTrue(search.complete)
        self.assertEqual(search.sources, [])
        self.assertTrue(any("publication postérieure" in warning for warning in search.warnings))
        self.assertIn("publication postérieure", self.page(dossier_id))

    def test_reopening_a_profile_not_validated_changes_nothing(self) -> None:
        dossier_id = self.send()
        before = self.review(dossier_id)
        self.assertEqual(self.client.post(f"/consultant/{dossier_id}/profil/rouvrir").status_code, 200)
        self.assertEqual(self.review(dossier_id), before)

    def test_failed_analysis_keeps_the_dossier_sent_and_can_be_retried(self) -> None:
        with (
            patch("src.graph.ingest_file", side_effect=OSError("disque")),
            self.assertLogs("src.app.dossiers", "ERROR"),
        ):
            dossier_id = self.send()
            retry = self.client.post(f"/consultant/{dossier_id}/analyse")
        self.assertEqual(retry.status_code, 400)
        self.assertIn("L'analyse a échoué", html.unescape(retry.text))
        self.assertIn("Lancer l'analyse", self.page(dossier_id))
        self.assertIn("Analyse non faite", self.client.get("/consultant").text)
        # Sans profil, il n'y a rien à valider.
        self.validate(dossier_id)
        self.assertIsNone(self.review(dossier_id).profile)

        self.client.post(f"/consultant/{dossier_id}/analyse")
        self.assertIn(LOCK, self.page(dossier_id))

    def test_new_analysis_never_replaces_the_consultant_work(self) -> None:
        dossier_id = self.send()
        self.validate(dossier_id, objectif="Objectif réécrit.")
        self.client.post(f"/consultant/{dossier_id}/analyse")
        profile, validated = self.review(dossier_id)
        self.assertTrue(validated)
        self.assertEqual(profile.objective.text, "Objectif réécrit.")

    def test_list_shows_only_sent_dossiers_with_their_state(self) -> None:
        self.assertIn("Aucun dossier envoyé", self.client.get("/consultant").text)
        draft = dossiers.create_dossier(self.root, "Brouillon Fictif")
        self.validate(self.send(client="Alpha Fictif"))
        self.send(client="Beta Fictif")
        self.assertNotIn("Brouillon Fictif", self.client.get("/consultant").text)
        self.assertIn("<td>Brouillon prêt à relire</td>", self.listed("Alpha Fictif"))
        self.assertIn("<td>Profil à vérifier</td>", self.listed("Beta Fictif"))
        for dossier_id in (draft, "0" * 32):
            for page in ("", "/brouillon", "/differences", "/historique", "/rapport.docx"):
                self.assertEqual(self.client.get(f"/consultant/{dossier_id}{page}").status_code, 404)
            for action in (
                "analyse", "profil", "profil/rouvrir", "differences/anglais", "differences/choix", "brouillon/texte", "validation",
                "historique/restaurer",
            ):
                form = {"notion": "fissures", "choix": "confirme", "phrase": "verrou-verrous-1", "restauree": "x"}
                response = self.client.post(f"/consultant/{dossier_id}/{action}", data=form)
                self.assertEqual(response.status_code, 404)

    def test_list_shows_the_sending_date(self) -> None:
        dossier_id = self.send()
        with closing(sqlite3.connect(dossiers.database_path(self.root))) as db, db:
            db.execute(
                "UPDATE dossiers SET cree_le = '2025-01-10T12:00:00+00:00', envoye_le = '2025-02-20T12:00:00+00:00'"
                " WHERE id = ?",
                (dossier_id,),
            )
        self.assertIn("<td>20/02/2025</td>", self.listed("Entreprise Fictive"))

    def test_list_shows_a_missing_analysis(self) -> None:
        with (
            patch("src.graph.ingest_file", side_effect=OSError("disque")),
            self.assertLogs("src.app.dossiers", "ERROR"),
        ):
            self.send()
        self.assertIn("<td>Analyse non faite</td>", self.listed("Entreprise Fictive"))

    def test_list_shows_a_running_search(self) -> None:
        dossier_id = self.send()
        seen = []

        def search(*_args, **_kwargs) -> CollectionResult:
            # LangGraph enregistre l'état en arrière-plan : la liste peut avoir un instant de retard.
            deadline = time.monotonic() + 5
            while "Profil à vérifier" in (row := self.listed("Entreprise Fictive")) and time.monotonic() < deadline:
                time.sleep(0.02)
            seen.append(row)
            return CollectionResult([], [], [], [])

        with patch("src.graph.collect_candidates", side_effect=search):
            self.validate(dossier_id)
        self.assertIn("<td>Recherche non terminée</td>", seen[0])
        self.assertIn("<td>Brouillon prêt à relire</td>", self.listed("Entreprise Fictive"))

    def test_list_shows_an_interrupted_search_until_the_profile_is_validated_again(self) -> None:
        dossier_id = self.send()
        with patch("src.graph.collect_candidates", side_effect=RuntimeError("arrêt")), self.assertRaises(RuntimeError):
            self.validate(dossier_id)
        self.assertIn("<td>Recherche non terminée</td>", self.listed("Entreprise Fictive"))
        self.client.post(f"/consultant/{dossier_id}/profil/rouvrir")
        self.assertIn("<td>Profil à vérifier</td>", self.listed("Entreprise Fictive"))
        self.validate(dossier_id)
        self.assertIn("<td>Brouillon prêt à relire</td>", self.listed("Entreprise Fictive"))

    def test_list_keeps_the_former_state_of_a_dossier_searched_before_the_drafts(self) -> None:
        dossier_id = self.send()
        self.validate(dossier_id)
        search = graph.read_search_results(dossiers.database_path(self.root), dossier_id)
        with patch("src.graph.read_search_results", return_value=search._replace(draft=None)):
            self.assertIn("<td>Profil validé</td>", self.listed("Entreprise Fictive"))

    def test_list_opens_the_draft_when_it_exists(self) -> None:
        dossier_id = self.send()
        self.validate(dossier_id)
        draft_link = f'href="/consultant/{dossier_id}/brouillon"'
        self.assertIn(draft_link, self.listed("Entreprise Fictive"))
        self.assertIn(draft_link, self.page(dossier_id))
        self.assertIn("<h1>Brouillon CIR 2025 : Entreprise Fictive</h1>", self.page(dossier_id, "/brouillon"))

    def test_list_opens_the_profile_when_there_is_no_draft(self) -> None:
        dossier_id = self.send()
        profile_link = f'href="/consultant/{dossier_id}"'
        self.assertIn(profile_link, self.listed("Entreprise Fictive"))
        self.validate(dossier_id)
        self.client.post(f"/consultant/{dossier_id}/profil/rouvrir")
        self.assertIn(profile_link, self.listed("Entreprise Fictive"))

    def test_draft_page_shows_the_sections_and_the_empty_cells(self) -> None:
        dossier_id = self.send()
        self.validate(dossier_id)
        page = self.page(dossier_id, "/brouillon")
        self.assertRegex(page, r"<h2>1\. Contexte général</h2>\s+<h3>Situation initiale</h3>\s+<p>à compléter par le consultant</p>")
        self.assertRegex(page, rf"<h3>Difficultés identifiées</h3>\s+<p><a [^>]+>{re.escape(LOCK)}</a></p>")
        self.assertIn("Aucune phrase choisie.", page)

    def sent_with_sources(self, **changes) -> str:
        """Dossier avec un brouillon qui cite le client, une publication et un brevet."""
        self.search_patcher.stop()
        publication = SearchResult(
            provider="openalex",
            title="Crack detection: fissures",
            abstract="Crack detection was tested. Fissures were found in 12 % of the parts.",
            authors=("A. Exemple", "B. Modèle"),
            year=2021,
            identifier="10.1234/example",
            url="https://example.org/notice",
        )
        patent = SearchResult(
            provider="epo_ops",
            title="Procédé de contrôle",
            abstract=None,
            authors=(),
            year=2022,
            identifier="EP1234567A1",
            url="https://worldwide.espacenet.com/patent/search?q=pn%3DEP1234567A1",
            published="2022-03-17",
        )
        providers = [Mock(search=Mock(return_value=[found])) for found in (publication, patent)]
        providers[0].name, providers[1].name = "openalex", "epo_ops"
        crossref = Mock()
        crossref.lookup_doi.return_value = publication
        with (
            patch("src.graph._research_providers", return_value=providers),
            patch("src.graph.CrossrefProvider", return_value=crossref),
        ):
            dossier_id = self.send()
            self.validate(dossier_id, **changes)
        return dossier_id

    def sentence_links(self, dossier_id: str) -> list[tuple[str, str]]:
        """(lien, texte) de chaque phrase du brouillon."""
        pattern = rf'<a [^>]*href="(/consultant/{dossier_id}/brouillon\?phrase=[^"]+)"[^>]*>([^<]+)</a>'
        return re.findall(pattern, self.page(dossier_id, "/brouillon"))

    def source_panel(self, dossier_id: str, text: str) -> str:
        """Panneau affiché après un clic sur la phrase."""
        link = next(link for link, sentence in self.sentence_links(dossier_id) if sentence == text)
        page = html.unescape(self.client.get(link).text)
        return page[page.index('<section id="source"') :]

    def test_every_sentence_opens_its_passage_with_the_sentence_highlighted(self) -> None:
        dossier_id = self.sent_with_sources()
        links = self.sentence_links(dossier_id)
        # Résumé (3), objectif, 2 sources dans l'état de l'art, verrou.
        self.assertEqual(len(links), 7)
        for link, text in links:
            with self.subTest(link):
                self.assertIn(f"<mark>{text}</mark>", html.unescape(self.client.get(link).text))

    def test_client_sentence_shows_its_document_and_page(self) -> None:
        panel = self.source_panel(self.sent_with_sources(), LOCK)
        self.assertRegex(panel, r"<h3>Document du client</h3>\s+<p>\s+spec\.pdf, page 2, section « Verrous »\s+</p>")

    @contextmanager
    def simulated_draft(self, text: str, passage: Passage | None, source_id: str, **changes) -> Iterator[str]:
        """Dossier dont le brouillon contient une seule phrase, « test-1 »."""
        dossier_id = self.send()
        self.validate(dossier_id)
        search = graph.read_search_results(dossiers.database_path(self.root), dossier_id)
        draft = [DraftSection("Rubrique", [DraftCell("Case", [DraftSentence("test-1", text, source_id, "p1", passage)])])]
        with patch("src.graph.read_search_results", return_value=search._replace(draft=draft, **changes)):
            yield dossier_id

    def test_client_sentence_from_a_word_document_shows_its_section(self) -> None:
        # Le brouillon ne cite pas encore les Word (US-12) : la phrase est simulée.
        passage = Passage(
            passage_id="p1", origin="document", source_id="note.docx", section="Verrous", offset=0, text=f"Avant. {LOCK}"
        )
        with self.simulated_draft(LOCK, passage, "note.docx") as dossier_id:
            panel = self.source_panel(dossier_id, LOCK)
        self.assertRegex(panel, r"<p>\s+note\.docx, section « Verrous »\s+</p>")
        self.assertIn(f">Avant. <mark>{LOCK}</mark></blockquote>", panel)

    def test_unknown_sentence_gives_a_clear_error_next_to_the_draft(self) -> None:
        dossier_id = self.send()
        self.validate(dossier_id)
        for phrase in ("verrou-verrous-99", "", "<script>alert(1)</script>"):
            with self.subTest(phrase):
                response = self.client.get(f"/consultant/{dossier_id}/brouillon", params={"phrase": phrase})
                self.assertEqual(response.status_code, 404)
                self.assertIn('<p role="alert">Phrase introuvable', response.text)
                self.assertIn(LOCK, response.text)
                self.assertNotIn("<script>alert", response.text)

    def test_sentence_without_its_passage_is_never_shown_as_sourced(self) -> None:
        with self.simulated_draft(LOCK, None, "X") as dossier_id:
            self.assertIn("</a> <strong>Source introuvable</strong>", self.page(dossier_id, "/brouillon"))
            response = self.client.get(f"/consultant/{dossier_id}/brouillon?phrase=test-1")
        self.assertEqual(response.status_code, 404)
        self.assertIn('<p role="alert">Source introuvable : le passage p1', response.text)
        self.assertNotIn("<mark>", response.text)

    def test_source_can_be_read_with_the_keyboard(self) -> None:
        dossier_id = self.sent_with_sources()
        self.assertNotIn("autofocus", self.page(dossier_id, "/brouillon"))
        for link, _ in self.sentence_links(dossier_id):
            page = self.client.get(link).text
            self.assertIn('<h2 id="source-heading" tabindex="-1" autofocus>', page)
            sentence_id = link.partition("?phrase=")[2]
            self.assertIn(f'<a href="#{sentence_id}">Revenir à la phrase</a>', page)
            self.assertEqual(page.count(f'<a id="{sentence_id}" '), 1)

    def test_draft_and_source_texts_cannot_inject_html(self) -> None:
        attack = '"><script>alert(1)</script>'
        source = Source(
            source_id="S1",
            provider="hal",
            title=attack,
            authors=[attack],
            abstract=attack,
            doi=f"10.1234/{attack}",
            url="javascript:alert(1)",
        )
        patent = source.model_copy(update={"patent_number": attack, "url": f"https://example.org/{attack}"})
        document = Passage(
            passage_id="p1", origin="document", source_id=attack, page=1, section=attack, offset=0, text=attack
        )
        for passage, sources in (
            (document, []),
            (source_passages(source)[0], [source]),
            (source_passages(source)[0], [patent]),
        ):
            with (
                self.subTest(sources),
                self.simulated_draft(attack, passage, passage.source_id, sources=sources) as dossier_id,
            ):
                response = self.client.get(f"/consultant/{dossier_id}/brouillon?phrase=test-1")
                self.assertEqual(response.status_code, 200)
                self.assertIn(f"<mark>{html.escape(attack).replace('&quot;', '&#34;')}</mark>", response.text)
                self.assertNotIn("<script>alert", response.text)
                self.assertNotIn("javascript:", response.text)

    def test_publication_sentence_shows_authors_year_doi_and_exact_passage(self) -> None:
        dossier_id = self.sent_with_sources()
        text = next(text for _, text in self.sentence_links(dossier_id) if "Fissures" in text or "Crack" in text)
        panel = self.source_panel(dossier_id, text)
        for expected in (
            "<h3>Publication</h3>",
            "<dd>A. Exemple, B. Modèle</dd>",
            "<dd>2021</dd>",
            '<a href="https://doi.org/10.1234/example"',
            "<h3>Passage exact (résumé)</h3>",
        ):
            self.assertIn(expected, panel)

    def test_patent_sentence_shows_its_number_and_link(self) -> None:
        panel = self.source_panel(self.sent_with_sources(), "Procédé de contrôle")
        for expected in (
            "<h3>Brevet</h3>",
            "<dd>EP1234567A1</dd>",
            '<a href="https://worldwide.espacenet.com/patent/search?q=pn%3DEP1234567A1"',
            "<h3>Passage exact (titre)</h3>",
        ):
            self.assertIn(expected, panel)
        self.assertNotIn("DOI", panel)

    def rewrite(self, dossier_id: str, phrase: str, text: str, status: str = "alerte") -> tuple[str, Mock]:
        with patch("src.app.main.check", return_value=status) as check:
            response = self.client.post(f"/consultant/{dossier_id}/brouillon", data={"phrase": phrase, "texte": text})
        self.assertEqual(response.status_code, 200)
        return html.unescape(response.text), check

    def test_alert_is_shown_under_the_rewritten_sentence_and_nothing_is_saved(self) -> None:
        passage = Passage(
            passage_id="p1", origin="document", source_id="spec.pdf", page=2, offset=0, text=f"Avant. {LOCK}"
        )
        with self.simulated_draft(LOCK, passage, "spec.pdf") as dossier_id:
            before = self.page(dossier_id, "/brouillon?phrase=test-1")
            page, check = self.rewrite(dossier_id, "test-1", "  Le bruit ne masque rien.  ")
            check.assert_called_once_with(f"Avant. {LOCK}", LOCK, "Le bruit ne masque rien.")
            # Sous la phrase concernée, à gauche ; la source reste affichée à droite, avec le texte à corriger.
            self.assertRegex(page, rf'id="test-1"[^>]*>{LOCK}</a></p>\s+<div id="resultat" tabindex="-1"[^>]*>\s+<p><strong>Alerte')
            self.assertLess(page.index("<strong>Alerte"), page.index('<section id="source"'))
            self.assertIn(f"Avant. <mark>{LOCK}</mark>", page)
            self.assertRegex(page, r"<textarea[^>]*>Le bruit ne masque rien\.</textarea>")
            self.assertEqual(self.page(dossier_id, "/brouillon?phrase=test-1"), before)
        self.assertNotIn('id="resultat"', before)
        self.assertRegex(before, rf"<textarea[^>]*>{LOCK}</textarea>")

    def test_only_the_verified_sentence_gets_the_result(self) -> None:
        dossier_id = self.sent_with_sources()
        links = self.sentence_links(dossier_id)
        self.assertGreater(len(links), 1)
        chosen = links[-1][0].partition("?phrase=")[2]
        page, _ = self.rewrite(dossier_id, chosen, "Autre phrase.")
        self.assertEqual(page.count('id="resultat"'), 1)
        self.assertIn(f'id="{chosen}"', page[: page.index('id="resultat"')].rpartition("<a ")[2])

    def test_each_result_has_its_own_message(self) -> None:
        dossier_id = self.sent_with_sources()
        phrase = self.sentence_links(dossier_id)[0][0].partition("?phrase=")[2]
        messages = {
            "alerte": "<strong>Alerte</strong>",
            "sans_alerte": "Aucune alerte",
            "identique": "Phrase inchangée",
            "non_faite": "<strong>Vérification non faite</strong>",
        }
        for status, message in messages.items():
            with self.subTest(status):
                page, _ = self.rewrite(dossier_id, phrase, "Autre phrase.", status)
                self.assertEqual([m for m in messages.values() if m in page], [message])

    def test_without_the_model_the_page_never_says_no_alert(self) -> None:
        dossier_id = self.sent_with_sources()
        phrase = self.sentence_links(dossier_id)[0][0].partition("?phrase=")[2]
        alerte._load.cache_clear()
        with patch.object(alerte, "MODEL_DIR", self.root / "absent"), self.assertLogs(alerte.LOGGER, "WARNING"):
            response = self.client.post(f"/consultant/{dossier_id}/brouillon", data={"phrase": phrase, "texte": "Autre."})
        self.assertEqual(response.status_code, 200)
        self.assertIn("<strong>Vérification non faite</strong>", response.text)
        self.assertNotIn("Aucune alerte", response.text)

    def test_empty_unknown_or_unsourced_sentence_is_not_verified(self) -> None:
        with self.simulated_draft(LOCK, None, "X") as dossier_id, patch("src.app.main.check") as check:
            url = f"/consultant/{dossier_id}/brouillon"
            self.assertNotIn("<textarea", self.client.get(f"{url}?phrase=test-1").text)
            for phrase, message in (("test-1", "Source introuvable"), ("test-9", "Phrase introuvable")):
                response = self.client.post(url, data={"phrase": phrase, "texte": "Autre."})
                self.assertEqual(response.status_code, 404)
                self.assertIn(f'<p role="alert">{message}', response.text)
        dossier_id = self.sent_with_sources()
        phrase = self.sentence_links(dossier_id)[0][0].partition("?phrase=")[2]
        with patch("src.app.main.check", check):
            response = self.client.post(f"/consultant/{dossier_id}/brouillon", data={"phrase": phrase, "texte": "  "})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('id="resultat"', response.text)
        check.assert_not_called()

    def test_rewritten_text_cannot_inject_html(self) -> None:
        dossier_id = self.sent_with_sources()
        phrase = self.sentence_links(dossier_id)[0][0].partition("?phrase=")[2]
        with patch("src.app.main.check", return_value="alerte"):
            response = self.client.post(
                f"/consultant/{dossier_id}/brouillon",
                data={"phrase": phrase, "texte": "</textarea><script>alert(1)</script>"},
            )
        self.assertNotIn("<script>alert", response.text)
        self.assertEqual(response.text.count("&lt;script&gt;alert(1)"), 2)

    def version(self, dossier_id: str) -> str:
        """Version du rapport, telle que la page ouverte l'envoie."""
        return re.search(r'name="version" value="([^"]+)"', self.page(dossier_id, "/brouillon")).group(1)

    def edit(self, dossier_id: str, phrase: str, text: str = "", version: str | None = None, **form):
        with patch("src.app.main.check", return_value="alerte"):
            return self.client.post(
                f"/consultant/{dossier_id}/brouillon/texte",
                data={"phrase": phrase, "texte": text, "version": version or self.version(dossier_id)} | form,
            )

    def confirm_report(self, dossier_id: str, version: str | None = None):
        return self.client.post(
            f"/consultant/{dossier_id}/validation", data={"version": version or self.version(dossier_id)}
        )

    def test_edited_sentence_is_saved_marked_and_compared_to_its_passage(self) -> None:
        dossier_id = self.sent_with_sources()
        response = self.edit(dossier_id, "verrou-verrous-1", "  Le bruit  ne masque rien. ")
        self.assertEqual(response.status_code, 200)
        page = html.unescape(response.text)
        self.assertIn("Phrase enregistrée dans le rapport.", page)
        self.assertIn("<strong>Alerte</strong>", page)
        # Le passage d'origine reste affiché, avec l'extrait que la phrase remplace.
        self.assertIn(f"<mark>{LOCK}</mark>", page)
        self.assertIn(f"Phrase d'origine : <q>{LOCK}</q>", page)
        page = self.page(dossier_id, "/brouillon")
        # Aussi dans le résumé, qui reprend le premier verrou.
        self.assertEqual(page.count(">Le bruit ne masque rien.</a> (modifié par le consultant)"), 2)
        self.assertNotIn(f">{LOCK}</a>", page)

        self.edit(dossier_id, "verrou-verrous-1", LOCK)
        page = self.page(dossier_id, "/brouillon")
        self.assertEqual(page.count(f">{LOCK}</a>"), 2)
        self.assertNotIn("modifié par le consultant", page)

    def test_empty_cell_is_filled_without_any_source(self) -> None:
        dossier_id = self.sent_with_sources()
        self.assertEqual(self.edit(dossier_id, "resume-transfert", "Transférable au bâtiment.").status_code, 200)
        page = self.page(dossier_id, "/brouillon")
        self.assertIn(">Transférable au bâtiment.</a> (saisi par le consultant)", page)
        self.assertNotIn("Source introuvable", page)
        panel = self.source_panel(dossier_id, "Transférable au bâtiment.")
        self.assertIn("il n'a pas de source", panel)
        self.assertNotIn("<mark>", panel)
        self.assertNotIn("Comparer au passage", panel)

    def test_removed_sentence_leaves_an_empty_cell(self) -> None:
        dossier_id = self.sent_with_sources()
        self.assertEqual(self.edit(dossier_id, "verrou-verrous-1", retirer="1").status_code, 200)
        self.assertNotIn(LOCK, self.page(dossier_id, "/brouillon"))
        self.assertIn('id="verrou-verrous"', self.page(dossier_id, "/brouillon"))

    def test_blank_text_never_removes_a_sentence(self) -> None:
        dossier_id = self.sent_with_sources()
        self.assertEqual(self.edit(dossier_id, "verrou-verrous-1", "  ").status_code, 200)
        self.assertIn(LOCK, self.page(dossier_id, "/brouillon"))

    def test_report_is_only_validated_on_request_and_an_edit_cancels_it(self) -> None:
        dossier_id = self.sent_with_sources()
        self.assertIn("Brouillon non validé.", self.page(dossier_id, "/brouillon"))
        self.assertIn("<td>Brouillon prêt à relire</td>", self.listed("Entreprise Fictive"))
        self.assertEqual(self.confirm_report(dossier_id).status_code, 200)
        page = self.page(dossier_id, "/brouillon")
        self.assertRegex(page, r"<strong>Rapport validé</strong> le \d\d/\d\d/\d{4}")
        self.assertNotIn("Valider le rapport", page)
        self.assertIn("<td>Rapport validé</td>", self.listed("Entreprise Fictive"))
        # Le texte enregistré n'a pas changé : la validation reste.
        self.edit(dossier_id, "verrou-verrous-1", LOCK)
        self.assertIn("<td>Rapport validé</td>", self.listed("Entreprise Fictive"))

        self.edit(dossier_id, "verrou-verrous-1", "Autre verrou.")
        self.assertIn("Brouillon non validé.", self.page(dossier_id, "/brouillon"))
        self.assertIsNone(dossiers.get_dossier(self.root, dossier_id)["valide_le"])
        self.confirm_report(dossier_id)
        self.assertIn("<td>Rapport validé</td>", self.listed("Entreprise Fictive"))

    def test_outdated_page_changes_nothing_and_keeps_the_typed_text(self) -> None:
        dossier_id = self.sent_with_sources()
        old = self.version(dossier_id)
        self.edit(dossier_id, "verrou-verrous-1", "Première correction.")
        attack = "<script>alert(1)</script>"
        for response in (
            self.edit(dossier_id, "verrou-verrous-1", attack, version=old),
            self.confirm_report(dossier_id, version=old),
        ):
            self.assertEqual(response.status_code, 409)
            self.assertIn("Rien n'a été enregistré", response.text)
            self.assertIn("Première correction.", response.text)
            self.assertNotIn(attack, response.text)
            # Les liens et formulaires de cette page de refus restent ceux du brouillon.
            self.assertIn(f'href="/consultant/{dossier_id}/brouillon?phrase=', response.text)
            self.assertNotIn("/texte/texte", response.text)
        self.assertIn("&lt;script&gt;", self.edit(dossier_id, "verrou-verrous-1", attack, version=old).text)
        self.assertFalse(graph.read_search_results(dossiers.database_path(self.root), dossier_id).validated)

    def test_unknown_place_in_the_report_is_refused(self) -> None:
        dossier_id = self.sent_with_sources()
        before = self.version(dossier_id)
        for phrase in ("verrou-verrous-9", "verrou-verrous-0", "verrou-verrous-x", "verrou-inconnu", "x", "verrou-art-²"):
            with self.subTest(phrase):
                self.assertEqual(self.edit(dossier_id, phrase, "Texte.").status_code, 409)
        self.assertEqual(self.version(dossier_id), before)

    def history_rows(self, dossier_id: str) -> list[tuple[str, str, str]]:
        """(lien, changement, état) de chaque version, la plus récente d'abord."""
        pattern = (
            r'<td><a href="([^"#]+)#version"[^>]*>Version \d+</a></td>\s+<td>\d\d/\d\d/\d{4} à [\d:]{8}</td>'
            r"\s+<td>([^<]+)</td>\s+<td>([^<]+)</td>"
        )
        return re.findall(pattern, self.page(dossier_id, "/historique"))

    def test_history_lists_shows_and_restores_the_versions(self) -> None:
        dossier_id = self.sent_with_sources()
        self.edit(dossier_id, "verrou-verrous-1", "Autre <b>verrou</b>.")
        self.confirm_report(dossier_id)
        self.assertIn(f'href="/consultant/{dossier_id}/historique"', self.page(dossier_id, "/brouillon"))
        rows = self.history_rows(dossier_id)
        self.assertEqual(
            [row[1:] for row in rows],
            [
                ("Rapport validé", "Validé (version actuelle)"),
                ("Phrase modifiée", "Brouillon"),
                ("Brouillon généré", "Brouillon"),
            ],
        )
        self.assertNotIn("Restaurer cette version", self.client.get(rows[0][0]).text)
        self.assertIn("Aucun texte.", self.client.get(rows[0][0]).text)
        edited = self.client.get(rows[1][0]).text
        self.assertIn(f"<del>{LOCK}</del>", edited)
        self.assertIn("<ins>Autre &lt;b&gt;verrou&lt;/b&gt;.</ins>", edited)
        first = self.client.get(rows[2][0]).text
        self.assertIn(f"<p>{LOCK}</p>", first)
        self.assertNotIn("Ce qui a changé", first)

        form = dict(re.findall(r'name="(version|restauree)" value="([^"]+)"', first))
        response = self.client.post(f"/consultant/{dossier_id}/historique/restaurer", data=form)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Brouillon non validé.", response.text)
        self.assertIn(f">{LOCK}</a>", response.text)
        self.assertEqual(self.history_rows(dossier_id)[0][1:], ("Version 1 restaurée", "Brouillon (version actuelle)"))
        # La même page, devenue périmée, ne restaure plus rien.
        response = self.client.post(f"/consultant/{dossier_id}/historique/restaurer", data=form)
        self.assertEqual(response.status_code, 409)
        self.assertIn("Rien n'a été restauré", html.unescape(response.text))
        self.assertEqual(len(self.history_rows(dossier_id)), 4)

    def test_history_without_a_report_and_unknown_version(self) -> None:
        dossier_id = self.send()
        self.assertIn("Aucune version", self.page(dossier_id, "/historique"))
        self.assertEqual(self.client.get(f"/consultant/{dossier_id}/historique?version=x").status_code, 404)

    def test_work_done_before_reopening_the_profile_can_be_restored(self) -> None:
        dossier_id = self.sent_with_sources()
        self.edit(dossier_id, "verrou-verrous-1", "Autre verrou.")
        self.client.post(f"/consultant/{dossier_id}/profil/rouvrir")
        self.assertIn(f'href="/consultant/{dossier_id}/historique"', self.page(dossier_id))
        page = self.client.get(self.history_rows(dossier_id)[0][0]).text
        form = dict(re.findall(r'name="(version|restauree)" value="([^"]+)"', page))
        response = self.client.post(f"/consultant/{dossier_id}/historique/restaurer", data=form)
        self.assertIn(">Autre verrou.</a>", response.text)

    def export(self, dossier_id: str) -> tuple[str, str, list[tuple[str, str]]]:
        """(nom du fichier, en-tête de page, [(style, texte)]) du Word exporté."""
        response = self.client.get(f"/consultant/{dossier_id}/rapport.docx")
        self.assertEqual(response.status_code, 200)
        name = unquote(response.headers["content-disposition"].partition("UTF-8''")[2])
        word = Document(io.BytesIO(response.content))
        return name, word.sections[0].header.paragraphs[0].text, [(p.style.name, p.text) for p in word.paragraphs]

    def test_word_export_keeps_the_structure_the_edits_and_the_bibliography(self) -> None:
        dossier_id = self.sent_with_sources()
        self.edit(dossier_id, "verrou-verrous-1", "Verrou reformulé.")
        self.edit(dossier_id, "resume-transfert", "Transférable\x00 au béton.")
        self.assertIn(f'href="/consultant/{dossier_id}/rapport.docx"', self.page(dossier_id, "/brouillon"))
        _, _, paragraphs = self.export(dossier_id)
        draft = graph.read_search_results(dossiers.database_path(self.root), dossier_id).draft
        self.assertEqual(
            [text for style, text in paragraphs if style == "Heading 1"], [s.title for s in draft] + ["Bibliographie"]
        )
        self.assertEqual(
            [text for style, text in paragraphs if style == "Heading 2"], [c.label for s in draft for c in s.cells]
        )
        texts = [text for _, text in paragraphs]
        self.assertIn("[spec.pdf] (spec.pdf-p0002, p. 2, reformulé par le consultant) Verrou reformulé.", texts)
        self.assertIn("Transférable au béton.", texts)
        self.assertIn("à compléter par le consultant", texts)
        entries = texts[texts.index("Bibliographie") + 1 :]
        self.assertEqual(len(entries), 2)
        publication, patent = sorted(entries, key=lambda entry: "Brevet" in entry)
        self.assertIn("A. Exemple, B. Modèle (2021). Crack detection: fissures.", publication)
        self.assertIn("DOI : 10.1234/example", publication)
        self.assertIn("Brevet EP1234567A1", patent)
        self.assertNotIn("DOI", patent)
        # Chaque source citée dans le texte est dans la bibliographie.
        for source_id in {s.source_id for section in draft for c in section.cells for s in c.sentences if s.passage}:
            if not source_id.startswith(dossier_id):
                self.assertTrue(any(f"[{source_id}]" in entry for entry in entries), source_id)

    def test_word_export_is_marked_as_a_draft_until_the_report_is_validated(self) -> None:
        dossier_id = self.sent_with_sources()
        name, header, paragraphs = self.export(dossier_id)
        self.assertEqual(name, "Rapport CIR - Entreprise Fictive - brouillon.docx")
        self.assertIn("BROUILLON", header)
        self.assertTrue(paragraphs[1][1].startswith("Brouillon"))

        self.confirm_report(dossier_id)
        name, header, paragraphs = self.export(dossier_id)
        self.assertEqual(name, "Rapport CIR - Entreprise Fictive.docx")
        self.assertEqual(header, "")
        self.assertTrue(paragraphs[1][1].startswith("Rapport validé"))
        self.assertNotIn("brouillon", " ".join(text for _, text in paragraphs).casefold())

        self.edit(dossier_id, "verrou-verrous-1", "Autre verrou.")
        self.assertIn("BROUILLON", self.export(dossier_id)[1])

    def test_word_export_needs_a_draft(self) -> None:
        response = self.client.get(f"/consultant/{self.send()}/rapport.docx")
        self.assertEqual(response.status_code, 404)
        self.assertIn("Ce dossier n'a pas de brouillon", html.unescape(response.text))

    def test_draft_page_says_when_there_is_no_draft(self) -> None:
        dossier_id = self.send()
        for step in ("profil à vérifier", "profil rouvert"):
            with self.subTest(step):
                # Avec `?phrase=` : page restée ouverte pendant que le profil est rouvert.
                for query in ("", "?phrase=verrou-verrous-1"):
                    response = self.client.get(f"/consultant/{dossier_id}/brouillon{query}")
                    self.assertEqual(response.status_code, 404)
                    self.assertIn("Ce dossier n'a pas de brouillon", html.unescape(response.text))
            self.validate(dossier_id)
            self.client.post(f"/consultant/{dossier_id}/profil/rouvrir")

    def notion_group(self, page: str, title: str) -> str:
        """Partie de la page des différences qui commence par ce titre."""
        return page.partition(f"<h2>{title}")[2].partition("<h2")[0]

    def test_differences_page_sorts_the_notions_and_opens_their_passage(self) -> None:
        dossier_id = self.sent_with_sources(mots_cles_fr=["fissures", "bruit de mesure", "mot ajouté"])
        link = f'href="/consultant/{dossier_id}/differences"'
        self.assertIn(link, self.page(dossier_id))
        self.assertIn(link, self.page(dossier_id, "/brouillon"))
        page = self.page(dossier_id, "/differences")
        self.assertIn("<h2>Points de différence possibles (0)</h2>", page)
        present = self.notion_group(page, "Notions déjà présentes dans les sources retenues (1)")
        self.assertRegex(present, r">fissures</a>\s+<p>Présente dans 1 source sur 2\.</p>")
        self.assertIn(">bruit de mesure</a>", self.notion_group(page, "Notions non vérifiables (1)"))
        self.assertNotIn("mot ajouté", page)

        for notion, text in (("notion-1", "fissures"), ("notion-2", "bruit de mesure")):
            self.assertIn(f'<a id="{notion}" href="/consultant/{dossier_id}/differences?notion={notion}">{text}</a>', page)
            panel = self.page(dossier_id, f"/differences?notion={notion}").partition('<section id="source"')[2]
            self.assertRegex(panel, r"<h3>Document du client</h3>\s+<p>\s+spec\.pdf, page 3\b")
            self.assertIn(f"<mark>{text}</mark>", panel)
            self.assertIn(f'<a href="#{notion}">Revenir à la notion</a>', panel)
        response = self.client.get(f"/consultant/{dossier_id}/differences?notion=notion-9")
        self.assertEqual(response.status_code, 404)
        self.assertIn('<p role="alert">Notion introuvable', response.text)

    def save_english(self, dossier_id: str, notion: str, english: str):
        return self.client.post(
            f"/consultant/{dossier_id}/differences/anglais",
            data={"notion": notion, "anglais": english},
            follow_redirects=False,
        )

    def points(self, dossier_id: str) -> dict[str, dict]:
        return dossiers.list_points(self.root, dossier_id)

    def test_english_equivalents_are_saved_and_sort_the_notion_again(self) -> None:
        dossier_id = self.sent_with_sources(mots_cles_fr=["fissures", "bruit de mesure"])
        title = "Points de différence possibles (1)"
        for english, saved, group in (
            (" measurement  noise ; ;sensor noise; measurement noise", ["measurement noise", "sensor noise"], title),
            ("measurement noise; crack detection", ["measurement noise", "crack detection"], "Notions déjà présentes"),
            (" ; ", [], "Notions non vérifiables (1)"),
        ):
            with self.subTest(english):
                response = self.save_english(dossier_id, "bruit de mesure", english)
                self.assertEqual(response.status_code, 303)
                self.assertEqual(response.headers["location"], f"/consultant/{dossier_id}/differences#notion-2")
                self.assertEqual(self.points(dossier_id)["bruit de mesure"]["anglais"], saved)
                found = self.notion_group(self.page(dossier_id, "/differences"), group)
                self.assertIn(">bruit de mesure</a>", found)
                self.assertIn(f'name="anglais" value="{" ; ".join(saved)}"', found)

    def test_english_equivalents_are_refused_for_an_unknown_notion(self) -> None:
        dossier_id = self.sent_with_sources(mots_cles_fr=["fissures", "mot ajouté"])
        for notion in ("inconnue", "mot ajouté"):
            response = self.save_english(dossier_id, notion, "word")
            self.assertEqual(response.headers["location"], f"/consultant/{dossier_id}/differences")
        self.client.post(f"/consultant/{dossier_id}/profil/rouvrir")
        self.save_english(dossier_id, "fissures", "cracks")
        self.assertEqual(self.points(dossier_id), {})

    def choose(self, dossier_id: str, notion: str, choice: str):
        return self.client.post(
            f"/consultant/{dossier_id}/differences/choix",
            data={"notion": notion, "choix": choice},
            follow_redirects=False,
        )

    def test_consultant_confirms_or_rejects_a_possible_difference(self) -> None:
        dossier_id = self.sent_with_sources(mots_cles_fr=["bruit de mesure"])
        self.save_english(dossier_id, "bruit de mesure", "measurement noise")
        draft = self.page(dossier_id, "/brouillon")
        for choice, shown, button, hidden in (
            ("confirme", "<strong>Confirmé</strong>", 'value="rejete"', 'value="confirme"'),
            ("rejete", "<strong>Rejeté</strong>", 'value="confirme"', 'value="rejete"'),
        ):
            with self.subTest(choice):
                response = self.choose(dossier_id, "bruit de mesure", choice)
                self.assertEqual(response.headers["location"], f"/consultant/{dossier_id}/differences#notion-1")
                page = self.page(dossier_id, "/differences")
                self.assertIn(shown, page)
                self.assertIn(button, page)
                self.assertNotIn(hidden, page)
                # Le consultant rédige la comparaison : un point confirmé n'entre pas dans le rapport.
                self.assertEqual("Comparaison à rédiger par le consultant" in page, choice == "confirme")
                self.assertEqual(self.page(dossier_id, "/brouillon"), draft)
        self.assertEqual(self.choose(dossier_id, "bruit de mesure", "a_reconfirmer").status_code, 422)

    def test_only_a_possible_difference_can_be_chosen(self) -> None:
        dossier_id = self.sent_with_sources(mots_cles_fr=["fissures", "bruit de mesure"])
        self.save_english(dossier_id, "fissures", "cracks")
        for notion in ("fissures", "bruit de mesure", "inconnue"):  # présente, non vérifiable, absente du profil
            self.assertEqual(self.choose(dossier_id, notion, "confirme").status_code, 303)
        self.assertEqual({notion: point["choix"] for notion, point in self.points(dossier_id).items()}, {"fissures": None})

    def test_new_english_equivalents_erase_the_choice(self) -> None:
        dossier_id = self.sent_with_sources(mots_cles_fr=["bruit de mesure"])
        self.save_english(dossier_id, "bruit de mesure", "measurement noise")
        self.choose(dossier_id, "bruit de mesure", "confirme")
        for english, choice in (("measurement noise", "confirme"), ("sensor noise", None)):
            self.save_english(dossier_id, "bruit de mesure", english)
            self.assertEqual(self.points(dossier_id)["bruit de mesure"]["choix"], choice)

    def test_reopened_profile_keeps_rejections_and_asks_confirmations_again(self) -> None:
        notions = ["fissures", "bruit de mesure"]
        dossier_id, other = (self.send(client=client) for client in ("Alpha Fictif", "Beta Fictif"))
        for each in (dossier_id, other):
            self.validate(each, mots_cles_fr=notions)
            for notion, choice in zip(notions, ("confirme", "rejete")):
                dossiers.save_english(self.root, each, notion, ["word"])
                dossiers.save_choice(self.root, each, notion, choice)
        self.client.post(f"/consultant/{dossier_id}/profil/rouvrir")
        self.assertEqual(
            self.points(dossier_id),
            {
                "fissures": {"anglais": ["word"], "choix": "a_reconfirmer"},
                "bruit de mesure": {"anglais": ["word"], "choix": "rejete"},
            },
        )
        self.assertEqual(self.points(other)["fissures"]["choix"], "confirme")
        paper = Source(source_id="S1", provider="fixture", title="Autre sujet")
        with patch("src.graph.collect_candidates", return_value=CollectionResult([], [Candidate("S1", paper)], [], [])):
            self.validate(dossier_id, mots_cles_fr=notions, date_debut="03/03/2025")
        search = graph.read_search_results(dossiers.database_path(self.root), dossier_id)
        ranking = [(paper, RankedSource(source_id="S1", score=1.0, passage=source_passages(paper)[0]))]
        with patch("src.graph.read_search_results", return_value=search._replace(ranking=ranking)):
            page = self.page(dossier_id, "/differences")
            self.assertIn("<strong>À reconfirmer</strong>", page)
            self.assertIn("<strong>Rejeté</strong>", page)
            self.choose(dossier_id, "fissures", "confirme")
        self.assertEqual(self.points(dossier_id)["fissures"]["choix"], "confirme")

    def test_english_equivalents_cannot_inject_html(self) -> None:
        dossier_id = self.sent_with_sources()
        self.save_english(dossier_id, "fissures", '"><script>alert(1)</script>')
        self.assertNotIn("<script>alert", self.client.get(f"/consultant/{dossier_id}/differences").text)

    def test_possible_difference_is_never_stated_as_a_fact(self) -> None:
        dossier_id = self.sent_with_sources(mots_cles_fr=["bruit de mesure"])
        self.save_english(dossier_id, "bruit de mesure", "measurement noise")

        def compare(profile, passages, retained, others, english):
            other = retained[0].model_copy(update={"title": "Measurement noise"})
            return compare_notions(profile, passages, retained, [other], english)

        with patch("src.app.main.compare_notions", side_effect=compare):
            page = " ".join(self.page(dossier_id, "/differences").split())
        self.assertIn(
            "Point de différence possible : notion absente des titres et résumés des 2 sources retenues.", page
        )
        self.assertIn("<strong>Présente dans 1 autre source</strong> du dossier, non retenue", page)
        self.assertNotRegex(page.lower(), "nouveau|nouvelle|innovant|inédit")

    def test_differences_page_needs_a_finished_search_and_a_retained_source(self) -> None:
        dossier_id = self.send()
        response = self.client.get(f"/consultant/{dossier_id}/differences")
        self.assertEqual(response.status_code, 404)
        self.assertIn('<p role="alert">Pas encore de comparaison', response.text)
        self.assertNotIn("/differences", self.page(dossier_id))
        self.validate(dossier_id)
        self.assertIn("<strong>Aucune source retenue</strong>", self.page(dossier_id, "/differences"))
        self.client.post(f"/consultant/{dossier_id}/profil/rouvrir")
        self.validate(dossier_id, mots_cles_fr=["mot du consultant"])
        self.assertIn("Aucune notion à comparer", self.page(dossier_id, "/differences"))

    def test_list_reports_search_errors_and_missing_sources(self) -> None:
        def provider(name: str, works: bool) -> Mock:
            found = [SearchResult(name, "Crack detection: fissures", None, (), 2020, None, None)]
            search = Mock(return_value=found) if works else Mock(side_effect=SearchError("HTTP 503"))
            mock = Mock(search=search)
            mock.name = name  # `name` a un sens particulier dans le constructeur de Mock
            return mock

        errors, no_source = "Erreurs pendant la recherche.", "Aucune source retenue."
        self.search_patcher.stop()
        for client, openalex, hal, expected, absent in (
            ("Sans Erreur", True, True, [], [errors, no_source]),
            ("Une Panne", True, False, [errors], [no_source]),
            ("Tout En Panne", False, False, [errors, no_source], []),
        ):
            with self.subTest(client):
                dossier_id = self.send(client=client)
                self.assertNotIn(no_source, self.listed(client))
                # Une réponse gardée par le cas précédent cacherait la panne.
                shutil.rmtree(self.root / "search-cache", ignore_errors=True)
                providers = [provider("openalex", openalex), provider("hal", hal)]
                with patch("src.graph._research_providers", return_value=providers):
                    self.validate(dossier_id)
                row = self.listed(client)
                self.assertIn("<td>Brouillon prêt à relire</td>", row)
                for text in expected:
                    self.assertEqual(row.count(text), 1)
                for text in absent:
                    self.assertNotIn(text, row)

    def test_document_text_cannot_inject_html(self) -> None:
        page = self.client.get(
            f"/consultant/{self.send(data=pdf_bytes([['Verrou : </textarea><script>alert(1)</script>']]))}"
        ).text
        self.assertNotIn("<script>alert", page)


if __name__ == "__main__":
    unittest.main()
