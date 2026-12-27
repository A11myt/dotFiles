"""Quickshell-QML mit qmllint und den echten Quickshell-Typen (tests/qs_lint.py).

Findet Tippfehler in Eigenschaften und Funktionen eigener Singletons (`Panels.toggel`) und von
Quickshell-Typen (`Hyprland.refreshToplevelz`), unbekannte Eigenschaften in Komponenten, kaputte
`qs.*`-Importe und Syntaxfehler – ohne laufendes Quickshell. Übersprungen, wenn qmllint fehlt
(Paket qt6-declarative bzw. `pip install PySide6-Essentials`) oder die Quickshell-Typen weder
installiert noch ladbar sind.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import qs_lint

QMLLINT = qs_lint.find_qmllint()
TYPES, WHY = None, "qmllint fehlt"
if QMLLINT:
    try:
        TYPES, _ = qs_lint.quickshell_types()
    except (RuntimeError, OSError) as e:
        WHY = f"Quickshell-Typen nicht verfügbar: {e}"


def fmt(found: list) -> str:
    return "\n".join(f"{f['file']}:{f['line']}:{f['col']} [{f['id']}] {f['msg']}" for f in found)


class ModuleTreeTest(unittest.TestCase):
    def test_singleton_detection(self):
        self.assertTrue(qs_lint.is_singleton("// Kommentar\npragma Singleton\nimport QtQuick\n"))
        self.assertTrue(qs_lint.is_singleton("pragma ComponentBehavior: Bound\npragma Singleton\n"))
        self.assertFalse(qs_lint.is_singleton("import QtQuick\n// pragma Singleton\nItem {}\n"))

    def test_qmldir_per_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            qs_lint.module_tree(qs_lint.QS, Path(tmp))
            services = (Path(tmp) / "qs/services/qmldir").read_text()
            self.assertIn("module qs.services", services)
            self.assertIn("singleton Panels 1.0 Panels.qml", services)
            self.assertIn("Theme 1.0 Theme.qml", (Path(tmp) / "qs/qmldir").read_text())
            self.assertIn("module qs.panels.quick", (Path(tmp) / "qs/panels/quick/qmldir").read_text())

    def test_known_false_needs_matching_line(self):
        # Fehlalarme von qmllint 6.12 gelten nur an der passenden Stelle – Tippfehler bleiben Fehler
        kf = qs_lint.known_false
        self.assertTrue(kf("missing-property", 'Could not find property "top".', "    margins { top: 6 }"))
        self.assertTrue(kf("missing-property", 'Could not find property "item".', "    anchor.item: target"))
        self.assertIsNone(kf("missing-property", 'Could not find property "top".', "    foo.top: 6"))
        self.assertIsNone(kf("missing-property", 'Could not find property "topp".', "    margins { topp: 6 }"))
        self.assertTrue(kf("missing-property", 'Member "values" not found on type "UntypedObjectModel"'))
        self.assertIsNone(kf("missing-property", 'Member "valeus" not found on type "UntypedObjectModel"'))

    def test_patch_qmldirs_folds_submodules(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Quickshell/Hyprland/_Ipc").mkdir(parents=True)
            (root / "Quickshell/Hyprland/qmldir").write_text(
                "module Quickshell.Hyprland\ntypeinfo leer.qmltypes\nimport Quickshell.Hyprland._Ipc\n")
            (root / "Quickshell/Hyprland/_Ipc/qmldir").write_text(
                "module Quickshell.Hyprland._Ipc\ntypeinfo ipc.qmltypes\ndepends QtQuick\n")
            qs_lint.patch_qmldirs(root)
            text = (root / "Quickshell/Hyprland/qmldir").read_text()
            self.assertIn("typeinfo _Ipc/ipc.qmltypes", text)
            self.assertNotIn("import Quickshell.Hyprland._Ipc", text)
            self.assertIn("depends Quickshell", text)


class UnsupportedJsTest(unittest.TestCase):
    """JavaScript, das Qts Engine nicht kennt (qs_lint.UNSUPPORTED_JS) – ohne qmllint prüfbar."""
    def test_repo_qml_is_clean(self):
        found = qs_lint.js_findings()
        self.assertEqual(found, [], "JS, das Qts Engine nicht kennt:\n" + fmt(found))

    def test_detects_and_ignores(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            (src / "A.qml").write_text(
                "Item {\n"
                "    property var x: list.flatMap(i => [i, i])\n"
                "    function f(s) { return s.replaceAll(\"a\", \"b\").at(-1) }\n"
                "    readonly property var rx: /(?<jahr>\\d{4})/\n"
                "    // im Kommentar: a.flatMap(x) ist egal\n"
                "    property var y: list.map(f)   // ohne flat(\n"
                "    property string sh: \"echo $(x.flat(1))\"   // qs-js-ok: Bash im String\n"
                "}\n")
            (src / "b.js").write_text("const o = Object.fromEntries(e)\n")
            found = qs_lint.js_findings(src)
        got = sorted((f["file"].split("/")[-1], f["line"], f["msg"].split(" gibt")[0]) for f in found)
        self.assertEqual(got, [("A.qml", 2, "Array.prototype.flatMap"), ("A.qml", 3, "Array.prototype.at"),
                               ("A.qml", 3, "String.prototype.replaceAll"), ("A.qml", 4, "benannte RegExp-Gruppen"),
                               ("b.js", 1, "Object.fromEntries")])
        self.assertTrue(all(f["error"] for f in found))

    @unittest.skipIf(subprocess.run([sys.executable, "-c", "from PySide6 import QtQml"],
                                    capture_output=True).returncode, "PySide6 fehlt")
    def test_list_matches_engine(self):
        """Die Liste stimmt mit Qts Engine überein: alles darin fehlt wirklich. Kennt eine neuere Qt-Version
        etwas davon, schlägt der Test fehl – dann den Eintrag streichen (falls auch Quickshell auf dem
        Rechner damit läuft)."""
        names = [n for n, _, _ in qs_lint.UNSUPPORTED_JS if n != "benannte RegExp-Gruppen"]
        code = ("import json, sys\nfrom PySide6.QtCore import QCoreApplication\napp = QCoreApplication([])\n"
                "from PySide6.QtQml import QJSEngine\ne = QJSEngine()\n"
                "names = json.loads(sys.argv[1])\n"
                "print(json.dumps({'version': __import__('PySide6.QtCore').QtCore.qVersion(),"
                " 'known': [n for n in names if e.evaluate('typeof ' + n).toString() != 'undefined'],"
                " 'groups': e.evaluate('String(/(?<n>a)/.exec(\"a\").groups)').toString()}))\n")
        r = subprocess.run([sys.executable, "-c", code, json.dumps(names)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1000:])
        res = json.loads(r.stdout)
        self.assertEqual(res["known"], [], f"Qt {res['version']} kennt inzwischen: {res['known']}")
        self.assertEqual(res["groups"], "undefined", f"Qt {res['version']} kennt benannte RegExp-Gruppen")


@unittest.skipUnless(TYPES, WHY)
class QmlLintTest(unittest.TestCase):
    def test_repo_qml_is_clean(self):
        errors = [f for f in qs_lint.lint(qmllint=QMLLINT, types=TYPES) if f["error"]]
        self.assertEqual(errors, [], "qmllint-Fehler (python3 tests/qs_lint.py --alle zeigt alles):\n" + fmt(errors))

    def test_detects_typos(self):
        """Gegenprobe: eingebaute Fehler müssen als Fehler auffallen, sonst prüft der Test nichts."""
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "qs"
            shutil.copytree(qs_lint.QS, src, ignore=shutil.ignore_patterns("scripts", "data", "*.json"))
            shell = src / "shell.qml"
            text = shell.read_text()
            for a, b in (("Panels.toggle(name)", "Panels.toggel(name)"),
                         ("Hyprland.refreshToplevels()", "Hyprland.refreshToplevelz()")):
                self.assertIn(a, text)
                text = text.replace(a, b, 1)
            shell.write_text(text)
            (src / "osd/Kaputt.qml").write_text("import QtQuick\nItem { width: 3 +; }\n")
            (src / "osd/Import.qml").write_text("import QtQuick\nimport qs.servics\nItem {}\n")
            (src / "osd/Name.qml").write_text("import QtQuick\nItem { id: r; property int a: 1\n"
                                              "  Item { width: a + gibtsNicht } }\n")
            found = [f for f in qs_lint.lint(src, QMLLINT, TYPES) if f["error"]]
            msgs = fmt(found)
            for needle in ("toggel", "refreshToplevelz", "qs.servics", "Kaputt.qml", '"gibtsNicht"'):
                self.assertIn(needle, msgs)
            self.assertNotIn('Unbekannter Name "a"', msgs)


@unittest.skipUnless(TYPES, WHY)
class QsCheckTest(unittest.TestCase):
    def test_schnell(self):
        """bin/qs-check --schnell: der Lint-Teil, wie ihn qs-restart und dotupdate aufrufen."""
        import os
        import subprocess
        import sys
        script = qs_lint.ROOT / "bin/.local/bin/qs-check"
        r = subprocess.run([sys.executable, str(script), "--schnell"], capture_output=True, text=True, timeout=300,
                           env={**os.environ, "DOTFILES_REPO": str(qs_lint.ROOT)})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("✓ QML-Lint: keine Fehler", r.stdout)
        self.assertNotIn("Prüfstand", r.stdout)


if __name__ == "__main__":
    unittest.main()
