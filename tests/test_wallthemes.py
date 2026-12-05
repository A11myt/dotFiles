"""bin/.local/bin/wallthemes: wallthemes.toml lesen/bearbeiten, Argumente prüfen, Sonnenstand, Hook-Aufteilung.

matugen wird nicht gebraucht: alles, was es aufrufen würde (recolor, source_colors), wird abgefangen."""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import shutil
import tempfile
import tomllib
import unittest
from datetime import date, datetime
from pathlib import Path

import _env

_env.setup()
_loader = importlib.machinery.SourceFileLoader("wallthemes", str(_env.ROOT / "bin/.local/bin/wallthemes"))
_spec = importlib.util.spec_from_loader("wallthemes", _loader)
wt = importlib.util.module_from_spec(_spec)
_loader.exec_module(wt)

REPO_RULES = _env.ROOT / "matugen/.config/matugen/wallthemes.toml"


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name)
        self.rules = self.home / "wallthemes.toml"
        shutil.copy(REPO_RULES, self.rules)
        self.image = self.home / "bild.jpg"
        self.image.write_bytes(b"x")
        self.recolored = 0
        self.patch("RULES", self.rules)
        self.patch("LOG", self.home / "wallthemes.log")
        self.patch("AUTO_STATE", self.home / "auto-phase")
        self.patch("current_image", lambda: self.image)
        self.patch("recolor", self.fake_recolor)

    def fake_recolor(self) -> int:
        self.recolored += 1
        return 0

    def patch(self, name, value):
        old = getattr(wt, name)
        setattr(wt, name, value)
        self.addCleanup(setattr, wt, name, old)

    def toml(self) -> dict:
        return tomllib.loads(self.rules.read_text())

    def quiet(self, fn, *args) -> tuple[int, str]:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = fn(*args)
        return rc, err.getvalue()


class CommentStart(unittest.TestCase):
    def test_faelle(self):
        cases = {
            'a = 1': None,
            'a = 1   # x': 8,
            'pywalfox = "#db79a9"': None,
            "pywalfox = '#db79a9'  # Farbe": 22,
            'a = "x\\"#y" # z': 12,
            '# ganz': 0,
        }
        for line, want in cases.items():
            self.assertEqual(wt.comment_start(line), want, line)


class EditRules(Base):
    def test_ersetzt_wert_und_behaelt_kommentar(self):
        wt.edit_rules("defer", "steam", ["steam"])
        self.assertIn('steam = ["steam"]   # Skin greift erst beim nächsten Steam-Start', self.rules.read_text())
        self.assertEqual(self.toml()["defer"]["steam"], ["steam"])

    def test_alles_andere_bleibt(self):
        before = self.rules.read_text().splitlines()
        wt.edit_rules("matugen", "scheme", "vibrant")
        after = self.rules.read_text().splitlines()
        self.assertEqual(len(before), len(after))
        self.assertEqual([i for i, (a, b) in enumerate(zip(before, after)) if a != b],
                         [before.index('scheme = "monochrome"')])

    def test_dateiname_als_schluessel(self):
        wt.edit_rules("pick", "neu bild.png", 2)
        wt.edit_rules("pick", "northbg.png", 1)
        self.assertEqual(self.toml()["pick"], {"northbg.png": 1, "TrainWallpaper.jpg": 0, "neu bild.png": 2})

    def test_neuer_schluessel_vor_leerzeilen_des_abschnitts(self):
        wt.edit_rules("auto", "lat", 52.5)
        wt.edit_rules("matugen", "contrast", 0.25)
        t = self.toml()
        self.assertEqual((t["matugen"]["contrast"], t["auto"]["lat"]), (0.25, 52.5))
        self.assertIn('mode = "dark"\ncontrast = 0.25\n\n[defer]', self.rules.read_text())

    def test_entfernen_und_neuer_abschnitt(self):
        wt.edit_rules("pick", "northbg.png", None)
        wt.edit_rules("override", "bild.jpg", '{"primary": "#112233"}')
        wt.edit_rules("override", "gibtsnicht.jpg", None)
        t = self.toml()
        self.assertNotIn("northbg.png", t["pick"])
        self.assertEqual(t["override"], {"bild.jpg": '{"primary": "#112233"}'})

    def test_ohne_datei(self):
        self.rules.unlink()
        wt.edit_rules("matugen", "mode", "light")
        self.assertEqual(self.toml(), {"matugen": {"mode": "light"}})

    def test_folgt_symlink(self):
        real = self.home / "echt.toml"
        self.rules.rename(real)
        self.rules.symlink_to(real)
        wt.edit_rules("matugen", "mode", "light")
        self.assertTrue(self.rules.is_symlink())
        self.assertEqual(tomllib.loads(real.read_text())["matugen"]["mode"], "light")


