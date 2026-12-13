"""Hyprland-Lua-Config im Prüfstand (tests/hl_sim.lua): lädt sie mit einer Attrappe der hl-API.

Findet, was luacheck nicht sieht: Laufzeitfehler (auch in hyprland.start-/Monitor-Handlern und
Gesten), Tippfehler in hl-/hl.dsp-Funktionen, falsche Argumenttypen, doppelt belegte Tasten,
Aufrufe von ~/.local/bin/… oder ~/.config/…-Dateien, die es im Repo nicht gibt, und
hl.dsp-Ausdrücke in Skripten/QML (`hyprctl dispatch '…'`), die die API nicht kennt.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _env
import hwfake

ROOT = _env.ROOT
SIM = ROOT / "tests/hl_sim.lua"
HYPR = ROOT / "hypr/.config/hypr"
GREETER = ROOT / "system/greetd"
LUA = next((p for p in (shutil.which(n) for n in ("luajit", "lua5.1", "lua")) if p), None)
STOW_PKGS = re.search(r"^STOW_PKGS=\((.*)\)", (ROOT / "install.sh").read_text(), re.M).group(1).split()


_SANDBOX = tempfile.TemporaryDirectory()
HWPROFIL = ROOT / "bin/.local/bin/hwprofil"


def hw_env(kind: str = "t470", profil: bool = True) -> dict:
    """Umgebung für den Prüfstand: Wegwerf-$HOME mit Hardware-Profil (hw.lua liest es), nichts landet im echten ~.
    kind: Name einer Funktion aus tests/hwfake.py; profil=False: Profil fehlt, hw.lua muss es selbst erzeugen."""
    base = Path(_SANDBOX.name) / f"{kind}-{profil}"
    env = {**os.environ, "HOME": str(base / "home"), "XDG_STATE_HOME": str(base / "state"),
           "XDG_CONFIG_HOME": str(base / "config"), "HWPROFIL_ROOT": str(base / "sys")}
    if not base.exists():
        getattr(hwfake, kind)(hwfake.FakeSys(base / "sys"))
        (base / "home/.local/bin").mkdir(parents=True)
        (base / "home/.local/bin/hwprofil").symlink_to(HWPROFIL)
        if profil:
            subprocess.run([sys.executable, str(HWPROFIL), "speichern"], env=env, check=True, capture_output=True)
    return env


def sim(*args: str, env: dict | None = None) -> list:
    r = subprocess.run([LUA, str(SIM), *args], capture_output=True, text=True, timeout=30, env=env or hw_env())
    if r.returncode != 0:
        raise AssertionError(f"hl_sim.lua abgestürzt: {r.stderr}")
    return [json.loads(line) for line in r.stdout.splitlines() if line.strip()]


def load(directory: Path, entry: str, monitors: int = 2, env: dict | None = None) -> list:
    return sim(str(directory), entry, str(monitors), env=env)


def errors(events: list) -> list:
    return [e["msg"] for e in events if e.get("t") == "error"]


def normalize(keys: str) -> tuple:
    """'SUPER + SHIFT + q' == 'shift+SUPER+Q' – Modifikatoren ohne Reihenfolge, Taste ohne Groß/klein."""
    parts = [p.strip() for p in keys.split("+") if p.strip()]
    mods = frozenset(p.upper().replace("CONTROL", "CTRL") for p in parts[:-1])
    return mods, parts[-1].lower() if parts else ""


@unittest.skipUnless(LUA, "kein Lua-Interpreter (luajit/lua5.1/lua)")
class HyprConfig(unittest.TestCase):
    def test_config_loads_without_errors(self):
        # 0 Monitore extern = nur Laptop; 1/2 = Dock. monitors.lua verteilt je nach Anzahl anders.
        for n in (0, 1, 2):
            with self.subTest(externe_monitore=n):
                self.assertEqual(errors(load(HYPR, "hyprland.lua", n)), [])

    def test_hardware_profile(self):
        """envvars.lua/monitors.lua/hyprland.lua mit anderer Hardware (hw.lua liest das Profil von hwprofil)."""
        expect = {"t470": {"LIBVA_DRIVER_NAME": "iHD", "WLR_NO_HARDWARE_CURSORS": "1"},
                  "amd_laptop": {"LIBVA_DRIVER_NAME": "radeonsi"},
                  "amd_nvidia_desktop": {"LIBVA_DRIVER_NAME": "nvidia", "__GLX_VENDOR_LIBRARY_NAME": "nvidia",
                                         "NVD_BACKEND": "direct"}}
        gpu_vars = {"LIBVA_DRIVER_NAME", "WLR_NO_HARDWARE_CURSORS", "__GLX_VENDOR_LIBRARY_NAME", "NVD_BACKEND"}
        for kind, want in expect.items():
            for n in (0, 1, 2):
                with self.subTest(hardware=kind, externe_monitore=n):
                    out = load(HYPR, "hyprland.lua", n, env=hw_env(kind))
                    self.assertEqual(errors(out), [])
                    env = {e["name"]: e["value"] for e in out if e.get("t") == "env" and e["name"] in gpu_vars}
                    self.assertEqual(env, want)

    def test_hardware_profile_fehlt(self):
        """Allererster Start: hw.lua erzeugt das Profil über ~/.local/bin/hwprofil, ohne Fehler."""
        env = hw_env("amd_laptop", profil=False)
        out = load(HYPR, "hyprland.lua", 1, env=env)
        self.assertEqual(errors(out), [])
        self.assertTrue((Path(env["XDG_STATE_HOME"]) / "hwprofil/profil.lua").exists())
        self.assertIn({"t": "env", "name": "LIBVA_DRIVER_NAME", "value": "radeonsi"},
                      [{k: e[k] for k in ("t", "name", "value")} for e in out if e.get("t") == "env"])

    def test_greeter_config_loads(self):
        self.assertEqual(errors(load(GREETER, "hyprland-greeter.lua")), [])

    def test_config_with_rendered_matugen_colors(self):
        """layout.lua liest themes/matugen.lua (von Matugen erzeugt) – mit einer erzeugten Datei laden."""
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            shutil.copytree(HYPR, d, dirs_exist_ok=True)
            (Path(d) / "themes").mkdir(exist_ok=True)
            (Path(d) / "themes/matugen.lua").write_text(
                'local M = {}\nM.primary = "rgba(aabbccff)"\nM.on_secondary = "rgba(112233ff)"\nreturn M\n')
            self.assertEqual(errors(load(Path(d), "hyprland.lua")), [])

    def test_no_duplicate_keybinds(self):
        seen, dups = {}, []
        for e in load(HYPR, "hyprland.lua"):
            if e["t"] != "bind":
                continue
            key = (normalize(e["keys"]), bool(e["opts"].get("mouse")))
            if key in seen:
                dups.append(f'{e["keys"]}: {seen[key]} und {e["src"]}')
            seen[key] = e["src"]
        self.assertEqual(dups, [], "doppelt belegte Tasten")

    def test_binds_complete(self):
        binds = [e for e in load(HYPR, "hyprland.lua") if e["t"] == "bind"]
        self.assertGreater(len(binds), 40)
        for n in range(10):   # SUPER+0…9 aus der Schleife
            self.assertIn((frozenset({"SUPER"}), str(n)), {normalize(b["keys"]) for b in binds})

    def test_called_repo_files_exist(self):
        """~/.local/bin/x und ~/.config/<paket-ordner>/… in exec-Befehlen müssen im Repo liegen."""
        owned = {p.relative_to(ROOT / pkg).parts[:2] for pkg in STOW_PKGS
                 for p in (ROOT / pkg).glob(".config/*")}
        missing = []
        cmds = [e for e in load(HYPR, "hyprland.lua") + load(GREETER, "hyprland-greeter.lua") if e["t"] == "exec"]
        for e in cmds:
            for path in re.findall(r'(?:~|\$HOME)/(\.(?:local/bin|config)/[^\s"\';&|)]+)', e["cmd"]):
                parts = Path(path).parts
                if parts[0] == ".config" and parts[:2] not in owned:
                    continue   # fremder Ordner unter ~/.config
                if not any((ROOT / pkg / path).exists() for pkg in STOW_PKGS):
                    missing.append(f'{e["src"]}: ~/{path}')
        self.assertEqual(missing, [])

    def test_dispatch_names_in_scripts_exist(self):
        """hl.dsp.<name>( in Skripten, QML und Configs muss eine bekannte Aktion sein."""
        known = set(sim("--list-dsp"))
        files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
        unknown = []
        for f in files:
            if f.startswith("tests/") or not (ROOT / f).is_file():
                continue
            try:
                text = (ROOT / f).read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for m in re.finditer(r"hl\.dsp\.([a-z_.]+)\(", text):
                if m.group(1) not in known:
                    line = text.count("\n", 0, m.start()) + 1
                    unknown.append(f"{f}:{line}: hl.dsp.{m.group(1)}")
        self.assertEqual(unknown, [], "unbekannte hl.dsp-Aktionen (tests/hl_sim.lua ergänzen, falls neu)")

    def test_literal_dispatch_expressions_run(self):
        """Feste Ausdrücke in `hyprctl dispatch '…'`/`hyprctl eval "…"` laufen in der Attrappe."""
        pat = re.compile(r"""hyprctl (?:dispatch|eval) (?:'([^']*)'|"([^"]*)")""")
        found = 0
        for f in ("bin/.local/bin/dropdown", "hypr/.config/hypr/hypridle.conf",
                  "hypr/.config/hypr/keybinds.lua", "system/greetd/hyprland-greeter.lua"):
            for m in pat.finditer((ROOT / f).read_text()):
                expr = (m.group(1) or m.group(2)).replace("$L", "master")
                found += 1
                with self.subTest(datei=f, ausdruck=expr):
                    self.assertEqual(errors(sim("--dispatch", expr)), [])
        self.assertGreaterEqual(found, 5)


