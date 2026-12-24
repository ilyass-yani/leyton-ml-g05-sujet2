import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

from src.search import (
    ArxivProvider,
    CrossrefProvider,
    EpoOpsProvider,
    HalProvider,
    OpenAlexProvider,
    SearchError,
    SearchResult,
    SemanticScholarProvider,
    search,
)


def json_bytes(value: object) -> bytes:
    return json.dumps(value).encode("utf-8")


def fixture_response(name: str) -> bytes:
    return (Path(__file__).parent / "fixtures" / "search" / name).read_bytes()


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
        transport = Mock(return_value=fixture_response("openalex_response.json"))

        result = OpenAlexProvider(transport, sleep=lambda _: None).search("  test query  ", limit=2)[0]

        self.assertEqual(result.title, "Machine Learning")
        self.assertIsNone(result.abstract)
        self.assertEqual(result.authors, ("Zhi‐Hua Zhou",))
        self.assertEqual(result.year, 2021)
        self.assertEqual(result.published, "2021-01-01")
        self.assertEqual(result.identifier, "https://doi.org/10.1007/978-981-15-1967-3")
        self.assertEqual(parse_qs(urlsplit(transport.call_args.args[0]).query)["search"], ["test query"])

    def test_crossref_normalizes_record_and_publication_year(self) -> None:
        transport = Mock(
            return_value=json_bytes(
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
        transport = Mock(return_value=json_bytes({"message": {"DOI": "10.1234/no-title"}}))

        result = CrossrefProvider(transport).search("test")[0]

        self.assertIsNone(result.title)
        self.assertEqual(result.identifier, "10.1234/no-title")

    def test_crossref_looks_up_an_exact_doi(self) -> None:
        doi = "10.1234/example"
        transport = Mock(
            return_value=json_bytes(
                {
                    "message": {
                        "DOI": doi,
                        "title": ["An article"],
                        "published-online": {"date-parts": [[2023, 5]]},
                    }
                }
            )
        )

        result = CrossrefProvider(transport).lookup_doi(doi)

        self.assertEqual(result.identifier, doi)
        self.assertEqual(result.title, "An article")
        self.assertEqual(result.year, 2023)
        self.assertTrue(transport.call_args.args[0].endswith("/works/10.1234/example"))

    def test_crossref_exact_lookup_returns_none_for_invented_doi(self) -> None:
        transport = Mock(side_effect=SearchError("HTTP 404", status_code=404))

        result = CrossrefProvider(transport).lookup_doi("10.9999/inexistant")

        self.assertIsNone(result)

    def test_epo_ops_authenticates_and_parses_bibliographic_search(self) -> None:
        token_transport = Mock(
            return_value=json_bytes({"access_token": "access-token", "expires_in": "3600"})
        )
        transport = Mock(return_value=fixture_response("epo_response.xml"))
        provider = EpoOpsProvider(
            transport=transport,
            api_key="client-key",
            api_secret="client-secret",
            token_transport=token_transport,
        )

        results = provider.search("machine vision", limit=5)
        provider.search("machine vision", limit=5)

        token_request = token_transport.call_args
        authorization = token_request.args[1]["Authorization"]
        expected = base64.b64encode(b"client-key:client-secret").decode("ascii")
        self.assertEqual(authorization, f"Basic {expected}")
        self.assertEqual(token_request.args[2], b"grant_type=client_credentials")
        self.assertEqual(token_transport.call_count, 1)
        url = transport.call_args.args[0]
        headers = transport.call_args.args[1]
        self.assertEqual(parse_qs(urlsplit(url).query), {"q": ["ti=machine vision"]})
        self.assertEqual(headers["Authorization"], "Bearer access-token")
        self.assertEqual(headers["Range"], "1-5")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].title, "Imaging for inspection")
        self.assertEqual(results[0].published, "2022-03-17")
        self.assertEqual(results[0].identifier, "EP1234567A1")
        self.assertIn("pn%3DEP1234567A1", results[0].url)
        self.assertIn("detecting defects", results[0].abstract)

    def test_epo_ops_requires_both_credentials(self) -> None:
        provider = EpoOpsProvider(api_key="client-key", api_secret="")

        with self.assertRaisesRegex(SearchError, "EPO_OPS_KEY and EPO_OPS_SECRET"):
            provider.search("machine vision")

    def test_semantic_scholar_sends_optional_api_key(self) -> None:
        transport = Mock(
            return_value=json_bytes(
                {"data": [{"title": "A paper", "abstract": None, "authors": [{"name": "Researcher"}],
                           "year": 2022, "publicationDate": "2022-02-01",
                           "externalIds": {"ArXiv": "2201.00001"}, "url": "https://example.test/paper"}]}
            )
        )

        result = SemanticScholarProvider(transport, api_key="test-key", sleep=lambda _: None).search("test")[0]

        self.assertEqual(transport.call_args.args[1]["x-api-key"], "test-key")
        self.assertEqual(result.identifier, "2201.00001")
        self.assertEqual(result.authors, ("Researcher",))
        self.assertEqual(result.published, "2022-02-01")

    def test_semantic_scholar_rate_limit_response_is_recorded(self) -> None:
        payload = json.loads(fixture_response("semantic_scholar_rate_limited.json"))

        self.assertEqual(payload["code"], "429")
        self.assertIn("Too Many Requests", payload["message"])

    def test_arxiv_parses_atom_feed(self) -> None:
        result = ArxivProvider(Mock(return_value=fixture_response("arxiv_response.xml"))).search("test")[0]

        self.assertEqual(
            result.title,
            "Changing Data Sources in the Age of Machine Learning for Official Statistics",
        )
        self.assertEqual(result.year, 2023)
        self.assertEqual(result.published, "2023-06-07")
        self.assertEqual(result.identifier, "2306.04338v1")

    def test_hal_parses_recorded_json_response(self) -> None:
        transport = Mock(return_value=fixture_response("hal_response.json"))

        result = HalProvider(transport).search('machine learning')[0]

        self.assertEqual(result.title, "Machine Learning")
        self.assertEqual(result.authors, ("L. Leyrit", "T. Chateau", "J.T. Lapresté"))
        self.assertEqual(result.year, 2010)
        self.assertEqual(result.identifier, "1296383")
        self.assertEqual(result.url, "https://hal.science/hal-01296383v1")
        self.assertEqual(parse_qs(urlsplit(transport.call_args.args[0]).query)["rows"], ["10"])

    def test_rejects_empty_query_and_invalid_limit_before_request(self) -> None:
        transport = Mock(return_value=b'{"results":[]}')
        provider = OpenAlexProvider(transport, sleep=lambda _: None)

        with self.assertRaises(ValueError):
            provider.search("  ")
        with self.assertRaises(ValueError):
            provider.search("query", limit=0)

        transport.assert_not_called()

    def test_reports_malformed_provider_response(self) -> None:
        provider = CrossrefProvider(Mock(return_value=b"not-json"))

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

    def test_unified_search_merges_metadata_for_duplicate_records(self) -> None:
        provider = StubProvider(
            "first",
            [[
                SearchResult("first", "A result", None, (), 2024, "10.1234/example", None),
                SearchResult("first", "Different title", "An abstract", ("A. Author",), 2024, "https://doi.org/10.1234/example", "https://example.test"),
            ]],
        )

        with tempfile.TemporaryDirectory() as directory:
            results = search("query", providers=[provider], cache_dir=directory)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].abstract, "An abstract")
        self.assertEqual(results[0].authors, ("A. Author",))
        self.assertEqual(results[0].url, "https://example.test")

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
