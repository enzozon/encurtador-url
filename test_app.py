"""Testes do encurtador de URL - stdlib pura (unittest + urllib)."""
import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import app


class _SemRedirecionamento(urllib.request.HTTPRedirectHandler):
    """Impede o urllib de seguir o 301 automaticamente, para inspecionar o Location."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class EncurtadorAppTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db_path = Path(__file__).resolve().parent / "test_encurtador.db"
        if cls.db_path.exists():
            cls.db_path.unlink()
        app.DB_PATH = cls.db_path  # isola do encurtador.db real
        conn = app._conectar()
        app.init_db(conn)
        conn.close()

        cls.server = ThreadingHTTPServer((app.HOST, 0), app.Handler)
        cls.porta = cls.server.server_address[1]  # porta efemera
        cls.base_url = f"http://{app.HOST}:{cls.porta}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls._opener_sem_redirect = urllib.request.build_opener(_SemRedirecionamento)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)
        if cls.db_path.exists():
            cls.db_path.unlink()

    # ---------- helpers ----------

    def _post_encurtar(self, corpo_bytes):
        req = urllib.request.Request(
            f"{self.base_url}/encurtar",
            data=corpo_bytes,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            resp = urllib.request.urlopen(req)
            return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def _get_sem_redirect(self, caminho):
        req = urllib.request.Request(f"{self.base_url}{caminho}", method="GET")
        try:
            resp = self._opener_sem_redirect.open(req)
            return resp.status, dict(resp.headers), None
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e

    def _encurtar(self, url):
        status, data = self._post_encurtar(json.dumps({"url": url}).encode("utf-8"))
        self.assertEqual(status, 200)
        return data

    # ---------- testes ----------

    def test_encurtar_url_valida_retorna_codigo_de_6_chars_e_curta(self):
        # Arrange
        url_original = "https://exemplo.com/pagina"

        # Act
        dados = self._encurtar(url_original)

        # Assert
        self.assertEqual(len(dados["codigo"]), 6)
        self.assertTrue(dados["codigo"].isalnum())
        self.assertTrue(dados["curta"].endswith(f"/{dados['codigo']}"))
        self.assertTrue(dados["curta"].startswith("http://"))

    def test_get_codigo_redireciona_301_para_url_original(self):
        # Arrange
        url_original = "https://exemplo.com/outra-pagina"
        dados = self._encurtar(url_original)

        # Act
        status, headers, _ = self._get_sem_redirect(f"/{dados['codigo']}")

        # Assert
        self.assertEqual(status, 301)
        self.assertEqual(headers.get("Location"), url_original)

    def test_url_ftp_retorna_400(self):
        # Arrange / Act
        status, dados = self._post_encurtar(json.dumps({"url": "ftp://exemplo.com"}).encode("utf-8"))

        # Assert
        self.assertEqual(status, 400)
        self.assertIn("erro", dados)

    def test_url_texto_puro_retorna_400(self):
        # Arrange / Act
        status, dados = self._post_encurtar(json.dumps({"url": "nao-e-uma-url"}).encode("utf-8"))

        # Assert
        self.assertEqual(status, 400)
        self.assertIn("erro", dados)

    def test_url_vazia_retorna_400(self):
        # Arrange / Act
        status, dados = self._post_encurtar(json.dumps({"url": ""}).encode("utf-8"))

        # Assert
        self.assertEqual(status, 400)
        self.assertIn("erro", dados)

    def test_codigo_inexistente_retorna_404(self):
        # Arrange / Act
        status, _, erro = self._get_sem_redirect("/naoexi")

        # Assert
        self.assertEqual(status, 404)
        self.assertIn("erro", json.loads(erro.read()))

    def test_json_malformado_retorna_400(self):
        # Arrange / Act
        status, dados = self._post_encurtar(b"{isso nao e json valido")

        # Assert
        self.assertEqual(status, 400)
        self.assertIn("erro", dados)

    def test_get_raiz_retorna_200_html(self):
        # Arrange
        req = urllib.request.Request(f"{self.base_url}/", method="GET")

        # Act
        resp = urllib.request.urlopen(req)

        # Assert
        self.assertEqual(resp.status, 200)
        self.assertIn("text/html", resp.headers.get("Content-Type", ""))


if __name__ == "__main__":
    unittest.main()
