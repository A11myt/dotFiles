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
                # Größe trotzdem setzen (wie Quickshell beim Anlegen der Fläche): sonst beginnt der Inhalt beim
                # Öffnen mit 1920 px Breite und Animationen (ListView-Markierung) laufen von dort
                hidden = layout([*(d for d in descs if d["visible"]), {**descs[k], "visible": True}], self.w, self.h)[-1]
                if hidden and hidden["w"] > 0 and hidden["h"] > 0:
                    item.setWidth(hidden["w"]); item.setHeight(hidden["h"])
                continue
            if item.parentItem() is not self.root:
                item.setParentItem(self.root)
            item.setX(g["x"]); item.setY(g["y"]); item.setWidth(g["w"]); item.setHeight(g["h"])
            item.setZ(z)
            item.setClip(True)   # wie eine Wayland-Fläche: Inhalt außerhalb des Fensters ist unsichtbar
            item.setProperty("color", QColor(descs[k].get("color") or "transparent"))
            item.setVisible(True)
            placed.append({"item": item, **g, "type": descs[k]["type"], "name": descs[k].get("name", "")})
        self.last = placed
        return placed

    def shot(self, describe, items: list):
        """describe() → Fensterdaten (aktuell). Layouts berechnen implizite Größen erst beim Zeichnen –
        daher zeichnen und neu anordnen, bis sich die Fenstergrößen nicht mehr ändern (wie Quickshell)."""
        geo = None
        for _ in range(4):
            placed = self.arrange(describe(), items)
            img = self.win.grabWindow()
            now = [(p["x"], p["y"], p["w"], p["h"]) for p in placed]
            if now == geo:
                break
            geo = now
        return img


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


# Bewusst so gebaute Stellen: (Regex auf „<datei>: <text>“, Grund). Leer = jeder Befund ist ein Fehler.
LAYOUT_OK: list[tuple[str, str]] = [
    (r"^quickshell/\.config/quickshell/bar/Workspaces\.qml: \d+$",
     "leere Arbeitsflächen sind absichtlich gedimmt (opacity 0.45), die aktive/belegte ist kräftig"),
]


def allowed(f: dict) -> str | None:
    key = f"{f.get('datei', '')}: {f['text']}"
    return next((why for rx, why in LAYOUT_OK if re.search(rx, key)), None)


ERRORS = ("abgeschnitten", "ragt-heraus", "ausserhalb", "fenster", "kontrast")


def summary(findings: list[dict], arts=ERRORS) -> list[str]:
    """Befunde je (Art, Datei, Text) einmal, mit dem ersten Bild und der größten Überschreitung."""
    seen: dict[tuple, dict] = {}
    for f in findings:
        if allowed(f):
            continue
        k = (f["art"], f.get("datei", ""), f["text"])
        if k not in seen or f["px"] > seen[k]["px"]:
            seen[k] = {**f, "bild": seen.get(k, f)["bild"]}
    words = {"abgeschnitten": "wird abgeschnitten", "ragt-heraus": "ragt aus seiner Karte",
             "ausserhalb": "liegt außerhalb des Fensters (unsichtbar)", "fenster": "Fenster ragt aus dem Bildschirm",
             "kontrast": "ist kaum lesbar", "kontrast-knapp": "hat knappen Kontrast"}

    def amount(f):
        return f"Kontrast {f['px'] / 10:.1f}:1" if f["art"].startswith("kontrast") else f"{f['px']} px"
    return [f"{f.get('datei') or f['fenster']}: „{f['text']}“ {words[f['art']]} ({amount(f)}, Fenster {f['fenster']}, "
            f"Bild {f['bild']})" for f in seen.values() if f["art"] in arts]


# ── Layout-Prüfung ──────────────────────────────────────────────────────────────────────────────────
TOL = 2.0   # Pixel Spielraum (Kantenglättung, Rundung)


def _chain(item, root):
    """Eltern-Items bis (ohne) zum Bildschirm."""
    p = item.parentItem()
    while p is not None and p is not root:
        yield p
        p = p.parentItem()


def _rect(item, x=0.0, y=0.0, w=None, h=None) -> tuple[float, float, float, float]:
    from PySide6.QtCore import QRectF
    r = item.mapRectToScene(QRectF(x, y, item.width() if w is None else w, item.height() if h is None else h))
    return (r.left(), r.top(), r.right(), r.bottom())


def _outside(inner, outer) -> float:
    """Wie weit (px) ragt inner über outer hinaus (größte Überschreitung an einer Kante)."""
    return max(outer[0] - inner[0], outer[1] - inner[1], inner[2] - outer[2], inner[3] - outer[3], 0.0)


