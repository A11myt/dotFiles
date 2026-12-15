"""tests/lauf.py: Auswertung der unittest-Ausgabe und Auswahl der Module."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import lauf

OUT = """..s.F
======================================================================
FAIL: test_x (test_a.A.test_x)
----------------------------------------------------------------------

Slowest test durations
----------------------------------------------------------------------
1.250s     test_x (test_a.A.test_x)
0.010s     test_y (test_a.A.test_y)

----------------------------------------------------------------------
Ran 5 tests in 1.300s

FAILED (failures=1, errors=2, skipped=1)
"""


class Parse(unittest.TestCase):
    def test_fehlschlag(self):
        r = lauf.parse(OUT, 1)
        self.assertFalse(r["ok"])
        self.assertEqual((r["tests"], r["failures"], r["errors"], r["skipped"]), (5, 1, 2, 1))
        self.assertEqual(r["langsam"][0], {"s": 1.25, "test": "test_a.A.test_x"})
        self.assertNotIn("Slowest", lauf.DURATIONS.sub("", OUT))
        self.assertIn("Ran 5 tests", lauf.DURATIONS.sub("", OUT))

    def test_gruen_und_leer(self):
        self.assertTrue(lauf.parse("Ran 3 tests in 0.1s\n\nOK (skipped=2)\n", 0)["ok"])
        self.assertEqual(lauf.parse("Ran 3 tests in 0.1s\n\nOK (skipped=2)\n", 0)["skipped"], 2)
        self.assertTrue(lauf.parse("Ran 0 tests in 0.0s\n\nNO TESTS RAN\n", 5)["ok"])
        self.assertFalse(lauf.parse("Traceback …\nImportError", 1)["ok"])   # Modul lässt sich nicht laden

    def test_muster(self):
        self.assertIn("test_lauf.py", lauf.module_files(["lauf"]))
        self.assertEqual(lauf.module_files(["gibtsnichtxyz"]), [])
        self.assertEqual(lauf.main(["gibtsnichtxyz"]), 2)


class Flackern(unittest.TestCase):
    def test_immer_rot_und_flackert(self):
        res = [{"modul": "test_a.py", "rot": ["test_a.A.x", "test_a.A.y"]},
               {"modul": "test_a.py", "rot": ["test_a.A.x"]},
               {"modul": "test_a.py", "rot": []}, {"modul": "test_b.py", "rot": []}]
        fl = lauf.flackern(res, 2)
        self.assertEqual(fl["test_a.py"]["test_a.A.x"]["art"], "immer rot")
        self.assertEqual(fl["test_a.py"]["test_a.A.y"], {"rot": 1, "von": 2, "art": "flackert"})
        self.assertNotIn("test_b.py", fl)

    def test_rote_tests_aus_der_ausgabe(self):
        self.assertEqual(lauf.parse(OUT, 1)["rot"], ["test_a.A.test_x"])
        self.assertEqual(lauf.parse("ImportError: kaputt\n", 1)["rot"],
                         ["(Modul lässt sich nicht laden oder bricht ab)"])


class Isolation(unittest.TestCase):
    def test_eigenes_home_echte_caches(self):
        env = lauf.isoliert({"HOME": "/home/echt", "XDG_CONFIG_HOME": "/home/echt/.config", "PATH": "/bin"},
                            Path("/tmp/h"))
        self.assertEqual(env["HOME"], "/tmp/h")
        self.assertNotIn("XDG_CONFIG_HOME", env)                   # folgt dem neuen HOME
        self.assertEqual(env["XDG_CACHE_HOME"], str(lauf.REAL_CACHE))
        self.assertIn("GIT_AUTHOR_EMAIL", env)

    def test_spuren(self):
        with tempfile.TemporaryDirectory() as d:
            h = Path(d)
            (h / ".config/leer").mkdir(parents=True)
            self.assertEqual(lauf.home_spuren(h), [])                  # leere Ordner zählen nicht
            (h / ".config/a").write_text("x")
            (h / ".local").mkdir()
            (h / ".local/link").symlink_to("/gibtsnicht")
            self.assertEqual(lauf.home_spuren(h), ["~/.config/a", "~/.local/link"])
            self.assertEqual(lauf.home_spuren(h, grenze=1), ["~/.config/a", "…"])


@unittest.skipUnless(lauf.netz_abschaltbar(), "unshare --net geht hier nicht")
class OhneNetz(unittest.TestCase):
    def test_loopback_ja_aussen_nein_eigene_uid(self):
        code = ("import os, socket\n"
                "s = socket.socket(); s.bind(('127.0.0.1', 0)); s.listen()\n"
                "socket.create_connection(s.getsockname(), timeout=2)\n"
                "try:\n    socket.create_connection(('192.0.2.1', 80), timeout=2); print('netz')\n"
                "except OSError:\n    print('ohne', os.getuid())\n")
        r = subprocess.run([*lauf.OHNE_NETZ, sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.stdout.split(), ["ohne", str(os.getuid())], r.stderr)


if __name__ == "__main__":
    unittest.main()
