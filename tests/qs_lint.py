#!/usr/bin/env python3
"""qmllint für die Quickshell-Oberfläche – mit den echten Typbeschreibungen von Quickshell.

Ohne Quickshell-Typen meldet qmllint nur „Failed to import Quickshell“. Dieses Skript
  1. besorgt die `.qmltypes` von Quickshell: vom Rechner (/usr/lib/qt6/qml/Quickshell) oder aus dem
     gepinnten Arch-Paket (Download einmalig in ~/.cache/dotfiles-qmllint, sha256 geprüft),
  2. flickt deren qmldir-Dateien, die qmllint sonst nicht lesen kann (Module, die nur andere Module
     importieren – Quickshell.Hyprland, Quickshell.Wayland, der Fenster-Teil von Quickshell),
  3. baut die `qs.*`-Module nach, die Quickshell zur Laufzeit selbst erzeugt (je Ordner ein Modul,
     `pragma Singleton` → Singleton),
  4. lässt qmllint über alle QML-Dateien laufen und teilt die Funde in „Fehler“ (Test schlägt fehl)
     und „Hinweise“ (nur mit --alle sichtbar),
  5. sucht JavaScript, das Qts Engine nicht kennt (UNSUPPORTED_JS, z. B. flatMap, replaceAll, at).

Aufruf:  python3 tests/qs_lint.py [--alle] [--json]      Exit 1 bei Fehlern, 2 wenn qmllint/Typen fehlen
qmllint: QMLLINT=…, sonst /usr/lib/qt6/bin/qmllint (qt6-declarative), qmllint6, qmllint, pyside6-qmllint.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QS = ROOT / "quickshell/.config/quickshell"

# Gepinnte Quickshell-Version für Rechner ohne Quickshell (claude-box, CI). Steht Quickshell auf dem
# Rechner, gewinnen dessen Typen – dann wird gegen genau die installierte Version geprüft.
PKG = "quickshell-0.3.2-1-x86_64.pkg.tar.zst"
PKG_SHA256 = "1af08ec9184d3a4aad5af697418e823fcd0fbd42c6e95974e3c0a9f6bc4f22a4"
PKG_URLS = [f"https://archive.archlinux.org/packages/q/quickshell/{PKG}",
            f"https://geo.mirror.pkgbuild.com/extra/os/x86_64/{PKG}"]
SYSTEM_TYPES = Path("/usr/lib/qt6/qml/Quickshell")

# Diese Funde lassen den Test scheitern: echte Fehler (Tippfehler in Eigenschaften, falsche Typen,
# kaputte Importe, Syntax). Alles andere ist Stil oder Rauschen von qmllint.
ERROR_IDS = {
    "syntax", "import", "missing-property", "missing-type", "unresolved-type", "incompatible-type",
    "uncreatable-type", "non-list-property", "duplicate-property-binding", "duplicated-name",
    "signal-handler-parameters", "read-only-property", "required", "missing-enum-entry",
    "invalid-lint-directive", "deprecated", "alias-cycle", "unresolved-alias", "multiline-strings",
    "attached-property-reuse", "recursion-depth-errors", "type",
}

# Bekannte Fehlalarme: (id, Regex auf die Meldung, Begründung[, Regex auf die Quellzeile]). Nur eintragen, was
# nachweislich kein Fehler ist – sonst lieber das QML korrigieren. Mit dem vierten Feld gilt der Eintrag nur, wenn
# die gemeldete Zeile passt (so bleiben Tippfehler an anderer Stelle sichtbar).
KNOWN_FALSE = [
    ("uncreatable-type", r"^Type PanelWindow is not creatable",
     "PanelWindow ist in den Typdateien nur eine Schnittstelle, Quickshell wählt die Umsetzung (Layer-Shell) zur Laufzeit"),
    ("incompatible-type", r"Cannot assign binding of type Edges::Enum to Edges::Flags",
     "Edges.Bottom ist ein gültiger Flags-Wert – qmllint unterscheidet Enum und Flags zu streng"),
    ("unresolved-type", r'incomplete type "FileViewAdapter"',
     "Typdatei von Quickshell nennt den C++-Namen ohne Namensraum (qs::io::FileViewAdapter)"),
    ("unresolved-type", r'Type "BluetoothAdapter" of property "defaultAdapter" not found',
     "BluetoothAdapter ist in Quickshell nicht deklarativ exportiert"),
    ("missing-property", r'not found on type "(QQuickItem|QObject)"$',
     "Zugriff über parent/drag.source o. Ä.: qmllint kennt nur den Basistyp, nicht die eigene Komponente"),
    ("missing-property", r'Member "toLowerCase" not found on type "QJSPrimitiveValue"',
     "Ergebnis von ?? / || auf Strings – qmllint kennt den JS-Typ nicht"),
    # qmllint 6.12 löst manche Quickshell-Typen nicht mehr auf, die nur per C++-Namen in einer anderen Typbeschreibung
    # stehen (UntypedObjectModel aus Diensten wie Mpris/Pipewire, Margins/PopupAnchor an Fenstern) – trotz depends,
    # zusammengeführter Typdateien und ohne Platzhalter. Zur Laufzeit funktioniert alles (Quickshell 0.3.2, Qt 6.12).
    ("missing-property", r'^Member "values" not found on type "UntypedObjectModel"$',
     "qmllint 6.12: ObjectModel.values aus Dienst-Modulen unbekannt (Laufzeit ok)"),
    ("missing-property", r'^Could not find property "(left|right|top|bottom)"\.$',
     "qmllint 6.12: Fenster-margins (Typ Margins) unbekannt (Laufzeit ok)", r"\bmargins\b"),
    ("missing-property", r'^Could not find property "(item|window|rect|edges|gravity|adjustment)"\.$',
     "qmllint 6.12: PopupWindow.anchor (Typ PopupAnchor) unbekannt (Laufzeit ok)", r"\banchor\."),
    ("unknown-name", r'^Unbekannter Name "margins"',
     "qmllint 6.12: anchor.margins (PopupAnchor) unbekannt (Laufzeit ok)", r"\banchor\.margins\."),
    ("unresolved-type", r"^Type margins is used but it is not resolved$",
     "qmllint 6.12: anchor.margins (PopupAnchor) unbekannt (Laufzeit ok)", r"\banchor\.margins\."),
]


def find_qmllint() -> str | None:
    for c in (os.environ.get("QMLLINT"), "/usr/lib/qt6/bin/qmllint", "qmllint6", "qmllint", "pyside6-qmllint"):
        if c and (shutil.which(c) or (os.path.isabs(c) and os.access(c, os.X_OK))):
            return shutil.which(c) or c
    return None


def cache_dir() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "dotfiles-qmllint"


def _download(dest: Path) -> None:
    last = None
    for url in PKG_URLS:
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                data = r.read()
        except OSError as e:
            last = e
            continue
        if hashlib.sha256(data).hexdigest() != PKG_SHA256:
            last = RuntimeError(f"Prüfsumme falsch: {url}")
            continue
        dest.write_bytes(data)
        return
    raise RuntimeError(f"Quickshell-Paket nicht ladbar: {last}")


def _extract(pkg: Path, out: Path) -> None:
    """Nur usr/lib/qt6/qml/Quickshell/** aus dem Paket (zstd über das zstd-Programm)."""
    zstd = shutil.which("zstd")
    if not zstd:
        raise RuntimeError("zstd fehlt (zum Entpacken des Quickshell-Pakets)")
    raw = subprocess.run([zstd, "-dc", str(pkg)], capture_output=True, check=True).stdout
    prefix = "usr/lib/qt6/qml/"
    with tempfile.TemporaryFile() as tf:
        tf.write(raw)
        tf.seek(0)
        with tarfile.open(fileobj=tf) as t:
            members = []
            for m in t.getmembers():
                if not m.name.startswith(prefix + "Quickshell") or not (m.isfile() or m.isdir()):
                    continue
                m.name = m.name[len(prefix):]
                if ".." in Path(m.name).parts:
                    continue
                members.append(m)
            t.extractall(out, members=members, filter="data")


def patch_qmldirs(types_root: Path) -> None:
    """qmllint (Qt 6.10–6.12) scheitert an Modulen, die ihre Typen nur per `import`/`default import` aus
    Untermodulen holen (Meldung „Failed to import Quickshell.Hyprland“). Lösung: die Typdateien der
    Untermodule direkt ins Elternmodul eintragen."""
    for qmldir in types_root.rglob("qmldir"):
        lines = qmldir.read_text().splitlines()
        out, extra = [], []
        for line in lines:
            m = re.match(r"^(?:default\s+|optional\s+)*import\s+(Quickshell[\w.]*)", line)
            if not m:
                out.append(line)
                continue
            sub = types_root / Path(*m.group(1).split("."))
            subdir = sub / "qmldir"
            if not subdir.is_file():
                continue
            rel = os.path.relpath(sub, qmldir.parent)
            for sl in subdir.read_text().splitlines():
                ti = f"typeinfo {rel}/{sl.split()[1]}" if sl.startswith("typeinfo ") else None
                if ti and ti not in extra:
                    extra.append(ti)
                elif sl.startswith("depends ") and sl not in out + extra:
                    extra.append(sl)
        # Untermodule nennen ihre Abhängigkeit zu Quickshell nicht immer (Bluetooth: devices ist ein
        # Quickshell-ObjectModel) – ohne sie bleiben solche Eigenschaften für qmllint unbekannt.
        if qmldir.parent != types_root / "Quickshell" and "depends Quickshell" not in out + extra:
            extra.append("depends Quickshell")
        if extra:
            qmldir.write_text("\n".join(out + extra) + "\n")


OPAQUE = re.compile(r'^\s*Component\s*\{\s*isTypeOpaque:\s*true;\s*name:\s*"([^"]+)"[^}]*\}\s*$', re.M)


def drop_opaque(types_root: Path) -> None:
    """Quickshell-Typdateien enthalten Platzhalter (`isTypeOpaque: true`) für Typen aus anderen Modulen.
    qmllint nimmt dann den leeren Platzhalter statt des echten Typs („Member values not found on
    UntypedObjectModel“, „Could not find property top“). Platzhalter entfernen, wenn es den Typ echt gibt."""
    files = list(types_root.rglob("*.qmltypes"))
    texts = {f: f.read_text() for f in files}
    real = set()
    for t in texts.values():
        real |= set(re.findall(r'^\s*name:\s*"([^"]+)"', t, re.M))
    for f, t in texts.items():
        new = OPAQUE.sub(lambda m: "" if m.group(1) in real else m.group(0), t)
        if new != t:
            f.write_text(new)


def quickshell_types(allow_download: bool = True) -> tuple[Path, str]:
    """(Verzeichnis, das `Quickshell/` enthält, Herkunft) – geflickte Kopie im Cache."""
    cache = cache_dir()
    if SYSTEM_TYPES.is_dir():
        stamp = str(int(max(p.stat().st_mtime for p in SYSTEM_TYPES.rglob("*"))))
        out = cache / f"system-{stamp}"
        if not (out / "Quickshell").is_dir():
            tmp = Path(tempfile.mkdtemp(dir=_mk(cache)))
            shutil.copytree(SYSTEM_TYPES, tmp / "Quickshell")
            patch_qmldirs(tmp)
            drop_opaque(tmp)
            tmp.rename(out)
        return out, f"installiertes Quickshell ({SYSTEM_TYPES})"
    out = cache / PKG.removesuffix(".pkg.tar.zst")
    if not (out / "Quickshell").is_dir():
        if not allow_download:
            raise RuntimeError("Quickshell-Typen fehlen (kein Download erlaubt)")
        tmp = Path(tempfile.mkdtemp(dir=_mk(cache)))
        pkg = tmp / PKG
        _download(pkg)
        _extract(pkg, tmp / "types")
        patch_qmldirs(tmp / "types")
        drop_opaque(tmp / "types")
        (tmp / "types").rename(out)
        shutil.rmtree(tmp, ignore_errors=True)
    return out, f"Arch-Paket {PKG.removesuffix('-x86_64.pkg.tar.zst')}"


def _mk(p: Path) -> Path:
    p.mkdir(parents=True, exist_ok=True)
    return p


def is_singleton(text: str) -> bool:
    """`pragma Singleton` vor dem ersten import (Kommentare davor erlaubt)."""
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("//"):
            continue
        if re.match(r"pragma\s+Singleton\b", s):
            return True
        if s.startswith("pragma "):
            continue
        return False
    return False


def module_tree(src: Path, dst: Path) -> dict:
    """Kopiert alle QML-Dateien nach dst/qs/… und legt je Ordner ein qmldir an, wie Quickshell es zur
    Laufzeit tut (`import qs.services` → Ordner services/). Rückgabe: {Kopie: Original}."""
    mapping = {}
    for d in [src, *sorted(p for p in src.rglob("*") if p.is_dir())]:
        qmls = sorted(d.glob("*.qml"))
        if not qmls:
            continue
        rel = d.relative_to(src)
        od = _mk(dst / "qs" / rel)
        lines = ["module " + ".".join(("qs", *rel.parts))]
        for f in qmls:
            text = f.read_text(encoding="utf-8")
            lines.append(f"{'singleton ' if is_singleton(text) else ''}{f.stem} 1.0 {f.name}")
            (od / f.name).write_text(text, encoding="utf-8")
            mapping[str(od / f.name)] = f
        (od / "qmldir").write_text("\n".join(lines) + "\n")
    return mapping


def known_false(wid: str, msg: str, line: str = "") -> str | None:
    for kid, rx, why, *src in KNOWN_FALSE:
        if kid == wid and re.search(rx, msg) and (not src or re.search(src[0], line)):
            return why
    return None


# JavaScript, das Qts Engine (V4) nicht kennt – qmllint meldet es nicht, zur Laufzeit gibt es einen TypeError
# („… is not a function“), oft in einem try/catch verschluckt. Ermittelt mit der echten Engine (Qt 6.12);
# tests/test_qml_lint.py prüft die Liste gegen die Engine von PySide6. (Name, Regex, Ersatz)
UNSUPPORTED_JS = [
    ("Array.prototype.flatMap", r"\.flatMap\(", "[].concat(...a.map(f))"),
    ("Array.prototype.flat", r"\.flat\(", "[].concat(...a)"),
    ("Array.prototype.at", r"\.at\(", "a[a.length - 1] bzw. a[i]"),
    ("Array.prototype.findLast", r"\.findLast\(", "a.slice().reverse().find(f)"),
    ("Array.prototype.findLastIndex", r"\.findLastIndex\(", "Schleife von hinten"),
    ("Array.prototype.toSorted", r"\.toSorted\(", "a.slice().sort(f)"),
    ("Array.prototype.toReversed", r"\.toReversed\(", "a.slice().reverse()"),
    ("Array.prototype.toSpliced", r"\.toSpliced\(", "a.slice() + splice"),
    ("Array.prototype.with", r"\.with\(", "a.slice(), dann b[i] = x"),
    ("String.prototype.replaceAll", r"\.replaceAll\(", "s.replace(/…/g, x) oder s.split(a).join(b)"),
    ("String.prototype.matchAll", r"\.matchAll\(", "Schleife mit RegExp.exec und /g"),
    ("String.prototype.trimStart", r"\.trimStart\(", "s.replace(/^\\s+/, \"\")"),
    ("String.prototype.trimEnd", r"\.trimEnd\(", "s.replace(/\\s+$/, \"\")"),
    ("String.prototype.isWellFormed", r"\.isWellFormed\(", "–"),
    ("String.prototype.toWellFormed", r"\.toWellFormed\(", "–"),
    ("Object.fromEntries", r"\bObject\.fromEntries\(", "entries.reduce((o, [k, v]) => (o[k] = v, o), {})"),
    ("Object.hasOwn", r"\bObject\.hasOwn\(", "Object.prototype.hasOwnProperty.call(o, k)"),
    ("Object.groupBy", r"\bObject\.groupBy\(", "reduce"),
    ("Map.groupBy", r"\bMap\.groupBy\(", "reduce"),
    ("Array.fromAsync", r"\bArray\.fromAsync\(", "–"),
    ("structuredClone", r"\bstructuredClone\(", "JSON.parse(JSON.stringify(x))"),
    ("Promise.allSettled", r"\bPromise\.allSettled\(", "–"),
    ("Promise.any", r"\bPromise\.any\(", "–"),
    ("Promise.withResolvers", r"\bPromise\.withResolvers\(", "–"),
    ("globalThis", r"\bglobalThis\b", "–"),
    ("WeakRef", r"\bWeakRef\b", "–"),
    ("BigInt", r"\bBigInt\(|\b\d+n\b", "Number"),
    ("Set.prototype.union", r"\.union\(", "new Set([...a, ...b])"),
    ("Set.prototype.intersection", r"\.intersection\(", "[...a].filter(x => b.has(x))"),
    ("benannte RegExp-Gruppen", r"\(\?<[A-Za-z_]", "nummerierte Gruppen (m[1]); .groups ist undefined"),
]
JS_OK = "qs-js-ok"   # Zeile bewusst ausnehmen (z. B. Bash-Code in einem String): Kommentar mit qs-js-ok


def js_findings(src: Path = QS) -> list[dict]:
    """UNSUPPORTED_JS in allen QML-/JS-Dateien (Kommentare ausgenommen) – Funde im Format von lint()."""
    rxs = [(name, re.compile(rx), fix) for name, rx, fix in UNSUPPORTED_JS]
    found = []
    for f in sorted([*src.rglob("*.qml"), *src.rglob("*.js")]):
        rel = str(f.relative_to(ROOT)) if f.is_relative_to(ROOT) else str(f)
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if JS_OK in line or line.lstrip().startswith(("//", "*", "/*")):
                continue
            code = re.sub(r"\s//\s.*$", "", line)
            for name, rx, fix in rxs:
                m = rx.search(code)
                if m:
                    found.append({"file": rel, "line": n, "col": m.start() + 1, "id": "unsupported-js",
                                  "type": "error", "error": True, "why": None,
                                  "msg": f"{name} gibt es in Qts JS-Engine nicht (TypeError zur Laufzeit) – stattdessen: {fix}"})
    return found


def lint(src: Path = QS, qmllint: str | None = None, types: Path | None = None) -> list[dict]:
    """Alle Funde: {file (relativ zum Repo), line, col, id, type, msg, error (bool), why (Fehlalarm)}."""
    qmllint = qmllint or find_qmllint()
    if not qmllint:
        raise RuntimeError("qmllint fehlt")
    if types is None:
        types, _ = quickshell_types()
    with tempfile.TemporaryDirectory(prefix="qslint-") as tmp:
        mapping = module_tree(src, Path(tmp))
        out = Path(tmp) / "out.json"
        r = subprocess.run([qmllint, "-I", tmp, "-I", str(types), "--json", str(out), *mapping],
                           capture_output=True, text=True, cwd=tmp, timeout=300)
        if not out.is_file():
            raise RuntimeError(f"qmllint ohne Ergebnis (Exit {r.returncode}): {r.stderr[-500:]}")
        data = json.loads(out.read_text())
    found = []
    for f in data.get("files", []):
        orig = mapping.get(f.get("filename", ""))
        rel = (str(orig.relative_to(ROOT)) if orig.is_relative_to(ROOT) else str(orig)) if orig else f.get("filename", "?")
        if not f.get("success", True) and not f.get("warnings"):
            found.append({"file": rel, "line": 0, "col": 0, "id": "syntax", "type": "error",
                          "msg": "qmllint konnte die Datei nicht lesen", "error": True, "why": None})
        src_lines = orig.read_text(encoding="utf-8").splitlines() if orig else []
        for w in f.get("warnings", []):
            wid = w.get("id") or ("syntax" if w.get("type") in ("critical", "error") else "?")
            msg = w.get("message", "")
            is_error = wid in ERROR_IDS or w.get("type") == "critical"
            if wid == "unqualified" and not w.get("suggestions"):
                # Ohne Vorschlag („x is a member of a parent element“) gibt es den Namen nirgends:
                # zur Laufzeit ein ReferenceError. Mit Vorschlag ist es nur Stil.
                ln, col = (w.get("line") or 1) - 1, (w.get("column") or 1) - 1
                name = src_lines[ln][col:col + (w.get("length") or 0)] if ln < len(src_lines) else ""
                wid, msg, is_error = "unknown-name", f'Unbekannter Name "{name}" (ReferenceError zur Laufzeit)', True
            if wid == "property-override" and "final member" in msg:
                is_error = True  # Qt ignoriert die eigene Eigenschaft/Funktion still (z. B. function focus())
            ln = (w.get("line") or 0) - 1
            why = known_false(wid, msg, src_lines[ln] if 0 <= ln < len(src_lines) else "")
            found.append({"file": rel, "line": w.get("line") or 0, "col": w.get("column") or 0, "id": wid,
                          "type": w.get("type", ""), "msg": msg, "why": why, "error": why is None and is_error})
    found += js_findings(src)
    found.sort(key=lambda x: (not x["error"], x["file"], x["line"], x["col"]))
    return found


def main(argv: list[str]) -> int:
    show_all = "--alle" in argv
    qmllint = find_qmllint()
    if not qmllint:
        print("qmllint fehlt (Paket qt6-declarative oder pip install PySide6-Essentials)", file=sys.stderr)
        return 2
    try:
        types, origin = quickshell_types()
        found = lint(qmllint=qmllint, types=types)
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 2
    errors = [f for f in found if f["error"]]
    if "--json" in argv:
        print(json.dumps({"types": origin, "findings": found if show_all else errors}, ensure_ascii=False))
        return 1 if errors else 0
    for f in found if show_all else errors:
        mark = "✗" if f["error"] else ("·" if f["why"] else "–")
        extra = f"  (Fehlalarm: {f['why']})" if f["why"] else ""
        print(f"{mark} {f['file']}:{f['line']}:{f['col']} [{f['id']}] {f['msg']}{extra}")
    print(f"{len(errors)} Fehler, {len(found) - len(errors)} Hinweise ({origin}, {Path(qmllint).name})")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
