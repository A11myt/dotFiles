"""JSON-Vertrag von dotdoctor (docs/DOTDOCTOR.md): Beispiele in der Doku ↔ echte Ausgaben ↔ was Widget und health.py lesen.

dotdoctor läuft zweimal in einem Wegwerf-$HOME (beim zweiten Mal tragen offene Befunde „seit“, dazwischen wird ein
Befund behoben, damit der Verlauf „behoben“ füllt). Die Struktur jeder Ausgabe muss zum Beispiel in der Doku passen
(gleiche Felder und Typen, Vergleich wie bei tests/qs_ausgaben.toml).
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _env
from test_qs_ausgaben import diff, shape

DOC = _env.ROOT / "docs/DOTDOCTOR.md"
DD = _env.ROOT / "bin/.local/bin/dotdoctor"
SIDEBAR = _env.ROOT / "quickshell/.config/quickshell/panels/Sidebar.qml"
HEALTH = _env.ROOT / "quickshell/.config/quickshell/scripts/health.py"


def beispiele() -> dict[str, object]:
    """```json <aufruf> … ``` aus der Doku → {aufruf: JSON}."""
    text = DOC.read_text(encoding="utf-8")
    return {m.group(1).strip(): json.loads(m.group(2)) for m in re.finditer(r"```json ([^\n]+)\n(.*?)```", text, re.S)}


def felder(v, out=None) -> set[str]:
    out = set() if out is None else out
    if isinstance(v, dict):
        for k, x in v.items():
            out.add(k)
            felder(x, out)
    elif isinstance(v, list):
        for x in v:
            felder(x, out)
    return out


class Vertrag(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        home = Path(cls.tmp.name)
        env = {**os.environ, "HOME": str(home), "XDG_STATE_HOME": str(home / ".local/state")}

        def run(*args):
            r = subprocess.run([sys.executable, str(DD), *args], env=env, capture_output=True, text=True, timeout=120)
            return json.loads(r.stdout)

        run("--json")                                  # erster Lauf: Verlauf anlegen
        (home / ".config/backup").mkdir(parents=True)  # „kein Backup eingerichtet“ verschwindet → behoben
        (home / ".config/backup/config").write_text("RESTIC_REPOSITORY=/nirgends\n")
        cls.echt = {"dotdoctor --json": run("--json"), "dotdoctor --aktionen --json": run("--aktionen", "--json"),
                    "dotdoctor --verlauf --json": run("--verlauf", "--json")}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_doku_hat_alle_ausgaben(self):
        self.assertEqual(set(beispiele()), set(self.echt))

    def test_struktur_wie_in_der_doku(self):
        for aufruf, beispiel in beispiele().items():
            with self.subTest(aufruf=aufruf):
                echt = self.echt[aufruf]
                self.assertEqual(echt.get("format"), 2)
                if aufruf.startswith("dotdoctor --verlauf"):
                    # Schlüssel von „offen“ sind Befunde, keine Felder: Einträge wie eine Liste vergleichen
                    beispiel = {**beispiel, "offen": list(beispiel["offen"].values())}
                    echt = {**echt, "offen": list(echt["offen"].values())}
                    self.assertTrue(echt["behoben"], "kein behobener Befund entstanden")
                probleme = diff(shape(beispiel), shape(echt), {"results[].aktion": "", "aktionen[].seit": ""})
                self.assertEqual(probleme, [], f"docs/DOTDOCTOR.md passt nicht zu {aufruf}:\n" + "\n".join(probleme))

    def test_seit_ab_dem_zweiten_lauf(self):
        offen = [r for r in self.echt["dotdoctor --json"]["results"] if r["state"] != "ok"]
        self.assertTrue(offen)
        self.assertTrue(any("seit" in r for r in offen), offen)
        self.assertFalse(any("seit" in r for r in self.echt["dotdoctor --json"]["results"] if r["state"] == "ok"))

    def test_widget_und_health_lesen_nur_dokumentiertes(self):
        doku = felder(list(beispiele().values()))
        qml = SIDEBAR.read_text(encoding="utf-8")
        block = qml[qml.index("id: healthW"):]
        block = block[:block.index("Component {")] if "Component {" in block else block
        # Befund-Felder im Widget; Arch-News/Updates sind eigene Objekte (Vertrag in qs_ausgaben.toml)
        gelesen = set(re.findall(r"modelData\??\.(\w+)", block)) - {"title", "link"}
        gelesen |= set(re.findall(r"\baktion\??\.(\w+)", block)) | set(re.findall(r"\ba\??\.(\w+)", block))
        self.assertTrue(gelesen)
        self.assertLessEqual(gelesen, doku, f"Widget liest Undokumentiertes: {sorted(gelesen - doku)}")
        py = HEALTH.read_text(encoding="utf-8")
        aus_json = set(re.findall(r'data(?:\["(\w+)"\]|\.get\("(\w+)")', py))
        aus_json = {a or b for a, b in aus_json}
        self.assertTrue(aus_json)
        self.assertLessEqual(aus_json, doku, f"health.py liest Undokumentiertes: {sorted(aus_json - doku)}")


if __name__ == "__main__":
    unittest.main()
