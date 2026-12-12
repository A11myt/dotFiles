"""Welche Programme ruft die Desktop-Config auf? Sammelt Befehle aus den Configs für tests/test_befehle.py.

Quellen (statisch, ohne das echte System):
  - Hyprland-Config: alle exec-Befehle aus dem Prüfstand (tests/hl_sim.lua), Greeter-Config inklusive
  - hypridle.conf: *_cmd und on-timeout/on-resume
  - Matugen: config.toml (post_hook, wallpaper.command)
  - QML: Befehlslisten `["prog", …]` in execDetached(…)/command: […], bei bash/sh -c auch der Skripttext
  - Python-Skripte: subprocess.*([…]) mit festem Programmnamen
  - Shell-Skripte (bin/, quickshell/scripts, matugen/wallpaper.sh …): ganzer Skripttext, ohne eigene und
    per source eingebundene Funktionen (log_info aus log.sh)
  - systemd-User-Units: Exec*=
  - Abnahme-Katalog (docs/abnahme.toml): befehl
Shell-Text wird grob zerlegt (shlex): erstes Wort nach ; && || | ( $( ` if/then/do …, Variablen-
Zuweisungen und Wrapper (exec, setsid, nohup, env …) übersprungen, `alacritty … -e prog` und
`bash -c '…'` werden verfolgt. Ergebnis: {befehl: {"quelle:zeile", …}}.
"""
import ast
import json
import re
import shlex
import subprocess
import tomllib
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Shell-Schlüsselwörter und Builtins – keine Programme
BUILTINS = set("""! { } [[ ]] [ if then else elif fi do done while until for in case esac function select time
. : cd echo printf read export local return exit set unset shift source true false test eval trap wait type
command builtin declare typeset let alias umask pushd popd dirs jobs fg bg disown kill hash ulimit getopts mapfile
readarray caller compgen complete break continue""".split())
WRAPPERS = {"exec", "setsid", "nohup", "env", "sudo", "command", "builtin", "nice", "ionice", "stdbuf"}
SEPARATORS = {";", "&&", "||", "|", "&", "(", ")", "|&", ";;", "\n", "{", "}"}
SHELLS = {"bash", "sh", "zsh"}


def shell_commands(text: str) -> set:
    """Programme in Shell-Text (eine Zeile oder ein ganzes Skript; grob, aber ohne Ausführung)."""
    text = re.sub(r"\\\n", " ", text)                                    # Zeilenfortsetzung
    text = re.sub(r"<<-?\s*'?(\w+)'?.*?\n.*?\n\s*\1\s*$", " ", text, flags=re.S | re.M)   # Heredocs
    text = re.sub(r"(^|\s)#(?![!{]).*$", "", text, flags=re.M)        # Kommentare
    text = re.sub(r"\$\(\((?:[^()]|\([^()]*\))*\)\)", "0", text)          # $((…)) Arithmetik
    text = re.sub(r"(^|[\s;&|(])\(\((?:[^()]|\([^()]*\))*\)\)", r"\1 true ", text)   # ((…)) als Befehl
    while re.search(r"\$\{[^{}]*\}", text):                             # ${…:-…}/${…:?Meldung}
        text = re.sub(r"\$\{[^{}]*\}", "$v", text)
    text = re.sub(r"(^|[\s;&|])([A-Za-z_]\w*\+?=)\((?:[^()'\"]|'[^']*'|\"[^\"]*\")*\)",
                  r"\1\2$v", text)                                     # arr=(…) auch mehrzeilig
    found = set()
    for inner in re.findall(r"\$\(([^()]*)\)", text):                 # $(…) auch in "…"
        found |= shell_commands(inner)
    text = text.replace("$(", " ( ").replace("`", " ( ").replace("\n", " ; ")
    lex = shlex.shlex(text, posix=True, punctuation_chars=";&|()<>")
    lex.whitespace_split = True
    lex.commenters = ""
    try:
        tokens = list(lex)
    except ValueError:   # unbalancierte Anführungszeichen (z. B. JS-Vorlagen) – Rest ignorieren
        return {c for c in (normalize(x) for x in found) if c}
    expect, i, cases = True, 0, 0
    while i < len(tokens):
        t = tokens[i]
        if t == "case":                       # case WORT in  muster) befehle ;; … esac
            while i < len(tokens) and tokens[i] != "in":
                i += 1
            cases += 1
            t = ";;"
        if t == ";;" and cases:               # Muster bis ")" überspringen
            i += 1
            while i < len(tokens) and tokens[i] not in (")", "esac"):
                i += 1
            if i < len(tokens) and tokens[i] == "esac":
                cases -= 1
            expect = True
        elif t == "esac":
            cases = max(0, cases - 1)
        elif t in SEPARATORS or t in {"if", "then", "else", "elif", "do", "while", "until", "!", "time"}:
            expect = True
        elif set(t) <= set("<>&") or re.fullmatch(r"\d*[<>]+&?\d*", t):
            i += 2   # Umleitung samt Ziel
            continue
        elif t in ("for", "select"):
            while i < len(tokens) and tokens[i] != "do":
                i += 1
            continue
        elif expect:
            if t == "command" and i + 2 < len(tokens) and tokens[i + 1] == "-v":
                found.add(tokens[i + 2])      # command -v prog: optionale Abhängigkeit
                i += 3
                expect = False
                continue
            if re.fullmatch(r"[A-Za-z_]\w*(\[[^]]*\])?\+?=.*", t) or t in WRAPPERS:
                i += 1
                continue
            if t == "timeout":   # timeout <dauer> prog
                found.add(t)
                i += 2
                continue
            found.add(t)
            expect = False
            if t in SHELLS and i + 2 < len(tokens) and tokens[i + 1] == "-c":
                found |= shell_commands(tokens[i + 2])
                i += 3
                continue
        elif t == "-e" and any(x in ("alacritty", "foot", "kitty") for x in tokens[max(0, i - 6):i]):
            expect = True
        i += 1
    funcs = set(re.findall(r"(?:^|[;&|{]|\bfunction)\s*([\w-]+)\s*\(\s*\)", text))
    return {c for c in (normalize(x) for x in found - funcs) if c}


