"""bildschirm: Profile wählen und anwenden gegen eine hyprctl-Attrappe (Monitore aus JSON, eval wird mitgeschrieben).

Risiko, das hier abgesichert wird: ein Profil, das nach dem Abziehen weiter gilt oder alle Monitore abschaltet,
lässt den Laptop schwarz – und `bildschirm merken` schreibt in die Profil-Datei im Repo (stow-Link).
"""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

import _env
import test_hypr_config as HC

TOOL = _env.ROOT / "bin/.local/bin/bildschirm"
_loader = importlib.machinery.SourceFileLoader("bildschirm", str(TOOL))
_spec = importlib.util.spec_from_loader("bildschirm", _loader)
B = importlib.util.module_from_spec(_spec)
_loader.exec_module(B)

HYPRCTL = """#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$HOME/hyprctl.log"
case "$1" in
    monitors) cat "$HOME/monitore.json" ;;
    eval) [ -f "$HOME/eval-fehler" ] && { echo "error: $(cat "$HOME/eval-fehler")"; exit 0; }; echo ok ;;
    *) exit 1 ;;
esac
"""


def mon(name, desc="", x=0, w=1920, h=1080, **kw):
    make, _, model = desc.partition(" | ")
    return {"name": name, "description": f"{make} {model} SN123".strip() if desc else "", "make": make,
            "model": model, "serial": "SN123", "width": w, "height": h, "refreshRate": 60.0, "x": x, "y": 0,
            "scale": 1.0, "transform": 0, "disabled": False, "mirrorOf": "none", **kw}


LAPTOP = mon("eDP-1", "Chimei Innolux | 0x14D4")
DELL = mon("DP-3", "Dell Inc. | DELL U2419H", x=1920)
LG = mon("HDMI-A-2", "LG Electronics | LG HDR 4K", x=3840, w=3840, h=2160)

PROFILE = """\
# Kopfkommentar bleibt
[[profil]]
name = "unterwegs"
monitore = [ { bildschirm = "intern", position = "0x0" } ]

# Schreibtisch
[[profil]]
name = "schreibtisch"
beschreibung = "Dock"
monitore = [
    { bildschirm = "intern", aus = true },
    { bildschirm = "DELL U2419H", modus = "1920x1080@60", position = "0x0" },
    { bildschirm = "LG HDR 4K", position = "1920x0", skalierung = 1.5, optional = true },
]

[[profil]]
name = "beamer"
monitore = [ { bildschirm = "intern" }, { bildschirm = "LG", spiegeln = "intern" } ]
"""


