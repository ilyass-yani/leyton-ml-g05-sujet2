import unittest

from fastapi.testclient import TestClient

from src.app.main import app


class IndexRouteTest(unittest.TestCase):
    def test_index_renders_page(self) -> None:
        response = TestClient(app).get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["content-type"])
        self.assertIn("Rapports techniques justificatifs", response.text)

    def test_htmx_is_served_locally(self) -> None:
        client = TestClient(app)
        page = client.get("/").text
        self.assertIn('src="/static/htmx.min.js"', page)
        self.assertNotIn("https://", page)
        self.assertEqual(client.get("/static/htmx.min.js").status_code, 200)


if __name__ == "__main__":
    unittest.main()
