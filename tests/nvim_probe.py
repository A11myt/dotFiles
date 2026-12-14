#!/usr/bin/env python3
"""Neovim-Probe: die Config aus nvim/ so starten wie auf einem frischen Rechner – ohne das echte ~ anzufassen.

Kopiert nvim/.config/nvim in ein Wegwerf-XDG_CONFIG_HOME, holt die Plugins mit `Lazy! restore` genau auf den Stand
von lazy-lock.json (Plugin-Ordner bleiben im Cache, zweiter Lauf ohne Download) und startet nvim headless mit
tests/nvim_probe.lua: Beispieldateien öffnen (Lua, Markdown, JSON, Go, TypeScript, Java), Meldungen sammeln.

  nvim_probe.py [--json] [--neu] [--config DIR] [--lock DATEI] [--nord darknord|original]

Befunde (Exit 1):
  - Fehler beim Start oder beim Öffnen der Beispieldateien (Lua-Fehler, E-Meldungen, notify mit Stufe ERROR)
  - Plugin aus lazy-lock.json fehlt nach dem Restore oder steht auf einem anderen Commit
  - Plugin der Config fehlt in lazy-lock.json (Lock unvollständig → frischer Rechner bekommt einen anderen Stand)
  - kein Farbschema geladen
Warnungen (Exit 0): notify mit Stufe WARN, Lock-Einträge ohne Plugin in der Config (verwaist).

Mason-Server und Treesitter-Parser installiert die Probe nicht (NVIM_PROBE=1, siehe lua/plugins/mason.lua).
darknord.nvim ist privat: ohne Zugang nimmt die Config shaunsingh/nord.nvim (lua/community.lua); die Probe zählt
den jeweils anderen Eintrag nicht als Befund.

Exit: 0 alles gut, 1 Befund, 2 Probe nicht möglich (kein nvim/git, kein Netz).
Cache-Ort: $NVIM_PROBE_CACHE (Standard ~/.cache/dotfiles-nvimprobe).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "nvim/.config/nvim"
SAMMLER = Path(__file__).resolve().parent / "nvim_probe.lua"
CACHE = Path(os.environ.get("NVIM_PROBE_CACHE") or Path.home() / ".cache/dotfiles-nvimprobe")
# Plugins, die sich gegenseitig vertreten (lua/community.lua): fehlt einer, ist das kein Befund
VERTRETER = {"darknord.nvim", "nord.nvim"}
BEISPIELE = {
    "probe.lua": 'local M = {}\nfunction M.hallo(name) return "hallo " .. name end\nreturn M\n',
    "probe.md": "# Überschrift\n\n- Punkt\n\n```lua\nprint(1)\n```\n",
    "probe.json": '{"a": [1, 2, 3]}\n',
    "probe.go": "package main\n\nfunc main() {}\n",
    "probe.ts": "export const x: number = 1;\n",
    "probe.java": "class Probe { void a() {} }\n",
}
# E-Meldungen/Lua-Fehler in :messages und stderr
ESC = re.compile(r"\x1b\][^\x07\x1b]*(\x07|\x1b\\)|\x1b\[[0-9;?]*[A-Za-z]|\x07")
FEHLER = re.compile(r"(^|\s)E\d{2,4}:|Error (executing|detected|in)|stack traceback|Too many rounds", re.M)


class ProbeUnmoeglich(Exception):
    """Umgebung erlaubt die Probe nicht (Exit 2)."""


def log(msg: str) -> None:
    print(f"\033[1;34m::\033[0m {msg}", file=sys.stderr, flush=True)


def netz() -> bool:
    try:
        socket.create_connection(("github.com", 443), timeout=5).close()
        return True
    except OSError:
        return False


def lies_lock(pfad: Path) -> dict[str, str]:
    return {name: e.get("commit", "") for name, e in json.loads(pfad.read_text(encoding="utf-8")).items()}


def umgebung(tmp: Path, nord: str | None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("NVIM", "XDG_", "VIM"))}
    env.update(
        XDG_CONFIG_HOME=str(tmp / "config"), XDG_STATE_HOME=str(tmp / "state"),
        XDG_DATA_HOME=str(CACHE / "data"), XDG_CACHE_HOME=str(CACHE / "cache"),
        NVIM_PROBE="1", GIT_TERMINAL_PROMPT="0", TERM="dumb",
    )
    if nord:
        env["NVIM_NORD"] = nord
    return env


def probe(config: Path, lock: Path, nord: str | None = None, neu: bool = False) -> dict:
    """Führt die Probe aus und gibt den Bericht samt Befunden zurück."""
    if not shutil.which("nvim") or not shutil.which("git"):
        raise ProbeUnmoeglich("nvim oder git fehlt")
    if neu:
        shutil.rmtree(CACHE, ignore_errors=True)
    if not (CACHE / "data/nvim/lazy/lazy.nvim").is_dir() and not netz():
        raise ProbeUnmoeglich("kein Netz für den ersten Plugin-Download")
    with tempfile.TemporaryDirectory(prefix="nvim-probe-") as t:
        tmp = Path(t)
        shutil.copytree(config, tmp / "config/nvim", ignore=shutil.ignore_patterns("matugen_colors.lua"))
        shutil.copy(lock, tmp / "config/nvim/lazy-lock.json")
        env = umgebung(tmp, nord)
        # Plugins aus dem Lock holen (installiert Fehlendes, setzt Vorhandenes auf den Lock-Commit)
        log("Plugins auf den Stand von lazy-lock.json bringen (erster Lauf: Download)")
        r = subprocess.run(["nvim", "--headless", "+Lazy! restore", "+qa"], env=env, cwd=tmp,
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=600)
        restore_err = [z for z in (r.stdout + r.stderr).splitlines() if re.search(r"fatal:|error", z, re.I)]
        # Start mit Beispieldateien
        for name, inhalt in BEISPIELE.items():
            (tmp / name).write_text(inhalt, encoding="utf-8")
        env["NVIM_PROBE_OUT"] = str(tmp / "bericht.json")
        env["NVIM_PROBE_DATEIEN"] = "\n".join(str(tmp / n) for n in BEISPIELE)
        log("nvim starten und Beispieldateien öffnen")
        # spellfile-Plugin aus: es fragt sonst „Download? [y/N]“ und die Probe hängt (fehlt → Warnung unten)
        try:
            r = subprocess.run(["nvim", "--headless", "--cmd", "let g:loaded_spellfile_plugin = 1",
                                "--cmd", f"luafile {SAMMLER}"], env=env, cwd=tmp, stdin=subprocess.DEVNULL,
                               capture_output=True, text=True, timeout=int(os.environ.get("NVIM_PROBE_TIMEOUT", "90")))
            ausgabe = r.stdout + r.stderr
        except subprocess.TimeoutExpired as e:
            ausgabe = (e.stdout or b"").decode(errors="replace") + (e.stderr or b"").decode(errors="replace")
            ausgabe += "\nError detected: nvim hängt (Zeitlimit) – wartet es auf eine Eingabe?"
        try:
            b = json.loads((tmp / "bericht.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            b = {"plugins": [], "notify": [], "fehler": ["nvim hat keinen Bericht geschrieben (Absturz beim Start?)"],
                 "messages": ""}
        b["stderr"] = ESC.sub("", ausgabe).replace(str(tmp / "config/nvim"), "nvim")
        b["restore_fehler"] = restore_err
    return bewerte(b, lies_lock(lock))


def bewerte(b: dict, lock: dict[str, str]) -> dict:
    """Befunde und Warnungen aus dem Rohbericht des Sammlers (rein, ohne nvim – testbar)."""
    befunde: list[str] = list(b.get("fehler", []))
    warnungen: list[str] = []
    for quelle in (b.get("messages", ""), b.get("stderr", "")):
        for zeile in quelle.splitlines():
            zeile = zeile.strip()
            if FEHLER.search(zeile) and zeile not in befunde:
                befunde.append(zeile)
        for m in re.finditer(r"(\S+) is deprecated", quelle):
            w = f"veraltet: {m.group(1)} (:checkhealth vim.deprecated)"
            if w not in warnungen:
                warnungen.append(w)
    for n in b.get("notify", []):
        text = n["msg"].strip().splitlines()[0] if n["msg"].strip() else ""
        if n.get("level", 2) >= 4:
            befunde.append(f"Meldung (Fehler): {text}")
        elif n.get("level", 2) == 3:
            warnungen.append(f"Meldung (Warnung): {text}")
    for quelle in (b.get("messages", ""), b.get("stderr", "")):
        for m in re.finditer(r'Cannot find word list "([^"]+)"', quelle):
            w = f"Rechtschreibdatei fehlt: {m.group(1)} (nvim fragt beim ersten Markdown-Öffnen nach dem Download)"
            if w not in warnungen:
                warnungen.append(w)
    plugins = {p["name"]: p for p in b.get("plugins", [])}
    for name, commit in sorted(lock.items()):
        p = plugins.get(name)
        if p is None:
            if name not in VERTRETER:
                warnungen.append(f"verwaist in lazy-lock.json (nicht mehr in der Config): {name}")
        elif not p.get("installiert"):
            befunde.append(f"nicht installiert: {name} ({p.get('url', '?')})")
        elif commit and p.get("commit") and p["commit"] != commit:
            befunde.append(f"anderer Stand als im Lock: {name} {p['commit'][:7]} statt {commit[:7]}")
    for name in sorted(set(plugins) - set(lock)):
        if name not in VERTRETER:
            befunde.append(f"fehlt in lazy-lock.json: {name}")
    if plugins and not b.get("colorscheme"):
        befunde.append("kein Farbschema geladen")
    b["befunde"], b["warnungen"] = befunde, warnungen
    b["ok"] = not befunde
    return b


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--json", action="store_true", help="Bericht als JSON")
    ap.add_argument("--neu", action="store_true", help="Plugin-Cache vorher löschen (wie ein frischer Rechner)")
    ap.add_argument("--config", type=Path, default=CONFIG, help="nvim-Config-Ordner (Standard: nvim/ im Repo)")
    ap.add_argument("--lock", type=Path, help="lazy-lock.json (Standard: die der Config)")
    ap.add_argument("--nord", choices=("darknord", "original"), help="darknord.nvim erzwingen bzw. umgehen")
    a = ap.parse_args(argv)
    try:
        b = probe(a.config, a.lock or a.config / "lazy-lock.json", a.nord, a.neu)
    except ProbeUnmoeglich as e:
        print(f"Neovim-Probe nicht möglich: {e}")
        return 2
    if a.json:
        print(json.dumps({k: b.get(k) for k in ("ok", "befunde", "warnungen", "startzeit_ms", "colorscheme")}
                         | {"plugins": len(b.get("plugins", []))}, ensure_ascii=False, indent=2))
    else:
        for w in b["warnungen"]:
            print(f"⚠ {w}")
        for f in b["befunde"]:
            print(f"✗ {f}")
        if b["ok"]:
            print(f"✓ Neovim startet ohne Fehler: {len(b['plugins'])} Plugins auf dem Lock-Stand, "
                  f"Farbschema {b.get('colorscheme')}")
    return 0 if b["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
