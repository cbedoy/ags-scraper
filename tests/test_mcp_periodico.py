import json
import unittest

from mcp.server.mcpserver.exceptions import ToolError

from ags_scraper.mcp_server import build_server


def issue(number, date="2000-01-01", total=1):
    return {
        "IdPeriodico": number,
        "FechaPublicacion": date + "T00:00:00",
        "Numero": 1,
        "Tomo": "I",
        "Edicion": "ORDINARIO",
        "Seccion": "PRIMERA SECCION",
        "Contenido": "x" * 900,
        "Total": total,
    }


class FakePoe:
    def __init__(self, blocks=None, documents=None, error=None):
        self.blocks = blocks or {}
        self.documents = documents or []
        self.error = error
        self.pages = []

    def buscar(self, pagina=1, **filters):
        if self.error:
            raise self.error
        self.pages.append(pagina)
        return self.blocks.get(pagina, [])

    def detalle(self, id_periodico):
        return self.documents


def twelve():
    return FakePoe({1: [issue(i, f"2000-01-{i:02d}", 12) for i in range(1, 13)]})


class PeriodicoToolsTest(unittest.IsolatedAsyncioTestCase):
    async def call(self, poe, name, **args):
        result = await build_server(poe=poe).call_tool(name, args)
        return json.loads(result.content[0].text)

    async def failure(self, poe, name, **args):
        with self.assertRaises(ToolError) as caught:
            await self.call(poe, name, **args)
        return str(caught.exception)

    async def test_newest_first_across_blocks(self):
        poe = FakePoe({
            1: [issue(1, "2001-01-01", 1001)],
            2: [issue(2, "2002-01-01", 1001)],
            3: [issue(3, "2026-12-07", 1001)],
        })
        data = await self.call(poe, "buscar_periodico", titulo="reglamento")
        self.assertEqual(data["resultados"][0]["id"], 3)
        self.assertEqual(data["resultados"][0]["fecha"], "2026-12-07")
        self.assertEqual(poe.pages, [1, 2, 3])

    async def test_defaults_to_10_and_pages(self):
        first = await self.call(twelve(), "buscar_periodico")
        second = await self.call(twelve(), "buscar_periodico", pagina=2)
        self.assertEqual((len(first["resultados"]), first["paginas"]), (10, 2))
        self.assertEqual(len(second["resultados"]), 2)
        self.assertEqual(len(first["resultados"][0]["extracto"]), 300)
        self.assertTrue(first["resultados"][0]["pdf"].endswith("/Archivos/12.pdf"))

    async def test_page_past_end_is_empty_with_total(self):
        data = await self.call(twelve(), "buscar_periodico", pagina=9)
        self.assertEqual((data["resultados"], data["total"]), ([], 12))

    async def test_too_broad_asks_for_dates(self):
        poe = FakePoe({1: [issue(1, total=2501)]})
        self.assertIn("fechas", await self.failure(poe, "buscar_periodico"))
        self.assertEqual(poe.pages, [1])

    async def test_invalid_date_is_readable(self):
        poe = FakePoe(error=ValueError("Fecha inválida 'ayer', use dd/mm/yyyy."))
        self.assertIn("Fecha inválida", await self.failure(poe, "buscar_periodico", fecha_ini="ayer"))

    async def test_network_failure_says_unavailable(self):
        poe = FakePoe(error=TimeoutError("timed out"))
        self.assertIn("no está disponible", await self.failure(poe, "buscar_periodico"))

    async def test_detail_links_to_pdf_page(self):
        poe = FakePoe(documents=[{"NombreDocumento": "D", "TipoPublicacion": "DECRETO",
                                  "Dependencia": "H", "Pagina": 7}])
        data = await self.call(poe, "detalle_periodico", id_periodico=568)
        self.assertTrue(data["documentos"][0]["visor"].endswith("#page=7"))
        self.assertEqual(data["total"], 1)

    async def test_unknown_issue_is_error(self):
        self.assertIn("999", await self.failure(FakePoe(), "detalle_periodico", id_periodico=999))


if __name__ == "__main__":
    unittest.main()
