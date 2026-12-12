"""Quickshell-QML mit qmllint und den echten Quickshell-Typen (tests/qs_lint.py).

Findet Tippfehler in Eigenschaften und Funktionen eigener Singletons (`Panels.toggel`) und von
Quickshell-Typen (`Hyprland.refreshToplevelz`), unbekannte Eigenschaften in Komponenten, kaputte
`qs.*`-Importe und Syntaxfehler – ohne laufendes Quickshell. Übersprungen, wenn qmllint fehlt
(Paket qt6-declarative bzw. `pip install PySide6-Essentials`) oder die Quickshell-Typen weder
installiert noch ladbar sind.
"""
import shutil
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
