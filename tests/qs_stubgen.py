"""Erzeugt aus den Quickshell-Typdateien (.qmltypes) QML-Attrappen für den Prüfstand (tests/qs_sim.py).

Jeder exportierte Quickshell-Typ wird eine QML-Datei mit denselben Eigenschaften, Signalen,
Methoden und Enums – ohne Funktion. Werte: Zahlen 0, Texte "", Listen [], Objekte null; Objekt-
Eigenschaften von Singletons (UPower.displayDevice …) und Wertetypen (anchors, margins) bekommen
eine Attrappe des passenden Typs, ObjectModel-Eigenschaften ein leeres Modell (`values: []`).
Handgeschriebene Typen mit Verhalten (Process, Variants, IpcHandler …) liegen in tests/qs_sim/ und
ersetzen die erzeugten.
"""
import re
from pathlib import Path

TOKEN = re.compile(r'\s*(?:(//[^\n]*)|("(?:[^"\\]|\\.)*")|([A-Za-z_][\w.]*)|(-?\d+(?:\.\d+)?)|(.))', re.S)


def _tokens(text: str):
    pos = 0
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m or m.end() == pos:
            break
        pos = m.end()
        if m.group(1):
            continue
        if m.group(2) is not None:
            yield ("str", m.group(2)[1:-1])
        elif m.group(3):
            yield ("id", m.group(3))
        elif m.group(4):
            yield ("num", m.group(4))
        elif m.group(5) and not m.group(5).isspace():
            yield ("sym", m.group(5))


def parse_qmltypes(text: str) -> list[dict]:
    """Liefert alle Component-Blöcke als dict: Felder + 'Property'/'Signal'/'Method'/'Enum'-Listen."""
    toks = list(_tokens(text))
    i = 0

    def value():
        nonlocal i
        kind, v = toks[i]
        if (kind, v) == ("sym", "["):
            i += 1
            out = []
            while toks[i] != ("sym", "]"):
                if toks[i] != ("sym", ","):
                    out.append(toks[i][1])
                i += 1
            i += 1
            return out
        i += 1
        return {"true": True, "false": False}.get(v, v) if kind == "id" else v

    def obj():
        nonlocal i
        i += 1  # '{'
        out: dict = {}
        while toks[i] != ("sym", "}"):
            kind, name = toks[i]
            if kind != "id":
                i += 1
                continue
            if toks[i + 1] == ("sym", ":"):
                i += 2
                out[name] = value()
            elif toks[i + 1] == ("sym", "{"):
                i += 1
                out.setdefault(name, []).append(obj())
            else:
                i += 1
            if i < len(toks) and toks[i] == ("sym", ";"):
                i += 1
        i += 1
        return out

    while i < len(toks) and toks[i] != ("id", "Module"):
        i += 1
    if i >= len(toks):
        return []
    i += 1
    return obj().get("Component", [])


BASIC = {
    "bool": ("bool", "false"), "QString": ("string", '""'), "QColor": ("color", '"transparent"'),
    "QUrl": ("url", '""'), "double": ("real", "0"), "float": ("real", "0"), "qreal": ("real", "0"),
    "QQmlComponent": ("Component", "null"),
    "QDateTime": ("var", "new Date(0)"), "QDate": ("var", "new Date(0)"),
}
INTS = {"int", "uint", "qint8", "quint8", "qint16", "quint16", "qint32", "quint32", "qint64", "quint64",
        "qlonglong", "qulonglong", "long", "ulong", "short", "ushort", "uchar", "char", "qsizetype"}
RESERVED = {"default", "property", "signal", "function", "enum", "readonly", "required", "alias", "var",
            "objectName", "data",
            "import", "pragma", "on", "as", "in", "if", "else", "for", "while", "do", "return", "new",
            "delete", "typeof", "this", "null", "true", "false", "switch", "case", "break", "continue",
            "class", "const", "let", "with", "try", "catch", "finally", "throw", "void", "instanceof",
            # in QML verbotene (künftig reservierte) JS-Wörter
            "abstract", "boolean", "byte", "char", "double", "final", "float", "goto", "int", "long", "native",
            "short", "synchronized", "throws", "transient", "volatile", "export", "extends", "super",
            "implements", "interface", "package", "private", "protected", "public", "static", "yield", "debugger"}
ITEM_BASES = {"QQuickItem"}


