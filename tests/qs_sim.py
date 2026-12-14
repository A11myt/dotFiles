#!/usr/bin/env python3
"""Prüfstand für die Quickshell-Oberfläche: lädt shell.qml in einer echten QML-Engine (PySide6,
ohne Bildschirm) mit Attrappen aller Quickshell-Typen und meldet Laufzeitfehler.

Die Attrappen erzeugt tests/qs_stubgen.py aus den Quickshell-Typdateien (dieselben wie qs_lint.py),
handgeschriebene Typen mit Verhalten liegen in tests/qs_sim/. Angehängte Eigenschaften wie
`WlrLayershell.layer: …` gibt es in reinem QML nicht; sie werden beim Kopieren in normale
Eigenschaften umgeschrieben (der Ausdruck wird trotzdem ausgewertet).

Aufruf:  python3 tests/qs_sim.py [--klicken] [--ms 1500] [--src <quickshell-ordner>]
         [--zustand leer|belebt] [--bilder <ordner> [--nur <regex>] [--groesse 1920x1080] [--palette <name>] [--schrift <pt>]]
         --klicken: danach jede IpcHandler-Funktion aufrufen (alle Panels/Seiten auf und zu)
         --zustand: vorher Akku/Medien/Bluetooth/Audio/Fenster/Netz/Benachrichtigung setzen (STATES);
                    „belebt“ liefert außerdem Befehlen die Beispielausgaben aus tests/qs_ausgaben.toml
                    und prüft, dass sie im QML ankommen; „kaputt“ wie „belebt“, aber die Befehle antworten
                    falsch (--ausgaben leer|unsinn|fehler, Standard unsinn) – nur Laufzeitfehler zählen
         --bilder: Bild-Prüfstand – nach jedem Schritt den Bildschirm als PNG in <ordner> (tests/qs_bild.py),
                   dazu index.html; --nur: nur Schritte, deren Name passt; prüft Layout und Kontrast (Fehler);
                   --palette: Farbschema aus tests/paletten.json (Standard monochrome-dunkel);
                   --schrift: Schriftgröße der Oberfläche in pt (wie fontgen size, Standard aus config.toml)
Ergebnis: eine JSON-Zeile je Meldung, Exit 1 bei Fehlern,
         2 wenn PySide6 oder die Quickshell-Typen fehlen.
Ausgabe: {"t": "error"|"warning"|"info", "file": "quickshell/…", "line": n, "msg": "…"}
"""
import importlib
import json
import time
import os
import re
import sys
import subprocess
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

# Nur im Bild-Prüfstand: Bilder werden dort wirklich geladen – fehlende Beispielbilder/kein Netz sind kein QML-Fehler
IMAGE_LOAD = re.compile(r"^QML (Animated)?Image: ")

FINAL_RE = re.compile(r"^Final member \w+ is overridden in class")

# Meldungen, die nur von der Attrappe kommen und nichts über das QML sagen
IGNORE = [
    re.compile(r"QQmlApplicationEngine failed"),
    re.compile(r"This plugin does not support"),
]


# Repo-Skripte ohne Nebenwirkungen, die der Prüfstand wirklich ausführt (mit dem Wegwerf-$HOME), damit
# auch die Auswertung ihrer Ausgabe im QML läuft. Alles andere startet die Attrappe nicht.
RUN_SCRIPTS = {"keybinds.py", "sysstat.sh", "slowstat.sh"}


SAMPLES_FILE = HERE / "qs_ausgaben.toml"


def load_samples(path: Path = SAMPLES_FILE) -> dict[str, dict]:
    """Beispielausgaben (tests/qs_ausgaben.toml): Name → {befehl (Regex), ausgabe, code, pruefe}."""
    import tomllib
    out = {}
    for name, s in tomllib.loads(path.read_text(encoding="utf-8")).items():
        unknown = set(s) - {"befehl", "ausgabe", "code", "pruefe", "datei", "kaputt"}
        if unknown or "befehl" not in s or "ausgabe" not in s:
            raise ValueError(f"{path.name} [{name}]: braucht befehl und ausgabe, unbekannt: {sorted(unknown)}")
        out[name] = {"rx": re.compile(s["befehl"]), "out": s["ausgabe"], "code": int(s.get("code", 0)),
                     "pruefe": s.get("pruefe", "").strip(), "datei": s.get("datei", ""),
                     "kaputt": s.get("kaputt", "").strip()}
    return out


# Prüfung ohne `pruefe`: irgendeine Eigenschaft des Objekts hat danach genau den Wert der JSON-Ausgabe
SAME_JS = """(function(o, want) {
    const w = JSON.stringify(want)
    for (const k in o) { try { if (JSON.stringify(o[k]) === w) return true } catch (e) {} }
    return false })"""


