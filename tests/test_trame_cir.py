import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from docx import Document

from src.generation.cir import (
    EMPTY,
    SECTIONS,
    TEMPLATES,
    build_draft,
    edit_cells,
    extract,
    render_sections,
)
from src.generation.report import create_report, render_markdown, write_docx
from src.ingestion import RuleBasedProfileExtractor, ingest_directory
from src.models import (
    EvidenceClaim,
    Passage,
    PassageRef,
    ProjectProfile,
    ReportSentence,
    Source,
)
from src.run import DOSSIERS
from src.search.collection import Candidate
from src.search.rerank import RankedCandidate, source_passages


class CirDraftTest(unittest.TestCase):
    def setUp(self):
        self.doc = Passage(
            passage_id="D-p1",
            source_id="D",
            origin="document",
            page=4,
            offset=12,
            text="Mesurer les vibrations. Tester le capteur.",
        )
        ref = PassageRef(passage_id="D-p1", doc_id="D", page=4, offset=12)
        claim = EvidenceClaim(text=self.doc.text, evidence=[ref])
        self.profile = ProjectProfile(
            dossier_id="d", objective=claim, hypotheses_proposees=[claim]
        )
        self.paper = Source(
            source_id="S1",
            provider="fixture",
            title="Capteurs",
            abstract="Les vibrations sont mesurées. Les essais sont reproductibles.",
        )

    def test_every_sentence_links_to_an_exact_passage_and_appears_in_the_draft(self):
        cells = extract(self.profile, [self.doc], [self.paper])
        self.assertEqual(len(cells["objectif"]), 2)
        self.assertEqual(len(cells["art"]), 1)
        self.assertFalse(cells["tests"])
        originals = {
            (p.source_id, p.passage_id): p.text
            for p in [self.doc, *source_passages(self.paper)]
        }
        draft = dict(render_sections(build_draft(cells, [self.doc], [self.paper])))
        self.assertEqual(list(draft), list(SECTIONS.values()))
        self.assertIn("[D] (D-p1, p. 4)", draft["1. Contexte général"])
        body = "\n".join(draft.values())
        for sentences in cells.values():
            for sentence in sentences:
                self.assertIsInstance(sentence, ReportSentence)
                self.assertIn(
                    sentence.text, originals[sentence.source_id, sentence.passage_id]
                )
                self.assertIn(f"[{sentence.source_id}] ({sentence.passage_id}", body)
                self.assertIn(sentence.text, body)

    def test_missing_or_mismatched_evidence_is_never_printed(self):
        for changes in (
            {"page": None},
            {"page": 5},
            {"text": "Autre texte"},
            {"offset": 0},
            {"source_id": "X"},
        ):
            doc = self.doc.model_copy(update=changes)
            cells = extract(self.profile, [doc], [])
            self.assertFalse(any(cells.values()))
            for _, body in render_sections(build_draft(cells, [doc], [])):
                self.assertIn(EMPTY, body)
                self.assertNotIn("vibrations", body)

    def test_consultant_input_is_not_a_quotation(self):
        self.profile.objective = EvidenceClaim(origin="consultant", text=self.doc.text)
        self.assertFalse(extract(self.profile, [self.doc], [])["objectif"])

    def test_reranker_only_receives_the_three_best_bm25_sentences(self):
        self.paper.abstract += (
            " Le capteur est étalonné au repos. Cette étude porte sur la température."
        )
        scorer = Mock(return_value=[0.1, 0.9, 0.4])
        cells = extract(self.profile, [], [self.paper], scorer)
        shortlist = scorer.call_args.args[1]
        self.assertEqual(len(shortlist), 3)
        self.assertEqual(
            shortlist[0], extract(self.profile, [], [self.paper])["art"][0].text
        )
        self.assertEqual(cells["art"][0].text, shortlist[1])

    def test_the_draft_keeps_every_text_of_the_templates(self):
        empty = {key: [] for key in extract(self.profile, [], [])}
        for name, (title, body) in zip(
            SECTIONS, render_sections(build_draft(empty, [], [])), strict=True
        ):
            template = TEMPLATES.get_template(name + ".j2")
            self.assertEqual(title, SECTIONS[name])
            self.assertEqual(body, template.render(cell=lambda *_: EMPTY))

    def test_every_displayed_sentence_leads_to_a_passage_with_its_exact_text(self):
        patent = Source(
            source_id="R1-S1",
            provider="epo_ops",
            title="Procédé de contrôle",
            patent_number="EP1",
        )
        displayed = 0
        for name, path in DOSSIERS.items():
            documents = ingest_directory(path, dossier_id=name).documents
            passages = [p for document in documents for p in document.passages]
            texts = {
                (p.source_id, p.passage_id): p.text
                for p in (
                    *passages,
                    *source_passages(self.paper),
                    *source_passages(patent),
                )
            }
            profile = RuleBasedProfileExtractor().extract(name, documents)
            cells = extract(profile, passages, [self.paper, patent])
            draft = build_draft(cells, passages, [self.paper, patent])
            sentences = [s for part in draft for c in part.cells for s in c.sentences]
            for s in sentences:
                self.assertEqual(
                    (s.passage.source_id, s.passage.passage_id),
                    (s.source_id, s.passage_id),
                )
                self.assertEqual(s.passage.text, texts[s.source_id, s.passage_id])
                self.assertIn(s.text, s.passage.text)
            self.assertEqual(len({s.sentence_id for s in sentences}), len(sentences))
            displayed += len(sentences)
        self.assertGreater(displayed, 0)

    def test_a_sentence_without_its_passage_is_reported(self):
        for changes in (
            {"passage_id": "D-p9"},
            {"source_id": "X"},
            {"text": "Phrase absente du passage."},
        ):
            with self.subTest(changes):
                cells = extract(self.profile, [self.doc], [])
                cells["objectif"] = [cells["objectif"][0].model_copy(update=changes)]
                draft = build_draft(cells, [self.doc], [self.paper])
                context = next(p for p in draft if p.title == SECTIONS["contexte"])
                self.assertIsNone(context.cells[1].sentences[0].passage)
                body = dict(render_sections(draft))[SECTIONS["contexte"]]
                self.assertIn(", passage introuvable) «", body)

    def test_word_passage_is_located_by_its_section(self):
        cells = extract(self.profile, [self.doc], [])
        word = self.doc.model_copy(update={"page": None, "section": "Objectif"})
        body = dict(render_sections(build_draft(cells, [word], [])))
        self.assertIn(
            "[D] (D-p1, section « Objectif ») « Tester le capteur. »",
            body[SECTIONS["contexte"]],
        )

    def test_consultant_text_is_never_exported_as_a_quotation(self):
        cells = extract(self.profile, [self.doc], [self.paper])
        cells = edit_cells(cells, "contexte-objectif-2", "Essayer le capteur.")
        cells = edit_cells(cells, "resume-transfert", "Transférable.")
        body = "\n".join(body for _, body in render_sections(build_draft(cells, [self.doc], [self.paper])))
        self.assertIn("[D] (D-p1, p. 4, reformulé par le consultant) Essayer le capteur.", body)
        self.assertIn("\nTransférable.", body)
        self.assertNotIn("« Essayer", body)
        self.assertNotIn("« Transférable", body)

    def test_markdown_and_word_have_the_same_content_as_the_draft(self):
        ranked = [RankedCandidate(Candidate("S1", self.paper), 1.0, 1)]
        report = create_report("d", "Titre", self.profile, ranked, passages=[self.doc])
        draft = build_draft(report.sections, [self.doc], [self.paper])
        expected = [
            line
            for title, body in render_sections(draft)
            for line in (title, *body.split("\n"))
            if line
        ]
        self.assertIn("[D] (D-p1, p. 4) « Tester le capteur. »", expected)
        self.assertIn("[S1] (S1-p1) « Les vibrations sont mesurées. »", expected)
        with tempfile.TemporaryDirectory() as folder:
            path = write_docx(report, Path(folder) / "rapport.docx")
            word = [p.text for p in Document(str(path)).paragraphs]
        markdown = [
            line.removeprefix("## ")
            for line in render_markdown(report).split("\n")
            if line
        ]
        for lines in (word, markdown):
            start = lines.index(expected[0])
            self.assertEqual(lines[start : start + len(expected)], expected)
            self.assertEqual(lines[start + len(expected)], "Bibliographie")
