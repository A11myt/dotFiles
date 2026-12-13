"""abnahme: Katalog prüfen, Kriterien bewerten, geführter Lauf mit Antworten, Veraltet-Erkennung per git, Bericht."""
import importlib.machinery
import importlib.util
import os
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

import _env

_loader = importlib.machinery.SourceFileLoader("abnahme", str(_env.ROOT / "bin/.local/bin/abnahme"))
_spec = importlib.util.spec_from_loader("abnahme", _loader)
ab = importlib.util.module_from_spec(_spec)
_loader.exec_module(ab)

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": "/dev/null"}


def antworten(*a):
    it = iter(a)

    def ask(_prompt):
        try:
            return next(it)
        except StopIteration:
            raise EOFError
    return ask


class Repo(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.repo = Path(d.name)
        self.env = {**os.environ, **GIT_ENV}
        self.git("init", "-q", "-b", "main")
        (self.repo / "install.sh").write_text("echo hallo\n")
        (self.repo / "system").mkdir()
        (self.repo / "system/a.conf").write_text("a\n")
        self.commit("start")
        self.out = []
        self.stand = {}

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, env=self.env, capture_output=True)

    def commit(self, msg):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", msg)

    def lauf(self, katalog, *ans, args=(), **kw):
        return ab.lauf(katalog, self.stand, self.repo, list(args), ask=antworten(*ans), echo=self.out.append,
                       save=lambda s: None, **kw)


class Katalog(unittest.TestCase):
    def test_echter_katalog_gueltig(self):
        with open(ab.KATALOG, "rb") as fh:
            data = tomllib.load(fh)
        self.assertEqual(ab.katalog_fehler(data, _env.ROOT), [])

    def test_fehler_werden_gefunden(self):
        data = {"pruefung": [
            {"id": "a", "name": "A", "bereich": "X", "befehl": "true"},
            {"id": "a", "name": "B", "bereich": "X"},                                   # doppelt, ohne befehl/frage
            {"id": "C!", "name": "C", "bereich": "X", "frage": "?", "erwartet": ["x"]},  # Kriterien ohne Befehl
            {"id": "d", "name": "D", "bereich": "X", "befehl": "true", "exit": True, "farbe": 1},
            {"id": "e", "name": "E", "bereich": "X", "befehl": "true", "verboten": ["("], "dateien": ["fehlt.txt"]},
            {"id": "f", "bereich": "X", "befehl": "true", "interaktiv": True, "erwartet": ["x"]},
        ]}
        f = "\n".join(ab.katalog_fehler(data, _env.ROOT))
        for teil in ("id doppelt", "braucht 'befehl' oder 'frage'", "nur aus a-z", "Kriterien ohne 'befehl'",
                     "'exit' hat den falschen Typ", "unbekanntes Feld 'farbe'", "verboten '('",
                     "fehlt.txt gibt es im Repo nicht", "Feld 'name' fehlt", "'interaktiv'"):
            self.assertIn(teil, f)
        self.assertEqual(ab.katalog_fehler({}), ["keine [[pruefung]]-Einträge"])


class Bewerten(unittest.TestCase):
    def test_kriterien(self):
        p = {"befehl": "x", "erwartet": [r"keine Konflikte", r"^✓ fertig$"], "verboten": [r"Konflikt:"],
             "max_sekunden": 6}
        self.assertEqual(ab.bewerte(p, 0, "keine Konflikte\n✓ fertig", 1.0), [])
        g = ab.bewerte(p, 1, "  Konflikt: ~/.zshrc\n✓ fertig", 7.5)
        self.assertEqual(len(g), 4)
        self.assertIn("Exit-Code 1, erwartet 0", g)
        self.assertIn("steht in der Ausgabe: Konflikt: ~/.zshrc", g)
        self.assertIn("dauerte 7.5 s, erlaubt 6 s", g)
        self.assertEqual(ab.bewerte({"befehl": "x", "exit": 1}, 1, "", 0), [])


