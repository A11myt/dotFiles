"""Bewertung der Neovim-Probe (tests/nvim_probe.py) ohne nvim: Befunde aus dem Rohbericht des Sammlers.

Die echte Probe (Plugins laden, nvim starten) läuft in ./check.sh als eigener Schritt."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import nvim_probe  # noqa: E402

LOCK = {"lazy.nvim": "a" * 40, "astrocore": "b" * 40, "darknord.nvim": "c" * 40}


def plugin(name, commit, installiert=True):
    return {"name": name, "url": f"https://github.com/x/{name}", "installiert": installiert, "commit": commit}


def roh(**k):
    b = {"plugins": [plugin("lazy.nvim", "a" * 40), plugin("astrocore", "b" * 40), plugin("nord.nvim", "d" * 40)],
         "notify": [], "fehler": [], "messages": "", "stderr": "", "colorscheme": "nord"}
    b.update(k)
    return b


class Bewerte(unittest.TestCase):
    def test_alles_gut_mit_vertreter_fuer_darknord(self):
        b = nvim_probe.bewerte(roh(), LOCK)
        self.assertTrue(b["ok"], b["befunde"])
        self.assertEqual(b["warnungen"], [])

    def test_anderer_commit_und_nicht_installiert(self):
        b = nvim_probe.bewerte(roh(plugins=[plugin("lazy.nvim", "f" * 40), plugin("astrocore", None, False)]), LOCK)
        self.assertFalse(b["ok"])
        self.assertTrue(any("anderer Stand als im Lock: lazy.nvim" in f for f in b["befunde"]))
        self.assertTrue(any("nicht installiert: astrocore" in f for f in b["befunde"]))

    def test_plugin_fehlt_im_lock_und_verwaister_eintrag(self):
        lock = dict(LOCK, alt=("e" * 40))
        b = nvim_probe.bewerte(roh(plugins=roh()["plugins"] + [plugin("neu.nvim", "1" * 40)]), lock)
        self.assertIn("fehlt in lazy-lock.json: neu.nvim", b["befunde"])
        self.assertTrue(any("verwaist" in w and "alt" in w for w in b["warnungen"]))

    def test_lua_fehler_und_notify(self):
        b = nvim_probe.bewerte(roh(
            stderr="Error detected while processing VimEnter:\nE5108: Error executing lua x.lua:1: boom\n",
            notify=[{"msg": "kaputt\nDetails", "level": 4}, {"msg": "Achtung", "level": 3}, {"msg": "info", "level": 2}],
        ), LOCK)
        self.assertFalse(b["ok"])
        self.assertIn("Meldung (Fehler): kaputt", b["befunde"])
        self.assertIn("Meldung (Warnung): Achtung", b["warnungen"])
        self.assertTrue(any(f.startswith("E5108") for f in b["befunde"]))

    def test_warnungen_ohne_befund(self):
        b = nvim_probe.bewerte(roh(stderr='Warning: Cannot find word list "de.utf-8.spl" or "de.ascii.spl"'
                                          "client.supports_method is deprecated. Run ..."), LOCK)
        self.assertTrue(b["ok"])
        self.assertEqual(len(b["warnungen"]), 2)

    def test_kein_farbschema(self):
        self.assertIn("kein Farbschema geladen", nvim_probe.bewerte(roh(colorscheme=None), LOCK)["befunde"])

    def test_escape_sequenzen_entfernen(self):
        self.assertEqual(nvim_probe.ESC.sub("", "\x1b]4;241;#d8dee9\x07Error in x\x1b[0m"), "Error in x")


if __name__ == "__main__":
    unittest.main()