def normalize(cmd: str) -> str | None:
    """Programmname oder None (Variablen, eigene Repo-Dateien, Builtins)."""
    if not cmd or "$" in cmd or cmd.startswith(("~", "./", "{")) or cmd in BUILTINS:
        return None
    if not re.fullmatch(r"[\w./+-]+", cmd) or cmd.startswith("-") or cmd.isdigit():
        return None
    if cmd.startswith(("/usr/bin/", "/bin/")):
        cmd = cmd.rsplit("/", 1)[1]
    if cmd.endswith((".sh", ".py")) and "/" not in cmd:
        return None
    return cmd


def _add(out, cmds, where):
    for c in cmds:
        out[c].add(where)


def from_hyprland(out):
    lua = next((p for p in ("luajit", "lua5.1", "lua") if subprocess.run(["sh", "-c", f"command -v {p}"],
                                                                          capture_output=True).returncode == 0), None)
    if not lua:
        return False
    for d, entry in (("hypr/.config/hypr", "hyprland.lua"), ("system/greetd", "hyprland-greeter.lua")):
        r = subprocess.run([lua, str(ROOT / "tests/hl_sim.lua"), str(ROOT / d), entry],
                           capture_output=True, text=True, check=True)
        for line in r.stdout.splitlines():
            e = json.loads(line)
            if e.get("t") == "exec":
                _add(out, shell_commands(e["cmd"]), f"{d}/{e['src']}")
    return True


def from_hypridle(out):
    f = "hypr/.config/hypr/hypridle.conf"
    for n, line in enumerate((ROOT / f).read_text().splitlines(), 1):
        m = re.match(r"\s*(\w+_cmd|on-timeout|on-resume)\s*=\s*(.*?)\s*(#.*)?$", line)
        if m:
            _add(out, shell_commands(m.group(2)), f"{f}:{n}")


def from_matugen(out):
    f = "matugen/.config/matugen/config.toml"
    cfg = tomllib.loads((ROOT / f).read_text())
    hooks = [t.get("post_hook", "") for t in cfg.get("templates", {}).values()]
    hooks.append(cfg.get("config", {}).get("wallpaper", {}).get("command", ""))
    for h in hooks:
        _add(out, shell_commands(re.sub(r"\{\{.*?\}\}", "x", h)), f)


QML_LIST = re.compile(r"(?:execDetached\(\s*|command\s*[:=]\s*)\[\s*((?:\"[^\"]*\"|'[^']*'|`[^`]*`)(?:\s*,\s*(?:\"[^\"]*\"|'[^']*'|`[^`]*`))*)", re.S)


def from_qml(out):
    for f in sorted((ROOT / "quickshell/.config/quickshell").rglob("*.qml")):
        text = f.read_text(encoding="utf-8")
        for m in QML_LIST.finditer(text):
            parts = [p[1:-1] for p in re.findall(r"\"[^\"]*\"|'[^']*'|`[^`]*`", m.group(1))]
            where = f"{f.relative_to(ROOT)}:{text.count(chr(10), 0, m.start()) + 1}"
            if parts[0] in SHELLS and len(parts) > 2 and parts[1] == "-c":
                cmds = shell_commands(re.sub(r"\$\{[^}]*\}", "x", parts[2]))
            else:
                cmds = shell_commands(" ".join(shlex.quote(p) for p in parts))
            _add(out, cmds, where)


def from_python(out, files):
    for f in files:
        try:
            tree = ast.parse((ROOT / f).read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.List)):
                continue
            fn = node.func
            name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
            if name not in ("run", "Popen", "check_output", "check_call", "call"):
                continue
            first = node.args[0].elts[:3]
            if first and isinstance(first[0], ast.Constant) and isinstance(first[0].value, str):
                cmd = first[0].value
                if cmd in SHELLS and len(first) == 3 and getattr(first[1], "value", None) == "-c" \
                        and isinstance(first[2], ast.Constant):
                    _add(out, shell_commands(first[2].value), f"{f}:{node.lineno}")
                elif normalize(cmd):
                    _add(out, {normalize(cmd)}, f"{f}:{node.lineno}")


