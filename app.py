"""Encurtador de URL - servidor stdlib puro (sem dependencias externas)."""
import json
import secrets
import sqlite3
import string
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "encurtador.db"
STATIC_INDEX = BASE_DIR / "static" / "index.html"
HOST, PORT = "127.0.0.1", 8000
ALFABETO = string.ascii_letters + string.digits
TAMANHO_CODIGO = 6
MAX_URL_LEN = 2048
MAX_BODY_LEN = 4096

FRONTEND_PENDENTE = "<!doctype html><html><body><p>frontend em construcao</p></body></html>"


def validar_url(url):
    """Aceita somente http/https com netloc nao vazio e tamanho limitado."""
    if not isinstance(url, str) or not url or len(url) > MAX_URL_LEN:
        return False
    if any(ord(c) < 0x20 for c in url):
        # caracteres de controle (\r\n) iriam crus para o header Location = response splitting
        return False
    partes = urlparse(url)
    return partes.scheme in ("http", "https") and bool(partes.netloc)


def gerar_codigo(conn):
    """secrets.choice sobre alfabeto alfanumerico, retry em colisao."""
    while True:
        codigo = "".join(secrets.choice(ALFABETO) for _ in range(TAMANHO_CODIGO))
        cur = conn.execute("SELECT 1 FROM urls WHERE codigo = ?", (codigo,))
        if cur.fetchone() is None:
            return codigo


def init_db(conn):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS urls ("
        "codigo TEXT PRIMARY KEY, url TEXT NOT NULL, criado_em TEXT NOT NULL)"
    )
    conn.commit()


def inserir_url(conn, url):
    while True:
        codigo = gerar_codigo(conn)
        try:
            conn.execute(
                "INSERT INTO urls (codigo, url, criado_em) VALUES (?, ?, ?)",
                (codigo, url, datetime.now(timezone.utc).isoformat()),
            )
            conn.commit()
            return codigo
        except sqlite3.IntegrityError:
            continue  # outra thread inseriu o mesmo codigo entre o SELECT e o INSERT


def buscar_url(conn, codigo):
    cur = conn.execute("SELECT url FROM urls WHERE codigo = ?", (codigo,))
    linha = cur.fetchone()
    return linha[0] if linha else None


def _conectar():
    # ponytail: nova conexao por requisicao, evita locking; trocar por pool se o trafego crescer
    return sqlite3.connect(DB_PATH)


class Handler(BaseHTTPRequestHandler):
    timeout = 10  # fecha conexao de cliente lento (slowloris) em vez de prender a thread

    def _responder(self, status, corpo, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(corpo)

    def _json(self, status, payload):
        corpo = json.dumps(payload).encode("utf-8")
        self._responder(status, corpo, "application/json; charset=utf-8")

    def do_GET(self):
        if self.path == "/":
            if STATIC_INDEX.exists():
                corpo = STATIC_INDEX.read_bytes()
            else:
                corpo = FRONTEND_PENDENTE.encode("utf-8")
            self._responder(200, corpo, "text/html; charset=utf-8")
            return

        codigo = self.path.split("?", 1)[0].lstrip("/")
        conn = _conectar()
        try:
            url = buscar_url(conn, codigo)
        finally:
            conn.close()
        if url is None:
            self._json(404, {"erro": "codigo nao encontrado"})
            return
        self.send_response(301)
        self.send_header("Location", url)
        self.end_headers()

    def do_POST(self):
        if self.path != "/encurtar":
            self._json(404, {"erro": "rota nao encontrada"})
            return

        try:
            tamanho = int(self.headers.get("Content-Length", 0))
        except ValueError:
            self._json(400, {"erro": "Content-Length invalido"})
            return
        if tamanho <= 0 or tamanho > MAX_BODY_LEN:
            self._json(400, {"erro": "corpo da requisicao invalido"})
            return

        bruto = self.rfile.read(tamanho)
        try:
            dados = json.loads(bruto)
        except json.JSONDecodeError:
            self._json(400, {"erro": "JSON invalido"})
            return

        url = dados.get("url") if isinstance(dados, dict) else None
        if not validar_url(url):
            self._json(400, {"erro": "URL invalida: use http:// ou https:// com host"})
            return

        conn = _conectar()
        try:
            codigo = inserir_url(conn, url)
        except sqlite3.Error:
            self._json(500, {"erro": "erro interno ao salvar"})
            return
        finally:
            conn.close()
        host = self.headers.get("Host") or f"{HOST}:{PORT}"
        self._json(200, {"curta": f"http://{host}/{codigo}", "codigo": codigo})

    def log_message(self, formato, *args):
        pass  # ponytail: sem log em stdout, adicionar logging se precisar de auditoria


def rodar_check():
    conn = sqlite3.connect(":memory:")
    init_db(conn)

    assert validar_url("https://exemplo.com") is True
    assert validar_url("http://exemplo.com/caminho") is True
    assert validar_url("ftp://exemplo.com") is False
    assert validar_url("nao-e-url") is False
    assert validar_url("") is False
    assert validar_url("http://") is False
    assert validar_url("http://" + "a" * MAX_URL_LEN) is False
    assert validar_url("http://evil.com/\r\nSet-Cookie: x=1") is False
    assert validar_url("http://evil.com/%0d%0a") is True  # percent-encoding e inofensivo no header

    codigo1 = gerar_codigo(conn)
    assert len(codigo1) == TAMANHO_CODIGO
    assert all(c in ALFABETO for c in codigo1)

    codigo = inserir_url(conn, "https://exemplo.com")
    assert buscar_url(conn, codigo) == "https://exemplo.com"
    assert buscar_url(conn, "naoexiste") is None

    codigo2 = inserir_url(conn, "https://outra.com")
    assert codigo != codigo2

    conn.close()
    print("OK")


if __name__ == "__main__":
    import sys

    if "--check" in sys.argv:
        rodar_check()
    else:
        conn = _conectar()
        init_db(conn)
        conn.close()
        servidor = ThreadingHTTPServer((HOST, PORT), Handler)
        print(f"Servidor rodando em http://{HOST}:{PORT}")
        servidor.serve_forever()