class MatugenArgs(Base):
    def write(self, text: str) -> None:
        self.rules.write_text(text)

    def test_repo_config(self):
        self.assertEqual(wt.matugen_args(Path("northbg.png")), ["-t", "scheme-monochrome", "-m", "dark",
                                                              "--source-color-index", "3"])
        self.assertEqual(wt.matugen_args(Path("x.png")), ["-t", "scheme-monochrome", "-m", "dark", "--prefer", "value"])

    def test_standard_ohne_datei(self):
        self.rules.unlink()
        self.assertEqual(wt.matugen_args(self.image), ["-t", "scheme-tonal-spot", "-m", "dark",
                                                       "--source-color-index", "0"])
        self.assertEqual(wt.source_args(self.image), ["image", str(self.image)])

    def test_kontrast_und_feste_farbe(self):
        self.write('[matugen]\ncontrast = 0.5\nmode = "light"\n[pick]\n"bild.jpg" = "#AABBCC"\n')
        self.assertEqual(wt.matugen_args(self.image), ["-t", "scheme-tonal-spot", "-m", "light", "--contrast", "0.5"])
        self.assertEqual(wt.source_args(self.image), ["color", "hex", "#AABBCC"])

    def test_ungueltige_feste_farbe_nimmt_das_bild(self):
        self.write('[pick]\n"bild.jpg" = "rot"\n')
        self.assertEqual(wt.source_args(self.image), ["image", str(self.image)])

    def test_overrides_filtert(self):
        raw = json.dumps({"primary": "#112233", "Böse": "#112233", "secondary": "blau", "on_primary": "#ABCDEF"})
        self.write(f'[override]\n"bild.jpg" = {json.dumps(raw)}\n')
        self.assertEqual(wt.overrides(self.image), {"primary": "#112233", "on_primary": "#ABCDEF"})
        self.write('[override]\n"bild.jpg" = "{kaputt"\n')
        self.assertEqual(wt.overrides(self.image), {})


