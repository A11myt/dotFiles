"""bin/fernmeldung: Anfragen je Zieltyp, Warteschlange, Sperrfrist, Puls – gegen einen lokalen HTTP-Server."""
import http.server
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import _env

BIN = _env.ROOT / "bin/.local/bin/fernmeldung"
FAKES = _env.ROOT / "tests/fakes"
_loader = importlib.machinery.SourceFileLoader("fernmeldung", str(BIN))
_spec = importlib.util.spec_from_loader("fernmeldung", _loader)
fm = importlib.util.module_from_spec(_spec)
_loader.exec_module(fm)

NOW = 1_800_000_000.0


class Server:
    """Nimmt POSTs an und merkt sie sich; status = Antwort-Code (oder None = Verbindung verweigern)."""

    def __init__(self):
        self.requests: list[dict] = []
        self.status = 200
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.requests.append({"path": self.path, "headers": dict(self.headers), "body": body})
                self.send_response(outer.status)
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *a):
                pass

        self.httpd = http.server.HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def json(self, i=-1) -> dict:
        return json.loads(self.requests[i]["body"])


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name)
        for name, val in (("STATE", self.home / "state"), ("LOGDIR", self.home / "logs")):
            p = mock.patch.object(fm, name, val)
            p.start()
            self.addCleanup(p.stop)
        self.srv = Server()
        self.addCleanup(self.srv.close)
        self.cfg = dict(fm.DEFAULTS, timeout=3)

    def sender(self, art="ntfy", url=None, token=""):
        self.cfg["art"] = art
        return fm.Sender(self.cfg, url=url if url is not None else self.srv.url + "/geheim", token=token)

    def queue(self) -> list:
        return json.loads((self.home / "state/warteschlange.json").read_text())


class Anfragen(Base):
    def test_ntfy_json_an_server_wurzel(self):
        s = self.sender(token="tk")
        self.assertEqual(s.send({"title": "Backup fehlgeschlagen", "text": "restic: Ö", "prio": "dringend",
                                 "quelle": "backup"}, now=NOW), "gesendet")
        r = self.srv.requests[0]
        self.assertEqual(r["path"], "/")
        self.assertEqual(r["headers"]["Authorization"], "Bearer tk")
        b = self.srv.json()
        self.assertEqual((b["topic"], b["title"], b["message"], b["priority"]),
                         ("geheim", "Backup fehlgeschlagen", "restic: Ö", 4))
        self.assertIn("backup", b["tags"])

    def test_ntfy_unterpfad_und_ohne_thema(self):
        req = fm.build_request("ntfy", "https://h.example/ntfy/thema/", "", {"title": "t"})
        self.assertEqual(req.full_url, "https://h.example/ntfy/")
        self.assertEqual(json.loads(req.data)["topic"], "thema")
        for bad in ("https://h.example", "h.example/thema", "file:///etc/passwd"):
            with self.subTest(url=bad), self.assertRaises(fm.Fehler):
                fm.build_request("ntfy", bad, "", {"title": "t"})

    def test_gotify(self):
        s = self.sender("gotify", url=self.srv.url + "/", token="app")
        s.send({"title": "x", "prio": "niedrig"}, now=NOW)
        r = self.srv.requests[0]
        self.assertEqual((r["path"], r["headers"]["X-Gotify-Key"]), ("/message", "app"))
        self.assertEqual(self.srv.json()["priority"], 2)
        with self.assertRaises(fm.Fehler):
            fm.build_request("gotify", "https://g", "", {"title": "t"})

    def test_webhook(self):
        s = self.sender("webhook", url=self.srv.url + "/hook")
        s.send({"title": "x", "text": "y", "quelle": "wache"}, now=NOW)
        b = self.srv.json()
        self.assertEqual((b["title"], b["text"], b["quelle"], b["prio"], b["time"]), ("x", "y", "wache", "normal", NOW))
        self.assertTrue(b["host"])

    def test_ohne_details_nur_titel(self):
        self.cfg["details"] = False
        self.sender().send({"title": "Dienst kaputt", "text": "/home/ich/geheim.txt"}, now=NOW)
        self.assertNotIn("geheim.txt", self.srv.json()["message"])

    def test_dienste_abschaltbar(self):
        self.cfg["dienste"] = False
        self.assertEqual(self.sender().send({"title": "x", "quelle": "dienst"}, now=NOW), "aus")
        self.assertEqual(self.sender().send({"title": "x", "quelle": "dotdoctor"}, now=NOW), "gesendet")
        self.assertEqual(len(self.srv.requests), 1)

    def test_nicht_eingerichtet(self):
        self.assertEqual(self.sender(url="").send({"title": "x"}, now=NOW), "nicht eingerichtet")
        self.assertEqual(self.srv.requests, [])