def make_runner(tmp: Path, samples: dict | None = None):
    """QObject für QML (QsSimRunner.run(argv) → JSON {ran, code, out}): führt nur RUN_SCRIPTS aus und
    liefert für Befehle mit Beispielausgabe (samples) diese; check() prüft danach, ob sie angekommen ist."""
    import subprocess
    from PySide6.QtCore import QObject, Slot

    home = tmp / "home"
    scripts = tmp / "tree/qs/scripts"

    class Runner(QObject):
        @Slot(list, result=str)
        def run(self, argv):
            argv = [str(a) for a in argv]
            script = next((Path(a) for a in argv[:2] if Path(a).parent == scripts), None)
            if not script or script.name not in RUN_SCRIPTS:
                line = " ".join(argv)
                for name, smp in (samples or {}).items():
                    if smp["rx"].search(line):
                        self.used.add(name)
                        if smp["datei"]:   # Skript schreibt sein Ergebnis (auch) in eine Datei
                            Path(smp["datei"]).parent.mkdir(parents=True, exist_ok=True)
                            Path(smp["datei"]).write_text(smp["out"], encoding="utf-8")
                        return json.dumps({"ran": True, "code": smp["code"], "out": smp["out"], "err": "",
                                           "sample": name, "file": smp["datei"]})
                return json.dumps({"ran": False})
            env = {**os.environ, "HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config")}
            try:
                r = subprocess.run(argv, capture_output=True, text=True, timeout=20, env=env, cwd=str(home))
            except (OSError, subprocess.TimeoutExpired) as e:
                return json.dumps({"ran": True, "code": 127, "out": "", "err": str(e)})
            return json.dumps({"ran": True, "code": r.returncode, "out": r.stdout, "err": r.stderr[-500:]})

        @Slot(QObject, str, result=str)
        def check(self, proc, name):
            """Leer = Beispielausgabe ist angekommen; sonst der Grund. Geprüft wird das Objekt, in dem der
            Process steht, und dessen Eltern (Komponenten wie DropPanel/Pill hängen ihren Inhalt an ein
            inneres Item) – das erste, für das die Prüfung gilt, reicht."""
            smp = samples[name]
            if smp.get("broken") and not smp["pruefe"]:
                return ""   # Zustand „kaputt“ ohne Erwartung: nur Laufzeitfehler zählen
            eng = self.engine
            chain, o = [], proc.parent() if proc is not None else None
            while o is not None and len(chain) < 12:
                chain.append(eng.newQObject(o))
                o = o.parent()
            if not chain:
                return "Process ohne Elternobjekt – Prüfung nicht möglich"
            if smp["pruefe"]:
                fn = eng.evaluate("(function(o) { return (" + smp["pruefe"] + ") })")
                first_err = ""
                for jo in chain:
                    r = fn.call([jo])
                    if r.isError():
                        first_err = first_err or r.toString()
                    elif r.toBool():
                        return ""
                what = f"kaputt ({smp['broken']})" if smp.get("broken") else "pruefe"
                return f"{what} ist falsch: " + " ".join(smp["pruefe"].split()) + (
                    f" (wirft {first_err})" if first_err else "")
            want = eng.evaluate("(" + smp["out"] + ")")
            if want.isError():
                return "Ausgabe ist kein JSON – dann braucht der Eintrag pruefe"
            fn = eng.evaluate(SAME_JS)
            if any(fn.call([jo, want]).toBool() for jo in chain):
                return ""
            return "keine Eigenschaft hat danach den Wert der Ausgabe (Auswertung gescheitert?)"

    # @HOME@ in Beispielausgaben → Wegwerf-$HOME; dort genannte Bilder als kleine Platzhalter anlegen
    from PySide6.QtGui import QColor, QImage
    samples = {n: {**smp, "out": smp["out"].replace("@HOME@", str(home)), "datei": smp["datei"].replace("@HOME@", str(home))}
               for n, smp in (samples or {}).items()}
    for smp in samples.values():
        for m in re.finditer(r"(%s/[^\s\"]+\.(?:jpe?g|png))" % re.escape(str(home)), smp["out"]):
            img = Path(m.group(1))
            img.parent.mkdir(parents=True, exist_ok=True)
            if not img.exists():
                q = QImage(16, 9, QImage.Format.Format_RGB32)
                q.fill(QColor("#4a6b3c"))
                q.save(str(img))
    runner = Runner()
    runner.used = set()
    return runner


def write_theme(dst: Path, palette: str | None = None, ui_size: float | None = None) -> None:
    """colors.json (Matugen-Vorlage mit der Test-Palette aus tests/matugen_render.py) und fonts.json
    (fontgen-Vorlage mit dem Standardprofil) – wie nach install.sh, damit Theme.qml echte Werte hat."""
    import tomllib
    import matugen_render
    dst.mkdir(parents=True, exist_ok=True)
    tpl = ROOT / "matugen/.config/matugen/templates/quickshell-colors.json"
    pal = None
    if palette:
        import paletten
        p = paletten.load()[palette]
        pal = p["colors"]
    (dst / "colors.json").write_text(matugen_render.render(tpl.read_text(), mode="dark" if not pal or p["dark"] else "light",
                                                           palette=pal))
    cfg = tomllib.loads((ROOT / "fontgen/.config/fontgen/config.toml").read_text())
    prof = dict(cfg["profiles"][cfg["profile"]])
    if ui_size:   # größere Schrift (fontgen size …) – prüft, ob die Oberfläche mitwächst
        prof["mono_size"] = round(prof["mono_size"] * ui_size / prof["ui_size"], 1)
        prof["ui_size"] = ui_size
    fonts = {"ui": prof["ui"], "mono": prof["mono"], "accent": prof.get("accent", prof["ui"]),
             "ui_px": round(prof["ui_size"] * 4 / 3), "mono_px": round(prof["mono_size"] * 4 / 3)}
    text = (ROOT / "fontgen/.config/fontgen/templates/quickshell.json").read_text()
    for k, v in fonts.items():
        text = text.replace("{{fonts.%s}}" % k, str(v))
    (dst / "fonts.json").write_text(text)


