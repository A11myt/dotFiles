"""Bild-Prüfstand (tests/qs_bild.py, tests/qs_sim.py --bilder): Platzierung der Fenster wie Hyprland
(layer-shell) und ein echtes Foto der Oberfläche im Zustand „belebt“ (übersprungen ohne PySide6)."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import qs_bild
import qs_lint
from test_qs_sim import SIM, WHY


def win(**kw) -> dict:
    d = {"type": "PanelWindow", "visible": True, "anchors": dict(top=False, bottom=False, left=False, right=False),
         "margins": dict(top=0, bottom=0, left=0, right=0), "w": 0, "h": 0, "zone": 0, "mode": qs_bild.EXCL_AUTO,
         "layer": 2, "popup": None}
    for k, v in kw.items():
        d[k] = {**d[k], **v} if isinstance(v, dict) else v
    return d


class Layout(unittest.TestCase):
    def test_bar_reserves_space_for_normal_panels(self):
        bar = win(anchors=dict(top=True, left=True, right=True), h=40)
        panel = win(anchors=dict(top=True, right=True), margins=dict(top=6, right=10), w=380, h=300,
                    mode=qs_bild.EXCL_NORMAL)
        over = win(anchors=dict(top=True), w=600, h=60, mode=qs_bild.EXCL_IGNORE)
        g = qs_bild.layout([bar, panel, over], 1920, 1080)
        self.assertEqual(g[0], {"x": 0, "y": 0, "w": 1920, "h": 40})
        self.assertEqual(g[1], {"x": 1920 - 10 - 380, "y": 46, "w": 380, "h": 300})
        self.assertEqual(g[2], {"x": 660, "y": 0, "w": 600, "h": 60})   # Ignore: oben am Rand, mittig

    def test_full_screen_hidden_and_popup(self):
        full = win(anchors=dict(top=True, bottom=True, left=True, right=True), mode=qs_bild.EXCL_IGNORE)
        hidden = win(visible=False, w=10, h=10)
        bar = win(anchors=dict(bottom=True, left=True, right=True), h=30)
        popup = win(type="PopupWindow", w=200, h=50, popup=[2, 100, -60])
        g = qs_bild.layout([full, hidden, bar, popup], 800, 600)
        self.assertEqual(g[0], {"x": 0, "y": 0, "w": 800, "h": 600})
        self.assertIsNone(g[1])
        self.assertEqual(g[2]["y"], 570)
        self.assertEqual(g[3], {"x": 100, "y": 510, "w": 200, "h": 50})


class Contrast(unittest.TestCase):
    def test_wcag_values(self):
        self.assertAlmostEqual(qs_bild.contrast((0, 0, 0), (255, 255, 255)), 21.0, places=1)
        self.assertAlmostEqual(qs_bild.contrast((119, 119, 119), (255, 255, 255)), 4.48, places=1)
        self.assertEqual(qs_bild.blend((255, 255, 255), (0, 0, 0), 0.5), (127.5, 127.5, 127.5))
        self.assertTrue(qs_bild.icon_only("󰄬 󰁅"))
        self.assertFalse(qs_bild.icon_only("󰄬 aktiv"))

    def test_palettes_complete(self):
        """Jede Palette hat alle Matugen-Farbnamen (sonst fällt Theme.qml still auf Ersatzfarben zurück)."""
        import matugen_render
        import paletten
        pals = paletten.load()
        self.assertIn(paletten.STANDARD, pals)
        for name, p in pals.items():
            self.assertEqual(set(p["colors"]), set(matugen_render.COLOR_NAMES), name)
            # Material garantiert lesbare Paare – sonst ist die Palette falsch erzeugt
            c = {k: qs_bild.hex_rgb(v) for k, v in p["colors"].items()}
            self.assertGreater(qs_bild.contrast(c["surface"], c["on_surface"]), 7, name)
            self.assertGreater(qs_bild.contrast(c["primary_container"], c["on_primary_container"]), 4.5, name)


@unittest.skipIf(WHY, WHY or "")
class Shot(unittest.TestCase):
    def test_bar_on_screen(self):
        from PySide6.QtGui import QColor, QImage
        with tempfile.TemporaryDirectory() as t:
            r = subprocess.run([sys.executable, str(SIM), "--zustand", "belebt", "--bilder", t, "--nur", "^Start$|prüfen"],
                               capture_output=True, text=True, timeout=180)
            events = [json.loads(ln) for ln in r.stdout.splitlines() if ln.startswith("{")]
            self.assertEqual([e for e in events if e["t"] == "error"], [])
            shots = [e["data"] for e in events if e["t"] == "shot"]
            self.assertEqual([s["name"] for s in shots], ["Start", "belebt: prüfen"])
            self.assertTrue((Path(t) / "index.html").exists())
            bars = [w for w in shots[-1]["windows"] if w["y"] == 0 and w["w"] == 1920 and w["h"] <= 60]
            self.assertTrue(bars, shots[-1]["windows"])
            img = QImage(str(Path(t) / shots[-1]["file"]))
            self.assertEqual((img.width(), img.height()), (1920, 1080))
            # Leiste gezeichnet: oben andere Farben als der leere Hintergrund
            colors = {img.pixelColor(x, 20).name() for x in range(0, 1920, 7)}
            self.assertGreater(len(colors - {QColor(qs_bild.BACKDROP).name()}), 3)

    def test_detects_layout_errors(self):
        """Gegenprobe: ein Text, der in einer zu schmalen clip-Fläche steckt, und einer, der aus seiner Karte
        ragt (eingebaut in den gemeinsamen Panel-Rahmen), müssen als Layout-Fehler auffallen."""
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "qs"
            shutil.copytree(qs_lint.QS, src, symlinks=True)
            dp = src / "components/DropPanel.qml"
            text = dp.read_text()
            anchor = "spacing: 12\n        }"
            self.assertIn(anchor, text)
            dp.write_text(text.replace(anchor, """spacing: 12
            Rectangle { Layout.preferredWidth: 60; Layout.preferredHeight: 20; clip: true; color: "red"
                Text { text: "Dieser Text passt nicht hinein" } }
            Rectangle { Layout.preferredWidth: 40; Layout.preferredHeight: 20; color: "blue"
                Text { text: "ragt aus der Karte" } }
            Text { text: "blass auf der Karte"; color: Theme.surfaceContainerHigh }
        }""", 1))
            r = subprocess.run([sys.executable, str(SIM), "--src", str(src), "--klicken", "--bilder", tmp + "/b",
                                "--nur", "panels toggle quick$"], capture_output=True, text=True, timeout=300)
            msgs = "\n".join(json.loads(ln).get("msg", "") for ln in r.stdout.splitlines() if ln.startswith("{"))
        self.assertEqual(r.returncode, 1, msgs)
        self.assertRegex(msgs, r"components/DropPanel.qml: „Dieser Text passt nicht hinein“ wird abgeschnitten")
        self.assertRegex(msgs, r"components/DropPanel.qml: „ragt aus der Karte“ ragt aus seiner Karte")
        self.assertRegex(msgs, r"components/DropPanel.qml: „blass auf der Karte“ ist kaum lesbar \(Kontrast 1\.\d:1")


if __name__ == "__main__":
    unittest.main()