class Logik(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.datei = Path(d.name) / "bildschirme.toml"
        self.datei.write_text(PROFILE)

    def _wandle(self, roh):
        old = B.hyprctl
        B.hyprctl = lambda *a: (0, json.dumps(list(roh)))
        try:
            return B.monitore()
        finally:
            B.hyprctl = old

    def namen(self, mons):
        return [p["name"] for p in B.passende(B.lade_profile(self.datei), mons)]

    def test_erkennung_nach_modell_nicht_anschluss(self):
        self.assertEqual(self.namen(self._wandle([LAPTOP])), ["unterwegs"])
        self.assertEqual(self.namen(self._wandle([LAPTOP, DELL])), ["schreibtisch"])   # LG optional
        # Dock an anderem Port: gleicher Monitor heißt jetzt DP-5
        self.assertEqual(self.namen(self._wandle([LAPTOP, dict(DELL, name="DP-5"), LG])), ["schreibtisch"])
        # unbekannter Monitor dazu → kein Profil passt, Rückfall automatisch
        fremd = mon("DP-4", "Acme | X1", x=5000)
        self.assertEqual(self.namen(self._wandle([LAPTOP, DELL, fremd])), [])

    def test_regeln_und_lua(self):
        mons = self._wandle([LAPTOP, DELL, LG])
        p = next(x for x in B.lade_profile(self.datei) if x["name"] == "schreibtisch")
        rs = B.regeln(p, mons)
        self.assertEqual([r["output"] for r in rs], ["eDP-1", "DP-3", "HDMI-A-2"])
        self.assertTrue(rs[0]["disabled"])
        self.assertEqual(B.lua_monitor(rs[2]),
                         'hl.monitor({ output = "HDMI-A-2", mode = "preferred", position = "1920x0", scale = 1.5 })')
        self.assertTrue(B.lua_eval(rs).endswith("if bildschirm_verteilen then bildschirm_verteilen() end"))

    def test_spiegeln_loest_anschluss_auf(self):
        mons = self._wandle([LAPTOP, LG])
        p = next(x for x in B.lade_profile(self.datei) if x["name"] == "beamer")
        self.assertEqual(B.regeln(p, mons)[1]["mirror"], "eDP-1")

    def test_automatisch_alle_an(self):
        mons = self._wandle([dict(LAPTOP, disabled=True), DELL])
        rs = B.regeln(B.automatisch(mons), mons)
        self.assertEqual([(r["output"], r["position"], "disabled" in r) for r in rs],
                         [("eDP-1", "0x0", False), ("DP-3", "auto-right", False)])

    def test_fehlerhafte_profile(self):
        faelle = {
            '[[profil]]\nname = "x"\nmonitore = [ { bildschirm = "intern", aus = true } ]\n': "schwarz",
            '[[profil]]\nname = "x"\nmonitore = [ { bildschirm = "intern", farbe = 1 } ]\n': "unbekanntes Feld",
            '[[profil]]\nname = "Gross"\nmonitore = [ { bildschirm = "intern" } ]\n': "name",
            '[[profil]]\nname = "automatisch"\nmonitore = [ { bildschirm = "intern" } ]\n': "name",
            '[[profil]]\nname = "x"\nmonitore = []\n': "monitore",
            '[[profil]]\nname = "x"\nmonitore = [ { bildschirm = "intern", drehung = 9 } ]\n': "drehung",
            "[[profil]\n": "",
        }
        for text, wort in faelle.items():
            with self.subTest(text=text):
                self.datei.write_text(text)
                with self.assertRaises(B.Fehler) as cm:
                    B.lade_profile(self.datei)
                self.assertIn(wort, str(cm.exception))

    def test_schnellmodi(self):
        mons = self._wandle([LAPTOP, DELL, LG])
        def an(modus):
            rs = B.regeln(B.modus_profil(modus, mons), mons)
            return [(r["output"], "aus" if r.get("disabled") else r.get("mirror", "an")) for r in rs]
        self.assertEqual(an("erweitern"), [("eDP-1", "an"), ("DP-3", "an"), ("HDMI-A-2", "an")])
        self.assertEqual(an("spiegeln"), [("eDP-1", "an"), ("DP-3", "eDP-1"), ("HDMI-A-2", "eDP-1")])
        self.assertEqual(an("extern"), [("eDP-1", "aus"), ("DP-3", "an"), ("HDMI-A-2", "an")])
        self.assertEqual(an("intern"), [("eDP-1", "an"), ("DP-3", "aus"), ("HDMI-A-2", "aus")])
        for modus in B.MODI:     # nur Laptop: kein Modus ergibt Sinn, nie alles aus
            with self.assertRaises(ValueError):
                B.modus_profil(modus, self._wandle([LAPTOP]))
        self.assertEqual([B.naechster_modus(m) for m in ("", "schreibtisch", *B.MODI)],
                         ["spiegeln", "spiegeln", "spiegeln", "extern", "intern", "erweitern"])

    def test_deckel_zu(self):
        mons = self._wandle([LAPTOP, DELL])
        rs = B.regeln(B.automatisch(mons), mons)
        self.assertEqual([r.get("disabled", False) for r in B.deckel_anwenden(rs, mons)], [True, False])
        # nur gespiegelt oder nur Laptop: eingebauter bleibt an (sonst schwarz)
        sp = B.regeln(B.modus_profil("spiegeln", mons), mons)
        self.assertEqual(B.deckel_anwenden(sp, mons), sp)
        allein = self._wandle([LAPTOP])
        rs = B.regeln(B.automatisch(allein), allein)
        self.assertEqual(B.deckel_anwenden(rs, allein), rs)

    def test_modusnamen_als_profil_verboten(self):
        self.datei.write_text('[[profil]]\nname = "spiegeln"\nmonitore = [ { bildschirm = "intern" } ]\n')
        with self.assertRaises(B.Fehler):
            B.lade_profile(self.datei)

    def test_aktiv_lua_hat_waechter(self):
        lua = B.lua_datei("x", [{"output": "eDP-1", "mode": "preferred", "position": "0x0", "scale": 1}])
        self.assertIn('local alle = { "eDP-1" }', lua)
        self.assertIn("if not bekannt[m.name] then return end", lua)


class Cli(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name)
        fake = self.home / "fakebin"
        fake.mkdir()
        (fake / "hyprctl").write_text(HYPRCTL)
        (fake / "hyprctl").chmod(0o755)
        (fake / "notify-send").write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$HOME/notify.log"\n')
        (fake / "notify-send").chmod(0o755)
        self.lid = self.home / "lid/LID0"
        self.lid.mkdir(parents=True)
        (self.lid / "state").write_text("state:      open\n")
        # Profil-Datei wie mit stow: Link ins „Repo“
        self.repo = self.home / "repo/hypr/.config/hypr/bildschirme.toml"
        self.repo.parent.mkdir(parents=True)
        self.repo.write_text(PROFILE)
        (self.home / ".config/hypr").mkdir(parents=True)
        (self.home / ".config/hypr/bildschirme.toml").symlink_to(self.repo)
        self.env = {"HOME": str(self.home), "PATH": f"{fake}:{os.environ['PATH']}", "LANG": "C.UTF-8",
                    "BILDSCHIRM_LID": str(self.lid.parent)}
        self.setze(LAPTOP, DELL)

    def setze(self, *mons):
        (self.home / "monitore.json").write_text(json.dumps(list(mons)))

    def run_(self, *args):
        return subprocess.run([str(TOOL), *args], capture_output=True, text=True, env=self.env, timeout=30)

    def evals(self):
        log = self.home / "hyprctl.log"
        return [z for z in log.read_text().splitlines() if z.startswith("eval ")] if log.exists() else []

    def test_auto_wendet_an_und_merkt(self):
        r = self.run_("auto")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Profil schreibtisch angewendet (1 von 2", r.stdout)
        self.assertEqual(len(self.evals()), 1)
        self.assertIn('output = "eDP-1"', self.evals()[0])
        state = self.home / ".local/state/bildschirm"
        self.assertEqual(json.loads((state / "aktiv.json").read_text())["profil"], "schreibtisch")
        self.assertIn("disabled = true", (state / "aktiv.lua").read_text())
        z = json.loads(self.run_("status", "--json").stdout)
        self.assertEqual((z["aktiv"], z["auto"], z["passend"]), ("schreibtisch", "schreibtisch", ["schreibtisch"]))
        # Hyprland hat umsortiert (DELL jetzt links vom Laptop, Laptop aus): Profil gilt weiter als aktiv
        self.setze(dict(LAPTOP, disabled=True, x=1920), dict(DELL, x=0))
        self.assertEqual(json.loads(self.run_("status", "--json").stdout)["aktiv"], "schreibtisch")
        self.setze(LAPTOP, DELL)
        # Dock ab: aktives Profil gilt nicht mehr für diese Monitore
        self.setze(LAPTOP)
        z = json.loads(self.run_("status", "--json").stdout)
        self.assertEqual((z["aktiv"], z["auto"]), ("", "unterwegs"))

    def test_probe_aendert_nichts(self):
        r = self.run_("auto", "--probe")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("hl.monitor(", r.stdout)
        self.assertEqual(self.evals(), [])
        self.assertFalse((self.home / ".local/state/bildschirm").exists())

    def test_anwenden_von_hand(self):
        self.assertEqual(self.run_("anwenden", "beamer").returncode, 1)           # LG fehlt
        self.assertEqual(self.run_("anwenden", "gibtsnicht").returncode, 2)
        r = self.run_("anwenden", "automatisch")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads((self.home / ".local/state/bildschirm/aktiv.json").read_text())["quelle"], "hand")

    def test_hyprland_lehnt_ab(self):
        (self.home / "eval-fehler").write_text("unknown key disabled")
        r = self.run_("auto")
        self.assertEqual(r.returncode, 1)
        self.assertIn("unknown key disabled", r.stderr)
        self.assertFalse((self.home / ".local/state/bildschirm/aktiv.lua").exists())

    def test_ohne_hyprland(self):
        env = dict(self.env, PATH="/usr/bin:/bin")
        r = subprocess.run([str(TOOL), "auto"], capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(r.returncode, 1)
        self.assertIn("nicht erreichbar", r.stderr)

    def test_merken_schreibt_ins_repo_und_ersetzt(self):
        self.setze(LAPTOP, dict(DELL, x=0), dict(LG, x=1920, scale=1.5, transform=1))
        self.assertEqual(self.run_("merken", "unterwegs").returncode, 2)          # gibt es schon
        r = self.run_("merken", "buero")
        self.assertEqual(r.returncode, 0, r.stderr)
        link = self.home / ".config/hypr/bildschirme.toml"
        self.assertTrue(link.is_symlink())
        text = self.repo.read_text()
        self.assertTrue(text.startswith("# Kopfkommentar bleibt"))
        self.assertIn('{ bildschirm = "LG Electronics LG HDR 4K", modus = "3840x2160@60", position = "1920x0", '
                      'skalierung = 1.5, drehung = 1 }', text)
        # gemerktes Profil passt (steht hinter „schreibtisch“, das auch passt – erstes gewinnt)
        z = json.loads(self.run_("status", "--json").stdout)
        self.assertEqual(z["passend"], ["schreibtisch", "buero"])
        # ersetzen: Block weg, Kommentar des folgenden Profils bleibt, Datei gültig
        self.setze(LAPTOP)
        r = self.run_("merken", "schreibtisch", "--ersetzen")
        self.assertEqual(r.returncode, 0, r.stderr)
        text = self.repo.read_text()
        self.assertIn("# Schreibtisch", text)
        self.assertEqual(text.count('name = "schreibtisch"'), 1)
        self.assertNotIn("DELL U2419H", text.split('name = "beamer"')[0])
        profile = [p["name"] for p in B.lade_profile(self.repo)]
        self.assertEqual(profile, ["unterwegs", "beamer", "buero", "schreibtisch"])

    def aktiv(self):
        return json.loads((self.home / ".local/state/bildschirm/aktiv.json").read_text())

    def test_modus_weiter_schaltet_durch(self):
        self.assertEqual(self.run_("auto").returncode, 0)
        gesehen = []
        for _ in range(5):
            r = self.run_("modus", "weiter")
            self.assertEqual(r.returncode, 0, r.stderr)
            gesehen.append(self.aktiv()["profil"])
        self.assertEqual(gesehen, ["spiegeln", "extern", "intern", "erweitern", "spiegeln"])
        self.assertEqual(self.aktiv()["quelle"], "modus")
        self.assertIn("Spiegeln", (self.home / "notify.log").read_text())
        self.assertIn('mirror = "eDP-1"', self.evals()[-1])

    def test_modus_ohne_externe(self):
        self.setze(LAPTOP)
        r = self.run_("modus", "extern")
        self.assertEqual(r.returncode, 1)
        self.assertIn("kein externer Monitor", r.stderr)
        self.assertEqual(self.evals(), [])

    def test_deckel(self):
        self.datei_ohne_schreibtisch()
        r = self.run_("deckel", "zu")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('output = "eDP-1", mode = "preferred", position = "0x0", scale = 1, disabled = true',
                      self.evals()[-1])
        self.assertTrue(self.aktiv()["deckel_zu"])
        # Hotplug bei geschlossenem Deckel: auto liest /proc
        (self.lid / "state").write_text("state:      closed\n")
        self.assertEqual(self.run_("auto").returncode, 0)
        self.assertIn("disabled = true", self.evals()[-1])
        r = self.run_("deckel", "auf")
        self.assertNotIn("disabled", self.evals()[-1])
        # gewählter Schnellmodus bleibt beim Deckel-Öffnen
        self.run_("modus", "spiegeln")
        n = len(self.evals())
        self.assertEqual(self.run_("deckel", "auf").returncode, 0)
        self.assertEqual(len(self.evals()), n)

    def datei_ohne_schreibtisch(self):
        # „schreibtisch“ schaltet den Laptop schon selbst ab – für den Deckel-Test nur automatisch
        self.repo.write_text(PROFILE.replace('name = "schreibtisch"', 'name = "anderswo"').replace(
            'bildschirm = "DELL U2419H"', 'bildschirm = "GIBTS NICHT"'))

    def test_beispielausgabe_der_oberflaeche_passt(self):
        """tests/qs_ausgaben.toml [bildschirm] muss dieselben Felder haben wie die echte Ausgabe."""
        import tomllib
        probe = json.loads(tomllib.loads((_env.ROOT / "tests/qs_ausgaben.toml").read_text())["bildschirm"]["ausgabe"])
        echt = json.loads(self.run_("status", "--json").stdout)
        self.assertEqual(sorted(probe), sorted(echt))
        self.assertEqual(sorted(probe["monitore"][0]), sorted(echt["monitore"][0]))
        self.assertEqual(sorted(probe["profile"][0]), sorted(echt["profile"][0]))

    def test_aufruf_falsch(self):
        for args in (["--gibts"], ["auto", "--json"], ["anwenden"], ["merken", "A B"], ["quatsch"],
                     ["modus", "kino"], ["deckel", "halb"], ["modus"], ["deckel", "zu", "--probe"]):
            with self.subTest(args=args):
                self.assertEqual(self.run_(*args).returncode, 2)


@unittest.skipUnless(HC.LUA, "kein Lua-Interpreter (luajit/lua5.1/lua)")
class HyprlandAnbindung(unittest.TestCase):
    """Was `bildschirm` an Hyprland gibt, läuft im Prüfstand (tests/hl_sim.lua) – Monitore dort: eDP-1, DP-3, DP-4."""

    def setUp(self):
        self.env = dict(HC.hw_env())
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.env["XDG_STATE_HOME"] = d.name
        # hw.lua liest das Hardware-Profil aus dem State-Ordner von hw_env
        src = Path(HC.hw_env()["XDG_STATE_HOME"]) / "hwprofil"
        (Path(d.name) / "hwprofil").symlink_to(src)
        self.aktiv = Path(d.name) / "bildschirm/aktiv.lua"
        self.aktiv.parent.mkdir()

    def monitore(self, out):
        return [(e["output"], e.get("position"), e.get("disabled", False)) for e in out if e["t"] == "monitor"]

    def test_eval_ausdruck_laeuft(self):
        rs = [{"output": "eDP-1", "mode": "preferred", "position": "0x0", "scale": 1, "disabled": True},
              {"output": "DP-3", "mode": "1920x1080@60", "position": "0x0", "scale": 1.25, "transform": 1},
              {"output": "DP-4", "mode": "preferred", "position": "auto-right", "scale": 1, "mirror": "DP-3"}]
        out = HC.sim("--dispatch", B.lua_eval(rs), env=self.env)
        self.assertEqual(HC.errors(out), [])
        self.assertEqual(len(self.monitore(out)), 3)

    def test_aktives_profil_gilt_nach_neuladen(self):
        rs = [{"output": "eDP-1", "mode": "preferred", "position": "0x0", "scale": 1, "disabled": True},
              {"output": "DP-3", "mode": "1920x1080@60", "position": "0x0", "scale": 1}]
        self.aktiv.write_text(B.lua_datei("schreibtisch", rs))
        out = HC.load(HC.HYPR, "hyprland.lua", 1, env=self.env)
        self.assertEqual(HC.errors(out), [])
        mons = self.monitore(out)
        # Profil kommt nach den Grundregeln (später gewinnt)
        self.assertEqual(mons[-2:], [("eDP-1", "0x0", True), ("DP-3", "0x0", False)])
        self.assertTrue(any(e["t"] == "exec" and e["cmd"].startswith("~/.local/bin/bildschirm auto") for e in out))

    def test_profil_gilt_nicht_fuer_andere_monitore(self):
        rs = [{"output": "eDP-1", "mode": "preferred", "position": "0x0", "scale": 1},
              {"output": "DP-3", "mode": "1920x1080@60", "position": "1920x0", "scale": 1}]
        self.aktiv.write_text(B.lua_datei("schreibtisch", rs))
        for n in (0, 2):     # Dock ab bzw. weiterer Monitor dazu
            with self.subTest(externe=n):
                out = HC.load(HC.HYPR, "hyprland.lua", n, env=self.env)
                self.assertEqual(HC.errors(out), [])
                self.assertNotIn(("DP-3", "1920x0", False), self.monitore(out))

    def test_kaputte_aktiv_lua_bricht_config_nicht(self):
        self.aktiv.write_text("hl.monitor({ output = ")
        out = HC.load(HC.HYPR, "hyprland.lua", 1, env=self.env)
        self.assertEqual(HC.errors(out), [])
        self.assertTrue(any(e["t"] == "exec" and "notify-send" in e["cmd"] for e in out))


class Dotdoctor(unittest.TestCase):
    """Abschnitt „Bildschirme“ in dotdoctor (bildschirm_findings ist rein, ohne Hyprland)."""

    def setUp(self):
        from test_dotdoctor import dotdoctor
        self.dd = dotdoctor

    def z(self, aktiv="schreibtisch", auto="schreibtisch", quelle="auto", intern_aus=False, n=2, deckel_zu=False):
        mons = [{"name": "eDP-1", "intern": True, "aus": intern_aus}] + \
               [{"name": f"DP-{i}", "intern": False, "aus": False} for i in range(3, 2 + n)]
        return {"monitore": mons, "aktiv": aktiv, "auto": auto, "quelle": quelle, "deckel_zu": deckel_zu}

    def zustaende(self, *a, **kw):
        return [(st, msg) for st, msg, _ in self.dd.bildschirm_findings(*a, **kw)]

    def test_alles_gut(self):
        out = self.zustaende(self.z(), "", ["2026-12-15 08:00:00 ✓ schreibtisch (auto): eDP-1, DP-3"], "offen")
        self.assertEqual(out, [("ok", "Profil schreibtisch – 2 von 2 Monitoren an")])
        self.assertEqual(self.zustaende(self.z(aktiv="", n=1), "", [], "offen")[0][0], "ok")   # nur Laptop

    def test_befunde_mit_aktion(self):
        faelle = [
            ((self.z(aktiv=""), "", [], "offen"), "warn", "bildschirm-auto"),
            ((self.z(aktiv="alt"), "", [], "offen"), "warn", "bildschirm-auto"),
            ((self.z(intern_aus=True, deckel_zu=True), "", [], "offen"), "warn", "bildschirm-deckel"),
            ((self.z(), "x.toml: Fehler", [], "offen"), "fail", None),
            ((None, "", ["… ✓ a (auto): eDP-1", "… ✗ b (auto): error: unknown key"], ""), "fail", None),
        ]
        for args, state, aktion in faelle:
            with self.subTest(args=args):
                st, msg, detail = self.dd.bildschirm_findings(*args)[0]
                self.assertEqual(st, state)
                self.assertEqual(self.dd.aktion_fuer("Bildschirme", msg, detail), aktion)
        # Deckel zu und Laptop aus ist gewollt; von Hand gewählter Modus auch
        self.assertEqual(self.zustaende(self.z(intern_aus=True, deckel_zu=True), "", [], "zu")[0][0], "ok")
        self.assertEqual(self.zustaende(self.z(aktiv="extern", quelle="modus", intern_aus=True), "", [], "offen")[0][0],
                         "ok")
        # später wieder erfolgreich: alter Fehler zählt nicht mehr
        self.assertEqual(self.zustaende(None, "", ["… ✗ b (auto): x", "… ✓ a (auto): eDP-1"], "")[0][0], "ok")


class Beispieldatei(unittest.TestCase):
    def test_repo_profile_gueltig(self):
        profile = B.lade_profile(_env.ROOT / "hypr/.config/hypr/bildschirme.toml")
        self.assertIn("unterwegs", [p["name"] for p in profile])

    def test_hilfe_nennt_alle_unterbefehle(self):
        hilfe = textwrap.dedent(B.__doc__)
        for cmd in ("status", "profile", "auto", "anwenden", "merken"):
            self.assertIn(f"bildschirm {cmd}", hilfe)


if __name__ == "__main__":
    unittest.main()
