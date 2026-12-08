"""Quickshell-Fernsteuerung: passen alle `qs ipc call <ziel> <funktion> …` zu den IpcHandlern im QML?

`qs ipc call` meldet bei unbekanntem Ziel oder falscher Funktion keinen Fehler (siehe bin/lock) –
eine Taste, die ins Leere ruft, fällt sonst erst auf, wenn man sie drückt. Geprüft werden
Tastenkürzel, Skripte, Configs und QML-Aufrufe (`["qs", "ipc", "call", …]`): Ziel und Funktion
vorhanden, Anzahl der Argumente stimmt, und bei Funktionen mit festen Werten (Panel-Namen,
Seiten) ist der Wert einer, den das QML kennt.
"""
import re
import subprocess
import unittest
from pathlib import Path

import _env

ROOT = _env.ROOT
QS = ROOT / "quickshell/.config/quickshell"


def block(text: str, start: int) -> str:
    """Text vom '{' ab start bis zur passenden '}'."""
    i = text.index("{", start)
    depth = 0
    for j in range(i, len(text)):
        depth += {"{": 1, "}": -1}.get(text[j], 0)
        if depth == 0:
            return text[i:j + 1]
    return text[i:]


def handlers(root: Path = QS) -> dict:
    """{ziel: {funktion: anzahl_parameter}} aus allen IpcHandler-Blöcken; doppelte Ziele → 'dup'."""
    out, dups = {}, []
    for f in sorted(root.rglob("*.qml")):
        text = f.read_text(encoding="utf-8")
        for m in re.finditer(r"\bIpcHandler\s*\{", text):
            body = block(text, m.start())
            t = re.search(r'target:\s*"([^"]+)"', body)
            if not t:
                continue
            fns = {}
            for fm in re.finditer(r"\bfunction\s+(\w+)\s*\(([^)]*)\)", body):
                fns[fm.group(1)] = len([p for p in fm.group(2).split(",") if p.strip()])
            if t.group(1) in out:
                dups.append(t.group(1))
            out[t.group(1)] = fns
    return {"handlers": out, "dup": dups}


def allowed_values(root: Path = QS) -> dict:
    """Feste Argumentwerte, die das QML kennt: {(ziel, funktion): {werte}}."""
    qml = {f: f.read_text(encoding="utf-8") for f in root.rglob("*.qml")}
    alltext = "\n".join(qml.values())
    panels = set(re.findall(r'\bpanel:\s*"(\w+)"', alltext)) | set(re.findall(r'Panels\.open\s*===\s*"(\w+)"', alltext))
    pages = set(re.findall(r'Panels\.page\s*===\s*"(\w+)"', alltext)) - {"main"}
    settings = set(re.findall(r'win\.page\s*===\s*"(\w+)"', qml.get(root / "panels/Settings.qml", "")))
    return {("panels", "toggle"): panels, ("panels", "page"): pages, ("settings", "open"): settings}


SHELL_CALL = re.compile(r"\bqs ipc call ([\w$-]+) ([\w$-]+)((?: +[\w:.-]+)*)")
LIST_CALL = re.compile(r'"qs",\s*"ipc",\s*"call"((?:\s*,\s*"[^"]*")*)')
COMMENT = re.compile(r"(//|^\s*#|\s#\s|--)")


def calls(files: list) -> list:
    """[(ort, ziel, funktion, [args])] – Aufrufe in Kommentaren (Beispiele) werden übersprungen."""
    out = []
    for f in files:
        try:
            text = (ROOT / f).read_text(encoding="utf-8")
        except (UnicodeDecodeError, IsADirectoryError, FileNotFoundError):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            for m in SHELL_CALL.finditer(line):
                if COMMENT.search(line[:m.start()]):
                    continue
                out.append((f"{f}:{n}", m.group(1), m.group(2), m.group(3).split()))
            for m in LIST_CALL.finditer(line):
                if COMMENT.search(line[:m.start()]):
                    continue
                parts = re.findall(r'"([^"]*)"', m.group(1))
                if len(parts) >= 2:
                    out.append((f"{f}:{n}", parts[0], parts[1], parts[2:]))
    return out


def problems(found: list, hs: dict, values: dict) -> list:
    bad = []
    for where, target, fn, args in found:
        if "$" in target or "$" in fn:
            continue   # Ziel aus Variable – nicht statisch prüfbar
        if target not in hs:
            bad.append(f"{where}: unbekanntes Ziel '{target}'")
        elif fn not in hs[target]:
            bad.append(f"{where}: '{target}' hat keine Funktion '{fn}' (da: {', '.join(sorted(hs[target]))})")
        elif len(args) != hs[target][fn]:
            bad.append(f"{where}: {target} {fn} erwartet {hs[target][fn]} Argument(e), bekommt {len(args)}")
        elif (target, fn) in values and args and "$" not in args[0] and args[0] not in values[(target, fn)]:
            bad.append(f"{where}: {target} {fn} '{args[0]}' unbekannt (da: {', '.join(sorted(values[(target, fn)]))})")
    return bad


class QsIpc(unittest.TestCase):
    def setUp(self):
        files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
        self.files = [f for f in files if not f.startswith("tests/") and not f.endswith(".md")]

    def test_handlers_found_and_unique(self):
        h = handlers()
        self.assertEqual(h["dup"], [], "IpcHandler-Ziel doppelt vergeben")
        for t in ("panels", "launcher", "lock", "screenshot", "settings", "sidebar"):
            self.assertIn(t, h["handlers"])
        self.assertEqual(h["handlers"]["calendar"]["month"], 2)

    def test_allowed_values_found(self):
        v = allowed_values()
        self.assertTrue({"center", "quick", "calendar", "clipboard"} <= v[("panels", "toggle")])
        self.assertTrue({"wifi", "bluetooth", "audio"} <= v[("panels", "page")])
        self.assertIn("colors", v[("settings", "open")])

    def test_all_calls_match_handlers(self):
        found = calls(self.files)
        self.assertGreater(len(found), 30, "zu wenige Aufrufe gefunden – Muster kaputt?")
        self.assertEqual(problems(found, handlers()["handlers"], allowed_values()), [])

    def test_detects_mistakes(self):
        hs = {"panels": {"toggle": 1}, "lock": {"lock": 0}}
        vals = {("panels", "toggle"): {"quick"}}
        found = [("a", "panel", "toggle", ["quick"]), ("b", "lock", "lok", []), ("c", "lock", "lock", ["x"]),
                 ("d", "panels", "toggle", ["quik"]), ("e", "panels", "toggle", ["quick"]), ("f", "$t", "x", [])]
        out = problems(found, hs, vals)
        self.assertEqual([p.split(":")[0] for p in out], ["a", "b", "c", "d"])

    def test_call_patterns(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x"
            p.write_text('hl.bind("A", hl.dsp.exec_cmd("brightnessctl set +5% && qs ipc call osd brightness"))\n'
                         'run: () => Quickshell.execDetached(["qs", "ipc", "call", "settings", "open", "colors"])\n'
                         '// Beispiel: qs ipc call gibts nicht\n'
                         'qs ipc call calendar month 2026 12 >/dev/null\n')
            found = calls([str(p)])
        self.assertEqual([c[1:] for c in found], [("osd", "brightness", []), ("settings", "open", ["colors"]),
                                                  ("calendar", "month", ["2026", "12"])])


if __name__ == "__main__":
    unittest.main()