class Registry:
    def __init__(self):
        self.by_cpp: dict[str, dict] = {}

    def add(self, comp: dict, module: str | None):
        comp["_module"] = module
        qml = None
        for e in comp.get("exports", []):
            mod, _, rest = e.partition("/")
            qml = rest.split()[0]
            break
        if qml and not qml[0].isupper():
            # Wertetypen exportiert Quickshell klein (panelAnchors, margins) – als QML-Datei braucht es
            # einen großgeschriebenen Namen
            base = comp["name"].split("::")[-1]
            qml = base if base[:1].isupper() else "QsSim" + qml[:1].upper() + qml[1:]
        if not qml and comp.get("accessSemantics") == "value" and re.match(r"^[A-Z]\w*$", comp["name"]) \
                and comp.get("Property"):
            qml = comp["name"]  # interner Wertetyp (Anchors, Margins, PopupAnchor) → Hilfstyp
        if qml and comp.get("isTypeOpaque"):
            qml = None
        comp["_qml"] = qml
        self.by_cpp[comp["name"]] = comp

    def chain(self, comp: dict) -> list[str]:
        out, c = [], comp
        while c and c.get("prototype"):
            out.append(c["prototype"])
            c = self.by_cpp.get(c["prototype"])
        return out

    def is_item(self, comp: dict) -> bool:
        return any(p in ITEM_BASES for p in self.chain(comp))

    def all_props(self, comp: dict) -> list[dict]:
        """Eigene + geerbte Quickshell-Eigenschaften (QObject/QQuickItem-Eigenschaften liefert die QML-Basis)."""
        seen, out, c = set(), [], comp
        while c:
            for p in c.get("Property", []):
                if p["name"] not in seen:
                    seen.add(p["name"])
                    out.append(p)
            c = self.by_cpp.get(c.get("prototype", ""))
        return out

    def all_members(self, comp: dict, key: str) -> list[dict]:
        seen, out, c = set(), [], comp
        while c:
            for m in c.get(key, []):
                if m["name"] not in seen:
                    seen.add(m["name"])
                    out.append(m)
            c = self.by_cpp.get(c.get("prototype", ""))
        return out


def _is_model(reg: Registry, t: str) -> bool:
    c = reg.by_cpp.get(t)
    return bool(c) and (t == "UntypedObjectModel" or "UntypedObjectModel" in reg.chain(c))


def _leaf(reg: Registry, comp: dict) -> bool:
    """Darf als festes Unterobjekt erzeugt werden: hat selbst keine solchen Unterobjekte (keine Schleifen)."""
    for p in reg.all_props(comp):
        t = reg.by_cpp.get(p.get("type", ""))
        if p.get("isReadonly") and p.get("isPointer") and t and t.get("_qml") and t.get("accessSemantics") != "value":
            return False
    return True


def prop_decl(reg: Registry, p: dict, singleton: bool, item_base: bool, module: str = "") -> str | None:
    name, t = p["name"], p.get("type", "QVariant")
    if name in RESERVED or (item_base and name in ITEM_PROPS):
        return None
    if p.get("isList"):
        return f"property var {name}: []"
    if t in BASIC:
        qt, dv = BASIC[t]
        return f"property {qt} {name}: {dv}"
    if t in INTS or (not p.get("isPointer") and t not in reg.by_cpp and ("::" in t or t.endswith(("Enum", "Flags")))):
        return f"property int {name}: 0"
    target = reg.by_cpp.get(t)
    if _is_model(reg, t):
        return f"property QsSimModel {name}: QsSimModel {{}}"
    if target and target.get("_qml") and target.get("_module") in (module, "Quickshell") \
            and not target.get("isSingleton") and (
                target.get("accessSemantics") == "value" or singleton
                # feste Unterobjekte wie PopupWindow.anchor (nur lesbar, immer vorhanden)
                or (p.get("isReadonly") and p.get("isPointer") and _leaf(reg, target))):
        q = target["_qml"]
        return f"property {q} {name}: {q} {{}}"
    if t in ("QVariantList", "QStringList", "QList<QObject*>", "QObjectList"):
        return f"property var {name}: []"
    if t in ("QVariantMap", "QVariantHash", "QJsonObject"):
        return f"property var {name}: ({{}})"
    return f"property var {name}: null"


ITEM_PROPS = {"parent", "children", "resources", "state", "states", "transitions", "x", "y", "z", "width", "height", "visible", "enabled", "opacity", "focus", "clip", "scale",
              "rotation", "anchors", "implicitWidth", "implicitHeight", "antialiasing", "smooth", "layer",
              "childrenRect", "activeFocus", "baselineOffset", "transform", "transformOrigin", "palette"}


