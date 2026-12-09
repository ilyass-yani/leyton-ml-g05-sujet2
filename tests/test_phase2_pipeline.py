import json
import tempfile
import unittest
from pathlib import Path

from docx import Document

from src.generation.report import (
    LLMReportWriter,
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
from src.ingestion.llm_profile import LLMProfileExtractor
from src.ingestion.profile import RuleBasedProfileExtractor
from src.llm import ChatCompletion
from src.run import run_pipeline
from src.search.collection import collect_candidates
from src.search.providers import SearchResult
from src.search.queries import generate_queries
from src.search.rerank import rank_candidates, tokenize


def _pdf_bytes(pages: list[list[str]]) -> bytes:
    page_ids = [3 + 2 * index for index in range(len(pages))]
    font_id = 3 + 2 * len(pages)
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        (
            f"<< /Type /Pages /Kids [{' '.join(f'{page_id} 0 R' for page_id in page_ids)}] "
            f"/Count {len(page_ids)} >>"
        ).encode("ascii"),
    ]
    for index, lines in enumerate(pages):
        page_id = page_ids[index]
        content_id = page_id + 1
        commands = ["BT", "/F1 12 Tf", "72 720 Td"]
        for line_index, line in enumerate(lines):
            escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            if line_index:
                commands.append("0 -16 Td")
            commands.append(f"({escaped}) Tj")
        commands.append("ET")
        stream = " ".join(commands).encode("ascii")
        objects.extend(
            [
                (
                    f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                    f"/Resources << /Font << /F1 {font_id} 0 R >> >> "
                    f"/Contents {content_id} 0 R >>"
                ).encode("ascii"),
                f"<< /Length {len(stream)} >>\nstream\n".encode("ascii")
                + stream
                + b"\nendstream",
            ]
        )
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    output = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output.extend(f"{index} 0 obj\n".encode("ascii"))
        output.extend(body)
        output.extend(b"\nendobj\n")
    xref_offset = len(output)
    output.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    output.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    output.extend(
        (
            f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(output)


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


class FakeLLM:
    def __init__(self, completions: list[ChatCompletion]) -> None:
        self.completions = list(completions)
        self.prompts: list[tuple[str, str]] = []

    def complete_json(self, system_prompt: str, user_prompt: str) -> ChatCompletion:
        self.prompts.append((system_prompt, user_prompt))
        return self.completions.pop(0)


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
                _pdf_bytes(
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
        self.assertTrue(all(item.doc_id == passages[0].doc_id for item in passages))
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

    def test_bm25_and_report_exports_are_reproducible_and_metadata_based(self) -> None:
        ingestion = ingest_directory(
            Path(__file__).parents[1] / "data/dossiers/dev/d1-vision-industrielle",
            "d1",
        )
        profile = RuleBasedProfileExtractor().extract("d1", ingestion.documents)
        queries = generate_queries(profile)
        with tempfile.TemporaryDirectory() as directory:
            collection = collect_candidates(
                profile, [StubProvider()], cache_dir=directory
            )
        ranked = rank_candidates(collection.candidates, queries, top_k=20)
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
            [item.candidate.source_id for item in rank_candidates(collection.candidates, queries)],
        )

    def test_llm_profile_retries_invalid_json_and_rejects_unknown_evidence(self) -> None:
        ingestion = ingest_directory(
            Path(__file__).parents[1] / "data/dossiers/dev/d1-vision-industrielle",
            "d1",
        )
        valid_passage = ingestion.documents[0].passages[0]
        bad = json.dumps(
            {
                "dossier_id": "d1",
                "verrous": [
                    {
                        "text": "unsupported",
                        "evidence": [
                            {
                                "passage_id": "not-real",
                                "doc_id": "d1-fake",
                                "page": 1,
                                "offset": 0,
                            }
                        ],
                    }
                ],
            }
        )
        good = json.dumps(
            {
                "dossier_id": "d1",
                "verrous": [
                    {
                        "text": "A verified lock",
                        "evidence": [
                            {
                                "passage_id": valid_passage.passage_id,
                                "doc_id": valid_passage.doc_id,
                                "page": valid_passage.page,
                                "offset": valid_passage.offset,
                            }
                        ],
                    }
                ],
            }
        )
        llm = FakeLLM(
            [
                ChatCompletion(content=bad),
                ChatCompletion(content=good),
            ]
        )

        profile = LLMProfileExtractor(llm).extract(ingestion)

        self.assertEqual(profile.extraction_method, "openai-compatible")
        self.assertEqual(profile.verrous[0].text, "A verified lock")
        self.assertEqual(len(llm.prompts), 2)
        self.assertIn("previous response failed validation", llm.prompts[1][1])

    def test_llm_report_receives_only_profile_and_source_excerpts(self) -> None:
        ingestion = ingest_directory(
            Path(__file__).parents[1] / "data/dossiers/dev/d1-vision-industrielle",
            "d1",
        )
        profile = RuleBasedProfileExtractor().extract("d1", ingestion.documents)
        with tempfile.TemporaryDirectory() as directory:
            collection = collect_candidates(
                profile, [StubProvider()], cache_dir=directory
            )
        ranked = rank_candidates(collection.candidates, generate_queries(profile))
        response = json.dumps(
            {
                "contexte": "Synthetic project facts.",
                "etat_de_l_art": "A candidate source [S1].",
                "verrous": "Open technical questions.",
                "travaux_realises": "No real experiments are documented.",
                "incertitudes_levees": "None documented.",
            }
        )
        llm = FakeLLM([ChatCompletion(content=response)])

        sections = LLMReportWriter(llm).write(profile, ranked, "D1")

        self.assertIn("[S1]", sections.etat_de_l_art)
        self.assertIn("source_excerpts", llm.prompts[0][1])
        self.assertNotIn("bibliography", llm.prompts[0][1].casefold())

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
                self.assertTrue((root / "reports/generated" / f"{dossier_id}-audit.json").exists())


if __name__ == "__main__":
    unittest.main()
