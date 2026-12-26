import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document
from sample_files import pdf_bytes

from src.generation.report import (
    create_report,
    render_markdown,
    write_docx,
)
from src.ingestion.documents import (
    UnsupportedFormatError,
    _normalize_pages,
    ingest_directory,
    ingest_file,
)
from src.ingestion.profile import RuleBasedProfileExtractor
from src.models import EvidenceClaim
from src.run import run_pipeline
from src.search.collection import collect_candidates
from src.search.providers import SearchError, SearchResult
from src.search.prior_art import filter_prior_art
from src.search.queries import generate_queries
from src.search.rerank import rank_candidates, ranking_query, tokenize


class StubProvider:
    name = "fixture"

    def __init__(self) -> None:
        self.calls: list[tuple[str, int]] = []

    def search(self, query: str, limit: int = 10) -> list[SearchResult]:
        self.calls.append((query, limit))
        return [
            SearchResult(
                provider=self.name,
                title="Industrial defect detection under illumination shifts",
                abstract="An abstract about robust visual inspection and domain adaptation.",
                authors=("A. Researcher",),
                year=2024,
                identifier="fixture-record-1",
                url=None,
            ),
            SearchResult(
                provider=self.name,
                title="Duplicate title!",
                abstract="Another record describing the same subject.",
                authors=(),
                year=2024,
                identifier=None,
                url=None,
            ),
        ]


class ParallelProvider:
    def __init__(self, name: str, barrier: threading.Barrier, result: SearchResult | None) -> None:
        self.name = name
        self.barrier = barrier
        self.result = result
        self.calls = 0

    def search(self, query: str, limit: int = 10) -> list[SearchResult]:
        self.calls += 1
        if self.calls == 1:
            self.barrier.wait(timeout=3)
        if self.result is None:
            raise SearchError("provider unavailable")
        return [self.result]


