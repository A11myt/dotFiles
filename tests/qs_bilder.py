#!/usr/bin/env python3
"""Bild-Prüfstand über mehrere Bildschirmgrößen und Farbschemata (je Kombination ein Lauf von
tests/qs_sim.py --zustand belebt --klicken --bilder), mit einer gemeinsamen Übersicht.

Aufruf:  python3 tests/qs_bilder.py <ordner> [--schnell] [--nur <regex>]
         python3 tests/qs_bilder.py <ordner> --vergleich <git-ref> [--nur <regex>]
         --schnell   nur Standard (1920×1080, monochrome-dunkel) – so läuft es in ./check.sh
         ohne        alle GROESSEN, alle Paletten aus tests/paletten.json und größere Schrift (einige Minuten)
         --vergleich die Oberfläche (quickshell/) aus <git-ref> und die aktuelle mit Standardgröße/-palette
                     fotografieren und nur die Ansichten zeigen, die sich unterscheiden (alt | neu | Differenz),
                     <ordner>/vergleich.html. Exit 0 auch bei Unterschieden; Prüfbefunde wie oben
Ergebnis: <ordner>/index.html (Tabelle Ansicht × Kombination, Befunde je Kombination),
          <ordner>/<kombination>/… (Bilder, wie qs_sim --bilder). Exit 1, wenn eine Kombination Fehler hat;
          Fehler bei anderen Paletten/größerer Schrift (SCHRIFTEN) sind Hinweise (Exit 0), solange --streng fehlt.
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
# größere Oberflächenschrift (fontgen size 13 12 statt 10) – wächst die Oberfläche mit?
SCHRIFTEN = [13]


def combos(schnell: bool) -> list[tuple[str, str, float | None]]:
    if schnell:
        return [(GROESSEN[0], paletten.STANDARD, None)]
    pals = list(paletten.load())
    # Größen mit der Standardpalette, Paletten/Schriften auf der Standardgröße – deckt alles ab, ohne n×m Läufe
    return ([(g, paletten.STANDARD, None) for g in GROESSEN]
            + [(GROESSEN[0], p, None) for p in pals if p != paletten.STANDARD]
            + [(GROESSEN[0], paletten.STANDARD, s) for s in SCHRIFTEN])


def run_one(dst: Path, size: str, palette: str, nur: str | None, src: Path | None = None, name: str = "",
            schrift: float | None = None) -> dict:
    out = dst / (name or f"{size}-{palette}" + (f"-{schrift:g}pt" if schrift else ""))
    cmd = [sys.executable, str(HERE / "qs_sim.py"), "--zustand", "belebt", "--klicken", "--bilder", str(out),
           "--groesse", size, "--palette", palette] + (["--nur", nur] if nur else []) + (["--src", str(src)] if src else []) \
        + (["--schrift", f"{schrift:g}"] if schrift else [])
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    events = [json.loads(ln) for ln in r.stdout.splitlines() if ln.startswith("{")]
    return {"name": out.name, "size": size, "palette": palette, "schrift": schrift, "rc": r.returncode,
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


# ── Vorher/Nachher ──
SCHWELLE = 0.002   # Anteil geänderter Pixel (verkleinertes Differenzbild), ab dem eine Ansicht als geändert gilt


def old_tree(ref: str, tmp: Path) -> Path:
    """quickshell/ aus einem Git-Stand nach tmp (git archive, ohne den Arbeitsbaum anzufassen)."""
    repo = HERE.parent
    rel = "quickshell/.config/quickshell"
    arch = subprocess.run(["git", "-C", str(repo), "archive", ref, rel], capture_output=True, check=True)
    subprocess.run(["tar", "-x", "-C", str(tmp)], input=arch.stdout, check=True)
    return tmp / rel


def diff_images(a: Path, b: Path, out: Path) -> float:
    """Anteil geänderter Pixel (0…1); schreibt das Differenzbild (schwarz = gleich) nach out."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    ia, ib = QImage(str(a)), QImage(str(b))
    if ia.size() != ib.size():
        return 1.0
    d = ib.convertToFormat(QImage.Format.Format_RGB32)
    p = QPainter(d)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Difference)
    p.drawImage(0, 0, ia)
    p.end()
    d.save(str(out))
    small = d.scaled(d.width() // 8, d.height() // 8, Qt.AspectRatioMode.IgnoreAspectRatio,
                     Qt.TransformationMode.SmoothTransformation)
    changed = sum(1 for y in range(small.height()) for x in range(small.width())
                  if max(small.pixelColor(x, y).getRgb()[:3]) > 12)
    return changed / max(1, small.width() * small.height())


