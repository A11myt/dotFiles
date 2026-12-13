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
from unittest import mock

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


def sim(src: Path | None = None, *extra: str) -> list[dict]:
    args = [sys.executable, str(SIM), "--ms", "800", *extra] + (["--src", str(src)] if src else [])
    r = subprocess.run(args, capture_output=True, text=True, timeout=180)
    if r.returncode not in (0, 1):
        raise AssertionError(f"qs_sim.py abgebrochen ({r.returncode}): {r.stderr[-2000:]}")
    return [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]


def fmt(evs: list) -> str:
    return "\n".join(f"{e['file']}:{e['line']}: {e['msg']}" + (f"  [Schritt: {e['step']}]" if e.get("step") else "")
                     for e in evs)


class CommandProblemsTest(unittest.TestCase):
    """Prüfung der gestarteten Befehle – ohne Qt, mit erfundenen Ereignissen."""
    def test_detects_missing_scripts_and_programs(self):
        import qs_sim
        ev = lambda *argv: {"t": "process", "data": list(argv), "step": "x"}  # noqa: E731
        bad = qs_sim.command_problems([
            ev("/tmp/a/tree/qs/scripts/gibtsnicht.sh"),
            ev("python3", "-I", "/tmp/a/tree/qs/scripts/fehlt.py"),
            ev("/tmp/a/home/.local/bin/wallthemes", "state"),
            ev("bash", "-c", "unbekanntes-tool --x && hyprctl reload"),
            ev("hyprctl", "dispatch", "x"),
            ev(),
            {"t": "ran", "data": {"command": ["python3", "/x/tree/qs/scripts/keybinds.py"], "code": 1,
                                  "err": "Traceback: kaputt"}, "step": "cheatsheet toggle"},
        ])
        text = "\n".join(bad)
        self.assertIn("scripts/gibtsnicht.sh fehlt", text)
        self.assertIn("scripts/fehlt.py fehlt", text)
        self.assertIn("unbekanntes-tool: nicht in packages/befehle.txt", text)
        self.assertIn("Process ohne Befehl", text)
        self.assertIn("keybinds.py endet mit Code 1 (Schritt: cheatsheet toggle): Traceback: kaputt", text)
        self.assertNotIn("wallthemes", text)
        self.assertNotIn("hyprctl: nicht", text)


    def test_uncovered_commands(self):
        """Abdeckung: Befehle mit Auswertung ohne Beispiel werden gemeldet (Wegwerf-Pfade gekürzt),
        Ausnahmen aus UNFED_OK nicht."""
        import qs_sim
        ev = lambda *argv: {"t": "unfed", "data": list(argv), "step": "x"}  # noqa: E731
        events = [ev("readlink", "-e", "/tmp/qssim-ab12/home/.cache/x"), ev("/tmp/qssim-ab12/tree/qs/scripts/neu.sh"),
                  ev("gibts-ok", "--json"), {"t": "process", "data": ["egal"]}]
        with mock.patch.object(qs_sim, "UNFED_OK", [(r"^gibts-ok ", "Grund")]):
            self.assertEqual(qs_sim.uncovered(events), ["readlink -e …/.cache/x", "…/scripts/neu.sh"])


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

    def test_click_through_states(self):
        """Jeder Zustand, danach alle IpcHandler-Funktionen (Panels/Seiten auf und zu): keine Laufzeitfehler,
        alle gestarteten Befehle bekannt, und die Gegenprobe im Zustand („prüfen“) besteht."""
        for state in ("leer", "belebt"):
            with self.subTest(zustand=state):
                events = sim(None, "--zustand", state, "--klicken")
                errors = [e for e in events if e["t"] == "error"]
                self.assertEqual(errors, [], f"Zustand {state}:\n" + fmt(errors))
                ran = [e["data"] for e in events if e["t"] == "ran"]
                self.assertTrue(any(r["command"][-1].endswith("keybinds.py") and r["code"] == 0 for r in ran),
                                "keybinds.py ist im Prüfstand nicht gelaufen")
                done = [e for e in events if e["t"] == "done"]
                self.assertTrue(done and done[0]["data"] > 50, "Durchklicken nicht bis zum Ende gelaufen")
                if state == "belebt":
                    # Beispielausgaben (tests/qs_ausgaben.toml): jede wird abgerufen und kommt im QML an
                    unused = [e["data"] for e in events if e["t"] == "unused"]
                    self.assertEqual(unused, [[]], "Beispielausgaben, die kein Befehl abgerufen hat "
                                                   "(befehl-Regex veraltet?)")
                    fed = {e["data"] for e in events if e["t"] == "sample"}
                    self.assertGreaterEqual(len(fed), 15, f"zu wenige Beispielausgaben angekommen: {sorted(fed)}")

    def test_broken_outputs(self):
        """Zustand „kaputt“: jeder Befehl mit Beispiel antwortet leer, mit Unsinn oder scheitert (Exit 1) –
        keine Laufzeitfehler, und wo `kaputt` steht, zeigt das Widget den Fehler statt Daten."""
        for art in ("leer", "unsinn", "fehler"):
            with self.subTest(ausgaben=art):
                events = sim(None, "--zustand", "kaputt", "--ausgaben", art, "--klicken")
                errors = [e for e in events if e["t"] == "error"]
                self.assertEqual(errors, [], f"Antworten {art}:\n" + fmt(errors))
                self.assertEqual([e["data"] for e in events if e["t"] == "unused"], [[]])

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

    def test_detects_broken_output_handling(self):
        """Gegenprobe Beispielausgaben: liest das QML ein Feld falsch (Fehler wird per try/catch verschluckt)
        oder nutzt JS, das Qts Engine nicht kennt (flatMap), muss das im Zustand „belebt“ auffallen."""
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "qs"
            shutil.copytree(qs_lint.QS, src, symlinks=True)
            w = src / "bar/Weather.qml"
            w.write_text(w.read_text().replace("p.txt = d.text", "p.txt = d.temp"))
            c = src / "panels/Clipboard.qml"
            text = c.read_text()
            self.assertIn("[].concat(...imgs.map(", text)
            c.write_text(text.replace("[].concat(...imgs.map(i => [i.line, i.image]))", "imgs.flatMap(i => [i.line, i.image])"))
            msgs = fmt([e for e in sim(src, "--zustand", "belebt", "--klicken") if e["t"] == "error"])
        self.assertIn("Beispielausgabe [wetter]", msgs)
        self.assertIn("flatMap", msgs)


if __name__ == "__main__":
    unittest.main()