class Zustellung(Base):
    def test_sperrfrist_zahlen_zaehlen_nicht(self):
        s = self.sender()
        self.assertEqual(s.send({"title": "Backup 3 Tage alt", "quelle": "w"}, now=NOW), "gesendet")
        self.assertEqual(s.send({"title": "Backup 4 Tage alt", "quelle": "w"}, now=NOW + 3600), "unterdrückt")
        self.assertEqual(s.send({"title": "Backup 4 Tage alt", "quelle": "w"}, now=NOW + 7 * 3600), "gesendet")
        self.assertEqual(s.send({"title": "Backup 4 Tage alt", "quelle": "w"}, now=NOW + 7 * 3600, dedup=False),
                         "gesendet")
        self.assertEqual(len(self.srv.requests), 3)

    def test_offline_warteschlange_und_nachsenden(self):
        s = self.sender(url="http://127.0.0.1:9/geheim")      # Port 9: niemand hört zu
        self.assertEqual(s.send({"title": "a"}, now=NOW), "warteschlange")
        self.assertEqual(s.send({"title": "b", "prio": "dringend"}, now=NOW + 1), "warteschlange")
        self.assertEqual([m["title"] for m in self.queue()], ["a", "b"])
        st = json.loads((self.home / "state/status.json").read_text())
        self.assertIn("offline", st["letzter_fehler"]["msg"])
        s.url = self.srv.url + "/geheim"
        self.assertEqual(s.send({"title": "c"}, now=NOW + 2), "gesendet")
        self.assertEqual([self.srv.json(i)["title"] for i in range(3)], ["a", "b", "c"])
        self.assertEqual(self.queue(), [])

    def test_server_fehler_puffert_client_fehler_nicht(self):
        self.srv.status = 503
        self.assertEqual(self.sender().send({"title": "a"}, now=NOW), "warteschlange")
        self.srv.status = 403
        with self.assertRaises(fm.Fehler):
            self.sender().send({"title": "b"}, now=NOW)
        self.assertEqual([m["title"] for m in self.queue()], ["a"])
        # abgelehnt (z. B. falsches Token) bleibt in der Warteschlange, bis das Ziel repariert ist
        self.assertEqual(self.sender().flush(NOW), (0, 1))
        self.srv.status = 200
        self.assertEqual(self.sender().flush(NOW), (1, 0))

    def test_warteschlange_kuerzen(self):
        q = [{"title": str(i), "time": NOW - i * 3600, "prio": "dringend" if i == 9 else "normal"} for i in range(10)]
        q.append({"title": "alt", "time": NOW - 5 * 86400})
        kept = fm.prune_queue(q, NOW, days=3, maximum=4)
        self.assertEqual([m["title"] for m in kept], ["9", "2", "1", "0"])

    def test_status_dateien_privat(self):
        self.sender(url="http://127.0.0.1:9/x").send({"title": "a"}, now=NOW)
        self.assertEqual(os.stat(self.home / "state/warteschlange.json").st_mode & 0o777, 0o600)


