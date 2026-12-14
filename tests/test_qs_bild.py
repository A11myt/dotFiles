"""Bild-Prüfstand (tests/qs_bild.py, tests/qs_sim.py --bilder): Platzierung der Fenster wie Hyprland
(layer-shell) und ein echtes Foto der Oberfläche im Zustand „belebt“ (übersprungen ohne PySide6)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import qs_bild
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


if __name__ == "__main__":
    unittest.main()
