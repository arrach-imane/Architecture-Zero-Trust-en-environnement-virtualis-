import contextlib
import importlib.util
import io
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

SCRIPT = Path(__file__).parent.parent / "wazuh" / "custom-n8n.py"
spec = importlib.util.spec_from_file_location("custom_n8n", SCRIPT)
cn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cn)

JETON = "jeton-de-test"
ALERTE = {
    "id": "1766514784.1", "timestamp": "2026-12-23T18:33:04.214+0000",
    "rule": {"id": "30305", "level": 5, "description": "Apache: Attempt to access forbidden file or directory."},
    "agent": {"id": "002", "name": "server-nextcloud"},
    "data": {"srcip": "10.10.5.50"}, "full_log": "x" * 2000, "decoder": {"name": "apache-errorlog"},
}


class Serveur(BaseHTTPRequestHandler):
    code = 200
    recu = None

    def do_POST(self):
        corps = self.rfile.read(int(self.headers["Content-Length"]))
        type(self).recu = (self.headers["X-SOAR-Token"], json.loads(corps))
        self.send_response(self.code)
        self.end_headers()

    def log_message(self, *args):
        pass


class TestIntegration(unittest.TestCase):
    def setUp(self):
        Serveur.code, Serveur.recu = 200, None
        self.serveur = HTTPServer(("127.0.0.1", 0), Serveur)
        threading.Thread(target=self.serveur.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.addCleanup(self.serveur.server_close)
        self.addCleanup(self.serveur.shutdown)
        self.url = f"http://127.0.0.1:{self.serveur.server_port}/webhook/wazuh-alert"

    def lancer(self, contenu):
        with tempfile.TemporaryDirectory() as d:
            fichier = Path(d) / "alerte.json"
            fichier.write_text(contenu, encoding="utf-8")
            sortie = io.StringIO()
            with contextlib.redirect_stderr(sortie), contextlib.redirect_stdout(sortie):
                code = cn.main(["custom-n8n", str(fichier), JETON, self.url])
        self.assertNotIn(JETON, sortie.getvalue())
        return code

    def test_envoi(self):
        self.assertEqual(self.lancer(json.dumps(ALERTE)), 0)
        jeton, corps = Serveur.recu
        self.assertEqual(jeton, JETON)
        self.assertEqual(corps["srcip"], "10.10.5.50")
        self.assertEqual(len(corps["full_log"]), cn.LOG_MAX)
        self.assertNotIn("decoder", corps)

    def test_refus_de_n8n(self):
        Serveur.code = 403
        self.assertEqual(self.lancer(json.dumps(ALERTE)), 4)

    def test_alerte_illisible(self):
        for contenu in ("pas du json", "{}", "[]"):
            with self.subTest(contenu):
                self.assertEqual(self.lancer(contenu), 3)
        self.assertIsNone(Serveur.recu)

    def test_arguments_manquants(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cn.main(["custom-n8n"]), 2)


if __name__ == "__main__":
    unittest.main()