class Puls(Base):
    def test_adressen(self):
        b = "https://hc-ping.com/KEY"
        self.assertEqual(fm.puls_url(b, "backup", "ok"), b + "/backup?create=1")
        self.assertEqual(fm.puls_url(b + "/", "backup", "start"), b + "/backup/start?create=1")
        self.assertEqual(fm.puls_url(b, "backup", "fehler"), b + "/backup/fail?create=1")
        self.assertEqual(fm.puls_url(b, "backup", "3", anlegen=False), b + "/backup/3")
        self.assertEqual(fm.puls_url("https://k/api/push/{name}?status=up", "x", "ok"), "https://k/api/push/x?status=up")

    def test_systemd_ergebnis(self):
        self.assertEqual(fm.systemd_result({"SERVICE_RESULT": "success", "EXIT_STATUS": "0"}), "ok")
        self.assertEqual(fm.systemd_result({"SERVICE_RESULT": "exit-code", "EXIT_STATUS": "3"}), "3")
        self.assertEqual(fm.systemd_result({"SERVICE_RESULT": "signal", "EXIT_STATUS": "TERM"}), "fehler")
        self.assertEqual(fm.systemd_result({}), "ok")

    def test_puls_senden_und_offline_still(self):
        self.assertEqual(fm.puls("backup", "fehler", "letzte Zeilen", self.cfg, base=self.srv.url + "/K"), "ok")
        r = self.srv.requests[0]
        self.assertEqual((r["path"], r["body"]), ("/K/backup/fail?create=1", b"letzte Zeilen"))
        self.assertTrue(fm.puls("backup", "ok", "", self.cfg, base="http://127.0.0.1:9/K").startswith("offline"))
        self.assertEqual(fm.puls("backup", "ok", "", self.cfg, base=""), "nicht eingerichtet")


class Config(Base):
    def test_abschnitte_flach_und_unbekanntes_ignoriert(self):
        p = self.home / "c.toml"
        p.write_text('[ziel]\nart = "gotify"\nquatsch = 1\n[melden]\nwache = "warn"\n')
        c = fm.load_config(p)
        self.assertEqual((c["art"], c["wache"], c["sperre_stunden"]), ("gotify", "warn", 6))
        self.assertNotIn("quatsch", c)
        self.assertEqual(fm.load_config(self.home / "fehlt.toml"), fm.DEFAULTS)

    def test_repo_config_passt_zu_den_vorgaben(self):
        c = fm.load_config(_env.ROOT / "fernmeldung/.config/fernmeldung/config.toml")
        self.assertEqual(set(c), set(fm.DEFAULTS))
        self.assertEqual(c["art"], "ntfy")


class Aufruf(Base):
    """Die CLI mit secret-tool-Attrappe, wie Skripte und systemd sie aufrufen."""

    def run_cli(self, *args, secrets=None, env=None):
        sdir = self.home / "secrets"
        sdir.mkdir(exist_ok=True)
        for k, v in (secrets or {}).items():
            (sdir / f"service_fernmeldung_key_{k}").write_text(v)
        e = {"HOME": str(self.home), "PATH": f"{FAKES}:{os.environ['PATH']}", "FAKE_SECRET_DIR": str(sdir), **(env or {})}
        return subprocess.run([str(BIN), *args], env=e, capture_output=True, text=True, timeout=30)

    def test_senden_exit_codes(self):
        self.assertEqual(self.run_cli("senden", "x").returncode, 3)
        r = self.run_cli("senden", "--prio", "dringend", "--quelle", "backup", "Titel", "Text",
                         secrets={"url": self.srv.url + "/t"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.srv.json()["priority"], 4)
        self.assertEqual(self.run_cli("senden", "y", secrets={"url": "http://127.0.0.1:9/t"}).returncode, 4)
        r = self.run_cli("status", "--json")
        d = json.loads(r.stdout)
        self.assertEqual((d["eingerichtet"], d["warteschlange"], d["puls_eingerichtet"]), (True, 1, False))

    def test_puls_systemd_scheitert_nie(self):
        r = self.run_cli("puls", "backup", "--systemd", secrets={"puls-url": self.srv.url + "/K"},
                         env={"SERVICE_RESULT": "exit-code", "EXIT_STATUS": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.srv.requests[0]["path"], "/K/backup/1?create=1")
        self.assertEqual(self.srv.requests[0]["body"], b"")          # ohne INVOCATION_ID kein Journal
        self.run_cli("puls", "backup", "--systemd", secrets={"puls-url": self.srv.url + "/K"},
                     env={"SERVICE_RESULT": "exit-code", "EXIT_STATUS": "1", "INVOCATION_ID": "ab" * 16,
                          "FAKE_JOURNAL": "restic: kaputt"})
        self.assertEqual(self.srv.requests[1]["body"], b"restic: kaputt\n")
        r = self.run_cli("puls", "backup", secrets={"puls-url": "http://127.0.0.1:9/K"})
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.run_cli("puls", "backup", "quatsch").returncode, 2)


if __name__ == "__main__":
    unittest.main()
