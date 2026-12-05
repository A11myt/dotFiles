"""bin/.local/bin/fontgen: Platzhalter, INI-Bearbeitung und das Umschreiben der config.toml (use/size/define)."""
import contextlib
import importlib.machinery
import importlib.util
import io
import shutil
import tempfile
import tomllib
import unittest
from pathlib import Path

import _env

_loader = importlib.machinery.SourceFileLoader("fontgen", str(_env.ROOT / "bin/.local/bin/fontgen"))
_spec = importlib.util.spec_from_loader("fontgen", _loader)
fontgen = importlib.util.module_from_spec(_spec)
_loader.exec_module(fontgen)

REPO_CONFIG = _env.ROOT / "fontgen/.config/fontgen/config.toml"
PROFILE = {"ui": "Sans", "mono": "Mono", "accent": "Deko", "ui_size": 10, "mono_size": 9.5}


class Render(unittest.TestCase):
    def test_values_rechnet_pt_in_px(self):
        v = fontgen.values(PROFILE)
        self.assertEqual((v["ui_px"], v["mono_px"], v["mono_size"]), ("13", "13", "9.5"))

    def test_platzhalter_mit_und_ohne_leerzeichen(self):
        v = fontgen.values(PROFILE)
        self.assertEqual(fontgen.render("{{fonts.ui}} {{ fonts.ui_size }}|{{fonts.mono}}", v), "Sans 10|Mono")

    def test_unbekannter_platzhalter_ist_fehler(self):
        with self.assertRaises(KeyError):
            fontgen.render("{{fonts.gibtsnicht}}", fontgen.values(PROFILE))

    def test_andere_platzhalter_bleiben(self):
        self.assertEqual(fontgen.render("{{colors.primary}}", fontgen.values(PROFILE)), "{{colors.primary}}")


