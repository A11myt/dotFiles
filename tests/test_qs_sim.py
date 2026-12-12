"""Quickshell-Oberfläche im Prüfstand (tests/qs_sim.py): startet shell.qml in einer echten QML-Engine
mit Attrappen aller Quickshell-Typen (erzeugt aus den Quickshell-Typdateien, tests/qs_stubgen.py).

Findet, was qmllint nicht sieht: Laufzeitfehler beim Start (TypeError, ReferenceError, falsche Werte
für Eigenschaften), fehlende Komponenten, eigene Funktionen/Eigenschaften, die ein finales Qt-Mitglied
verdecken und deshalb still ignoriert werden. Übersprungen ohne PySide6 (`pip install
PySide6-Essentials`, braucht libEGL) oder ohne Quickshell-Typen (siehe tests/qs_lint.py).
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import qs_lint

SIM = Path(__file__).resolve().parent / "qs_sim.py"


def available() -> str | None:
    r = subprocess.run([sys.executable, "-c", "from PySide6 import QtGui, QtQml"], capture_output=True, text=True)
    if r.returncode:
        return "PySide6 nicht nutzbar: " + (r.stderr.strip().splitlines() or ["?"])[-1]
    try:
        qs_lint.quickshell_types()
    except (RuntimeError, OSError) as e:
        return f"Quickshell-Typen nicht verfügbar: {e}"
    return None


WHY = available()


def sim(src: Path | None = None) -> list[dict]:
    args = [sys.executable, str(SIM), "--ms", "800"] + (["--src", str(src)] if src else [])
    r = subprocess.run(args, capture_output=True, text=True, timeout=180)
    if r.returncode not in (0, 1):
        raise AssertionError(f"qs_sim.py abgebrochen ({r.returncode}): {r.stderr[-2000:]}")
    return [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]


def fmt(evs: list) -> str:
    return "\n".join(f"{e['file']}:{e['line']}: {e['msg']}" for e in evs)


@unittest.skipIf(WHY, WHY or "")
class QsSimTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events = sim()

    def test_starts_without_errors(self):
        errors = [e for e in self.events if e["t"] == "error"]
        self.assertEqual(errors, [], "Laufzeitfehler beim Start der Oberfläche:\n" + fmt(errors))

    def test_everything_loaded(self):
        """Alle IpcHandler sind entstanden – sonst wurde ein Teil der Oberfläche gar nicht geladen."""
        want = sorted(re.findall(r'\bIpcHandler\s*\{[^}]*?target:\s*"([^"]+)"',
                                 "\n".join(f.read_text() for f in qs_lint.QS.rglob("*.qml")), re.S))
        got = sorted(e["data"] for e in self.events if e["t"] == "ipc")
        self.assertEqual(got, want)

    def test_detects_runtime_errors(self):
        """Gegenprobe: eingebaute Laufzeitfehler müssen gemeldet werden."""
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "qs"
            shutil.copytree(qs_lint.QS, src, symlinks=True)
            panels = src / "services/Panels.qml"
            text = panels.read_text()
            i = text.rindex("}")
            panels.write_text(text[:i] + "    Component.onCompleted: gibtsNicht.auch()\n"
                              "    property int kaputt: Config.gibtsNicht.wert\n}\n")
            osd = src / "components/Pill.qml"
            text = osd.read_text()
            i = text.rindex("}")
            osd.write_text(text[:i] + "    function focus(x) { }\n}\n")
            msgs = fmt([e for e in sim(src) if e["t"] == "error"])
        self.assertIn("gibtsNicht is not defined", msgs)
        self.assertIn("Cannot read property 'wert' of undefined", msgs)
        self.assertIn("Final member focus", msgs)


if __name__ == "__main__":
    unittest.main()