def python_files() -> list:
    """Versionierte Python-Dateien (Endung .py oder python-Shebang), ohne tests/ und system/."""
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    out = []
    for f in files:
        p = ROOT / f
        if f.startswith(("tests/", "system/")) or not p.is_file():
            continue
        if f.endswith(".py"):
            out.append(f)
            continue
        with open(p, "rb") as fh:
            first = fh.readline()
        if first.startswith(b"#!") and b"python" in first:
            out.append(f)
    return out


# Shell-Skripte, die zur Laufzeit des Desktops laufen. Nicht dabei: install.sh/bootstrap.sh (bringen ihre
# Werkzeuge selbst mit bzw. laufen vor der Paketinstallation), check.sh, hooks/, tests/ (nur fürs Repo).
SHELL_SKIP = ("install.sh", "bootstrap.sh", "check.sh", "hooks/", "tests/", "system/")


def shell_files() -> list:
    """Versionierte Shell-Skripte (Endung .sh oder sh/bash-Shebang) außerhalb von SHELL_SKIP."""
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    out = []
    for f in files:
        p = ROOT / f
        if f.startswith(SHELL_SKIP) or not p.is_file():
            continue
        with open(p, "rb") as fh:
            first = fh.readline()
        if f.endswith(".sh") or re.match(rb"#!\s*/\S*(env\s+)?(ba)?sh\b", first):
            out.append(f)
    return out


def repo_file(path: str) -> Path | None:
    """~/… bzw. $HOME/… → Datei im passenden stow-Paket (None, wenn nicht im Repo)."""
    m = re.fullmatch(r"(?:~|\$HOME|\$\{HOME\})/(.+)", path.strip("\"'"))
    if not m:
        return None
    hits = [p for p in ROOT.glob(f"*/{m.group(1)}") if p.is_file()]
    return hits[0] if hits else None


def shell_functions(text: str) -> set:
    return set(re.findall(r"^\s*(?:function\s+)?([\w-]+)\s*\(\s*\)", text, flags=re.M))


def sourced_functions(text: str) -> set:
    """Funktionen aus Dateien, die das Skript per source/. einbindet (z. B. log_info aus log.sh)."""
    out = set()
    for m in re.finditer(r"(?:^|[\s;&|])(?:source|\.)\s+(\"[^\"]+\"|'[^']+'|\S+)", text, flags=re.M):
        f = repo_file(m.group(1))
        if f:
            out |= shell_functions(f.read_text(encoding="utf-8"))
    return out


def from_shell(out, files):
    for f in files:
        text = (ROOT / f).read_text(encoding="utf-8")
        cmds = shell_commands(text) - sourced_functions(text) - shell_functions(text)
        for c in cmds:   # Fundstelle: erste Zeile, in der das Wort als Befehl vorkommen kann
            n = next((i for i, line in enumerate(text.splitlines(), 1)
                      if re.search(rf"(?<![\w.-]){re.escape(c)}(?![\w.-])", re.sub(r"(^|\s)#.*", "", line))), 0)
            out[c].add(f"{f}:{n}")


def from_systemd(out):
    for f in sorted(ROOT.glob("*/.config/systemd/user/*.service")):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            m = re.match(r"\s*Exec(?:Start|StartPre|StartPost|Stop|StopPost|Reload)=[-@+!:]*(.*)", line)
            if m:
                _add(out, shell_commands(m.group(1).replace("%h", "~")), f"{f.relative_to(ROOT)}:{n}")


def from_abnahme(out):
    """Befehle der Abnahme-Prüfungen (docs/abnahme.toml) – laufen auf dem echten Rechner."""
    with open(ROOT / "docs/abnahme.toml", "rb") as fh:
        for p in tomllib.load(fh).get("pruefung", []):
            if p.get("befehl"):
                _add(out, shell_commands(p["befehl"]), f"docs/abnahme.toml:{p['id']}")


OWN = {p.name for p in (ROOT / "bin/.local/bin").iterdir()}


def collect() -> dict:
    """{befehl: {fundstellen}} ohne eigene Werkzeuge aus bin/ (die liefert stow)."""
    out = defaultdict(set)
    from_hyprland(out)
    from_hypridle(out)
    from_matugen(out)
    from_qml(out)
    from_python(out, python_files())
    from_shell(out, shell_files())
    from_systemd(out)
    from_abnahme(out)
    return {c: w for c, w in out.items() if c not in OWN}


def read_list(path: Path = ROOT / "packages/befehle.txt") -> dict:
    """{befehl: (paket, über)} aus packages/befehle.txt."""
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        f = line.split("#", 1)[0].split()
        if f:
            out[f[0]] = (f[1] if len(f) > 1 else "", f[2] if len(f) > 2 else "")
    return out


if __name__ == "__main__":
    for cmd, where in sorted(collect().items()):
        print(f"{cmd:28} {sorted(where)[0]}" + (f" (+{len(where) - 1})" if len(where) > 1 else ""))