class SetIni(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "settings.ini"

    def test_neue_datei(self):
        fontgen.set_ini(self.path, "Settings", "gtk-font-name", "Sans 10")
        self.assertEqual(self.path.read_text(), "[Settings]\ngtk-font-name=Sans 10\n")

    def test_ersetzt_nur_im_richtigen_abschnitt(self):
        self.path.write_text("[Andere]\nkey=alt\n\n[Fonts]\n# Kommentar\nkey = alt\nfixed=x\n")
        fontgen.set_ini(self.path, "Fonts", "key", "neu")
        self.assertEqual(self.path.read_text(), "[Andere]\nkey=alt\n\n[Fonts]\n# Kommentar\nkey=neu\nfixed=x\n")

    def test_fehlender_schluessel_kommt_ans_abschnittsende(self):
        self.path.write_text("[Fonts]\nfixed=x\n[Appearance]\nstyle=Fusion\n")
        fontgen.set_ini(self.path, "Fonts", "general", "y")
        self.assertEqual(self.path.read_text(), "[Fonts]\nfixed=x\ngeneral=y\n[Appearance]\nstyle=Fusion\n")

    def test_fehlender_abschnitt_wird_angehaengt(self):
        self.path.write_text("[Appearance]\nstyle=Fusion\n")
        fontgen.set_ini(self.path, "Fonts", "general", "y")
        self.assertEqual(self.path.read_text(), "[Appearance]\nstyle=Fusion\n\n[Fonts]\ngeneral=y\n")

    def test_aehnlicher_schluessel_bleibt(self):
        self.path.write_text("[S]\ngtk-font-name-x=1\n")
        fontgen.set_ini(self.path, "S", "gtk-font-name", "2")
        self.assertEqual(self.path.read_text(), "[S]\ngtk-font-name-x=1\ngtk-font-name=2\n")


class ConfigBearbeiten(unittest.TestCase):
    """use/size/define auf einer Kopie der echten config.toml; apply() wird abgefangen."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.config = Path(d.name) / "config.toml"
        shutil.copy(REPO_CONFIG, self.config)
        self.applied = []
        for name, value in (("CONFIG", self.config), ("apply", lambda cfg: self.applied.append(cfg) or 0)):
            old = getattr(fontgen, name)
            setattr(fontgen, name, value)
            self.addCleanup(setattr, fontgen, name, old)

    def cfg(self) -> dict:
        return tomllib.loads(self.config.read_text())

    def quiet(self, fn, *args) -> tuple[int, str]:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = fn(*args)
        return rc, err.getvalue()

    def test_use(self):
        self.assertEqual(fontgen.use("hack"), 0)
        self.assertEqual(self.cfg()["profile"], "hack")
        self.assertEqual(self.applied[-1]["profile"], "hack")

    def test_use_unbekannt(self):
        before = self.config.read_text()
        self.assertEqual(self.quiet(fontgen.use, "gibtsnicht")[0], 1)
        self.assertEqual(self.config.read_text(), before)

    def test_size_aendert_nur_aktives_profil(self):
        before = self.cfg()
        self.assertEqual(fontgen.size("12", "10.5"), 0)
        after = self.cfg()
        self.assertEqual((after["profiles"]["iosevka"]["ui_size"], after["profiles"]["iosevka"]["mono_size"]), (12, 10.5))
        del after["profiles"]["iosevka"], before["profiles"]["iosevka"]
        self.assertEqual(after, before)

    def test_size_begrenzt(self):
        fontgen.size("3", "99")
        p = self.cfg()["profiles"]["iosevka"]
        self.assertEqual((p["ui_size"], p["mono_size"]), (7, 20))

    def test_size_unsinn_ohne_traceback(self):
        before = self.config.read_text()
        for args in (("abc", "9"), ("10", "nan"), ("inf", "9")):
            rc, err = self.quiet(fontgen.size, *args)
            self.assertEqual(rc, 2, args)
            self.assertIn("ungültige Größe", err)
        self.assertEqual(self.config.read_text(), before)
        self.assertEqual(self.applied, [])

    def test_define_neues_profil_vor_den_templates(self):
        self.assertEqual(fontgen.define("studio", "A B", 'Mo"no', "C", "11", "9.5"), 0)
        text = self.config.read_text()
        self.assertEqual(self.cfg()["profiles"]["studio"],
                         {"ui": "A B", "mono": 'Mo"no', "accent": "C", "ui_size": 11, "mono_size": 9.5})
        self.assertEqual(self.cfg()["profile"], "studio")
        self.assertLess(text.index("[profiles.studio]"), text.index("# ── Templates"))
        self.assertIn("mono_size = 9.5\n\n# ── Templates", text)

    def test_define_ersetzt_letztes_profil_ohne_kommentar_zu_verlieren(self):
        before = self.config.read_text()
        self.assertEqual(fontgen.define("jetbrains", "X", "Y", "Z", "10", "9"), 0)
        text = self.config.read_text()
        self.assertEqual(text.count("[profiles.jetbrains]"), 1)
        self.assertEqual(self.cfg()["profiles"]["jetbrains"]["ui"], "X")
        # alle Kommentarzeilen bleiben erhalten
        self.assertEqual([l for l in text.splitlines() if l.startswith("#")],
                         [l for l in before.splitlines() if l.startswith("#")])
        self.assertIn("mono_size = 9\n\n# ── Templates", text)

    def test_define_zweimal_ist_stabil(self):
        fontgen.define("studio", "A", "B", "C", "10", "9")
        once = self.config.read_text()
        fontgen.define("studio", "A", "B", "C", "10", "9")
        self.assertEqual(self.config.read_text(), once)

    def test_define_ungueltig(self):
        before = self.config.read_text()
        self.assertEqual(self.quiet(fontgen.define, "Böse Name", "A", "B", "C", "10", "9")[0], 2)
        self.assertEqual(self.quiet(fontgen.define, "ok", "A", "B", "C", "zehn", "9")[0], 2)
        self.assertEqual(self.config.read_text(), before)

    def test_size_mit_kommentar_hinter_der_kopfzeile(self):
        self.config.write_text('profile = "p"\n[profiles.p]   # meins\nui = "a"\nmono = "b"\naccent = "c"\n'
                               'ui_size = 10\nmono_size = 9\n')
        self.assertEqual(fontgen.size("11", "8"), 0)
        self.assertEqual(self.cfg()["profiles"]["p"]["ui_size"], 11)


if __name__ == "__main__":
    unittest.main()