class Kommandos(Base):
    def test_set_gueltig(self):
        self.assertEqual(wt.set_option("scheme", "vibrant"), 0)
        self.assertEqual(wt.set_option("contrast", "2"), 0)
        self.assertEqual(self.toml()["matugen"]["scheme"], "vibrant")
        self.assertEqual(self.toml()["matugen"]["contrast"], 1.0)
        self.assertEqual(self.recolored, 2)

    def test_set_ungueltig_ohne_traceback(self):
        before = self.rules.read_text()
        for key, value in (("scheme", "bunt"), ("mode", "grau"), ("contrast", "viel"), ("contrast", "nan"),
                           ("gibtsnicht", "1")):
            rc, err = self.quiet(wt.set_option, key, value)
            self.assertEqual(rc, 2, (key, value))
            self.assertIn("ungültig", err)
        self.assertEqual(self.rules.read_text(), before)
        self.assertEqual(self.recolored, 0)

    def test_pick(self):
        wt.edit_rules("override", "bild.jpg", '{"primary": "#112233"}')
        self.assertEqual(wt.pick("7"), 0)
        self.assertEqual(self.toml()["pick"]["bild.jpg"], 3)
        self.assertNotIn("override", {k for k, v in self.toml().items() if v})
        self.assertEqual(wt.pick("auto"), 0)
        self.assertNotIn("bild.jpg", self.toml()["pick"])

    def test_pick_ungueltig_ohne_traceback(self):
        rc, err = self.quiet(wt.pick, "eins")
        self.assertEqual(rc, 2)
        self.assertIn("0-3 oder auto", err)
        self.assertEqual(self.recolored, 0)

    def test_studio_options(self):
        argv = [str(self.image), "--color", "#AABBCC", "--scheme", "vibrant", "--contrast", "-3",
                "--override", "primary=#112233"]
        self.assertEqual(wt.studio_options(self.image, argv), 0)
        t = self.toml()
        self.assertEqual((t["matugen"]["scheme"], t["matugen"]["contrast"]), ("vibrant", -1.0))
        self.assertEqual(t["pick"]["bild.jpg"], "#aabbcc")
        self.assertEqual(json.loads(t["override"]["bild.jpg"]), {"primary": "#112233"})

    def test_studio_options_ungueltig(self):
        before = self.rules.read_text()
        for extra in (["--color", "rot"], ["--color", "#aabbcc", "--mode", "grau"],
                      ["--color", "#aabbcc", "--override", "primary=blau"],
                      ["--color", "#aabbcc", "--contrast", "x"], ["--color"]):
            self.assertEqual(self.quiet(wt.studio_options, self.image, [str(self.image), *extra])[0], 2, extra)
        self.assertEqual(self.rules.read_text(), before)

    def test_hilfe(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(wt.main(["--help"]), 0)
        self.assertIn("wallthemes <bild>", out.getvalue())

    def test_bild_fehlt(self):
        self.assertEqual(self.quiet(wt.main, [str(self.home / "nicht-da.png")])[0], 1)
        self.assertIn("Bild nicht gefunden", (self.home / "wallthemes.log").read_text())


class Sonne(Base):
    def assertNear(self, got: datetime, hhmm: str, minutes: int = 3):
        h, m = map(int, hhmm.split(":"))
        self.assertLessEqual(abs(got.hour * 60 + got.minute - (h * 60 + m)), minutes, f"{got:%H:%M} ≠ {hhmm}")

    def test_berlin_sommer_und_winter(self):
        # Referenz (Ortszeit Europe/Berlin, inkl. Sommerzeit): Berlin 52.52 N / 13.40 E
        for day, want in ((date(2026, 6, 21), ("04:43", "21:33")), (date(2026, 12, 21), ("08:15", "15:54"))):
            rise, set_ = wt.sun_times(day, 52.52, 13.40)
            self.assertNear(rise, want[0])
            self.assertNear(set_, want[1])

    def test_polartag_und_polarnacht_ohne_fehler(self):
        rise, set_ = wt.sun_times(date(2026, 6, 21), 78.2, 15.6)
        self.assertGreater((set_ - rise).total_seconds(), 23 * 3600)
        rise, set_ = wt.sun_times(date(2026, 12, 21), 78.2, 15.6)
        self.assertLess((set_ - rise).total_seconds(), 3600)

    def test_phase(self):
        wt.edit_rules("auto", "lat", 52.52)
        wt.edit_rules("auto", "lon", 13.40)
        tz = datetime.now().astimezone().tzinfo
        self.assertEqual(wt.sun_phase(datetime(2026, 6, 21, 12, 0, tzinfo=tz))[0], "light")
        self.assertEqual(wt.sun_phase(datetime(2026, 6, 21, 23, 0, tzinfo=tz))[0], "dark")

    def test_auto_schaltet_nur_beim_uebergang(self):
        self.patch("sun_phase", lambda now=None: ("light", datetime.now(), datetime.now()))
        self.assertEqual(wt.auto(None), 0)              # aus → nichts
        self.assertEqual(self.recolored, 0)
        wt.auto("on")
        self.assertEqual((self.toml()["auto"]["enabled"], wt.mode(), self.recolored), (True, "light", 1))
        wt.edit_rules("matugen", "mode", "dark")        # von Hand zurück auf dunkel …
        wt.auto(None)
        self.assertEqual((wt.mode(), self.recolored), ("dark", 1))   # … gilt bis zum nächsten Übergang
        wt.auto("off")
        self.assertFalse(self.toml()["auto"]["enabled"])


class SplitHooks(Base):
    def test_nach_laufenden_prozessen(self):
        self.patch("running_processes", lambda: {"firefox", "tmux: server"})
        cfg = {"templates": {n: {"post_hook": "true"} for n in ("steam", "pywalfox", "vscode", "tmux", "gtk")}}
        cfg["templates"]["ohne"] = {}
        now, later, delay = wt.split_hooks(cfg)
        self.assertEqual((now, later, delay), (["pywalfox", "tmux", "gtk"], ["steam", "vscode"], 0))


if __name__ == "__main__":
    unittest.main()
