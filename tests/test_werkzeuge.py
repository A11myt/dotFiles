"""werkzeuge: liest Aufrufzeilen aus den --help-Texten und liefert daraus die nächsten Wörter für die zsh-Vervollständigung."""
import importlib.machinery
import importlib.util
import os
import shutil
import sys
import subprocess
import tempfile
import unittest
from pathlib import Path

import _env

BIN = _env.ROOT / "bin/.local/bin"
COMPLETION = _env.ROOT / "zsh/.config/zsh/completions/_werkzeuge"


def lade():
    sys.dont_write_bytecode = True   # kein __pycache__ in bin/.local/bin (würde nach ~/.local/bin verlinkt)
    loader = importlib.machinery.SourceFileLoader("werkzeuge", str(BIN / "werkzeuge"))
    spec = importlib.util.spec_from_loader("werkzeuge", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


W = lade()

HILFE = """beispiel – macht Beispiele.

  beispiel                 alles anzeigen
  beispiel liste [--json]  dasselbe
  beispiel lauf [auswahl…]  Prüfungen durchgehen; auswahl = id
       --alle             auch bestandene
  beispiel modus [an|aus]  umschalten
  beispiel bild <bild> [--mode dark|light] [--stufe N]
                           Bild setzen
                           mit langer Beschreibung
  beispiel --check         nur prüfen. Danach mehr Text

Exit-Code: 0
"""


def namen(paare):
    return [w for w, _ in paare]


class ParserTest(unittest.TestCase):
    def test_aufrufzeilen(self):
        a = W.aufrufe("beispiel", HILFE)
        self.assertEqual([x["syntax"] for x in a], ["beispiel", "beispiel liste [--json]", "beispiel lauf [auswahl…]",
                                                     "beispiel modus [an|aus]",
                                                     "beispiel bild <bild> [--mode dark|light] [--stufe N]",
                                                     "beispiel --check"])
        self.assertEqual(a[0]["text"], "alles anzeigen")
        self.assertEqual(a[0]["pfad"], [])
        self.assertEqual(a[2]["optionen"], {"--alle": []})
        self.assertEqual(a[2]["optionstexte"], {"--alle": "auch bestandene"})
        self.assertEqual(a[4]["pfad"], ["bild"])
        self.assertEqual(a[4]["optionen"], {"--mode": ["dark|light"], "--stufe": ["N"]})
        self.assertEqual(a[4]["text"], "Bild setzen mit langer Beschreibung")

    def test_woerter(self):
        self.assertEqual(namen(W.woerter("beispiel", [], HILFE)), ["bild", "lauf", "liste", "modus", "--check"])
        self.assertEqual(namen(W.woerter("beispiel", ["liste"], HILFE)), ["--json"])
        self.assertEqual(namen(W.woerter("beispiel", ["lauf"], HILFE)), ["--alle"])
        self.assertEqual(namen(W.woerter("beispiel", ["modus"], HILFE)), ["an", "aus"])
        self.assertEqual(namen(W.woerter("beispiel", ["bild"], HILFE)), ["@dateien", "--mode", "--stufe"])
        self.assertEqual(namen(W.woerter("beispiel", ["bild", "x.png", "--mode"], HILFE)), ["dark", "light"])
        self.assertEqual(namen(W.woerter("beispiel", ["bild", "--stufe"], HILFE)), ["@nichts"])
        # schon getippte Optionen nicht noch einmal anbieten
        self.assertEqual(namen(W.woerter("beispiel", ["bild", "x.png", "--mode", "dark"], HILFE)), ["--stufe"])

    def test_exitcodes(self):
        roh, codes = W.exitcodes("x\n\nExit-Code: 0 = gut, 1 = schlecht; sonst x,\n           10 = mit --check: neu.\nDanach\n")
        self.assertEqual(codes, {"0": "gut", "1": "schlecht; sonst x", "10": "mit --check: neu"})
        self.assertTrue(roh.startswith("0 = gut") and roh.endswith("neu."))
        self.assertEqual(W.exitcodes("ohne"), ("", {}))

    def test_knapp(self):
        self.assertEqual(W.knapp("nur prüfen. Danach mehr Text"), "nur prüfen")
        self.assertEqual(W.knapp("Ergebnis setzen (z. B. von Hand); sonst nichts"), "Ergebnis setzen (z. B. von Hand)")
        self.assertEqual(W.knapp("Prüfungen durchgehen. Danach kommt mehr"), "Prüfungen durchgehen")
        self.assertLessEqual(len(W.knapp("wort " * 40)), 90)


class EchteWerkzeugeTest(unittest.TestCase):
    """Die echten Hilfetexte liefern, was man beim Tippen erwartet."""

    @classmethod
    def setUpClass(cls):
        cls.cache = Path(tempfile.mkdtemp())

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.cache, True)

    def woerter(self, name, *getippt):
        return namen(W.woerter(name, list(getippt), W.hilfe(name, self.cache)))

    def test_jedes_werkzeug_hat_aufrufzeilen(self):
        for name in W.befehle():
            with self.subTest(werkzeug=name):
                self.assertTrue(W.aufrufe(name, W.hilfe(name, self.cache)), "keine Zeile „  name …“ in --help")

    def test_exitcodes_in_jeder_hilfe(self):
        """Jede Hilfe nennt ihre Exit-Codes; wer Optionen prüft (tests/test_werkzeuge_cli.py), nennt 2 = Aufruf falsch."""
        import test_werkzeuge_cli
        for name in W.befehle():
            with self.subTest(werkzeug=name):
                roh, codes = W.exitcodes(W.hilfe(name, self.cache))
                self.assertTrue(roh, "keine Zeile „Exit-Code: …“")
                if name not in test_werkzeuge_cli.FREIE_ARGUMENTE:
                    self.assertIn("2", codes)

    def test_beispiele(self):
        self.assertIn("--sicherheit", self.woerter("dotdoctor"))
        self.assertIn("--zeiten", self.woerter("dotdoctor"))
        self.assertEqual(self.woerter("akku"), ["schonen", "status", "voll"])
        self.assertEqual(self.woerter("dotdrift")[:4], ["dienste", "etc", "home", "pakete"])
        self.assertIn("pacnew", self.woerter("sysupdate"))
        self.assertEqual(self.woerter("sysupdate", "pacnew"), ["--liste"])
        self.assertEqual(self.woerter("wallthemes", "bild.png", "--mode"), ["dark", "light"])
        self.assertIn("ssh", self.woerter("zugaenge", "erneuern"))
        self.assertIn("--probe", self.woerter("zugaenge", "erneuern", "ssh"))
        self.assertEqual(self.woerter("fernmeldung", "senden", "--prio"), ["dringend", "normal", "niedrig"])
        self.assertIn("zurueckholen", self.woerter("backup"))
        self.assertIn("--probe", self.woerter("backup", "zurueckholen"))

    def test_dynamische_werte(self):
        self.assertIn("sicherheit", self.woerter("dotdoctor", "--nur"))
        ids = self.woerter("abnahme", "zeige")
        self.assertIn("dotdrift", ids)
        self.assertIn("Sicherheit", self.woerter("abnahme", "lauf"))

    def test_cache_folgt_der_datei(self):
        t1 = W.hilfe("akku", self.cache)
        self.assertTrue((self.cache / "akku.txt").read_text().endswith(t1))
        (self.cache / "akku.txt").write_text("veraltet\nalt")
        self.assertEqual(W.hilfe("akku", self.cache), t1)


