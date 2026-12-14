#!/usr/bin/env python3
"""Bild-Prüfstand über mehrere Bildschirmgrößen und Farbschemata (je Kombination ein Lauf von
tests/qs_sim.py --zustand belebt --klicken --bilder), mit einer gemeinsamen Übersicht.

Aufruf:  python3 tests/qs_bilder.py <ordner> [--schnell] [--nur <regex>]
         --schnell   nur Standard (1920×1080, monochrome-dunkel) – so läuft es in ./check.sh
         ohne        alle GROESSEN × alle Paletten aus tests/paletten.json (dauert einige Minuten)
Ergebnis: <ordner>/index.html (Tabelle Ansicht × Kombination, Befunde je Kombination),
          <ordner>/<kombination>/… (Bilder, wie qs_sim --bilder). Exit 1, wenn eine Kombination Fehler hat;
          Fehler bei anderen als der Standard-Palette sind Hinweise (Exit 0), solange --streng fehlt.
"""
import html
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import paletten  # noqa: E402

# 1366×768: T470 mit HD-Panel, 1920×1080: T470 FHD, 2560×1440: externer Monitor
GROESSEN = ["1920x1080", "1366x768", "2560x1440"]


def combos(schnell: bool) -> list[tuple[str, str]]:
    if schnell:
        return [(GROESSEN[0], paletten.STANDARD)]
    pals = list(paletten.load())
    # Größen mit der Standardpalette, Paletten auf der Standardgröße – deckt beides ab, ohne n×m Läufe
    return [(g, paletten.STANDARD) for g in GROESSEN] + [(GROESSEN[0], p) for p in pals if p != paletten.STANDARD]


def run_one(dst: Path, size: str, palette: str, nur: str | None) -> dict:
    out = dst / f"{size}-{palette}"
    cmd = [sys.executable, str(HERE / "qs_sim.py"), "--zustand", "belebt", "--klicken", "--bilder", str(out),
           "--groesse", size, "--palette", palette] + (["--nur", nur] if nur else [])
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    events = [json.loads(ln) for ln in r.stdout.splitlines() if ln.startswith("{")]
    return {"name": out.name, "size": size, "palette": palette, "rc": r.returncode,
            "shots": [e["data"] for e in events if e["t"] == "shot"],
            "errors": [e["msg"] for e in events if e["t"] == "error"],
            "hints": [e["msg"] for e in events if e["t"] == "hint"],
            "stderr": r.stderr[-2000:] if r.returncode not in (0, 1) else ""}


def report(dst: Path, results: list[dict]) -> Path:
    views = []
    for res in results:
        for s in res["shots"]:
            if s["name"] not in views:
                views.append(s["name"])
    head = "".join(f"<th>{html.escape(r['name'])}<br><small>{len(r['errors'])} Fehler · {len(r['hints'])} Hinweise"
                   f"</small></th>" for r in results)
    rows = []
    for v in views:
        cells = []
        for r in results:
            s = next((s for s in r["shots"] if s["name"] == v), None)
            cells.append(f'<td><a href="{r["name"]}/{s["file"]}"><img src="{r["name"]}/{s["file"]}" loading="lazy"></a></td>'
                         if s else "<td></td>")
        rows.append(f"<tr><th>{html.escape(v)}</th>{''.join(cells)}</tr>")
    finds = "".join(
        f"<h3>{html.escape(r['name'])}</h3><ul>" + "".join(f"<li class=e>{html.escape(m)}</li>" for m in r["errors"])
        + "".join(f"<li>{html.escape(m)}</li>" for m in r["hints"]) + "</ul>" for r in results if r["errors"] or r["hints"])
    page = f"""<!doctype html><meta charset="utf-8"><title>Quickshell-Bild-Prüfstand</title>
<style>body{{font:13px sans-serif;background:#1e1e1e;color:#ddd;margin:12px}}table{{border-collapse:collapse}}
td,th{{border:1px solid #333;padding:4px;vertical-align:top}}th{{text-align:left;font-weight:normal}}
img{{width:320px}}.e{{color:#ff8a80}}</style>
<h1>Quickshell-Bild-Prüfstand</h1>{finds or "<p>Keine Befunde.</p>"}
<table><tr><th>Ansicht</th>{head}</tr>{''.join(rows)}</table>
"""
    p = dst / "index.html"
    p.write_text(page, encoding="utf-8")
    return p


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0 if argv else 2
    dst = Path(argv[0])
    nur = argv[argv.index("--nur") + 1] if "--nur" in argv else None
    todo = combos("--schnell" in argv)
    dst.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=2) as ex:
        results = list(ex.map(lambda c: run_one(dst, c[0], c[1], nur), todo))
    rc = 0
    for r in results:
        gate = r["palette"] == paletten.STANDARD or "--streng" in argv
        if r["rc"] not in (0, 1):
            print(f"✗ {r['name']}: Prüfstand nicht lauffähig (Exit {r['rc']})\n{r['stderr']}")
            rc = 2
            continue
        mark = "✓" if not r["errors"] else ("✗" if gate else "⚠")
        print(f"{mark} {r['name']}: {len(r['shots'])} Bilder, {len(r['errors'])} Fehler, {len(r['hints'])} Hinweise")
        for m in r["errors"]:
            print(f"    {m}")
        if r["errors"] and gate:
            rc = max(rc, 1)
    print(f"Übersicht: {report(dst, results)}")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
