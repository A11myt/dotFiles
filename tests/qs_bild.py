"""Bildschirm für den Quickshell-Prüfstand (tests/qs_sim.py --bilder): legt die Fenster-Attrappen
(PanelWindow, FloatingWindow, PopupWindow, WlSessionLockSurface) wie Hyprland auf einen Bildschirm
und fotografiert ihn – ohne echten Bildschirm (Qt offscreen, Software-Renderer).

Platzierung wie wlr-layer-shell: an zwei gegenüberliegenden Kanten verankert = volle Breite/Höhe, an einer
Kante = dort angelegt, sonst mittig; Ränder (margins) zählen. Fenster mit exklusiver Zone (die Leiste,
ExclusionMode.Auto) verkleinern die Fläche für Fenster mit ExclusionMode.Normal; Ignore nutzt den ganzen
Bildschirm. Ebenen (WlrLayershell.layer) bestimmen, was oben liegt.

Nicht nachgebildet: Unschärfe/Schatten von Hyprland, echte Symbole (leer) und echte Schriften (die
Box nimmt, was fontconfig findet) – die Bilder zeigen Aufbau, Größen und Farben, nicht jedes Pixel.
"""
from __future__ import annotations

import html
import re
from pathlib import Path

# Enums wie in den Quickshell-Typdateien (Reihenfolge der Werte)
EXCL_NORMAL, EXCL_IGNORE, EXCL_AUTO = 0, 1, 2
LAYER_TOP = 2
WINDOW_TYPES = {"PanelWindow", "FloatingWindow", "PopupWindow", "WlSessionLockSurface", "WlrLayershell"}
BACKDROP = "#3b4252"   # statt Wallpaper: ruhiges Grau, damit halbtransparente Flächen sichtbar bleiben


def place_axis(lo: bool, hi: bool, m_lo: float, m_hi: float, want: float, a0: float, a1: float) -> tuple[float, float]:
    """Eine Achse wie layer-shell: (Anfang, Länge) im Bereich a0…a1."""
    if lo and hi:
        return a0 + m_lo, max(0.0, a1 - a0 - m_lo - m_hi)
    if lo:
        return a0 + m_lo, want
    if hi:
        return a1 - m_hi - want, want
    return a0 + (a1 - a0 - want) / 2, want


def layout(windows: list[dict], sw: int, sh: int) -> list[dict]:
    """windows: [{type, visible, anchors{top,bottom,left,right}, margins{…}, w, h, zone, mode, layer,
    popup: [parent-index, x, y] | None}] → je Fenster {x, y, w, h} (unsichtbare: None).
    Reine Rechnung (ohne Qt), damit sie für sich testbar ist."""
    area = [0.0, 0.0, float(sw), float(sh)]   # x0, y0, x1, y1 nach exklusiven Zonen
    out: list[dict | None] = [None] * len(windows)

    def panel(w, a):
        an, m = w["anchors"], w["margins"]
        x, width = place_axis(an["left"], an["right"], m["left"], m["right"], w["w"], a[0], a[2])
        y, height = place_axis(an["top"], an["bottom"], m["top"], m["bottom"], w["h"], a[1], a[3])
        return {"x": x, "y": y, "w": width, "h": height}

    # 1. Fenster mit exklusiver Zone (an genau einer Kante, ggf. über die ganze Breite/Höhe)
    for i, w in enumerate(windows):
        if not w["visible"] or w["type"] != "PanelWindow":
            continue
        an = w["anchors"]
        zone = w["zone"]
        if w["mode"] == EXCL_AUTO:
            g = panel(w, [0, 0, sw, sh])
            zone = g["h"] if (an["top"] != an["bottom"]) else g["w"] if (an["left"] != an["right"]) else 0
        if zone <= 0 or w["mode"] == EXCL_IGNORE:
            continue
        out[i] = panel(w, [0, 0, sw, sh])
        if an["top"] and not an["bottom"]:
            area[1] = max(area[1], zone + w["margins"]["top"])
        elif an["bottom"] and not an["top"]:
            area[3] = min(area[3], sh - zone - w["margins"]["bottom"])
        elif an["left"] and not an["right"]:
            area[0] = max(area[0], zone + w["margins"]["left"])
        elif an["right"] and not an["left"]:
            area[2] = min(area[2], sw - zone - w["margins"]["right"])
    # 2. übrige Fenster
    for i, w in enumerate(windows):
        if not w["visible"] or out[i] is not None or w.get("popup"):
            continue
        if w["type"] in ("WlSessionLockSurface",):
            out[i] = {"x": 0, "y": 0, "w": sw, "h": sh}
        elif w["type"] == "FloatingWindow":
            out[i] = {"x": (sw - w["w"]) / 2, "y": (sh - w["h"]) / 2, "w": w["w"], "h": w["h"]}
        else:
            out[i] = panel(w, [0, 0, sw, sh] if w["mode"] == EXCL_IGNORE else area)
    # 3. Popups relativ zu ihrem Elternfenster
    for i, w in enumerate(windows):
        if w["visible"] and w.get("popup"):
            pi, px, py = w["popup"]
            base = out[pi] if pi is not None and 0 <= pi < len(out) else None
            if base:
                out[i] = {"x": base["x"] + px, "y": base["y"] + py, "w": w["w"], "h": w["h"]}
    return out