class Phase2PipelineTests(unittest.TestCase):
    def test_ingests_txt_docx_and_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "notes.txt").write_text(
                "Repeated Header\nThis is a techni-\ncal investigation.", encoding="utf-8"
            )
            docx = Document()
            docx.add_paragraph("DOCX project evidence.")
            docx.save(root / "memo.docx")
            (root / "paper.pdf").write_bytes(
                pdf_bytes(
                    [
                        ["Repeated Header", "First PDF page."],
                        ["Repeated Header", "Second PDF page."],
                    ]
                )
            )

            txt = ingest_file(root / "notes.txt", "demo", chunk_size=100, overlap=10)
            word = ingest_file(root / "memo.docx", "demo")
            pdf = ingest_file(root / "paper.pdf", "demo")

        self.assertIn("technical investigation", txt.text)
        self.assertIn("Repeated Header", txt.text)
        self.assertIn("DOCX project evidence.", word.text)
        self.assertEqual(pdf.page_count, 2)
        self.assertNotIn("Repeated Header", pdf.text)
        self.assertEqual({passage.page for passage in pdf.passages}, {1, 2})

    def test_ingestion_chunks_preserve_offsets_and_skip_unknown_format(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "notes.txt").write_text(
                "alpha beta gamma delta epsilon zeta eta theta", encoding="utf-8"
            )
            (root / "ignored.bin").write_bytes(b"not a supported format")
            ingestion = ingest_directory(root, "demo", chunk_size=20, overlap=5)

            with self.assertRaises(UnsupportedFormatError):
                ingest_file(root / "ignored.bin", "demo")

        passages = ingestion.documents[0].passages
        self.assertGreater(len(passages), 1)
        self.assertTrue(all(item.source_id == passages[0].source_id for item in passages))
        self.assertEqual(passages[0].offset, 0)
        self.assertLess(passages[1].offset, len(passages[0].text) + passages[0].offset)

    def test_repeated_headers_are_removed_only_when_repeated_across_pages(self) -> None:
        pages = _normalize_pages(
            ["Header\nPage one content\nFooter", "Header\nPage two content\nFooter"]
        )
        self.assertNotIn("Header", "\n".join(pages))
        self.assertNotIn("Footer", "\n".join(pages))
        self.assertIn("Page one content", pages[0])
        self.assertEqual(_normalize_pages(["Header\nSingle page\nFooter"])[0], "Header\nSingle page\nFooter")

    def test_profile_queries_retain_evidence_and_cover_each_lock_bilingually(self) -> None:
        directory = Path(__file__).parents[1] / "data/dossiers/dev/d1-vision-industrielle"
        ingestion = ingest_directory(directory, "d1")
        profile = RuleBasedProfileExtractor().extract("d1", ingestion.documents)
        # Les mots-clés anglais ne sont pas devinés : le consultant les saisit.
        self.assertEqual(profile.mots_cles_en, [])
        profile.mots_cles_en = [
            EvidenceClaim(text=keyword, origin="consultant")
            for keyword in ("defect detection", "specular reflection", "false rejects", "microcrack")
        ]
        queries = generate_queries(profile)

        self.assertEqual(len(profile.verrous), 2)
        self.assertEqual(profile.hypotheses_testees, [])
        self.assertGreaterEqual(len(profile.hypotheses_proposees), 2)
        self.assertEqual(profile.resultats_essais, [])
        self.assertTrue(all(claim.evidence for claim in profile.verrous))
        self.assertGreaterEqual(len(queries), 5)
        self.assertLessEqual(len(queries), 15)
        self.assertEqual({query.language for query in queries}, {"fr", "en"})
        for lock_index in range(1, len(profile.verrous) + 1):
            lock_id = f"d1-lock{lock_index:02d}"
            lock_queries = [query for query in queries if query.lock_id == lock_id]
            self.assertTrue(any(query.language == "fr" for query in lock_queries))
            self.assertTrue(any(query.language == "en" for query in lock_queries))

    def test_collector_deduplicates_and_preserves_query_provenance(self) -> None:
        ingestion = ingest_directory(
            Path(__file__).parents[1] / "data/dossiers/dev/d1-vision-industrielle",
            "d1",
        )
        profile = RuleBasedProfileExtractor().extract("d1", ingestion.documents)
        provider = StubProvider()

        with tempfile.TemporaryDirectory() as directory:
            collection = collect_candidates(
                profile,
                providers=[provider],
                cache_dir=directory,
                limit_per_query=5,
            )

        self.assertGreaterEqual(len(collection.queries), 5)
        self.assertGreaterEqual(len(provider.calls), 5)
        self.assertEqual(len(collection.candidates), 2)
        self.assertEqual(collection.candidates[0].source_id, "S1")
        self.assertGreater(len(collection.candidates[0].query_ids), 1)

    def test_collector_queries_providers_in_parallel_and_merges_normalized_sources(self) -> None:
        profile = RuleBasedProfileExtractor().extract(
            "d1",
            ingest_directory(
                Path(__file__).parents[1] / "data/dossiers/dev/d1-vision-industrielle",
                "d1",
            ).documents,
        )
        barrier = threading.Barrier(4)
        providers = [
            ParallelProvider(
                "openalex",
                barrier,
                SearchResult("openalex", "A study", None, ("A. Author",), 2024, "10.1234/EXAMPLE", None),
            ),
            ParallelProvider(
                "semantic_scholar",
                barrier,
                SearchResult("semantic_scholar", "A study", "A useful abstract.", (), 2024, "https://doi.org/10.1234/example", None),
            ),
            ParallelProvider(
                "arxiv",
                barrier,
                SearchResult("arxiv", "A study", None, (), 2024, "2401.00001", None),
            ),
            ParallelProvider("hal", barrier, None),
        ]

        with tempfile.TemporaryDirectory() as directory:
            collection = collect_candidates(
                profile,
                providers=providers,
                cache_dir=directory,
                query_limit=1,
            )

        self.assertEqual(len(collection.candidates), 1)
        source = collection.candidates[0].source
        self.assertEqual(source.doi, "10.1234/example")
        self.assertEqual(source.provider, "openalex")
        self.assertEqual(source.authors, ["A. Author"])
        self.assertEqual(source.abstract, "A useful abstract.")
        self.assertEqual(source.published, "2024")
        self.assertTrue(any("hal: provider unavailable" in error for error in collection.errors))
        self.assertEqual(
            collection.stats[0].provider,
            "openalex, semantic_scholar, arxiv",
        )

    def test_collector_keeps_distinct_patents_and_filters_them_by_publication_date(self) -> None:
        profile = RuleBasedProfileExtractor().extract(
            "d1",
            ingest_directory(
                Path(__file__).parents[1] / "data/dossiers/dev/d1-vision-industrielle",
                "d1",
            ).documents,
        )

        class PatentProvider:
            name = "epo_ops"

            def search(self, _query: str, _limit: int = 10) -> list[SearchResult]:
                return [
                    SearchResult(
                        provider=self.name,
                        title="Imaging for inspection",
                        abstract="A patent abstract.",
                        authors=(),
                        year=2024,
                        identifier="EP1234567A1",
                        url="https://worldwide.espacenet.com/patent/search?q=pn%3DEP1234567A1",
                        published="2024-03-17",
                    ),
                    SearchResult(
                        provider=self.name,
                        title="Imaging for inspection",
                        abstract="A distinct patent abstract.",
                        authors=(),
                        year=2026,
                        identifier="EP7654321A1",
                        url="https://worldwide.espacenet.com/patent/search?q=pn%3DEP7654321A1",
                        published="2026-03-17",
                    ),
                ]

        with tempfile.TemporaryDirectory() as directory:
            collection = collect_candidates(
                profile,
                providers=[PatentProvider()],
                cache_dir=directory,
                query_limit=1,
            )

        self.assertEqual(len(collection.candidates), 2)
        self.assertEqual(
            {candidate.source.patent_number for candidate in collection.candidates},
            {"EP1234567A1", "EP7654321A1"},
        )
        source = collection.candidates[0].source
        self.assertEqual(source.provider, "epo_ops")
        self.assertEqual(source.title, "Imaging for inspection")
        self.assertEqual(source.abstract, "A patent abstract.")
        self.assertEqual(source.published, "2024-03-17")
        self.assertIn("espacenet.com", source.url)
        eligible = filter_prior_art(
            [candidate.source for candidate in collection.candidates],
            profile.date_debut.value if profile.date_debut else None,
        )
        self.assertEqual(
            [source.patent_number for source in eligible.eligible],
            ["EP1234567A1"],
        )

    def test_bm25_and_report_exports_are_reproducible_and_metadata_based(self) -> None:
        ingestion = ingest_directory(
            Path(__file__).parents[1] / "data/dossiers/dev/d1-vision-industrielle",
            "d1",
        )
        profile = RuleBasedProfileExtractor().extract("d1", ingestion.documents)
        query = ranking_query(profile, "bm25")
        with tempfile.TemporaryDirectory() as directory:
            collection = collect_candidates(
                profile, [StubProvider()], cache_dir=directory
            )
        ranked = rank_candidates(collection.candidates, query, top_k=20)
        report = create_report("d1", "Test report", profile, ranked)
        markdown = render_markdown(report)

        with tempfile.TemporaryDirectory() as directory:
            docx_path = write_docx(report, Path(directory) / "report.docx")
            exported = Document(docx_path)
            docx_text = "\n".join(paragraph.text for paragraph in exported.paragraphs)

        self.assertEqual([item.rank for item in ranked], list(range(1, len(ranked) + 1)))
        self.assertIn("[S1]", markdown)
        self.assertIn("fixture-record-1", markdown)
        self.assertIn("Brouillon généré automatiquement", markdown)
        self.assertIn("Aucune incertitude levée n'est documentée", markdown)
        self.assertIn("non présentés comme réalisés", markdown)
        self.assertIn("Bibliographie", docx_text)
        self.assertEqual(tokenize("Vision industrielle — défauts"), ["vision", "industrielle", "défauts"])
        self.assertEqual(
            [item.candidate.source_id for item in ranked],
            [item.candidate.source_id for item in rank_candidates(collection.candidates, query)],
        )

    def test_pipeline_runs_offline_for_each_development_dossier(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for dossier_id in ("d1", "d2", "d3"):
                output = root / f"{dossier_id}.md"
                result = run_pipeline(
                    dossier_id,
                    providers=[StubProvider()],
                    cache_dir=root / "cache",
                    output_markdown=output,
                    output_root=root,
                )
                self.assertEqual(result, output)
                self.assertTrue(output.exists())
                self.assertTrue(output.with_suffix(".docx").exists())
                self.assertTrue(
                    (root / "data/processed" / f"{dossier_id}-profile.json").exists()
                )
                self.assertTrue((root / "data/candidates" / f"{dossier_id}.jsonl").exists())
                audit_path = root / "reports/generated" / f"{dossier_id}-audit.json"
                self.assertTrue(audit_path.exists())
                if dossier_id == "d2":
                    audit = json.loads(audit_path.read_text(encoding="utf-8"))
                    self.assertEqual(audit["candidate_count"], 0)
                    self.assertTrue(audit["prior_art_exclusions"])

    def test_pipeline_never_reports_a_doi_not_found_by_crossref(self) -> None:
        class DoiProvider:
            name = "fixture"

            def search(self, _query: str, _limit: int = 10) -> list[SearchResult]:
                return [
                    SearchResult(
                        provider=self.name,
                        title="Invented paper",
                        abstract="Not registered.",
                        authors=(),
                        year=2024,
                        identifier="10.9999/inexistant",
                        url=None,
                    )
                ]

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch("src.run.CrossrefProvider") as provider:
                provider.return_value.lookup_doi.return_value = None
                output = run_pipeline(
                    "d1",
                    providers=[DoiProvider()],
                    cache_dir=root / "cache",
                    output_markdown=root / "d1.md",
                    output_root=root,
                )
            markdown = output.read_text(encoding="utf-8")

            audit = json.loads(
                (root / "reports/generated/d1-audit.json").read_text(encoding="utf-8")
            )

        self.assertNotIn("Invented paper", markdown)
        self.assertEqual(audit["candidate_count"], 0)
        self.assertEqual(audit["doi_exclusions"][0]["status"], "inconnu")


if __name__ == "__main__":
    unittest.main()
