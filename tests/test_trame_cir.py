import unittest
from unittest.mock import Mock

from src.generation.cir import EMPTY, SECTIONS, extract, render_sections
from src.models import (
    EvidenceClaim,
    Passage,
    PassageRef,
    ProjectProfile,
    ReportSentence,
    Source,
)
from src.search.rerank import source_passages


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
        draft = dict(render_sections(cells, [self.doc]))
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
            for _, body in render_sections(cells, [doc]):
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