class Lauf(Repo):
    KAT = [
        {"id": "auto", "name": "Automatisch", "bereich": "Install", "befehl": "echo keine Konflikte",
         "erwartet": ["keine Konflikte"], "dateien": ["install.sh"]},
        {"id": "kaputt", "name": "Kaputt", "bereich": "Install", "befehl": "echo Konflikt: x; exit 3",
         "verboten": ["Konflikt:"], "todo": "abc123"},
        {"id": "frage", "name": "Mit Frage", "bereich": "Desktop", "befehl": "echo sieh hin", "frage": "Passt es?",
         "todo": "def456"},
        {"id": "nurfrage", "name": "Nur Frage", "bereich": "Desktop", "frage": "Klappt das Mausrad?"},
        {"id": "update", "name": "Update", "bereich": "System", "befehl": "touch gelaufen", "aendert": True},
    ]

    def test_ganzer_lauf(self):
        rc = self.lauf(self.KAT,
                       "",                  # auto: ausführen (Enter = Standard)
                       "a", "",             # kaputt: ausführen, keine Notiz
                       "a", "j",            # frage: ausführen, ja
                       "n", "Rad tot",      # nurfrage: nein + Notiz
                       "a", "n")            # update: ausführen, aber Änderung nicht bestätigen
        self.assertEqual(rc, 1)
        st = {k: v["status"] for k, v in self.stand.items()}
        self.assertEqual(st, {"auto": "ok", "kaputt": "fehler", "frage": "ok", "nurfrage": "fehler",
                              "update": "uebersprungen"})
        self.assertIn("Exit-Code 3, erwartet 0", self.stand["kaputt"]["notiz"])
        self.assertEqual(self.stand["nurfrage"]["notiz"], "Rad tot")
        self.assertEqual(self.stand["auto"]["ausgabe"], ["keine Konflikte"])
        self.assertFalse((self.repo / "gelaufen").exists())
        self.assertTrue(self.stand["auto"]["rev"])

        # zweiter Lauf: nur Offenes/Fehlgeschlagenes, Änderung diesmal bestätigt
        self.out.clear()
        self.lauf(self.KAT, "ü", "j", "a", "j")
        self.assertEqual(self.stand["kaputt"]["status"], "uebersprungen")
        self.assertEqual(self.stand["nurfrage"]["status"], "ok")
        self.assertTrue((self.repo / "gelaufen").exists())
        self.assertTrue(any(o.startswith("3 Prüfung(en)") for o in self.out))

    def test_beenden_behaelt_stand(self):
        self.lauf(self.KAT, "", "b")
        self.assertEqual(list(self.stand), ["auto"])
        self.assertIn("Beendet.", self.out)

    def test_ja_nur_automatische(self):
        self.lauf(self.KAT, ja=True)
        self.assertEqual(set(self.stand), {"auto", "kaputt"})
        self.assertFalse((self.repo / "gelaufen").exists())

    def test_auswahl_nach_bereich_und_unbekannt(self):
        self.lauf(self.KAT, "a", "j", "j", args=["desktop"])
        self.assertEqual(set(self.stand), {"frage", "nurfrage"})
        with self.assertRaises(SystemExit):
            self.lauf(self.KAT, args=["gibtsnicht"])

    def test_veraltet_nach_aenderung(self):
        self.lauf(self.KAT, "", ja=False, args=["auto"])
        zeile = lambda: ab.uebersicht(self.KAT, self.stand, self.repo)[0]   # noqa: E731
        self.assertEqual(zeile()["status"], "ok")
        (self.repo / "system/a.conf").write_text("b\n")      # betrifft die Prüfung nicht
        self.commit("system")
        self.assertEqual(zeile()["status"], "ok")
        (self.repo / "install.sh").write_text("echo neu\n")  # uncommittet reicht schon
        self.assertEqual(zeile()["status"], "veraltet")
        self.assertIn("install.sh", zeile()["grund"])
        self.commit("install")
        self.assertEqual(zeile()["status"], "veraltet")
        # erneuter Lauf nimmt veraltete mit und macht sie wieder grün
        self.lauf(self.KAT, "", args=["auto"])
        self.assertEqual(zeile()["status"], "ok")
        # Prüfung im Katalog geändert → veraltet
        kat = [dict(self.KAT[0], erwartet=["anders"])]
        self.assertEqual(ab.uebersicht(kat, self.stand, self.repo)[0]["grund"], "Prüfung im Katalog geändert")
        # unbekannter Stand (z. B. anderer Klon) → nicht veraltet
        self.stand["auto"]["rev"] = "0" * 40
        self.assertEqual(zeile()["status"], "ok")


class Kurz(unittest.TestCase):
    def test_kurz(self):
        z = [{"id": f"v{i}", "status": "veraltet"} for i in range(5)] + [{"id": "f", "status": "fehler"},
                                                                         {"id": "o", "status": "offen"}]
        self.assertEqual(ab.kurz(z, True),
                         "Abnahme: 5 wieder offen (v0, v1, v2, v3, …); 1 fehlgeschlagen (f) → abnahme lauf")
        self.assertEqual(ab.kurz(z, False), "")
        self.assertEqual(ab.kurz([{"id": "o", "status": "offen"}], True), "")


class Bericht(Repo):
    def test_bericht(self):
        kat = Lauf.KAT
        self.stand = {"auto": {"status": "ok", "zeit": 0, "rev": "", "fingerabdruck": ab.fingerabdruck(kat[0])},
                      "kaputt": {"status": "fehler", "zeit": 0, "notiz": "a|b", "ausgabe": ["Konflikt: x"]},
                      "frage": {"status": "ok", "zeit": 0, "fingerabdruck": ab.fingerabdruck(kat[2])}}
        md = ab.bericht(kat, self.stand, self.repo, mit_ausgabe=True, host="thinkpad", jetzt=0)
        self.assertIn("## Abnahme auf thinkpad", md)
        self.assertIn("| ✗ | Kaputt (`kaputt`) | Install | a\\|b |", md)
        self.assertIn("| ○ | Update (`update`) | System |  |", md)
        self.assertIn("TODO-ERLEDIGT: def456", md)
        self.assertNotIn("TODO-ERLEDIGT: abc123", md)
        self.assertIn("Konflikt: x", md)
        self.assertNotIn("Konflikt: x", ab.bericht(kat, self.stand, self.repo, host="h", jetzt=0))


if __name__ == "__main__":
    unittest.main()