def compare(dst: Path, ref: str, nur: str | None) -> int:
    import tempfile
    size, pal = GROESSEN[0], paletten.STANDARD
    with tempfile.TemporaryDirectory(prefix="qs-vergleich-") as t:
        try:
            src = old_tree(ref, Path(t))
        except subprocess.CalledProcessError as e:
            print(f"✗ {ref}: Stand nicht lesbar ({(e.stderr or b'').decode().strip()})")
            return 2
        with ThreadPoolExecutor(max_workers=2) as ex:
            alt, neu = ex.map(lambda a: run_one(dst, size, pal, nur, *a),
                              [(src, "alt"), (None, "neu")])
    for r in (alt, neu):
        if r["rc"] not in (0, 1):
            print(f"✗ {r['name']}: Prüfstand nicht lauffähig (Exit {r['rc']})\n{r['stderr']}")
            return 2
    (dst / "diff").mkdir(exist_ok=True)
    old = {s["name"]: s for s in alt["shots"]}
    rows, changed = [], 0
    for s in neu["shots"]:
        o = old.get(s["name"])
        if o is None:
            rows.append((1.0, s["name"], None, s["file"], None))
            continue
        share = diff_images(dst / "alt" / o["file"], dst / "neu" / s["file"], dst / "diff" / s["file"])
        if share >= SCHWELLE:
            rows.append((share, s["name"], o["file"], s["file"], s["file"]))
    rows.sort(reverse=True)
    weg = [n for n in old if n not in {s["name"] for s in neu["shots"]}]
    for share, name, *_ in rows:
        changed += 1
        print(f"  ≠ {name}: {share * 100:.1f} % geändert")
    for n in weg:
        print(f"  − {n}: gibt es nicht mehr")
    neu_err = [m for m in neu["errors"] if m not in alt["errors"]]
    for m in neu_err:
        print(f"  ✗ neu: {m}")
    cell = lambda d, f: f'<td><a href="{d}/{f}"><img src="{d}/{f}" loading="lazy"></a></td>' if f else "<td>–</td>"  # noqa: E731
    body = "".join(f"<tr><th>{html.escape(n)}<br><small>{sh * 100:.1f} %</small></th>{cell('alt', a)}{cell('neu', b)}"
                   f"{cell('diff', d)}</tr>" for sh, n, a, b, d in rows)
    page = f"""<!doctype html><meta charset="utf-8"><title>Vergleich {html.escape(ref)} → jetzt</title>
<style>body{{font:13px sans-serif;background:#1e1e1e;color:#ddd;margin:12px}}table{{border-collapse:collapse}}
td,th{{border:1px solid #333;padding:4px;vertical-align:top}}th{{text-align:left;font-weight:normal}}img{{width:420px}}
.e{{color:#ff8a80}}</style><h1>Vergleich {html.escape(ref)} → Arbeitsstand: {changed} von {len(neu["shots"])} Ansichten geändert</h1>
<p>Rauschen: Uhrzeit der Benachrichtigung und Systemwerte (CPU/Netz/Prozesse) ändern sich zwischen zwei Läufen.</p>
<ul>{"".join(f"<li>nicht mehr da: {html.escape(n)}</li>" for n in weg)}
{"".join(f"<li class=e>neuer Befund: {html.escape(m)}</li>" for m in neu_err)}</ul>
<table><tr><th>Ansicht</th><th>{html.escape(ref)}</th><th>jetzt</th><th>Differenz</th></tr>{body}</table>
"""
    (dst / "vergleich.html").write_text(page, encoding="utf-8")
    print(f"{changed} von {len(neu['shots'])} Ansichten geändert, {len(neu_err)} neue Befunde – {dst / 'vergleich.html'}")
    return 1 if neu_err else 0


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0 if argv else 2
    dst = Path(argv[0])
    nur = argv[argv.index("--nur") + 1] if "--nur" in argv else None
    if "--vergleich" in argv:
        dst.mkdir(parents=True, exist_ok=True)
        return compare(dst, argv[argv.index("--vergleich") + 1], nur)
    todo = combos("--schnell" in argv)
    dst.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=2) as ex:
        results = list(ex.map(lambda c: run_one(dst, c[0], c[1], nur, schrift=c[2]), todo))
    rc = 0
    for r in results:
        # blockierend nur, was Jason gerade nutzt (Standardpalette, Schrift aus config.toml); der Rest sind Hinweise
        gate = (r["palette"] == paletten.STANDARD and not r["schrift"]) or "--streng" in argv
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