def _opacity(item, root) -> float:
    o = item.opacity()
    for p in _chain(item, root):
        o *= p.opacity()
    return o


def _type(item) -> str:
    return item.metaObject().className().split("_QML")[0].removeprefix("QQuick")


# Enum-Eigenschaften kann PySide nicht lesen – daher über die QML-Engine
TEXT_JS = """(function(t) { return [t.effectiveHorizontalAlignment, t.verticalAlignment, t.contentWidth, t.contentHeight,
    String(t.text), t.truncated, t.font.pixelSize > 0 ? t.font.pixelSize : t.font.pointSize * 4 / 3, t.font.bold,
    String(t.color), t.color.a, t.textFormat] })"""


def text_info(engine, item) -> tuple:
    """(hAlign, vAlign, contentWidth, contentHeight, text, gekürzt, Pixelgröße, fett, Farbe "#rrggbb", Alpha, Format)"""
    if not hasattr(engine, "_qs_bild_text"):
        engine._qs_bild_text = engine.evaluate(TEXT_JS)
    r = engine._qs_bild_text.call([engine.newQObject(item)])
    g = [r.property(i) for i in range(11)]
    return (g[0].toInt(), g[1].toInt(), g[2].toNumber(), g[3].toNumber(), g[4].toString(), g[5].toBool(),
            g[6].toNumber(), g[7].toBool(), g[8].toString(), g[9].toNumber(), g[10].toInt())


# ── Kontrast (WCAG 2.x) ──
def luminance(rgb: tuple[float, float, float]) -> float:
    def ch(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: tuple, b: tuple) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def blend(fg: tuple, bg: tuple, alpha: float) -> tuple:
    return tuple(f * alpha + b * (1 - alpha) for f, b in zip(fg, bg))


def hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")[-6:]
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def background(img, rect) -> tuple[int, int, int] | None:
    """Häufigste Farbe im Rechteck (der Hintergrund hinter dem Text; Schrift ist die Minderheit)."""
    x0, y0, x1, y1 = (int(round(v)) for v in rect)
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, img.width() - 1), min(y1, img.height() - 1)
    if x1 <= x0 or y1 <= y0:
        return None
    counts: dict[int, int] = {}
    step = 1 if (x1 - x0) * (y1 - y0) < 4000 else 2
    for y in range(y0, y1 + 1, step):
        for x in range(x0, x1 + 1, step):
            v = img.pixel(x, y) & 0xFFFFFF
            counts[v] = counts.get(v, 0) + 1
    v = max(counts, key=counts.get)
    return (v >> 16) & 255, (v >> 8) & 255, v & 255


MIN_CONTRAST = 3.0      # darunter: Fehler (kaum lesbar)
GOOD_CONTRAST = 4.5     # WCAG AA für normalen Text; dazwischen: Hinweis
LARGE_PX = 24           # ab hier (oder fett ab 18.66 px) reicht 3.0 für AA


def _visible_fill(item) -> bool:
    c = item.property("color")
    return c is not None and c.alphaF() > 0.2


def _scrolls(item) -> bool:
    """Item ist (der Inhalt) eine(r) Flickable/ListView/GridView/ScrollView – dort ist Überlauf gewollt."""
    for it in (item, item.parentItem()):
        if it is not None and any(k in it.metaObject().className() for k in ("Flickable", "ListView", "GridView",
                                                                               "ScrollView", "PathView")):
            return True
    return False


def text_paint_rect(item, info) -> tuple[float, float, float, float]:
    """Gemalte Fläche eines Text-Items (contentWidth/-Height, je nach Ausrichtung) in Bildschirmkoordinaten."""
    ha, va, cw, ch = info[:4]
    w, h = item.width(), item.height()
    x = w - cw if ha & 2 else (w - cw) / 2 if ha & 4 else 0.0
    y = h - ch if va & 64 else (h - ch) / 2 if va & 128 else 0.0
    return _rect(item, x, y, cw, ch)


def icon_only(text: str) -> bool:
    """Nur Symbole aus dem Private-Use-Bereich (Nerd Fonts) und Leerzeichen."""
    return all(c.isspace() or 0xE000 <= ord(c) <= 0xF8FF or ord(c) >= 0xF0000 for c in text)