class ZshTest(unittest.TestCase):
    def test_compdef_nennt_alle_befehle(self):
        kopf = COMPLETION.read_text().splitlines()[0].split()
        self.assertEqual(kopf[0], "#compdef")
        self.assertEqual(sorted(kopf[1:]), W.befehle())

    @unittest.skipUnless(shutil.which("zsh") or os.environ.get("ZSH_BIN"), "zsh fehlt")
    def test_zsh_ruft_werkzeuge(self):
        """Die zsh-Funktion reicht die getippten Wörter weiter und trennt Dateien/Werte (ohne compsys: Attrappen)."""
        skript = r"""
[[ -n $ZSH_MODULE_PATH ]] && module_path=($ZSH_MODULE_PATH $module_path)
_describe() { shift 3; print -l -- "${(@P)1}"; }
_files() { print '<dateien>'; }
fpath=(%s $fpath); autoload -Uz _werkzeuge
service=wallthemes; words=(wallthemes bild.png --mode ''); CURRENT=4; _werkzeuge
service=wallthemes; words=(wallthemes ''); CURRENT=2; _werkzeuge | grep -c -e '<dateien>' -e '^build:'
""" % COMPLETION.parent
        env = {**os.environ, "PATH": f"{BIN}:{os.environ['PATH']}", "XDG_CACHE_HOME": str(Path(tempfile.mkdtemp()))}
        zsh = os.environ.get("ZSH_BIN") or shutil.which("zsh")
        r = subprocess.run([zsh, "-f", "-c", skript], capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(r.stdout.split(), ["dark", "light", "2"], r.stderr)


if __name__ == "__main__":
    unittest.main()
