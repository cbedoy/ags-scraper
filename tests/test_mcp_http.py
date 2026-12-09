import unittest

from starlette.testclient import TestClient

from ags_scraper.mcp_server import build_app

SECRET = "s" * 48
HEADERS = {"Accept": "application/json, text/event-stream"}
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    },
}


class HttpAppTest(unittest.TestCase):
    def post(self, path, body):
        with TestClient(build_app(SECRET), base_url="https://x.vercel.app") as client:
            return client.post(path, json=body, headers=HEADERS)

    def test_secret_path_answers_on_public_host(self):
        self.assertEqual(self.post(f"/{SECRET}/mcp", INITIALIZE).status_code, 200)

    def test_path_without_secret_is_not_found(self):
        self.assertEqual(self.post("/mcp", INITIALIZE).status_code, 404)

    def test_lists_the_five_tools(self):
        body = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
        tools = self.post(f"/{SECRET}/mcp", body).json()["result"]["tools"]
        self.assertEqual(
            sorted(t["name"] for t in tools),
            ["buscar_calles", "buscar_colonias", "buscar_direccion",
             "buscar_periodico", "detalle_periodico"],
        )

    def test_short_secret_is_rejected(self):
        with self.assertRaises(ValueError):
            build_app("corto")


if __name__ == "__main__":
    unittest.main()