class Screen:
    """Ein QQuickWindow als Bildschirm. shot(fenster) ordnet die Fensterinhalte an und liefert ein QImage."""

    def __init__(self, width: int = 1920, height: int = 1080):
        from PySide6.QtGui import QColor
        from PySide6.QtQuick import QQuickWindow
        self.w, self.h = width, height
        self.win = QQuickWindow()
        self.win.setColor(QColor(BACKDROP))
        self.win.resize(width, height)
        self.win.show()   # offscreen: nichts erscheint, aber der Renderer läuft
        self.root = self.win.contentItem()
        self.last: list[dict] = []

    def arrange(self, descs: list[dict], items: list) -> list[dict]:
        """descs: Fenster als Daten (QsSim.describe() in den Attrappen), items: deren contentItem."""
        from PySide6.QtGui import QColor
        geo = layout(descs, self.w, self.h)
        placed = []
        order = sorted(range(len(descs)), key=lambda k: (descs[k].get("popup") is not None, descs[k]["layer"], k))
        for z, k in enumerate(order):
            item, g = items[k] if k < len(items) else None, geo[k]
            if item is None:
                continue
            if g is None or g["w"] <= 0 or g["h"] <= 0:
                item.setVisible(False)
                continue
            if item.parentItem() is not self.root:
                item.setParentItem(self.root)
            item.setX(g["x"]); item.setY(g["y"]); item.setWidth(g["w"]); item.setHeight(g["h"])
            item.setZ(z)
            item.setProperty("color", QColor(descs[k].get("color") or "transparent"))
            item.setVisible(True)
            placed.append({"item": item, **g, "type": descs[k]["type"], "name": descs[k].get("name", "")})
        self.last = placed
        return placed

    def shot(self, descs: list[dict], items: list):
        self.arrange(descs, items)
        return self.win.grabWindow()


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9äöüß]+", "-", name.lower()).strip("-")
    return s[:80] or "bild"


def gallery(dst: Path, shots: list[dict]) -> Path:
    """index.html mit allen Bildern (Name, Schritt) – zum Durchblättern im Browser."""
    rows = "\n".join(
        f'<figure><a href="{html.escape(s["file"])}"><img src="{html.escape(s["file"])}" loading="lazy"></a>'
        f'<figcaption>{html.escape(s["name"])}</figcaption></figure>' for s in shots)
    page = f"""<!doctype html><meta charset="utf-8"><title>Quickshell-Prüfstand: Bilder</title>
<style>body{{font:14px sans-serif;background:#222;color:#ddd;margin:16px}}
main{{display:grid;grid-template-columns:repeat(auto-fill,minmax(480px,1fr));gap:16px}}
figure{{margin:0}}img{{width:100%;border:1px solid #444}}</style>
<h1>Quickshell-Prüfstand – {len(shots)} Bilder</h1><main>
{rows}
</main>
"""
    p = dst / "index.html"
    p.write_text(page, encoding="utf-8")
    return p

