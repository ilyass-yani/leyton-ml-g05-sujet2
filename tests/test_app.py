import unittest

from fastapi.testclient import TestClient

from src.app.main import app


class IndexRouteTest(unittest.TestCase):
    def test_index_renders_page_with_htmx(self) -> None:
        response = TestClient(app).get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["content-type"])
        self.assertIn("Rapports techniques justificatifs", response.text)
        self.assertIn("htmx.min.js", response.text)


if __name__ == "__main__":
    unittest.main()
