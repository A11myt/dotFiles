#!/usr/bin/env python3
"""Prüfstand für die Quickshell-Oberfläche: lädt shell.qml in einer echten QML-Engine (PySide6,
ohne Bildschirm) mit Attrappen aller Quickshell-Typen und meldet Laufzeitfehler.

Die Attrappen erzeugt tests/qs_stubgen.py aus den Quickshell-Typdateien (dieselben wie qs_lint.py),
handgeschriebene Typen mit Verhalten liegen in tests/qs_sim/. Angehängte Eigenschaften wie
`WlrLayershell.layer: …` gibt es in reinem QML nicht; sie werden beim Kopieren in normale
Eigenschaften umgeschrieben (der Ausdruck wird trotzdem ausgewertet).

Aufruf:  python3 tests/qs_sim.py [--ms 1500] [--src <quickshell-ordner>]     eine JSON-Zeile je Meldung, Exit 1 bei Fehlern,
         2 wenn PySide6 oder die Quickshell-Typen fehlen.
Ausgabe: {"t": "error"|"warning"|"info", "file": "quickshell/…", "line": n, "msg": "…"}
"""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import qs_lint  # noqa: E402
import qs_stubgen  # noqa: E402

ROOT = qs_lint.ROOT
QS = qs_lint.QS
OVERRIDES = HERE / "qs_sim"

# Angehängte Eigenschaften (Typ.eigenschaft: wert) → property var __att_Typ_eigenschaft: wert
ATTACHED = ("WlrLayershell", "HyprlandWindow", "QsWindow", "Retainable")
ATTACHED_RE = re.compile(r"^(\s*)(" + "|".join(ATTACHED) + r")\.(\w+)\s*:", re.M)

FINAL_RE = re.compile(r"^Final member \w+ is overridden in class")

# Meldungen, die nur von der Attrappe kommen und nichts über das QML sagen
IGNORE = [
    re.compile(r"QQmlApplicationEngine failed"),
    re.compile(r"This plugin does not support"),
]


def prepare(tmp: Path, src: Path = QS) -> tuple[Path, dict]:
    """Attrappen + qs-Modulbaum nach tmp; Rückgabe (Pfad der shell.qml-Kopie, {Kopie: Original})."""
    types, _ = qs_lint.quickshell_types()
    home = tmp / "home"
    for d in (".config", ".local/share/quickshell", ".local/state", ".cache", "runtime"):
        (home / d).mkdir(parents=True, exist_ok=True)
    env = {"HOME": str(home), "USER": "nutzer", "XDG_RUNTIME_DIR": str(home / "runtime"),
           "XDG_CONFIG_HOME": str(home / ".config"), "XDG_DATA_HOME": str(home / ".local/share"),
           "XDG_STATE_HOME": str(home / ".local/state"), "XDG_CACHE_HOME": str(home / ".cache"),
           "PATH": "/usr/bin", "LANG": "de_DE.UTF-8"}
    qs_stubgen.generate(types, tmp / "stubs", OVERRIDES, {
        "SHELLDIR": str(tmp / "tree/qs"), "HOME": str(home), "ENV": json.dumps(env)})
    mapping = qs_lint.module_tree(src, tmp / "tree")
    for copy in mapping:
        p = Path(copy)
        text = p.read_text(encoding="utf-8")
        new = ATTACHED_RE.sub(lambda m: f"{m.group(1)}property var __att_{m.group(2)}_{m.group(3)}:", text)
        if new != text:
            p.write_text(new, encoding="utf-8")
    # Nicht-QML-Dateien (Skripte, Daten, config.json) mitnehmen – das QML liest sie per Pfad
    for f in src.rglob("*"):
        if f.is_file() and f.suffix != ".qml":
            dst = tmp / "tree/qs" / f.relative_to(src)
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists():
                dst.symlink_to(f)
    return tmp / "tree/qs/shell.qml", mapping


def run(ms: int = 1500, src: Path = QS) -> list[dict]:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["QML_XHR_ALLOW_FILE_READ"] = "1"
    from PySide6.QtCore import QTimer, QUrl, qInstallMessageHandler, QtMsgType
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlComponent, QQmlEngine

    out: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="qssim-") as t:
        tmp = Path(t)
        shell, mapping = prepare(tmp, src)

        def where(url: str) -> str:
            p = url.removeprefix("file://")
            orig = mapping.get(p)
            if orig:
                return str(orig.relative_to(ROOT)) if orig.is_relative_to(ROOT) else str(orig)
            return p.replace(str(tmp) + "/", "")

        seen = set()

        def add(kind: str, url: str, line: int, msg: str):
            ev = {"t": kind, "file": where(url), "line": line, "msg": msg}
            key = (ev["file"], line, msg)
            if any(rx.search(msg) for rx in IGNORE) or key in seen:
                return
            seen.add(key)
            out.append(ev)

        def handler(mode, ctx, msg):
            if msg.startswith("qssim "):
                ev = json.loads(msg[6:])
                out.append({"t": ev["kind"], "data": ev["data"], "file": where(ctx.file or ""), "line": ctx.line or 0})
                return
            kind = {QtMsgType.QtDebugMsg: "info", QtMsgType.QtInfoMsg: "info"}.get(mode, "warning")
            m = re.match(r"^(file://\S+?):(\d+):(?:\d+:)? (.*)$", msg, re.S)
            if m:
                add("error" if kind == "warning" else kind, m.group(1), int(m.group(2)), m.group(3))
            elif FINAL_RE.search(msg):
                # Eigene Eigenschaft/Funktion mit dem Namen eines finalen Qt-Mitglieds (focus, x, width …):
                # Qt ignoriert sie stillschweigend – Aufrufe landen beim Original
                add("error", "", 0, msg)
            else:
                add(kind, ctx.file or "", ctx.line or 0, msg)

        app = QGuiApplication.instance() or QGuiApplication(["qs_sim"])
        qInstallMessageHandler(handler)
        engine = QQmlEngine()
        engine.addImportPath(str(tmp / "stubs"))
        engine.addImportPath(str(tmp / "tree"))
        engine.warnings.connect(lambda ws: [add("error", w.url().toString(), w.line(), w.description()) for w in ws])
        comp = QQmlComponent(engine, QUrl.fromLocalFile(str(shell)))
        if comp.isError():
            for e in comp.errors():
                add("error", e.url().toString(), e.line(), e.description())
            return out
        root = comp.create()
        if root is None:
            for e in comp.errors():
                add("error", e.url().toString(), e.line(), e.description())
            return out
        QTimer.singleShot(ms, app.quit)
        app.exec()
        del root
        qInstallMessageHandler(None)
    return out


def main(argv: list[str]) -> int:
    ms = int(argv[argv.index("--ms") + 1]) if "--ms" in argv else 1500
    src = Path(argv[argv.index("--src") + 1]) if "--src" in argv else QS
    try:
        from PySide6 import QtGui  # noqa: F401  (braucht libEGL)
    except ImportError as e:
        print(f"PySide6 nicht nutzbar (pip install PySide6-Essentials): {e}", file=sys.stderr)
        return 2
    try:
        found = run(ms, src)
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 2
    for f in found:
        print(json.dumps(f, ensure_ascii=False))
    return 1 if any(f["t"] == "error" for f in found) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