def return_value(reg: Registry, t: str | None) -> str:
    if not t or t == "void":
        return ""
    if t in BASIC:
        return BASIC[t][1]
    if t in INTS or "::" in t:
        return "0"
    if t in ("QVariantList", "QStringList"):
        return "[]"
    return "null"


MEMBER = re.compile(r"^\s*(?:readonly\s+|default\s+|required\s+)*(?:property\s+[\w<>.]+\s+(\w+)|function\s+(\w+)|signal\s+(\w+))")


def apply_mixin(text: str, mixin: str) -> str:
    """Ersetzt in einer erzeugten Attrappe die Mitglieder, die die Mixin-Datei (tests/qs_sim/…/Typ.mixin)
    selbst definiert, und hängt deren Text vor der letzten '}' an. Importe (Zeilen `import …`) aus dem
    Mixin wandern nach oben."""
    imports = [ln for ln in mixin.splitlines() if ln.startswith("import ")]
    body = "\n".join(ln for ln in mixin.splitlines() if not ln.startswith("import "))
    names = {next(g for g in m.groups() if g) for m in map(MEMBER.match, body.splitlines()) if m}
    keep = []
    for ln in text.rstrip().splitlines()[:-1]:
        m = MEMBER.match(ln)
        if m and next(g for g in m.groups() if g) in names and ln.startswith("    "):
            continue
        keep.append(ln)
    for imp in imports:
        if imp not in keep:
            keep.insert(keep.index("") if "" in keep else 1, imp)
    return "\n".join(keep) + "\n" + body.rstrip() + "\n}\n"


WINDOWS_VISIBLE = {"PanelWindow", "FloatingWindow", "XPanelWindow"}


def render(reg: Registry, comp: dict, imports: list[str]) -> str:
    singleton = bool(comp.get("isSingleton"))
    item = reg.is_item(comp)
    window = any("WindowInterface" in p or p == "ProxyWindowBase" for p in [comp["name"], *reg.chain(comp)])
    lines = []
    if singleton:
        lines.append("pragma Singleton")
    lines += ["import QtQuick", *[f"import {m}" for m in imports], ""]
    base = "Item" if item else "QtObject"
    lines.append(f"{base} {{")
    lines.append(f'    readonly property string qsSimType: "{comp["_qml"]}"')
    if not item:
        if window:
            # Fenster: Inhalt in einem echten Item, damit `parent`/`anchors.fill: parent` funktionieren
            # (Rectangle: tests/qs_bild.py legt es auf den Bildschirm und färbt es mit der Fensterfarbe)
            lines.append('    property Item contentItem: Rectangle { id: qsSimContent; width: 1920; height: 1080; color: "transparent" }')
            lines.append("    default property alias data: qsSimContent.data")
            lines.append("    Component.onCompleted: QsSim.windows.push(this)")
            lines.append("    Component.onDestruction: QsSim.windows = QsSim.windows.filter(w => w !== this)")
        else:
            lines.append("    default property list<QtObject> qsSimChildren")
    for e in comp.get("Enum", []):
        vals = [v for v in e.get("values", []) if re.match(r"^[A-Z]\w*$", v)]
        if vals and re.match(r"^[A-Z]\w*$", e["name"]):
            lines.append(f"    enum {e['name']} {{ {', '.join(vals)} }}")
    names = set()
    for p in reg.all_props(comp):
        d = prop_decl(reg, p, singleton, item, comp.get("_module") or "")
        if window and p["name"] in ("data", "contentItem"):
            continue
        if window and p["name"] == "visible" and comp["_qml"] in WINDOWS_VISIBLE:
            d = "property bool visible: true"   # wie Quickshell: Fenster sind sichtbar, außer QML sagt anderes
        if window and p["name"] == "screen" and comp["_module"] == "Quickshell":
            d = "property var screen: Quickshell.qsSimScreen"   # wie Quickshell: ohne Angabe der erste Bildschirm
        if d:
            names.add(p["name"])
            lines.append(f"    {d}")
    if window:
        for n, v in (("width", "1920"), ("height", "1080"), ("visible", "false")):
            if n not in names:
                lines.append(f"    property {'bool' if n == 'visible' else 'real'} {n}: {v}")
    for s in reg.all_members(comp, "Signal"):
        if s["name"] in RESERVED or s["name"].endswith("Changed") and s["name"][:-7] in names:
            continue
        params = ", ".join(f"var {p['name']}" for p in s.get("Parameter", []) if p["name"] not in RESERVED)
        lines.append(f"    signal {s['name']}({params})")
    for m in reg.all_members(comp, "Method"):
        if m["name"] in RESERVED or m["name"] in names or re.match(r"^(on[A-Z]|[A-Z])", m["name"]):
            continue
        params = ", ".join(p["name"] for p in m.get("Parameter", []) if p["name"] not in RESERVED)
        rv = return_value(reg, m.get("type"))
        body = f"return {rv}" if rv else ""
        lines.append(f"    function {m['name']}({params}) {{ {body} }}")
    lines.append("}")
    return "\n".join(lines) + "\n"


