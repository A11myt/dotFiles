#!/usr/bin/env python3
"""Echte Material-3-Farbschemata für den Bild-Prüfstand (tests/qs_sim.py --bilder --palette …).

matugen erzeugt die Farben der Oberfläche aus dem Wallpaper (Schema, Modus, Ausgangsfarbe – siehe
`wallthemes`). Die Testpalette aus tests/matugen_render.py ist absichtlich grell und taugt nicht für
Kontrast- oder Aussehensprüfungen. Hier liegen feste Paletten, erzeugt mit derselben Bibliothek wie Matugen
(Material Color Utilities, Python-Port `materialyoucolor`), in tests/paletten.json – zum Prüfen wird nichts
installiert.

Aufruf:  python3 tests/paletten.py             Liste der Paletten
         python3 tests/paletten.py erzeugen    tests/paletten.json neu schreiben (pip install materialyoucolor)
"""
import json
import sys
from pathlib import Path

FILE = Path(__file__).resolve().parent / "paletten.json"

# (Name, Schema wie in wallthemes, dunkel?, Ausgangsfarbe). Monochrome = aktuelle Wahl in wallthemes.toml.
SPECS = [
    ("monochrome-dunkel", "monochrome", True, "#5b7fa6"),
    ("monochrome-hell", "monochrome", False, "#5b7fa6"),
    ("tonal-spot-blau-dunkel", "tonal-spot", True, "#3f6fb5"),
    ("tonal-spot-blau-hell", "tonal-spot", False, "#3f6fb5"),
    ("tonal-spot-orange-dunkel", "tonal-spot", True, "#c0773a"),
    ("tonal-spot-orange-hell", "tonal-spot", False, "#c0773a"),
    ("vibrant-gruen-dunkel", "vibrant", True, "#3d8b4f"),
    ("vibrant-gruen-hell", "vibrant", False, "#3d8b4f"),
]
STANDARD = "monochrome-dunkel"


def load() -> dict[str, dict]:
    """Name → {scheme, dark, seed, colors: {matugen-Name: "#rrggbb"}}"""
    return json.loads(FILE.read_text(encoding="utf-8"))


def generate() -> dict[str, dict]:
    import matugen_render
    from materialyoucolor.dynamiccolor.material_dynamic_colors import MaterialDynamicColors as M
    from materialyoucolor.hct import Hct
    from materialyoucolor.scheme.scheme_monochrome import SchemeMonochrome
    from materialyoucolor.scheme.scheme_tonal_spot import SchemeTonalSpot
    from materialyoucolor.scheme.scheme_vibrant import SchemeVibrant
    classes = {"monochrome": SchemeMonochrome, "tonal-spot": SchemeTonalSpot, "vibrant": SchemeVibrant}
    out = {}
    for name, scheme, dark, seed in SPECS:
        # Spezifikation 2021 wie Matugen (material-colors); 2025 ergibt andere Flächenfarben
        s = classes[scheme](Hct.from_int(0xFF000000 | int(seed[1:], 16)), dark, 0.0, spec_version="2021")
        colors = {}
        for n in matugen_render.COLOR_NAMES:
            if n == "source_color":
                colors[n] = seed
                continue
            dc = getattr(M, "primary" if n == "surface_tint" else n)
            colors[n] = "#%06x" % (dc.get_argb(s) & 0xFFFFFF)
        out[name] = {"scheme": scheme, "dark": dark, "seed": seed, "colors": colors}
    return out


def main(argv: list[str]) -> int:
    if argv[:1] in (["-h"], ["--help"]):
        print(__doc__.strip())
        return 0
    if argv == ["erzeugen"]:
        sys.path.insert(0, str(FILE.parent))
        FILE.write_text(json.dumps(generate(), indent=1, sort_keys=True) + "\n", encoding="utf-8")
        print(f"{FILE} geschrieben ({len(SPECS)} Paletten)")
        return 0
    if argv:
        print(f"unbekannt: {' '.join(argv)} (--help)", file=sys.stderr)
        return 2
    for name, p in load().items():
        print(f"{name:28} {p['scheme']:11} {'dunkel' if p['dark'] else 'hell':7} {p['seed']}  "
              f"Fläche {p['colors']['surface']}  Text {p['colors']['on_surface']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
