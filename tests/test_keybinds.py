import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import _env

_env.setup()
import keybinds  # noqa: E402

LUA = '''local mainMod = "SUPER"
-- ── Fenster ──
hl.bind(mainMod .. " + Q", hl.dsp.window.close())   -- Fenster schließen
hl.bind(mainMod .. " + SHIFT + left", hl.dsp.focus("l")) -- Nach links
hl.bind("Print", hl.dsp.exec_cmd("shot"))            -- Screenshot
hl.bind("Print", hl.dsp.exec_cmd("shot"))            -- Screenshot
hl.bind("ALT + Print", foo())
-- ── Arbeitsflächen ──
-- @ SUPER + 1-9 | Arbeitsfläche wechseln
'''


class Keybinds(unittest.TestCase):
    def test_keys(self):
        self.assertEqual(keybinds.keys("SUPER + SHIFT + q"), ["Super", "Shift", "Q"])
        self.assertEqual(keybinds.keys("CTRL+grave"), ["Strg", "`"])
        self.assertEqual(keybinds.keys("XF86AudioMute"), ["Stumm-Taste"])

    def test_parse_file(self):
        with tempfile.TemporaryDirectory() as d:
            keybinds.SRC = Path(d) / "keybinds.lua"
            keybinds.SRC.write_text(LUA)
            buf = io.StringIO()
            with redirect_stdout(buf):
                keybinds.main()
        out = json.loads(buf.getvalue())
        self.assertEqual(out, [
            {"section": "Fenster", "keys": ["Super", "Q"], "desc": "Fenster schließen"},
            {"section": "Fenster", "keys": ["Super", "Shift", "←"], "desc": "Nach links"},
            {"section": "Fenster", "keys": ["Druck"], "desc": "Screenshot"},          # doppelt → einmal
            {"section": "Arbeitsflächen", "keys": ["Super", "1-9"], "desc": "Arbeitsfläche wechseln"},
        ])

    def test_real_keybinds_file_parses(self):
        """Die echte keybinds.lua aus dem Repo liefert Einträge (SUPER+/ zeigt sonst nichts an)."""
        keybinds.SRC = _env.ROOT / "hypr/.config/hypr/keybinds.lua"
        buf = io.StringIO()
        with redirect_stdout(buf):
            keybinds.main()
        out = json.loads(buf.getvalue())
        self.assertGreater(len(out), 10)
        self.assertTrue(all(e["keys"] and e["desc"] for e in out))


if __name__ == "__main__":
    unittest.main()
