import unittest

from src.generation.differences import compare_notions
from src.ingestion import RuleBasedProfileExtractor, ingest_directory
from src.models import EvidenceClaim, Passage, PassageRef, ProjectProfile, Source
from src.run import DOSSIERS

TEXT = "Le degré de cure et les faux rejets varient selon la surface. Le symbole Ω est relevé."


def source(number: int, title: str, abstract: str | None = None) -> Source:
    return Source(source_id=f"S{number}", provider="fixture", title=title, abstract=abstract)


class DifferencePointsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.passage = Passage(
            passage_id="D-p1", origin="document", source_id="D", section="Contexte", offset=0, text=TEXT
        )
        reference = PassageRef(passage_id="D-p1", doc_id="D", section="Contexte", offset=0)
        self.profile = ProjectProfile(
            dossier_id="d",
            mots_cles_fr=[
                *(EvidenceClaim(text=text, evidence=[reference]) for text in ("degré de cure", "faux rejets", "surface")),
                EvidenceClaim(text="mot du consultant", origin="consultant"),
            ],
            mots_cles_en=[EvidenceClaim(text="degree of cure", origin="consultant")],
        )
        self.papers = [source(1, "Surface temperature"), source(2, "Curing", "A model of the panel.")]

    def compare(self, retained=None, others=(), english=None) -> dict:
        papers = self.papers if retained is None else retained
        notions = compare_notions(self.profile, [self.passage], papers, others, english or {})
        return {notion.sentence.text: notion for notion in notions}

    def test_notion_typed_by_the_consultant_is_not_proposed(self) -> None:
        self.assertEqual(list(self.compare()), ["degré de cure", "faux rejets", "surface"])

    def test_notion_without_english_equivalent_is_never_a_difference(self) -> None:
        # Le mot-clé anglais du profil n'est relié à aucune notion : il ne compte pas comme équivalent.
        for english in ({}, {"degré de cure": []}, {"degré de cure": ["Ω", " "]}, {"autre": ["degree of cure"]}):
            with self.subTest(english):
                self.assertEqual(self.compare(english=english)["degré de cure"].status, "non_verifiable")

    def test_notion_absent_in_both_languages_is_a_possible_difference(self) -> None:
        notion = self.compare(english={"degré de cure": ["degree of cure"]})["degré de cure"]
        self.assertEqual((notion.status, notion.retained, notion.others), ("possible", 0, 0))
        self.assertEqual(notion.english, ["degree of cure"])

    def test_notion_found_in_french_or_in_english_is_present(self) -> None:
        self.assertEqual(self.compare()["surface"].status, "presente")
        papers = [source(1, "DEGRÉS de cure"), source(2, "Autre titre", "The Degree-of-Cure model, and false reject rates.")]
        for english, notion, expected in (
            ({}, "degré de cure", 1),  # ni la casse, ni les accents, ni le « s » final ne comptent
            ({"degré de cure": ["degree of cure"]}, "degré de cure", 2),
            ({"faux rejets": ["false alarms", "false rejects"]}, "faux rejets", 1),
        ):
            with self.subTest(english):
                self.assertEqual(self.compare(papers, english=english)[notion].retained, expected)

    def test_only_whole_words_are_found(self) -> None:
        papers = [source(1, "Resurfaced roads")]
        self.assertEqual(self.compare(papers, english={"surface": ["surface"]})["surface"].status, "possible")

    def test_notion_found_only_in_other_sources_stays_possible_and_is_counted(self) -> None:
        others = [source(n, "Degree of cure in composites") for n in (3, 4)]
        notion = self.compare(others=others, english={"degré de cure": ["degree of cure"]})["degré de cure"]
        self.assertEqual((notion.status, notion.retained, notion.others), ("possible", 0, 2))

    def test_nothing_is_a_difference_without_retained_source(self) -> None:
        notions = self.compare([], english={"degré de cure": ["degree of cure"], "surface": ["surface"]})
        self.assertEqual({notion.status for notion in notions.values()}, {"non_verifiable"})

    def test_missing_passage_is_reported(self) -> None:
        self.passage = self.passage.model_copy(update={"text": "Autre texte."})
        self.assertIsNone(self.compare()["surface"].sentence.passage)

    def test_every_notion_of_the_fictional_dossiers_leads_to_its_passage(self) -> None:
        for name, path in DOSSIERS.items():
            with self.subTest(name):
                documents = ingest_directory(path, dossier_id=name).documents
                passages = [p for document in documents for p in document.passages]
                profile = RuleBasedProfileExtractor().extract(name, documents)
                notions = compare_notions(profile, passages, self.papers, [], {})
                self.assertEqual(len(notions), len(profile.mots_cles_fr))
                self.assertGreater(len(notions), 0)
                for notion in notions:
                    self.assertIn(notion.sentence.text, notion.sentence.passage.text)
                self.assertEqual(len({notion.sentence.sentence_id for notion in notions}), len(notions))


if __name__ == "__main__":
    unittest.main()
