import json
import unittest

from mcp.server.mcpserver.exceptions import ToolError

from ags_scraper.mcp_server import build_server
from ags_scraper.vicia import ViceaClient

SEARCHES = (
    ("buscar_direccion", {"calle": "convencion", "numero": "102"}),
    ("buscar_colonias", {"nombre": "centro"}),
    ("buscar_calles", {"nombre": "convencion"}),
)


class FakeVicea:
    def __init__(self, error=None, addresses=None):
        self.error = error
        self.addresses = addresses or []
        self.calls = []

    def __call__(self, municipio, timeout=None):
        return self

    def _answer(self, *call, result=()):
        self.calls.append(call)
        if self.error:
            raise self.error
        return list(result)

    def informacion_direccion(self, calle, numero, asentamiento=None, limit=50):
        return self._answer(calle, numero, asentamiento, limit, result=self.addresses)

    def buscar_asentamientos(self, nombre, limit=50):
        return self._answer(nombre, limit)

    def buscar_vialidades(self, nombre, cve_asentamiento=None, limit=50):
        return self._answer(nombre, cve_asentamiento, limit)


class CatastroToolsTest(unittest.IsolatedAsyncioTestCase):
    async def call(self, factory, name, args):
        result = await build_server(vicea_factory=factory).call_tool(name, args)
        return json.loads(result.content[0].text)

    async def failure(self, factory, name, args):
        with self.assertRaises(ToolError) as caught:
            await self.call(factory, name, args)
        return str(caught.exception)

    async def assert_unavailable(self, error):
        for name, args in SEARCHES:
            message = await self.failure(FakeVicea(error=error), name, args)
            self.assertIn("catastro", message)
            self.assertIn("no está disponible", message)

    async def test_service_stopped_is_error_not_empty(self):
        await self.assert_unavailable(RuntimeError("Error de ArcGIS: {'code': 500}"))

    async def test_network_failure_says_unavailable(self):
        await self.assert_unavailable(OSError("connection refused"))

    async def test_no_matches_is_empty_list(self):
        for name, args in SEARCHES:
            data = await self.call(FakeVicea(), name, args)
            self.assertEqual(data, {"total": 0, "resultados": []})

    async def test_address_has_map_link_and_caps_at_10(self):
        fake = FakeVicea(addresses=[
            {"attributes": {"LOTE": "1"}, "centroide": {"lat": 21.5, "lon": -102.5}, "predios": []},
            {"attributes": {}, "centroide": None, "predios": []},
        ])
        data = await self.call(fake, *SEARCHES[0])
        self.assertTrue(data["resultados"][0]["mapa"].endswith("query=21.5,-102.5"))
        self.assertIsNone(data["resultados"][1]["mapa"])
        self.assertEqual(fake.calls[0][-1], 10)

    async def test_blank_name_is_rejected(self):
        fake = FakeVicea()
        await self.failure(fake, "buscar_direccion", {"calle": "  ", "numero": "1"})
        await self.failure(fake, "buscar_colonias", {"nombre": ""})
        await self.failure(fake, "buscar_calles", {"nombre": " "})
        self.assertEqual(fake.calls, [])

    async def test_quotes_are_rejected(self):
        fake = FakeVicea()
        await self.failure(fake, "buscar_direccion", {"calle": "a", "numero": "1' OR '1'='1"})
        await self.failure(fake, "buscar_calles", {"nombre": "a", "cve_colonia": "1'"})
        self.assertEqual(fake.calls, [])

    async def test_unknown_municipality_is_readable(self):
        message = await self.failure(ViceaClient, "buscar_colonias", {"nombre": "a", "municipio": "x"})
        self.assertIn("Municipio no reconocido", message)


if __name__ == "__main__":
    unittest.main()