def write_hwprofil(sysroot: Path, state: Path) -> None:
    """Hardware-Profil wie nach dem Hyprland-Start (hwprofil speichern), hier vom T470 aus tests/hwfake.py –
    services/Hardware.qml liest es (Helligkeitsregler, Akku-Namen)."""
    import hwfake
    hwfake.t470(hwfake.FakeSys(sysroot))
    env = {**os.environ, "HWPROFIL_ROOT": str(sysroot), "XDG_STATE_HOME": str(state),
           "XDG_CONFIG_HOME": str(sysroot / "config")}
    subprocess.run([sys.executable, str(ROOT / "bin/.local/bin/hwprofil"), "speichern"], env=env, check=True,
                   capture_output=True)


def write_quellen(state: Path) -> None:
    """Stand der Datenquellen mit dem echten Schreiber (scripts/quelle.py), damit das Format nicht abweicht:
    Mail gestört (seit 2 h, alte Daten), Wetter in Ordnung."""
    sys.path.insert(0, str(QS / "scripts"))
    import quelle
    alt = {k: os.environ.get(k) for k in ("QS_QUELLEN_DIR", "QS_NETZ")}
    os.environ.update(QS_QUELLEN_DIR=str(state / "quickshell/quellen"), QS_NETZ="online")
    try:
        jetzt = int(time.time())
        quelle.setze("mail", "ok", jetzt=jetzt - 7200)
        quelle.setze("mail", "fehler", "Privat: Anmeldung fehlgeschlagen", aus_cache=True, jetzt=jetzt - 60)
        quelle.setze("wetter", "ok", jetzt=jetzt)
    finally:
        for k, v in alt.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def prepare(tmp: Path, src: Path = QS, palette: str | None = None,
            screen_size: tuple[int, int] = (1920, 1080), ui_size: float | None = None) -> tuple[Path, dict]:
    """Attrappen + qs-Modulbaum nach tmp; Rückgabe (Pfad der shell.qml-Kopie, {Kopie: Original})."""
    types, _ = qs_lint.quickshell_types()
    home = tmp / "home"
    for d in (".config", ".local/share/quickshell", ".local/state", ".cache", "runtime"):
        (home / d).mkdir(parents=True, exist_ok=True)
    env = {"HOME": str(home), "USER": "nutzer", "XDG_RUNTIME_DIR": str(home / "runtime"),
           "XDG_CONFIG_HOME": str(home / ".config"), "XDG_DATA_HOME": str(home / ".local/share"),
           "XDG_STATE_HOME": str(home / ".local/state"), "XDG_CACHE_HOME": str(home / ".cache"),
           "PATH": "/usr/bin", "LANG": "de_DE.UTF-8"}
    write_theme(home / ".config/quickshell", palette, ui_size)
    write_hwprofil(tmp / "sys", home / ".local/state")
    write_quellen(home / ".local/state")
    (home / ".config/hypr").symlink_to(ROOT / "hypr/.config/hypr")   # keybinds.py liest die echte Config
    qs_stubgen.generate(types, tmp / "stubs", OVERRIDES, {
        "SHELLDIR": str(tmp / "tree/qs"), "HOME": str(home), "ENV": json.dumps(env),
        "SCREEN_W": str(screen_size[0]), "SCREEN_H": str(screen_size[1])})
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


DRIVER = """import QtQuick
import Quickshell
%s
import qs
import qs.services
QtObject {
    property var steps: [
%s
    ]
    property int i: 0
    property int base: %d
    // Schritt [Name, Funktion, Wartezeit ms] – ohne Wartezeit der Grundtakt
    property Timer timer: Timer {
        interval: i < steps.length && steps[i][2] ? steps[i][2] : base; repeat: true; running: true
        onTriggered: {
            if (i >= steps.length) { stop(); QsSim.log("done", i); return }
            const s = steps[i++]
            QsSim.log("step", s[0])
            try { s[1]() } catch (e) { QsSim.log("throw", String(e) + (e.stack ? " @ " + e.stack.split("\\n")[0] : "")) }
        }
    }
}
"""