def _overlap(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _contrast_finding(img, it, root, info, tr, win):
    """Kontrast Textfarbe (mit Deckkraft) gegen den gerenderten Hintergrund. Nur sichtbarer Teil im Fenster."""
    r = (max(tr[0], win[0]), max(tr[1], win[1]), min(tr[2], win[2]), min(tr[3], win[3]))
    if r[2] - r[0] < 4 or r[3] - r[1] < 4 or info[10] in (1, 4):   # RichText/MarkdownText: Farben im Text selbst
        return None, 0
    if icon_only(info[4]):   # Nerd-Font-Symbole: ohne die Schrift zeichnet Qt Ersatzkästchen, Kontrast wäre Zufall
        return None, 0
    bg = background(img, r)
    if bg is None:
        return None, 0
    alpha = info[9] * _opacity(it, root)
    if alpha < 0.3:        # bewusst ausgeblendet/halbdurchsichtig (Platzhalter, Animation)
        return None, 0
    c = contrast(blend(hex_rgb(info[8]), bg, alpha), bg)
    large = info[6] >= LARGE_PX or (info[7] and info[6] >= 18.66)
    if c < MIN_CONTRAST:
        return "kontrast", round(c * 10)
    if c < (MIN_CONTRAST if large else GOOD_CONTRAST):
        return "kontrast-knapp", round(c * 10)
    return None, 0


def inspect(engine, placed: list[dict], screen_size: tuple[int, int], where=None, img=None) -> list[dict]:
    """Layout-Befunde für die angeordneten Fenster (Screen.last):
    - fenster: Fenster liegt (teils) außerhalb des Bildschirms
    - abgeschnitten: Text ragt aus einem clip-Eltern (wird mitten im Wort abgeschnitten, statt „…“)
    - ragt-heraus: Text ragt aus seiner Karte (nächster Eltern-Rectangle mit Farbe)
    - ausserhalb: Text ragt aus dem Fenster (Wayland schneidet am Fensterrand ab)
    - kontrast / kontrast-knapp: Text zu blass auf seinem gerenderten Hintergrund (px = Kontrast × 10)
    where(item) → Datei oder None. Ergebnis: [{art, fenster, text, px, datei, typ}]"""
    out = []
    sw, sh = screen_size
    for k, p in enumerate(placed):
        item = p["item"]
        # Fenster darüber (placed ist nach Ebene sortiert): verdeckte Texte nicht auf Kontrast prüfen
        above = [(o["x"], o["y"], o["x"] + o["w"], o["y"] + o["h"]) for o in placed[k + 1:]]
        root = item.parentItem()
        win = (p["x"], p["y"], p["x"] + p["w"], p["y"] + p["h"])
        d = _outside(win, (0, 0, sw, sh))
        if d > TOL:
            out.append({"art": "fenster", "fenster": p["name"], "text": "", "px": round(d), "typ": p["type"]})
        todo = list(item.childItems())
        while todo:
            it = todo.pop()
            if not it.isVisible() or it.width() < 0:
                continue
            todo.extend(it.childItems())
            cls = it.metaObject().className()
            if cls.startswith("QQuickText") and not cls.startswith(("QQuickTextInput", "QQuickTextEdit")):
                info = text_info(engine, it)
                if not info[4].strip():
                    continue
                tr, label, is_text = text_paint_rect(it, info), " ".join(info[4].split())[:60], True
            elif _type(it) == "Rectangle" and it.width() > 4 and it.height() > 4 and _visible_fill(it):
                tr, label, is_text = _rect(it), f"Fläche {round(it.width())}×{round(it.height())}", False
            else:
                continue
            if tr[2] - tr[0] <= 0 or _opacity(it, root) < 0.05:
                continue
            art, px = None, 0.0
            card, clipped = None, False
            for anc in _chain(it, item):   # ohne die Fensterfläche selbst (die prüft „ausserhalb“)
                if anc.clip():
                    clipped = True
                    cr = _rect(anc)
                    if _scrolls(anc):   # Liste/Flickable: senkrecht wird gescrollt, nur seitlich zählt
                        cr = (cr[0], tr[1], cr[2], tr[3])
                    d = _outside(tr, cr)
                    if d > TOL:
                        art, px = "abgeschnitten", d
                    break
                if card is None and is_text and _type(anc) == "Rectangle" and anc.width() > 0 and anc.height() > 0 \
                        and _visible_fill(anc):
                    card = anc
            if clipped:   # innerhalb eines clip-Elternteils entscheidet nur der (Listen scrollen)
                pass
            elif art is None and card is not None:
                d = _outside(tr, _rect(card))
                if d > TOL:
                    art, px = "ragt-heraus", d
            if art is None and not clipped:
                d = _outside(tr, win)
                if d > TOL:
                    art, px = "ausserhalb", d
            if art is None and is_text and img is not None and not any(_overlap(tr, o) for o in above):
                art, px = _contrast_finding(img, it, root, info, tr, win)
            if art:
                f = {"art": art, "fenster": p["name"], "text": label,
                     "px": round(px), "typ": _type(it)}
                loc = where(it) if where else None
                if loc:
                    f["datei"] = loc
                out.append(f)
    return out
