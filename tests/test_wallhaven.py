"""wallhaven.py: Suchergebnis als JSON und Download mit Prüfung der Bilddaten (ohne Netz)."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import _env

_env.setup()
import wallhaven  # noqa: E402

HIT = {"id": "abc123", "thumbs": {"small": "https://th.wallhaven.cc/small/ab/abc123.jpg"},
       "path": "https://w.wallhaven.cc/full/ab/wallhaven-abc123.jpg", "resolution": "2560x1440", "file_size": 1234}
URL = HIT["path"]
JPG = b"\xff\xd8\xff\xe0" + b"0" * 100
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 "


def run(fn, *args):
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = fn(*args)
    return code, buf.getvalue().strip()


class Search(unittest.TestCase):
    def search(self, answer, query="", page=1):
        calls = []

        def fake_get(url, timeout=15):
            calls.append(url)
            if isinstance(answer, Exception):
                raise answer
            return json.dumps(answer).encode()
        with mock.patch.object(wallhaven, "get", fake_get):
            code, out = run(wallhaven.search, query, page)
        self.assertEqual(code, 0)
        return json.loads(out), calls[0]

    def test_treffer(self):
        d, url = self.search({"data": [HIT], "meta": {"current_page": 2, "last_page": 7}}, " berge ", 2)
        self.assertEqual(d, {"items": [{"id": "abc123", "thumb": HIT["thumbs"]["small"], "full": URL,
                                        "res": "2560x1440", "size": 1234}], "page": 2, "lastPage": 7})
        self.assertIn("q=berge", url)
        self.assertIn("sorting=relevance", url)
        self.assertIn("purity=100", url)   # nur jugendfrei
        self.assertIn("page=2", url)

    def test_leer_ist_toplist(self):
        _, url = self.search({"data": [], "meta": {"current_page": 1, "last_page": 1}}, "   ")
        self.assertIn("sorting=toplist", url)
        self.assertNotIn("q=", url)

    def test_netzfehler_als_json(self):
        d, _ = self.search(OSError("weg"))
        self.assertEqual(d, {"items": [], "error": "OSError"})

    def test_unerwartete_antwort_als_json(self):
        """Fehler-JSON ohne „meta“ oder kaputte Einträge: kein Traceback, sondern {error}."""
        self.assertEqual(self.search({"error": "rate limit"})[0], {"items": [], "error": "KeyError"})
        d, _ = self.search({"data": [{"id": "x"}], "meta": {"current_page": 1, "last_page": 1}})
        self.assertEqual(d["error"], "KeyError")


class Download(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dest = Path(d.name) / "wallpapers"
        p = mock.patch.object(wallhaven, "DEST", self.dest)
        p.start()
        self.addCleanup(p.stop)

    def get(self, data: bytes, wid="abc123", url=URL):
        fake = mock.Mock(return_value=data)
        with mock.patch.object(wallhaven, "get", fake):
            code, out = run(wallhaven.download, wid, url)
        return code, out, fake

    def test_jpg(self):
        code, out, _ = self.get(JPG)
        self.assertEqual(code, 0)
        self.assertEqual(out, str(self.dest / "wallhaven-abc123.jpg"))
        self.assertEqual(Path(out).read_bytes(), JPG)
        self.assertEqual([f.name for f in self.dest.iterdir()], ["wallhaven-abc123.jpg"])

    def test_endung_nach_inhalt(self):
        self.assertTrue(self.get(b"\x89PNG\r\n\x1a\n...")[1].endswith(".png"))
        self.assertTrue(self.get(WEBP, wid="webp01")[1].endswith("wallhaven-webp01.webp"))

    def test_kein_bild(self):
        for data in (b"<html>Fehler</html>", b"RIFF\x00\x00\x00\x00WAVEfmt "):
            code, out, _ = self.get(data, wid="kein01")
            self.assertEqual((code, out), (1, ""))
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_ungueltige_angaben(self):
        for wid, url in (("../etc", URL), ("ABC123", URL), ("abc123", "https://evil.example/full/x.jpg"),
                         ("abc123", "http://w.wallhaven.cc/full/ab/x.jpg")):
            code, out, fake = self.get(JPG, wid, url)
            self.assertEqual(code, 2, (wid, url))
            fake.assert_not_called()

    def test_vorhanden_wird_nicht_neu_geladen(self):
        self.dest.mkdir()
        (self.dest / "wallhaven-abc123.png").write_bytes(b"x")
        code, out, fake = self.get(JPG)
        self.assertEqual((code, out), (0, str(self.dest / "wallhaven-abc123.png")))
        fake.assert_not_called()

    def test_rest_eines_abbruchs_zaehlt_nicht(self):
        """Eine liegengebliebene .part-Datei darf nicht als fertiges Wallpaper zurückkommen."""
        self.dest.mkdir()
        (self.dest / "wallhaven-abc123.part").write_bytes(b"\xff\xd8")
        code, out, fake = self.get(JPG)
        self.assertEqual((code, out), (0, str(self.dest / "wallhaven-abc123.jpg")))
        fake.assert_called_once()


if __name__ == "__main__":
    unittest.main()