def make_shots(dst: Path, screen_size: tuple[int, int], where=None):
    """QObject für QML (QsSimShots.shot(name, JSON-Beschreibung, Fensterinhalte)): Bildschirm fotografieren → dst/NNN-name.png;
    meldet {"t": "shot", "data": {name, file, windows: [{name, type, x, y, w, h}]}}."""
    import qs_bild
    from PySide6.QtCore import QObject, Slot
    from PySide6.QtQml import QJSValue

    class Shots(QObject):
        def __init__(self):
            super().__init__()
            self.screen = qs_bild.Screen(*screen_size)
            self.taken: list[dict] = []

        @Slot(str, QJSValue, QJSValue)
        def shot(self, name, describe, items):
            # Items einzeln aus der JS-Liste (als list scheitert die Umwandlung an den Attrappen-Typen),
            # Fensterdaten als JSON über eine JS-Funktion (QsSim.describe)
            items = [items.property(i).toQObject() for i in range(items.property("length").toInt())]
            img = self.screen.shot(lambda: json.loads(describe.call([]).toString()), items)
            fn = f"{len(self.taken) + 1:03d}-{qs_bild.slug(name)}.png"
            img.save(str(dst / fn))
            info = {"name": name, "file": fn, "windows": [
                {k: (round(v) if isinstance(v, float) else v) for k, v in p.items() if k != "item"}
                for p in self.screen.last]}
            self.taken.append(info)
            self.events.append({"t": "shot", "data": info, "file": "", "line": 0, "step": name})
            for f in qs_bild.inspect(self.engine, self.screen.last, screen_size, where, img):
                self.events.append({"t": "layout", "data": {**f, "bild": fn}, "file": f.get("datei", ""), "line": 0,
                                    "step": name})

    dst.mkdir(parents=True, exist_ok=True)
    return Shots()


SHOT_WAIT = 300   # ms vor einem Foto: Ein-/Ausblenden (Theme.anim = 220 ms) abwarten


def with_shots(steps: list[tuple[str, str]], only: str | None = None) -> list[tuple[str, str]]:
    """Nach jedem Schritt ein Foto (only: Regex auf den Schrittnamen – nur dort); „aufräumen“-Schritte ohne."""
    out = []
    for name, js in steps:
        if name.endswith(": aufräumen"):   # Schließen-Animation abwarten, sonst liegt es im nächsten Bild noch
            out.append((name, js, SHOT_WAIT))
            continue
        out.append((name, js))
        if only and not re.search(only, name):
            continue
        out.append((f"📷 {name}", f"QsSimShots.shot({json.dumps(name)}, () => JSON.stringify(QsSim.describe()), "
                    "QsSim.windows.map(w => w.contentItem))", SHOT_WAIT))
    return out