def generate(types_root: Path, out: Path, overrides: Path | None = None, subst: dict | None = None) -> list[str]:
    """Schreibt die Attrappen-Module nach out/Quickshell/… Rückgabe: erzeugte Modulnamen.
    overrides: Ordner mit <Modulpfad>/<Typ>.qml (ersetzt ganz) und <Typ>.mixin (ergänzt/ersetzt Mitglieder);
    subst: Platzhalter @NAME@ → Wert in diesen Dateien."""
    def fill(text: str) -> str:
        for k, v in (subst or {}).items():
            text = text.replace(f"@{k}@", v)
        return text

    reg = Registry()
    modules: dict[str, list[dict]] = {}
    for qmldir in sorted(types_root.rglob("qmldir")):
        text = qmldir.read_text()
        m = re.search(r"^module\s+(\S+)", text, re.M)
        if not m or "._" in m.group(1) or m.group(1).split(".")[-1].startswith("_"):
            continue
        mod = m.group(1)
        comps = []
        for ti in re.findall(r"^typeinfo\s+(\S+)", text, re.M):
            f = (qmldir.parent / ti).resolve()
            if f.is_file():
                for c in parse_qmltypes(f.read_text()):
                    reg.add(c, mod)
                    comps.append(c)
        modules[mod] = comps
    # Die Wertetypen ohne Export (Anchors, Margins, PopupAnchor …) sind in den Typdateien nur
    # intern – sie werden im Kernmodul als Hilfstypen mit erzeugt.
    names = []
    for mod, comps in modules.items():
        d = out / Path(*mod.split("."))
        d.mkdir(parents=True, exist_ok=True)
        imports = ["Quickshell"] if mod != "Quickshell" else []
        entries, done = [], set()
        for c in comps:
            q = c.get("_qml")
            if not q or q in done or not re.match(r"^[A-Z]\w*$", q):
                continue
            done.add(q)
            (d / f"{q}.qml").write_text(render(reg, c, imports))
            entries.append(f"{'singleton ' if c.get('isSingleton') else ''}{q} 0.0 {q}.qml")
        # QML-Dateien, die Quickshell selbst mitbringt (IconImage, ClippingRectangle …), unverändert nehmen
        src_dir = types_root / Path(*mod.split("."))
        src_qmldir = src_dir / "qmldir"
        for line in src_qmldir.read_text().splitlines() if src_qmldir.is_file() else []:
            m2 = re.match(r"^(singleton\s+)?([A-Z]\w*)\s+[\d.]+\s+(\w+\.qml)$", line.strip())
            if m2 and (src_dir / m2.group(3)).is_file() and m2.group(2) not in done:
                done.add(m2.group(2))
                (d / m2.group(3)).write_text((src_dir / m2.group(3)).read_text())
                entries.append(line.strip())
        if mod == "Quickshell":
            (d / "QsSimModel.qml").write_text(
                "import QtQuick\n// ObjectModel: Repeater/ListView sehen die Einträge aus `values` (anfangs leer)\n"
                "ListModel {\n    dynamicRoles: true\n    property var values: []\n"
                "    function indexOf(o) { return values.indexOf(o) }\n"
                "    onValuesChanged: { clear(); for (const v of (values ?? [])) append({ modelData: v }) }\n}\n")
            entries.append("QsSimModel 0.0 QsSimModel.qml")
        if overrides:
            od = overrides / Path(*mod.split("."))
            for f in sorted(od.glob("*.mixin")) if od.is_dir() else []:
                target = d / f"{f.stem}.qml"
                if target.is_file():
                    target.write_text(apply_mixin(target.read_text(), fill(f.read_text())))
            for f in sorted(od.glob("*.qml")) if od.is_dir() else []:
                text = fill(f.read_text())
                (d / f.name).write_text(text)
                if not any(e.split()[-1] == f.name for e in entries):
                    entries.append(f"{'singleton ' if 'pragma Singleton' in text else ''}{f.stem} 0.0 {f.name}")
        depends = "\n".join(f"depends {i}" for i in imports)
        (d / "qmldir").write_text(f"module {mod}\n" + "\n".join(entries) + ("\n" + depends if depends else "") + "\n")
        names.append(mod)
    return names