@unittest.skipUnless(LUA, "kein Lua-Interpreter (luajit/lua5.1/lua)")
class Simulator(unittest.TestCase):
    """Die Attrappe selbst: Fehler müssen auffallen, sonst ist der Prüfstand wertlos."""

    def run_config(self, lua: str) -> list:
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "init.lua").write_text(lua)
            return load(Path(d), "init.lua")

    def test_unknown_function(self):
        self.assertIn("hl.windowrule", " ".join(errors(self.run_config("hl.windowrule({})"))))
        self.assertIn("hl.dsp.window.kill", " ".join(errors(self.run_config(
            'hl.bind("SUPER + C", hl.dsp.window.kill())'))))

    def test_wrong_arguments(self):
        self.assertTrue(errors(self.run_config('hl.bind("SUPER + C", "alacritty")')))
        self.assertTrue(errors(self.run_config("hl.exec_cmd(42)")))
        self.assertTrue(errors(self.run_config('hl.config({ genral = { gaps_in = 1 } })')))

    def test_error_in_event_handler_and_gesture(self):
        out = errors(self.run_config(
            'hl.on("hyprland.start", function() local x = nil; x.y = 1 end)\n'
            'hl.gesture({ fingers = 3, direction = "up", action = function() hl.nope() end })'))
        self.assertEqual(len(out), 2)
        self.assertIn("hyprland.start", out[0])
        self.assertIn("init.lua:1", out[0])

    def test_missing_module(self):
        self.assertIn("gibtsnicht", " ".join(errors(self.run_config('require("gibtsnicht")'))))

    def test_records_binds_and_exec(self):
        out = self.run_config('hl.bind("SUPER + Q", hl.dsp.exec_cmd("alacritty"))')
        self.assertEqual([e["t"] for e in out], ["bind", "exec"])
        self.assertEqual(out[1]["cmd"], "alacritty")
        self.assertEqual(out[1]["src"], "init.lua:1")

    def test_normalize(self):
        self.assertEqual(normalize("SUPER + SHIFT + q"), normalize("shift+SUPER+Q"))
        self.assertNotEqual(normalize("SUPER + 1"), normalize("SUPER + SHIFT + 1"))


if __name__ == "__main__":
    unittest.main()
