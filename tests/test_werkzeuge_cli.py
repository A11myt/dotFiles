"""Vertrag aller eigenen Werkzeuge in bin/.local/bin:

- `-h`/`--help` zeigt die Hilfe (Exit 0, nennt den Befehl) und tut sonst NICHTS: kein anderes Programm wird
  aufgerufen, in $HOME entsteht keine Datei (früher startete `dotdoctor --help` den vollen Lauf und
  `dropdown --help` blendete das Terminal ein).
- Eine unbekannte Option (Tippfehler) bricht mit Exit 2 und Hinweis auf stderr ab, statt still etwas anderes zu tun
  (früher lief `dotdoctor --sicherhiet` einfach alle Abschnitte).

Die Werkzeuge laufen dafür mit leerem $HOME und einem PATH, der nur Interpreter und ein paar Textwerkzeuge enthält:
Ruft ein Werkzeug trotzdem etwas anderes auf, landet „command not found“ auf stderr und der Test schlägt fehl.
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import _env

BIN = _env.ROOT / "bin/.local/bin"
WERKZEUGE = sorted(p.name for p in BIN.iterdir() if p.is_file() and os.access(p, os.X_OK))
# Was die Hilfe selbst braucht (Bash-Werkzeuge drucken ihren Kopfkommentar mit sed)
ERLAUBT = ("python3", "bash", "sh", "env", "sed", "cat", "dirname", "readlink", "realpath", "basename")
# Werkzeuge, deren Argumente frei sind (Dateien, Befehle, Unit-Namen) – dort ist „--xyz“ keine Option
FREIE_ARGUMENTE = {"godot-nvim", "logrun", "unit-failed", "ssh-askpass-keyring.sh"}
UNBEKANNT = "--gibts-nicht"


class WerkzeugeCliTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.pfad = cls.tmp / "pfad"
        cls.pfad.mkdir()
        for name in ERLAUBT:
            ziel = shutil.which(name)
            if ziel:
                (cls.pfad / name).symlink_to(ziel)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, True)

    def aufruf(self, name: str, *args: str) -> tuple[subprocess.CompletedProcess, list[str]]:
        home = Path(tempfile.mkdtemp(dir=self.tmp))
        env = {"HOME": str(home), "PATH": str(self.pfad), "LANG": "C.UTF-8", "TZ": "Europe/Berlin",
               "XDG_RUNTIME_DIR": str(home / "run"), "PYTHONDONTWRITEBYTECODE": "1"}
        r = subprocess.run([str(BIN / name), *args], capture_output=True, text=True, env=env, timeout=30,
                           stdin=subprocess.DEVNULL)
        neu = sorted(str(p.relative_to(home)) for p in home.rglob("*"))
        return r, neu

    def test_werkzeuge_gefunden(self):
        self.assertGreaterEqual(len(WERKZEUGE), 20)

    def test_hilfe_ohne_nebenwirkungen(self):
        for name in WERKZEUGE:
            for flag in ("--help", "-h"):
                with self.subTest(werkzeug=name, flag=flag):
                    r, neu = self.aufruf(name, flag)
                    self.assertEqual(r.returncode, 0, r.stderr)
                    self.assertEqual(r.stderr, "")
                    self.assertIn(name, r.stdout)
                    self.assertGreater(len(r.stdout.splitlines()), 1, "Hilfe ist nur eine Zeile")
                    self.assertEqual(neu, [], "Hilfe legt Dateien in $HOME an")

    def test_unbekannte_option(self):
        for name in WERKZEUGE:
            if name in FREIE_ARGUMENTE:
                continue
            with self.subTest(werkzeug=name):
                r, neu = self.aufruf(name, UNBEKANNT)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn(UNBEKANNT, r.stderr)
                self.assertNotIn("Traceback", r.stderr)
                self.assertNotIn("not found", r.stderr)
                self.assertEqual(neu, [], "Aufruf mit unbekannter Option legt Dateien in $HOME an")


if __name__ == "__main__":
    unittest.main()
