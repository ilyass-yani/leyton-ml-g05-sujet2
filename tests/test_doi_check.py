import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from src.models import Source
from src.search.doi_check import verify_sources
from src.search.providers import CrossrefProvider, SearchError, SearchResult


def source(source_id: str, doi: str | None, title: str, published: str | None) -> Source:
    return Source(
        source_id=source_id,
        provider="openalex",
        title=title,
        doi=doi,
        published=published,
    )


def crossref_record(
    doi: str = "10.1234/example",
    title: str = "An Example Paper",
    year: int | None = 2023,
) -> SearchResult:
    return SearchResult(
        provider="crossref",
        title=title,
        abstract=None,
        authors=(),
        year=year,
        identifier=doi,
        url=f"https://doi.org/{doi}",
    )


class DoiVerificationTests(unittest.TestCase):
    def test_matching_crossref_metadata_is_retained_as_verified_and_cached(self) -> None:
        provider = Mock()
        provider.lookup_doi.return_value = crossref_record(title="An example paper!")
        publication = source("S1", "10.1234/example", "AN EXAMPLE PAPER", "2023-04")

        with tempfile.TemporaryDirectory() as directory:
            first = verify_sources([publication], provider, directory)
            second = verify_sources([publication], provider, directory)
            cache_files = list(Path(directory).glob("*.json"))

        provider.lookup_doi.assert_called_once_with("10.1234/example")
        self.assertEqual(len(cache_files), 1)
        self.assertEqual(first.excluded, [])
        self.assertEqual(first.retained[0].crossref_status, "verifie")
        self.assertEqual(second.retained[0].crossref_status, "verifie")

    def test_unknown_doi_is_excluded_and_reported(self) -> None:
        transport = Mock(side_effect=SearchError("HTTP 404", status_code=404))
        provider = CrossrefProvider(transport)
        publication = source("S2", "10.9999/inexistant", "Paper not registered", "2023")

        with tempfile.TemporaryDirectory() as directory:
            first = verify_sources([publication], provider, directory)
            result = verify_sources([publication], provider, directory)

        transport.assert_called_once()
        self.assertEqual(first.retained, [])
        self.assertEqual(result.retained, [])
        self.assertEqual(result.excluded[0].status, "inconnu")
        self.assertIn("absent du registre Crossref", result.excluded[0].reason)

    def test_title_and_year_mismatches_are_incoherent_and_excluded(self) -> None:
        provider = Mock()
        provider.lookup_doi.return_value = crossref_record(title="Different paper", year=2022)
        publication = source("S3", "10.1234/example", "Expected paper", "2023")

        with tempfile.TemporaryDirectory() as directory:
            result = verify_sources([publication], provider, directory)

        self.assertEqual(result.retained, [])
        self.assertEqual(result.excluded[0].status, "incoherent")
        self.assertIn("titre", result.excluded[0].reason)

    def test_year_mismatch_is_incoherent_and_excluded(self) -> None:
        provider = Mock()
        provider.lookup_doi.return_value = crossref_record(year=2022)
        publication = source("S7", "10.1234/example", "An Example Paper", "2023")

        with tempfile.TemporaryDirectory() as directory:
            result = verify_sources([publication], provider, directory)

        self.assertEqual(result.retained, [])
        self.assertEqual(result.excluded[0].status, "incoherent")
        self.assertIn("année", result.excluded[0].reason)

    def test_crossref_errors_exclude_doi_but_keep_sources_without_doi(self) -> None:
        provider = Mock()
        provider.lookup_doi.side_effect = SearchError("HTTP 503", status_code=503)
        publications = [
            source("S4", "10.1234/unavailable", "Unavailable paper", "2023"),
            source("S5", None, "No DOI paper", "2023"),
        ]

        with tempfile.TemporaryDirectory() as directory:
            result = verify_sources(publications, provider, directory)

        self.assertEqual([item.source_id for item in result.retained], ["S5"])
        self.assertEqual(result.excluded[0].status, "inconnu")
        self.assertIn("indisponible", result.excluded[0].reason)

    def test_incomplete_metadata_is_unknown_and_excluded(self) -> None:
        provider = Mock()
        provider.lookup_doi.return_value = crossref_record(year=None)
        publication = source("S6", "10.1234/example", "An Example Paper", "2023")

        with tempfile.TemporaryDirectory() as directory:
            result = verify_sources([publication], provider, directory)

        self.assertEqual(result.retained, [])
        self.assertEqual(result.excluded[0].status, "inconnu")
        self.assertIn("insuffisants", result.excluded[0].reason)


if __name__ == "__main__":
    unittest.main()
