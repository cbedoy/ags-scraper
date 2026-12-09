import unittest

from ags_scraper.periodico import PeriodicoOficialClient


class PagingTest(unittest.TestCase):
    def test_page_is_sent_as_record_offset(self):
        client = PeriodicoOficialClient()
        sent = []

        def fake_post(url, payload):
            sent.append(payload["indiceActual"])
            return {"d": ""}

        client._post = fake_post
        for page in (1, 2, 3, 0):
            client.buscar(pagina=page)
        self.assertEqual(sent, [1, 501, 1001, 1])


if __name__ == "__main__":
    unittest.main()
