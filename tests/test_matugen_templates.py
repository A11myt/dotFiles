"""Matugen-Templates mit Beispielpalette rendern (tests/matugen_render.py) und die Ergebnisse prüfen.

Die Templates sind erst nach dem Rendern gültig – bisher fiel ein Fehler (Tippfehler im Farbnamen,
Komma zu viel im JSON, Lua-Syntax) erst beim nächsten Wallpaperwechsel auf dem echten Rechner auf.
Geprüft wird: config.toml passt zu templates/ und wallthemes.toml, jede Ausgabe ist im jeweiligen
Format gültig, und die Abnehmer kommen mit der Ausgabe klar (Hyprland-Farben im Prüfstand, Quickshell-
Theme, hyprlock-Variablen, vscode-theme.py und godot-theme.py in einem Wegwerf-$HOME).
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

import _env
import matugen_render as mr

ROOT = _env.ROOT
MATUGEN = ROOT / "matugen/.config/matugen"
TEMPLATES = MATUGEN / "templates"
CONFIG = tomllib.loads((MATUGEN / "config.toml").read_text())["templates"]
STOW_PKGS = re.search(r"^STOW_PKGS=\((.*)\)", (ROOT / "install.sh").read_text(), re.M).group(1).split()
LUA = next((p for p in (shutil.which(n) for n in ("luajit", "lua5.1", "lua")) if p), None)

# Templates, die (noch) in keinem [templates.*] stehen – bewusst behalten (siehe PR #14, Frage an Jason)
UNUSED_OK = {"firefox.css", "nvim-colors.vim"}


def template_file(entry: dict) -> Path:
    return TEMPLATES / Path(entry["input_path"]).name


def rendered() -> dict:
    """{template-name: ausgabe-text}; nicht renderbare Templates fehlen (test_all_render nennt sie)."""
    out = {}
    for name, e in CONFIG.items():
        try:
            out[name] = mr.render(template_file(e).read_text(encoding="utf-8"))
        except mr.TemplateError:
            pass
    return out


def lua_ok(code: str) -> str | None:
    """None = gültig, sonst Fehlermeldung des Lua-Parsers."""
    r = subprocess.run([LUA, "-e", "local f, e = loadstring(io.read('*a')); if not f then io.write(e) os.exit(1) end"],
                       input=code, capture_output=True, text=True)
    return None if r.returncode == 0 else r.stdout or r.stderr


class Config(unittest.TestCase):
    def test_inputs_exist_and_outputs_unique(self):
        outs = {}
        for name, e in CONFIG.items():
            self.assertTrue(e["input_path"].startswith("~/.config/matugen/templates/"), name)
            self.assertTrue(template_file(e).is_file(), f"{name}: {e['input_path']} fehlt")
            self.assertNotIn(e["output_path"], outs, f"{name} und {outs.get(e['output_path'])} schreiben dieselbe Datei")
            outs[e["output_path"]] = name

    def test_every_template_used(self):
        used = {template_file(e).name for e in CONFIG.values()}
        unused = {p.name for p in TEMPLATES.iterdir()} - used - UNUSED_OK
        self.assertEqual(unused, set(), "Template wird in config.toml nicht benutzt")

    def test_generated_repo_files_are_gitignored(self):
        """Ausgaben, die in einem stow-Paket landen, dürfen nicht committet werden (.gitignore)."""
        for name, e in CONFIG.items():
            out = e["output_path"]
            if not out.startswith("~/"):
                continue
            rel = out[2:]
            for pkg in STOW_PKGS:
                if (ROOT / pkg / Path(rel).parent).is_dir():
                    path = f"{pkg}/{rel}"
                    r = subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT)
                    self.assertEqual(r.returncode, 0, f"{name}: {path} fehlt in .gitignore")

    def test_wallthemes_defer_names_templates(self):
        defer = tomllib.loads((MATUGEN / "wallthemes.toml").read_text()).get("defer", {})
        self.assertEqual(set(defer) - set(CONFIG), set(), "wallthemes.toml [defer] nennt unbekannte Templates")


class Render(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = rendered()

    def test_all_render(self):
        bad = []
        for name, e in CONFIG.items():
            try:
                mr.render(template_file(e).read_text(encoding="utf-8"))
            except mr.TemplateError as err:
                bad.append(f"{template_file(e).name}: {err}")
        self.assertEqual(bad, [])

    def test_no_leftover_placeholders(self):
        for name, text in self.out.items():
            for marker in ("{{", "}}", "<*", "*>"):
                self.assertNotIn(marker, text, f"{name}: Platzhalter übrig")

    def test_formats_valid(self):
        for name, e in CONFIG.items():
            if name not in self.out:
                continue   # test_all_render meldet es
            text, out = self.out[name], e["output_path"]
            with self.subTest(template=name):
                if out.endswith(".json"):
                    json.loads(text)
                elif out.endswith(".toml"):
                    tomllib.loads(text)
                elif out.endswith(".css"):
                    self.assertEqual(text.count("{"), text.count("}"), "Klammern unausgeglichen")
                elif out.endswith(".lua") and LUA:
                    self.assertIsNone(lua_ok(text))

    def test_unused_templates_render_too(self):
        for f in UNUSED_OK:
            if (TEMPLATES / f).exists():
                mr.render((TEMPLATES / f).read_text())

    def test_renderer_rejects_mistakes(self):
        for bad in ("{{colors.primry.default.hex}}", "{{colors.primary.default.hexx}}",
                    "{{colors.primary.default.hex | set_alpha: 0.5}}", "<* if x *>y<* endif *>", "{{foo}}"):
            with self.subTest(bad), self.assertRaises(mr.TemplateError):
                mr.render(bad)

    def test_loop(self):
        out = mr.render("<* for name, value in colors *>\n{{name}}={{value.default.hex_stripped}}\n<* endfor *>\n")
        self.assertEqual(len(out.splitlines()), len(mr.PALETTE))
        self.assertIn(f"primary={mr.PALETTE['primary'][1:]}", out)


class Consumers(unittest.TestCase):
    """Wer liest die erzeugten Dateien – und findet er, was er braucht?"""

    @classmethod
    def setUpClass(cls):
        cls.out = rendered()

    def setUp(self):
        missing = set(CONFIG) - set(self.out)
        if missing:
            self.skipTest(f"Templates nicht renderbar: {', '.join(sorted(missing))} (siehe test_all_render)")

    def test_quickshell_theme_names_exist(self):
        colors = json.loads(self.out["quickshell"])
        theme = (ROOT / "quickshell/.config/quickshell/Theme.qml").read_text()
        used = set(re.findall(r"\bc\.(\w+)\s*\?\?", theme))
        self.assertGreater(len(used), 10)
        self.assertEqual(used - set(colors), set(), "Theme.qml liest Farben, die colors.json nicht hat")

    def test_hyprlock_variables_defined(self):
        defined = set(re.findall(r"^\$(\w+)\s*=", self.out["hyprlock"], re.M))
        lock = (ROOT / "hypr/.config/hypr/hyprlock.conf").read_text()
        defined |= set(re.findall(r"^\$(\w+)\s*=", lock, re.M))
        defined |= {"font", "font_ui", "font_accent"}   # fontgen → themes/fonts.conf
        defined |= {"LAYOUT", "PAMFAIL", "TIME", "USER", "ATTEMPTS", "FAIL", "DESC"}   # hyprlock selbst
        used = set(re.findall(r"\$(\w+)", "\n".join(l.split("#")[0] for l in lock.splitlines())))
        self.assertEqual(used - defined, set(), "hyprlock.conf nutzt Variablen, die niemand setzt")

    @unittest.skipUnless(LUA, "kein Lua-Interpreter")
    def test_hyprland_loads_rendered_colors(self):
        from test_hypr_config import errors, load
        with tempfile.TemporaryDirectory() as d:
            shutil.copytree(ROOT / "hypr/.config/hypr", d, dirs_exist_ok=True)
            (Path(d) / "themes").mkdir(exist_ok=True)
            (Path(d) / "themes/matugen.lua").write_text(self.out["hyprland"])
            self.assertEqual(errors(load(Path(d), "hyprland.lua")), [])
        layout = (ROOT / "hypr/.config/hypr/layout.lua").read_text()
        for name in set(re.findall(r"\bcolors\.(\w+)", layout)):
            self.assertIn(f"M.{name} =", self.out["hyprland"])

    def run_script(self, script: str, home: Path) -> subprocess.CompletedProcess:
        env = {**os.environ, "HOME": str(home)}
        return subprocess.run([sys.executable, str(MATUGEN / script)], env=env, capture_output=True, text=True, timeout=30)

    def place(self, home: Path, name: str) -> None:
        p = home / CONFIG[name]["output_path"][2:]
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(self.out[name])

    def test_vscode_theme_script(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            self.place(home, "vscode")
            settings = home / ".config/Code/User/settings.json"
            settings.parent.mkdir(parents=True)
            settings.write_text('{\n  // Kommentar bleibt\n  "workbench.colorTheme": "Default Dark Modern"\n}\n')
            for _ in range(2):   # zweiter Lauf ersetzt den Block, statt ihn zu verdoppeln
                r = self.run_script("vscode-theme.py", home)
                self.assertEqual(r.returncode, 0, r.stderr)
            text = settings.read_text()
            self.assertEqual(text.count("workbench.colorCustomizations"), 1)
            self.assertIn("// Kommentar bleibt", text)
            body = re.sub(r"^\s*//.*$", "", text, flags=re.M)
            data = json.loads(body)
            self.assertEqual(data["workbench.colorCustomizations"]["[Default Dark Modern]"]["foreground"],
                             mr.PALETTE["on_surface"])

    def test_godot_theme_script(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            self.place(home, "nvim")
            r = self.run_script("godot-theme.py", home)
            self.assertEqual(r.returncode, 0, r.stderr)
            tet = home / ".var/app/org.godotengine.Godot/config/godot/text_editor_themes/matugen.tet"
            self.assertIn("function_color", tet.read_text())

    def test_folder_icons_accent(self):
        spec = importlib.util.spec_from_file_location("folder_icons", MATUGEN / "folder-icons.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        accent = self.out["folder-icons"].strip()
        self.assertRegex(accent, r"^#[0-9a-f]{6}$")
        self.assertIn(mod.nearest(accent), mod.PALETTE)


if __name__ == "__main__":
    unittest.main()
