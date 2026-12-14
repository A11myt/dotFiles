"""Stand der Datenquellen: scripts/quelle.py (Schreiben aus den Skripten) und bin/quellen (Bewertung, Exit-Code).

Der Stand ist Beiwerk der Widgets: Er darf den letzten Erfolg bei einem Fehler nicht vergessen (sonst sagt
`quellen` nicht, seit wann alte Daten zu sehen sind) und lange ruhende Quellen nicht ewig anmahnen.
"""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _env

_env.setup()
import quelle  # noqa: E402

TOOL = _env.ROOT / "bin/.local/bin/quellen"
_loader = importlib.machinery.SourceFileLoader("quellen", str(TOOL))
_spec = importlib.util.spec_from_loader("quellen", _loader)
quellen = importlib.util.module_from_spec(_spec)
_loader.exec_module(quellen)

T = 1_800_000_000


class QuelleTest(unittest.TestCase):
    def setUp(self):
        self.state = tempfile.mkdtemp()
        p = mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.state})
        p.start()
        os.environ.pop("QS_QUELLEN_DIR", None)          # hier den echten Pfad unter XDG_STATE_HOME prüfen
        self.addCleanup(p.stop)

    def test_fehler_behaelt_letzten_erfolg(self):
        quelle.setze("wetter", "ok", jetzt=T)
        d = quelle.setze("wetter", "fehler", "Open-Meteo nicht erreichbar", aus_cache=True, jetzt=T + 600)
        self.assertEqual((d["letzter_erfolg"], d["zeit"], d["aus_cache"]), (T, T + 600, True))
        self.assertEqual(quelle.lies("wetter"), d)
        self.assertEqual(quelle.setze("wetter", "teilweise", jetzt=T + 900)["letzter_erfolg"], T + 900)

    def test_offline(self):
        net = Path(self.state) / "net"
        net.mkdir()
        kopf = "Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\tMTU\tWindow\tIRTT\n"
        (net / "route").write_text(kopf + "wlan0\t00000000\t0102A8C0\t0003\t0\t0\t600\t00000000\t0\t0\t0\n")
        (net / "ipv6_route").write_text("")
        with mock.patch.dict(os.environ, {"QS_NETZ": ""}):
            self.assertTrue(quelle.online(net))
            (net / "route").write_text(kopf + "wlan0\t0002A8C0\t00000000\t0001\t0\t0\t600\t00FFFFFF\t0\t0\t0\n")
            self.assertFalse(quelle.online(net))                           # nur lokales Netz, kein Gateway
            (net / "ipv6_route").write_text("0" * 32 + " 00 " + "0" * 32 + " 00 " + "0" * 32
                                            + " ffffffff 00000001 00000000 00200200 lo\n")
            self.assertFalse(quelle.online(net))                           # „unreachable“-Route über lo
            (net / "ipv6_route").write_text("0" * 32 + " 00 " + "0" * 32 + " 00 fe80" + "0" * 28
                                            + " 00000400 00000001 00000000 00000003 wlan0\n")
            self.assertTrue(quelle.online(net))
        quelle.setze("wetter", "ok", jetzt=T - 7200)
        with mock.patch.dict(os.environ, {"QS_NETZ": "offline"}):
            d = quelle.setze("wetter", "fehler", "Open-Meteo nicht erreichbar", aus_cache=True, jetzt=T)
            self.assertEqual(quelle.setze("mail", "ok", jetzt=T)["stand"], "ok")
        self.assertEqual((d["stand"], d["letzter_erfolg"]), ("offline", T - 7200))
        q = quellen.bewerte("wetter", d, T)
        self.assertEqual(q["text"], "offline (kein Netz) · letzter Erfolg vor 2 h · zeigt alte Daten")
        self.assertFalse(q["problem"])

    def test_aus_fehlern(self):
        self.assertEqual(quelle.aus_fehlern([("a", None), ("b", None)]), ("ok", ""))
        self.assertEqual(quelle.aus_fehlern([("a", None), ("b", "weg")]), ("teilweise", "1 von 2 gestört – b: weg"))
        self.assertEqual(quelle.aus_fehlern([("a", "x")])[0], "fehler")
        self.assertEqual(quelle.aus_fehlern([]), ("ok", ""))

    def test_ungueltig(self):
        with self.assertRaises(ValueError):
            quelle.setze("../x", "ok")
        with self.assertRaises(ValueError):
            quelle.setze("wetter", "kaputt")

    def test_aus_bash(self):
        skript = _env.ROOT / "quickshell/.config/quickshell/scripts/quelle.py"
        env = {**os.environ, "XDG_STATE_HOME": self.state}
        r = subprocess.run([sys.executable, "-I", str(skript), "setze", "vorhersage", "fehler", "kein", "Netz",
                            "--aus-cache"], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        d = json.loads((Path(self.state) / "quickshell/quellen/vorhersage.json").read_text())
        self.assertEqual((d["stand"], d["meldung"], d["aus_cache"]), ("fehler", "kein Netz", True))
        r = subprocess.run([sys.executable, "-I", str(skript), "setze", "vorhersage"], env=env, capture_output=True)
        self.assertEqual(r.returncode, 2)

    def test_bewertung(self):
        quelle.setze("wetter", "ok", jetzt=T - 60)
        quelle.setze("mail", "ok", jetzt=T - 7200)
        quelle.setze("mail", "fehler", "privat: Anmeldung fehlgeschlagen", jetzt=T - 60)
        quelle.setze("twitch", "fehler", "decapi: URLError", jetzt=T - 3 * 86400)
        quelle.setze("nachrichten", "teilweise", "1 von 3 gestört – heise: nicht erreichbar", jetzt=T)
        q = {x["quelle"]: x for x in quellen.alle(T)}
        self.assertEqual(q["wetter"]["bewertung"], "ok")
        self.assertEqual(q["mail"]["text"], "gestört seit 2 h · privat: Anmeldung fehlgeschlagen")
        self.assertEqual(q["twitch"]["bewertung"], "ruht")       # Widget aus: nicht ewig anmahnen
        self.assertFalse(q["twitch"]["problem"])
        self.assertTrue(q["nachrichten"]["problem"])
        self.assertEqual(q["wallhaven"]["bewertung"], "nie")
        self.assertEqual(set(q), set(quellen.QUELLEN))

    def test_cli(self):
        env = {**os.environ, "XDG_STATE_HOME": self.state}

        def lauf(*args):
            return subprocess.run([str(TOOL), *args], env=env, capture_output=True, text=True)
        self.assertEqual(lauf().returncode, 0)                  # nichts abgerufen → nichts gestört
        quelle.setze("mail", "fehler", "IMAP-Fehler")
        r = lauf("--json")
        self.assertEqual(r.returncode, 1)
        self.assertEqual({x["quelle"]: x["bewertung"] for x in json.loads(r.stdout)["quellen"]}["mail"], "fehler")
        r = lauf("zeige", "mail")
        self.assertEqual(r.returncode, 1)
        self.assertIn("IMAP-Fehler", r.stdout)
        self.assertEqual(lauf("zeige", "gibtsnicht").returncode, 2)

    def test_dotdoctor_abschnitt(self):
        """Nur Störungen ohne Erfolg seit über einer Stunde werden ⚠, sonst eine Zusammenfassung."""
        from test_dotdoctor import dotdoctor
        quelle.setze("wetter", "ok", jetzt=T - 1800)
        quelle.setze("wetter", "fehler", "kurz weg", jetzt=T - 60)            # Aussetzer: Erfolg vor 30 min
        quelle.setze("mail", "fehler", "IMAP-Fehler", aus_cache=False, jetzt=T - 60)   # nie erfolgreich
        quelle.setze("twitch", "fehler", "alt", jetzt=T - 5 * 86400)          # ruht
        f = dotdoctor.quellen_findings(quellen.alle(T), T)
        self.assertEqual([(s, m) for s, m, _ in f], [("warn", "Mail: gestört, noch nie erfolgreich")])
        self.assertIn("quellen zeige mail", f[0][2])
        quelle.setze("mail", "ok", jetzt=T)
        self.assertEqual(dotdoctor.quellen_findings(quellen.alle(T), T),
                         [("ok", "Datenquellen: 1 ok, 1 kurz gestört, 1 ruhen", "")])

    def pruefe(self, name, stand=None, meldung="", rc=0, probe="api.open-meteo.com: erreichbar"):
        aufrufe = []

        def run(cmd, **kw):
            aufrufe.append(cmd)
            if stand:
                quelle.setze(name, stand, meldung)
            return subprocess.CompletedProcess(cmd, rc, "", "")
        with mock.patch("sys.stdout", new_callable=__import__("io").StringIO) as out:
            code = quellen.pruefe(name, run=run, probe=lambda host: probe)
        return code, out.getvalue(), aufrufe

    def test_pruefe(self):
        code, out, aufrufe = self.pruefe("wetter", "ok")
        self.assertEqual(code, 0)
        self.assertEqual(aufrufe[0][0::2], ["bash", "--refresh"])          # ohne Cache
        code, out, _ = self.pruefe("mail", "fehler", "privat: kein Passwort im Schlüsselbund")
        self.assertEqual(code, 1)
        self.assertIn("Ursache: Passwort fehlt im Schlüsselbund", out)
        self.assertNotIn("Netzprobe", out)                                  # Mail hat keinen festen Server
        code, out, _ = self.pruefe("vorhersage", "fehler", "Open-Meteo nicht erreichbar", probe="kein DNS")
        self.assertIn("Ursache: Server nicht erreichbar", out)
        self.assertIn("Netzprobe: kein DNS", out)
        code, out, _ = self.pruefe("twitch", None, rc=1)                    # Skript meldet nichts
        self.assertEqual(code, 1)
        self.assertIn("keinen Stand gemeldet", out)

    def test_pruefe_nutzt_oberflaechen_config(self):
        cfg = Path(self.state) / "cfg/quickshell"
        cfg.mkdir(parents=True)
        (cfg / "config.json").write_text(json.dumps({"feeds": [{"name": "a", "url": "u"}], "twitch": ["x"]}))
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(cfg.parent)}):
            c = quellen.oberflaeche_config()
        self.assertEqual(json.loads(quellen.befehl("nachrichten", Path("/s"), c)[3]), [{"name": "a", "url": "u"}])
        self.assertEqual(quellen.befehl("twitch", Path("/s"), c)[2:], ["/s/twitch.py", '["x"]', "--refresh"])
        for name in quellen.QUELLEN:                                         # jedes Skript gibt es
            self.assertTrue(Path(quellen.befehl(name, quellen.skripte(), {})[1 if name in ("wetter", "vorhersage")
                                                                                 else 2]).is_file(), name)

    def test_jede_quelle_hat_ihr_skript(self):
        """Die Namen in bin/quellen und in den Skripten (setze("<name>" …)) müssen zusammenpassen."""
        scripts = _env.ROOT / "quickshell/.config/quickshell/scripts"
        for name, (_, skript, _) in quellen.QUELLEN.items():
            with self.subTest(quelle=name):
                text = (scripts / skript).read_text()
                self.assertTrue(f'setze("{name}"' in text or f"setze {name} " in text, f"{skript} meldet {name} nicht")


if __name__ == "__main__":
    unittest.main()
