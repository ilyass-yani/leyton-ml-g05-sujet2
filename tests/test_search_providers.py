import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from src.search import (
    ArxivProvider,
    CrossrefProvider,
    OpenAlexProvider,
    SearchError,
    SearchResult,
    SemanticScholarProvider,
    search,
)


class FakeTransport:
    def __init__(self, response: bytes) -> None:
        self.response = response
        self.calls: list[tuple[str, dict[str, str], float]] = []

    def __call__(self, url: str, headers: dict[str, str], timeout: float) -> bytes:
        self.calls.append((url, dict(headers), timeout))
        return self.response


def json_bytes(value: object) -> bytes:
    return json.dumps(value).encode("utf-8")


class StubProvider:
    def __init__(self, name: str, responses: list[object]) -> None:
        self.name = name
        self.responses = list(responses)
        self.calls = 0
        self.requests: list[tuple[str, int]] = []

    def search(self, query: str, limit: int = 10) -> list[SearchResult]:
        self.calls += 1
        self.requests.append((query, limit))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class SearchProviderTests(unittest.TestCase):
    def test_openalex_normalizes_authors_and_abstract(self) -> None:
        transport = FakeTransport(
            json_bytes(
                {
                    "results": [
                        {
                            "title": "  A study ",
                            "publication_year": 2024,
                            "doi": "https://doi.org/10.1234/example",
                            "authorships": [
                                {"author": {"display_name": "A. Author"}},
                                {"author": {"display_name": "B. Author"}},
                            ],
                            "abstract_inverted_index": {
                                "careful": [2],
                                "A": [0],
                                "study": [1],
                            },
                        }
                    ]
                }
            )
        )

        result = OpenAlexProvider(transport).search("  test query  ", limit=2)[0]

        self.assertEqual(result.title, "A study")
        self.assertEqual(result.abstract, "A study careful")
        self.assertEqual(result.authors, ("A. Author", "B. Author"))
        self.assertEqual(result.year, 2024)
        self.assertEqual(result.identifier, "https://doi.org/10.1234/example")
        self.assertEqual(parse_qs(urlsplit(transport.calls[0][0]).query)["search"], ["test query"])

    def test_crossref_normalizes_record_and_publication_year(self) -> None:
        transport = FakeTransport(
            json_bytes(
                {
                    "message": {
                        "items": [
                            {
                                "title": ["An article"],
                                "author": [{"given": "Ada", "family": "Lovelace"}],
                                "DOI": "10.1234/example",
                                "published-online": {"date-parts": [[2023, 5]]},
                            }
                        ]
                    }
                }
            )
        )

        result = CrossrefProvider(transport).search("test")[0]

        self.assertEqual(result.authors, ("Ada Lovelace",))
        self.assertEqual(result.year, 2023)
        self.assertEqual(result.url, "https://doi.org/10.1234/example")

    def test_crossref_preserves_missing_title_as_missing(self) -> None:
        transport = FakeTransport(
            json_bytes({"message": {"items": [{"DOI": "10.1234/no-title"}]}})
        )

        result = CrossrefProvider(transport).search("test")[0]

        self.assertIsNone(result.title)
        self.assertEqual(result.identifier, "10.1234/no-title")

    def test_semantic_scholar_sends_optional_api_key(self) -> None:
        transport = FakeTransport(
            json_bytes(
                {
                    "data": [
                        {
                            "title": "A paper",
                            "abstract": None,
                            "authors": [{"name": "Researcher"}],
                            "year": 2022,
                            "externalIds": {"ArXiv": "2201.00001"},
                            "url": "https://example.test/paper",
                        }
                    ]
                }
            )
        )

        result = SemanticScholarProvider(transport, api_key="test-key").search("test")[0]

        self.assertEqual(transport.calls[0][1]["x-api-key"], "test-key")
        self.assertEqual(result.identifier, "2201.00001")
        self.assertEqual(result.authors, ("Researcher",))

    def test_arxiv_parses_atom_feed(self) -> None:
        feed = b"""<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <id>https://arxiv.org/abs/2401.01234v2</id>
            <published>2024-01-03T00:00:00Z</published>
            <title>  Sample paper </title>
            <summary>A useful abstract.</summary>
            <author><name>Researcher</name></author>
          </entry>
        </feed>"""

        result = ArxivProvider(FakeTransport(feed)).search("test")[0]

        self.assertEqual(result.title, "Sample paper")
        self.assertEqual(result.abstract, "A useful abstract.")
        self.assertEqual(result.year, 2024)
        self.assertEqual(result.identifier, "2401.01234v2")

    def test_rejects_empty_query_and_invalid_limit_before_request(self) -> None:
        transport = FakeTransport(b'{"results":[]}')
        provider = OpenAlexProvider(transport)

        with self.assertRaises(ValueError):
            provider.search("  ")
        with self.assertRaises(ValueError):
            provider.search("query", limit=0)

        self.assertEqual(transport.calls, [])

    def test_reports_malformed_provider_response(self) -> None:
        provider = CrossrefProvider(FakeTransport(b"not-json"))

        with self.assertRaisesRegex(SearchError, "invalid JSON"):
            provider.search("test")

    def test_unified_search_caches_and_deduplicates(self) -> None:
        provider = StubProvider(
            "first",
            [
                [
                    SearchResult(
                        "first", "A result", None, (), 2024,
                        "https://doi.org/10.1234/EXAMPLE", None,
                    ),
                    SearchResult(
                        "first", "Duplicate DOI", None, (), 2024,
                        "10.1234/example", None,
                    ),
                    SearchResult(
                        "first", "Same title!", None, (), 2024, None, None,
                    ),
                    SearchResult(
                        "first", "same title", None, (), 2024, None, None,
                    ),
                    SearchResult(
                        "first", "Another result", None, (), 2023, None, None,
                    ),
                ]
            ],
        )
        with tempfile.TemporaryDirectory() as directory:
            first = search(
                " test ",
                providers=[provider],
                cache_dir=directory,
                sleep=lambda _: None,
            )
            second = search(
                "test",
                providers=[provider],
                cache_dir=directory,
                sleep=lambda _: None,
            )

        self.assertEqual(len(first), 3)
        self.assertEqual(second, first)
        self.assertEqual(provider.calls, 1)

    def test_unified_search_retries_throttling_then_uses_fallback(self) -> None:
        primary = StubProvider(
            "primary",
            [
                SearchError("rate limited", status_code=429),
                SearchError("server error", status_code=503),
                SearchError("server error", status_code=503),
            ],
        )
        fallback = StubProvider(
            "fallback",
            [[SearchResult("fallback", "Recovered", None, (), None, None, None)]],
        )
        delays: list[float] = []

        with tempfile.TemporaryDirectory() as directory:
            results = search(
                "query",
                providers=[primary, fallback],
                cache_dir=directory,
                attempts=3,
                backoff_seconds=0.25,
                sleep=delays.append,
            )

        self.assertEqual([result.title for result in results], ["Recovered"])
        self.assertEqual(primary.calls, 3)
        self.assertEqual(fallback.calls, 1)
        self.assertEqual(primary.requests[0], ("query", 10))
        self.assertEqual(fallback.requests[0], ("query", 10))
        self.assertEqual(delays, [0.25, 0.5])

    def test_unified_search_reports_when_all_providers_fail(self) -> None:
        provider = StubProvider("offline", [SearchError("unavailable")])

        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(SearchError, "All search providers failed"):
                search(
                    "query",
                    providers=[provider],
                    cache_dir=directory,
                    sleep=lambda _: None,
                )

    def test_corrupt_cache_is_reported_instead_of_ignored(self) -> None:
        provider = StubProvider(
            "first",
            [[SearchResult("first", "A result", None, (), None, None, None)]],
        )
        with tempfile.TemporaryDirectory() as directory:
            search("query", providers=[provider], cache_dir=directory)
            cache_file = next(Path(directory).glob("*.json"))
            cache_file.write_text("not-json", encoding="utf-8")

            with self.assertRaisesRegex(SearchError, "Invalid search cache"):
                search("query", providers=[provider], cache_dir=directory)


if __name__ == "__main__":
    unittest.main()