def run(ms: int = 1500, src: Path = QS, steps: list[tuple[str, str]] | None = None, step_ms: int = 60,
        samples: dict | None = None, shots_dir: Path | None = None,
        screen_size: tuple[int, int] = (1920, 1080), palette: str | None = None,
        ui_size: float | None = None) -> list[dict]:
    """shots_dir: Bild-Prüfstand – Bildschirm in Schritten „📷 …“ (with_shots) fotografieren."""
    """steps: [(Name, JS-Anweisungen)] – laufen nach dem Start nacheinander (QsSim.handlers[ziel].fn(…),
    Singletons aus Quickshell/qs.services sind importiert). Jede Meldung bekommt den laufenden Schritt.
    samples (load_samples()): Befehle bekommen diese Beispielausgaben; Meldung „sample“ je Einspeisung
    (Fehler, wenn sie nicht ankommt), am Ende „unused“ mit den Beispielen, die kein Befehl abgerufen hat."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["QML_XHR_ALLOW_FILE_READ"] = "1"
    from PySide6.QtCore import QTimer, QUrl, qInstallMessageHandler, QtMsgType
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlComponent, QQmlEngine

    out: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="qssim-") as t:
        tmp = Path(t)
        shell, mapping = prepare(tmp, src, palette, screen_size, ui_size)

        def where(url: str) -> str:
            p = url.removeprefix("file://")
            orig = mapping.get(p)
            if orig:
                return str(orig.relative_to(ROOT)) if orig.is_relative_to(ROOT) else str(orig)
            return p.replace(str(tmp) + "/", "")

        seen = set()

        def add(kind: str, url: str, line: int, msg: str):
            ev = {"t": kind, "file": where(url), "line": line, "msg": msg, "step": state["step"]}
            key = (ev["file"], line, msg, state["step"])
            if any(rx.search(msg) for rx in IGNORE) or key in seen or (shots_dir is not None and IMAGE_LOAD.search(msg)):
                return
            seen.add(key)
            out.append(ev)

        state = {"step": None, "done": steps is None}

        def handler(mode, ctx, msg):
            if state.get("closing"):
                return
            if msg.startswith("qssim "):
                ev = json.loads(msg[6:])
                if ev["kind"] == "step":
                    state["step"] = ev["data"]
                    if os.environ.get("QSSIM_TRACE"):
                        print("schritt:", ev["data"], file=sys.stderr, flush=True)
                elif ev["kind"] == "done":
                    state["done"] = True
                    out.append({"t": "done", "data": ev["data"], "file": "", "line": 0, "step": state["step"]})
                    QTimer.singleShot(300, app.quit)
                elif ev["kind"] == "throw":
                    out.append({"t": "error", "file": "", "line": 0, "msg": ev["data"], "step": state["step"]})
                elif ev["kind"] == "sample":
                    d = ev["data"]
                    out.append({"t": "error" if d["fail"] else "sample", "data": d["name"], "file": where(ctx.file or ""),
                                "line": ctx.line or 0, "step": state["step"],
                                **({"msg": f"Beispielausgabe [{d['name']}] (tests/qs_ausgaben.toml): {d['fail']}"}
                                   if d["fail"] else {})})
                else:
                    out.append({"t": ev["kind"], "data": ev["data"], "file": where(ctx.file or ""),
                                "line": ctx.line or 0, "step": state["step"]})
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

        if shots_dir is not None:
            from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
            QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)
        app = QGuiApplication.instance() or QGuiApplication(["qs_sim"])
        qInstallMessageHandler(handler)
        engine = QQmlEngine()
        runner = make_runner(tmp, samples)
        runner.engine = engine
        engine.rootContext().setContextProperty("QsSimRunner", runner)
        shots = None
        if shots_dir is not None:
            from PySide6.QtQml import QQmlEngine as _E

            def item_file(item):
                ctx = _E.contextForObject(item)
                while ctx is not None and not ctx.baseUrl().isValid():
                    ctx = ctx.parentContext()
                return where(ctx.baseUrl().toString()) if ctx is not None else None
            shots = make_shots(shots_dir, screen_size, item_file)
            shots.events = out
            shots.engine = engine
            engine.rootContext().setContextProperty("QsSimShots", shots)
        # Quickshell liefert Symbole über image://icon/… – hier ein leeres Bild
        from PySide6.QtGui import QColor, QPixmap
        from PySide6.QtQuick import QQuickImageProvider

        class Icons(QQuickImageProvider):
            def __init__(self):
                super().__init__(QQuickImageProvider.ImageType.Pixmap)

            def requestPixmap(self, id_, size, requested):
                pm = QPixmap(16, 16)
                pm.fill(QColor("transparent"))
                return pm
        engine.addImageProvider("icon", Icons())
        if shots_dir is not None:
            # Bilder aus dem Netz (Wallhaven-Vorschauen …) nicht laden: Proxy ins Leere, Fehler zählen nicht
            from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxy
            from PySide6.QtQml import QQmlNetworkAccessManagerFactory

            class NoNet(QQmlNetworkAccessManagerFactory):
                def create(self, parent):
                    nam = QNetworkAccessManager(parent)
                    nam.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.HttpProxy, "127.0.0.1", 9))
                    return nam
            run.nonet = NoNet()
            engine.setNetworkAccessManagerFactory(run.nonet)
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
        driver = None
        if steps:
            body = ",\n".join(f"        [{json.dumps(s[0])}, function() {{ {s[1]} }}, {s[2] if len(s) > 2 else 0}]"
                               for s in steps)
            dc = QQmlComponent(engine)
            imports = "\n".join(f"import {m}" for m in STATE_IMPORTS)
            dc.setData((DRIVER % (imports, body, step_ms)).encode(), QUrl.fromLocalFile(str(tmp / "tree/qs/QsSimDriver.qml")))
            driver = dc.create()
            if driver is None:
                for e in dc.errors():
                    add("error", e.url().toString(), e.line(), "Treiber: " + e.description())
        QTimer.singleShot(ms if not steps else ms + sum(s[2] + 1500 if len(s) > 2 else step_ms for s in steps) + 5000, app.quit)
        app.exec()
        if not state["done"]:
            add("error", "", 0, "Prüfstand: Schritte nicht fertig geworden (Zeitlimit)")
        # Kein Abbau der Objekte: beim Zerstören werten Bindungen mit halb abgebauten Singletons aus
        # (Scheinfehler, gelegentlich Absturz). main() beendet den Prozess hart mit os._exit.
        if samples is not None:
            out.append({"t": "unused", "data": sorted(set(samples) - runner.used), "file": "", "line": 0, "step": None})
        state["closing"] = True
        run.keep = (app, engine, comp, root, driver, shots)
    return out


# Zustände für den Prüfstand: JS, das vor dem Durchklicken läuft. „leer“ = frischer Rechner ohne Akku,
# Netz, Medien; „belebt“ = Laptop mit fast leerem Akku, Musik, Bluetooth-Kopfhörer, WLAN, Fenster,
# Tray-Symbol und einer Benachrichtigung. Objekte entstehen über QsSim.make (Attrappen-Typen).
STATES = {
    "leer": [],
    "belebt": [
        ("Akku fast leer", """
        const d = UPower.displayDevice
        d.isLaptopBattery = true; d.isPresent = true; d.ready = true; d.percentage = 0.07; d.timeToEmpty = 1500
        d.iconName = "battery-caution"; d.state = UPowerDeviceState.Discharging
        UPower.onBattery = true"""),
        ("Musik läuft", """
        Mpris.players.values = [QsSim.make("Quickshell.Services.Mpris", "MprisPlayer", {
            identity: "Spotify", desktopEntry: "spotify", trackTitle: "Lied", trackArtist: "Band", trackAlbum: "Album",
            length: 200, position: 30, isPlaying: true, playbackState: MprisPlaybackState.Playing, canControl: true,
            canPlay: true, canPause: true, canTogglePlaying: true, canGoNext: true, canGoPrevious: true,
            canSeek: true, positionSupported: true, lengthSupported: true, volume: 0.6, volumeSupported: true })]"""),
        ("Bluetooth-Kopfhörer", """
        const ad = QsSim.make("Quickshell.Bluetooth", "BluetoothAdapter", { name: "hci0", enabled: true })
        const kh = QsSim.make("Quickshell.Bluetooth", "BluetoothDevice", { name: "Kopfhörer", deviceName: "Kopfhörer",
            address: "00:11:22:33:44:55", icon: "audio-headphones", connected: true, paired: true, trusted: true,
            batteryAvailable: true, battery: 0.4, state: BluetoothDeviceState.Connected, adapter: ad })
        ad.devices.values = [kh]; Bluetooth.defaultAdapter = ad
        Bluetooth.adapters.values = [ad]; Bluetooth.devices.values = [kh]"""),
        ("Audio", """
        const M = (m, t, p) => QsSim.make(m, t, p)
        const sink = M("Quickshell.Services.Pipewire", "PwNode", { id: 50, name: "alsa_output.speaker",
            description: "Lautsprecher", nickname: "Lautsprecher", isSink: true, ready: true,
            audio: M("Quickshell.Services.Pipewire", "PwNodeAudio", { volume: 0.5, muted: false, volumes: [0.5, 0.5] }) })
        const mic = M("Quickshell.Services.Pipewire", "PwNode", { id: 51, name: "alsa_input.mic",
            description: "Mikrofon", isSink: false, ready: true,
            audio: M("Quickshell.Services.Pipewire", "PwNodeAudio", { volume: 0.8, muted: true, volumes: [0.8] }) })
        Pipewire.nodes.values = [sink, mic]; Pipewire.ready = true
        Pipewire.defaultAudioSink = sink; Pipewire.defaultAudioSource = mic"""),
        ("Fenster und Arbeitsflächen", """
        const M = (m, t, p) => QsSim.make(m, t, p)
        const ws = M("Quickshell.Hyprland", "HyprlandWorkspace", { id: 1, name: "1", active: true, focused: true })
        const ws2 = M("Quickshell.Hyprland", "HyprlandWorkspace", { id: 2, name: "2", urgent: true })
        const tl = M("Quickshell.Hyprland", "HyprlandToplevel", { address: "55aa", title: "Firefox", activated: true,
            workspace: ws, lastIpcObject: { class: "firefox", at: [0, 0], size: [800, 600], workspace: { id: 1 } } })
        ws.toplevels.values = [tl]
        Hyprland.workspaces.values = [ws, ws2]; Hyprland.toplevels.values = [tl]
        Hyprland.focusedWorkspace = ws; Hyprland.activeToplevel = tl"""),
        ("Apps und Tray", """
        DesktopEntries.applications.values = [QsSim.make("Quickshell", "DesktopEntry", { id: "firefox",
            name: "Firefox", genericName: "Browser", icon: "firefox", command: ["firefox"], categories: ["Network"],
            keywords: ["web"], actions: [] })]
        SystemTray.items.values = [QsSim.make("Quickshell.Services.SystemTray", "SystemTrayItem", { id: "nm",
            title: "Netz", icon: "image://icon/nm-signal-100", tooltipTitle: "WLAN", status: Status.Active })]"""),
        ("WLAN", """
        const wlan = QsSim.make("Quickshell.Networking", "WifiDevice", { name: "wlan0", connected: true,
            type: DeviceType.Wifi })
        wlan.networks.values = [QsSim.make("Quickshell.Networking", "WifiNetwork", { name: "Heimnetz",
            connected: true, known: true, signalStrength: 0.8, security: WifiSecurityType.Wpa2Psk, device: wlan })]
        Networking.devices.values = [wlan]; Networking.wifiEnabled = true; Networking.wifiHardwareEnabled = true"""),
        ("Benachrichtigung", """
        for (const s of QsSim.servers) {
            const n = QsSim.make("Quickshell.Services.Notifications", "Notification", { id: 7,
                appName: "Thunderbird", summary: "Neue Mail", body: "Hallo <b>du</b>",
                urgency: NotificationUrgency.Normal, expireTimeout: 5000, actions: [] })
            s.notification(n)
            if (n.tracked) s.trackedNotifications.values = [...s.trackedNotifications.values, n]
        }"""),
        # Mail/Twitch-Abruf auslösen (Antworten: tests/qs_ausgaben.toml [mail], [twitch])
        ("Konten", """
        Accounts.mailAccounts = [{ name: "Privat", user: "nutzer@example.org", host: "imap.example.org", web: "https://mail.example.org" }]
        Accounts.refreshMail(true)
        Config.set("twitch", ["kanal1", "kanal2"])"""),
        # Gegenprobe: kommt der Zustand in der Oberfläche an?
        ("prüfen", """
        const fail = []
        if (Notifs.all.length !== 1 || Notifs.popups.length !== 1) fail.push("Benachrichtigung nicht angekommen")
        if (!Cava.playing) fail.push("Musik nicht erkannt (Cava.playing)")
        if (!Theme.c || Object.keys(Theme.c).length < 10) fail.push("colors.json nicht geladen")
        if (Hardware.backlight !== "intel_backlight" || !Hardware.has("thinkpad")) fail.push("hwprofil-Profil nicht geladen (Hardware)")
        if (Hardware.batteryLabel("BAT1", 2) !== "Wechselakku" || Hardware.batteryLabel("BAT0", 1) !== "Akku") fail.push("Hardware.batteryLabel")
        if (Quellen.hinweis("mail").indexOf("gestört seit 2 h · zeigt alte Daten · Privat: Anmeldung") < 0
            || Quellen.hinweis("wetter") !== "" || Quellen.hinweis("twitch") !== "")
            fail.push("Stand der Datenquellen nicht angekommen (Quellen.hinweis: " + Quellen.hinweis("mail") + ")")
        if (fail.length) throw new Error("Zustand belebt: " + fail.join(", "))"""),
    ],
}
STATES["belebt"].append(("Beispieldaten angekommen", """
        if (Accounts.mail.unread !== 2) throw new Error("Mail-Beispiel nicht angekommen (Accounts.mail.unread)")"""))
# „kaputt“: wie „belebt“, aber jeder Befehl mit Beispiel antwortet falsch (--ausgaben leer|unsinn|fehler)
STATES["kaputt"] = [s for s in STATES["belebt"] if s[0] != "Beispieldaten angekommen"]
BROKEN = {
    "leer": lambda s: {**s, "out": ""},                                    # Skript gibt nichts aus
    "unsinn": lambda s: {**s, "out": '<html><body>502 Bad Gateway</body></html>\n{"text": '},   # halbe/falsche Antwort
    "fehler": lambda s: {**s, "out": "", "code": 1},                       # Skript scheitert
}


def broken_samples(samples: dict, art: str) -> dict:
    """Beispiele für den Zustand „kaputt“: gleiche Befehle, falsche Antwort; geprüft wird statt pruefe
    der Ausdruck `kaputt` (z. B. Fehleranzeige statt alter Daten), sonst nur Laufzeitfehler."""
    return {n: {**BROKEN[art](smp), "pruefe": smp["kaputt"], "broken": art} for n, smp in samples.items()}


STATE_IMPORTS = ["Quickshell.Services.UPower", "Quickshell.Services.Mpris", "Quickshell.Bluetooth",
                 "Quickshell.Services.Pipewire", "Quickshell.Hyprland", "Quickshell.Services.SystemTray",
                 "Quickshell.Networking", "Quickshell.Services.Notifications"]

# Argumente für IpcHandler-Funktionen, die keine festen Werte aus dem QML haben
EXTRA_ARGS = {("calendar", "month"): [(2026, 2)], ("launcher", "find"): [("fire",), (">dotd",)],
              ("launcher", "onlineFind"): [("katze",)]}
LAST = {"lock"}   # sperrt den Bildschirm – zum Schluss


# Nach jedem Ziel alles schließen, was es geöffnet hat (sonst liegen im Bild-Prüfstand Panels übereinander):
# close()/cancel(), und bei reinen Umschaltern einmal toggle() – öffnet das ein Fenster, war es zu → zurück.
# (Öffnen macht sofort sichtbar, Schließen erst nach der Animation – daher die Zählung in diese Richtung.)
CLEANUP = """Panels.close()
        const h = QsSim.handlers[%s]
        if (h.close) h.close(); else if (h.cancel) h.cancel()
        else if (h.toggle) {
            const vis = () => QsSim.windows.filter(w => w.visible).length
            const before = vis(); h.toggle(); if (vis() > before) h.toggle()
        }"""


def click_steps(src: Path = QS) -> list[tuple[str, str]]:
    """Jede IpcHandler-Funktion einmal aufrufen, wie `qs ipc call` (Panels, Seiten, Launcher …);
    Umschalter zweimal (auf und zu). Werte für Panel-/Seitennamen liest test_qs_ipc aus dem QML."""
    import test_qs_ipc
    hs = test_qs_ipc.handlers(src)["handlers"]
    values = test_qs_ipc.allowed_values(src)
    steps = []
    for target in sorted(hs, key=lambda t: (t in LAST, t)):
        for fn, n in sorted(hs[target].items()):
            calls = [()] if n == 0 else EXTRA_ARGS.get((target, fn)) or [(v,) for v in sorted(values.get((target, fn), []))]
            for args in calls:
                if len(args) != n:
                    continue
                js_args = ", ".join(json.dumps(a) for a in args)
                name = " ".join([target, fn, *map(str, args)])
                call = f"QsSim.handlers[{json.dumps(target)}].{fn}({js_args})"
                steps.append((name, call))
                if fn == "toggle":
                    steps.append((name + " (zu)", call))
            steps.append((f"{target}: aufräumen", CLEANUP % json.dumps(target)))
    return steps


REPO_PATHS = [(re.compile(r"/tree/qs/(\S+)$"), "quickshell/.config/quickshell/"),
              (re.compile(r"/home/\.local/bin/(\S+)$"), "bin/.local/bin/")]


def command_problems(events: list[dict]) -> list[str]:
    """Gestartete Befehle (Process/execDetached) prüfen: Repo-Skripte (quickshell/scripts, ~/.local/bin)
    müssen existieren, Programme in packages/befehle.txt stehen (wie tests/test_befehle.py, aber mit den
    zur Laufzeit zusammengesetzten Befehlen)."""
    import befehle
    known = set(befehle.read_list())
    bad = set()

    def check_path(arg: str, step) -> bool:
        for rx, prefix in REPO_PATHS:
            m = rx.search(arg)
            if m:
                if not (ROOT / prefix / m.group(1)).exists():
                    bad.add(f"{prefix}{m.group(1)} fehlt im Repo (Schritt: {step})")
                return True
        return False

    for e in events:
        if e["t"] == "ran" and e["data"].get("code") and not e["data"].get("sample"):   # Beispiel: Code gewollt
            name = Path(str(e["data"]["command"][-1])).name
            bad.add(f"{name} endet mit Code {e['data']['code']} (Schritt: {e.get('step')}): "
                    f"{(e['data'].get('err') or '').strip()[-200:]}")
        if e["t"] not in ("process", "exec") or not isinstance(e.get("data"), list):
            continue
        argv = [str(a) for a in e["data"]]
        if not argv or not argv[0]:
            bad.add(f"Process ohne Befehl gestartet (Schritt: {e.get('step')})")
            continue
        if check_path(argv[0], e.get("step")):
            continue
        cmds = set()
        if argv[0] in befehle.SHELLS and len(argv) > 2 and argv[1] == "-c":
            cmds = befehle.shell_commands(argv[2])
        else:
            c = befehle.normalize(argv[0])
            cmds = {c} if c else set()
            if argv[0] in befehle.SHELLS | {"python3", "python"}:
                for a in argv[1:]:
                    if not a.startswith("-"):
                        check_path(a, e.get("step"))
                        break
        for c in cmds - known:
            bad.add(f"{c}: nicht in packages/befehle.txt (Schritt: {e.get('step')}, Befehl: {' '.join(argv)[:80]})")
    return sorted(bad)


# Befehle, deren Ausgabe das QML auswertet, die aber bewusst kein Beispiel haben: (Regex, Grund)
UNFED_OK: list[tuple[str, str]] = []


def uncovered(events: list[dict]) -> list[str]:
    """Gestartete Befehle mit stdout-Auswertung ohne Beispielausgabe und ohne Ausnahme (Zustand „belebt“)."""
    out = set()
    for e in events:
        if e["t"] != "unfed":
            continue
        line = re.sub(r"\S*/qssim-[^/\s]+/(?:home|tree/qs)", "…", " ".join(map(str, e["data"])))
        if not any(re.search(rx, line) for rx, _ in UNFED_OK):
            out.add(" ".join(line.split())[:120])
    return sorted(out)


def main(argv: list[str]) -> int:
    ms = int(argv[argv.index("--ms") + 1]) if "--ms" in argv else 1500
    src = Path(argv[argv.index("--src") + 1]) if "--src" in argv else QS
    try:
        importlib.import_module("PySide6.QtGui")  # braucht libEGL
    except ImportError as e:
        print(f"PySide6 nicht nutzbar (pip install PySide6-Essentials): {e}", file=sys.stderr)
        return 2
    try:
        state = argv[argv.index("--zustand") + 1] if "--zustand" in argv else None
        steps = None
        if state or "--klicken" in argv:
            steps = [(f"{state}: {n}", js) for n, js in STATES[state]] if state else []
            steps += click_steps(src) if "--klicken" in argv else []
        samples = load_samples() if state in ("belebt", "kaputt") else None
        if state == "kaputt":
            samples = broken_samples(samples, argv[argv.index("--ausgaben") + 1] if "--ausgaben" in argv else "unsinn")
        shots_dir = Path(argv[argv.index("--bilder") + 1]) if "--bilder" in argv else None
        size = tuple(int(x) for x in argv[argv.index("--groesse") + 1].split("x")) if "--groesse" in argv else (1920, 1080)
        palette = argv[argv.index("--palette") + 1] if "--palette" in argv else None
        if shots_dir is not None:
            import paletten
            steps = with_shots([("Start", "")] + (steps or []), argv[argv.index("--nur") + 1] if "--nur" in argv else None)
            palette = palette or paletten.STANDARD
            if palette not in paletten.load():
                print(f"unbekannte Palette {palette} (python3 tests/paletten.py)", file=sys.stderr)
                return 2
        ui_size = float(argv[argv.index("--schrift") + 1]) if "--schrift" in argv else None
        found = run(ms, src, steps, samples=samples, shots_dir=shots_dir, screen_size=size, palette=palette,
                    ui_size=ui_size)
        if shots_dir is not None:
            import qs_bild
            taken = [f["data"] for f in found if f["t"] == "shot"]
            print(f"{len(taken)} Bilder: {qs_bild.gallery(shots_dir, taken)}", file=sys.stderr)
            layout = [f["data"] for f in found if f["t"] == "layout"]
            for msg in qs_bild.summary(layout):
                found.append({"t": "error", "file": "", "line": 0, "step": None, "msg": "Layout: " + msg})
            for msg in qs_bild.summary(layout, ("kontrast-knapp",)):
                found.append({"t": "hint", "file": "", "line": 0, "step": None, "msg": "Layout: " + msg})
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 2
    if samples is not None:
        for c in uncovered(found):
            found.append({"t": "error", "file": "", "line": 0, "step": None,
                          "msg": f"Abdeckung: „{c}“ wertet seine Ausgabe aus, hat aber kein Beispiel in tests/qs_ausgaben.toml "
                                 "(oder eine begründete Ausnahme in qs_sim.UNFED_OK)"})
    for p in command_problems(found):
        found.append({"t": "error", "file": "", "line": 0, "msg": "Befehl: " + p, "step": None})
    for f in found:
        print(json.dumps(f, ensure_ascii=False))
    return 1 if any(f["t"] == "error" for f in found) else 0


if __name__ == "__main__":
    rc = main(sys.argv[1:])
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(rc)   # ohne Qt-Abbau (siehe run)
