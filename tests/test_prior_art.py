import unittest
from datetime import date

from src.models import Source
from src.search.prior_art import filter_prior_art


def source(source_id: str, published: str | None) -> Source:
    return Source(
        source_id=source_id,
        provider="fixture",
        title=f"Publication {source_id}",
        published=published,
    )


class PriorArtTests(unittest.TestCase):
    def test_keeps_only_sources_certainly_published_on_or_before_start(self) -> None:
        result = filter_prior_art(
            [
                source("before", "2024-06-14"),
                source("same-day", "2024-06-15"),
                source("after", "2024-06-16"),
                source("prior-month", "2024-05"),
                source("overlapping-month", "2024-06"),
                source("overlapping-year", "2024"),
                source("old-year", "2023"),
                source("invalid-day", "2024-02-31"),
                source("missing", None),
            ],
            date(2024, 6, 15),
        )

        self.assertEqual(
            [item.source_id for item in result.eligible],
            ["before", "same-day", "prior-month", "old-year"],
        )
        exclusions = {item.source_id: item.reason for item in result.excluded}
        self.assertEqual(exclusions["after"], "publication postérieure au début du projet")
        self.assertIn("précision de date insuffisante", exclusions["overlapping-month"])
        self.assertIn("précision de date insuffisante", exclusions["overlapping-year"])
        self.assertIn("invalide", exclusions["invalid-day"])
        self.assertIn("absente", exclusions["missing"])

    def test_missing_project_start_excludes_and_explains_every_source(self) -> None:
        result = filter_prior_art([source("dated", "2020"), source("unknown", None)], None)

        self.assertEqual(result.eligible, [])
        self.assertEqual(len(result.excluded), 2)
        self.assertTrue(
            all("date de début du projet indisponible" in item.reason for item in result.excluded)
        )


if __name__ == "__main__":
    unittest.main()
