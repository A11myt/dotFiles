"""Doku-Abgleich (tests/doku_abgleich.py): Aufrufe eigener Befehle in Doku, Units, Abnahme-Katalog und Skripten passen
zu deren --help – und der Abgleich findet falsche Aufrufe tatsächlich."""
import unittest

import _env
import doku_abgleich as D

HILFE = """beispiel – Test.

  beispiel                  alles
  beispiel lauf [--ja]      laufen
  beispiel --nur <a>        nur a
"""


class AbgleichTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v = {"beispiel": D.Vertrag("beispiel", HILFE)}
        cls.m = D.muster(cls.v)

    def finde(self, stellen, text):
        out = []
        for _, stueck, modus in stellen(text):
            stueck = D.PFAD.sub("", stueck)
            treffer = [self.m.match(stueck)] if modus == "anfang" else self.m.finditer(stueck)
            for t in filter(None, treffer):
                out += self.v["beispiel"].pruefe([w.rstrip(",:;.)") for w in t.group(2).split()], modus != "optionen")
        return out

    def test_markdown(self):
        self.assertEqual(self.finde(D.stellen_markdown, "Mit `beispiel lauf --ja` und `beispiel --nur x`."), [])
        self.assertEqual(self.finde(D.stellen_markdown, "`beispiel lauff`"), ["beispiel hat keinen Unterbefehl „lauff“"])
        self.assertEqual(self.finde(D.stellen_markdown, "```\nbeispiel --nein   # Kommentar --egal\n```"),
                         ["beispiel kennt --nein nicht"])
        self.assertEqual(self.finde(D.stellen_markdown, "beispiel --nein ohne Backticks ist Prosa"), [])

    def test_units_und_bash(self):
        self.assertEqual(self.finde(D.stellen_units, "ExecStart=%h/.local/bin/beispiel --falsch"),
                         ["beispiel kennt --falsch nicht"])
        self.assertEqual(self.finde(D.stellen_bash, "x=1; beispiel lauf || beispiel kaputt"),
                         ["beispiel hat keinen Unterbefehl „kaputt“"])
        # Kommentare und Wörter mitten im Befehl (Listen, Argumente) zählen nicht
        self.assertEqual(self.finde(D.stellen_bash, "# beispiel kaputt\nPKGS=(a beispiel kaputt)\necho beispiel kaputt"), [])

    def test_zeichenketten(self):
        # Meldungstext: nur Optionen prüfen; Befehlsliste: auch das erste Wort
        self.assertEqual(self.finde(D.stellen_zeichenketten, 'msg = "beispiel antwortet nicht"'), [])
        self.assertEqual(self.finde(D.stellen_zeichenketten, 'msg = "→ beispiel --kaputt"'), ["beispiel kennt --kaputt nicht"])
        self.assertEqual(self.finde(D.stellen_zeichenketten, 'cmd = ["beispiel", "kaputt"]'),
                         ["beispiel hat keinen Unterbefehl „kaputt“"])

    def test_repo(self):
        self.assertEqual(D.ROOT, _env.ROOT)

    def test_zweite_ebene(self):
        v = D.Vertrag("zwei", """zwei – Test.

  zwei erneuern ssh [--probe]     Schlüssel wechseln
  zwei auto on|off                an/aus
  zwei setze <id> ok|fehler       frei an zweiter Stelle
  zwei zeige <id|karte>           Platzhalter mit Beispielwort
""")
        self.assertEqual(v.pruefe(["erneuern", "ssh", "--probe"]), [])
        self.assertEqual(v.pruefe(["erneuern", "gpg"]), ["zwei erneuern kennt „gpg“ nicht"])
        self.assertEqual(v.pruefe(["auto", "an"]), ["zwei auto kennt „an“ nicht"])
        self.assertEqual(v.pruefe(["auto", "off"]), [])
        self.assertEqual(v.pruefe(["setze", "abc", "ok"]), [])
        self.assertEqual(v.pruefe(["zeige", "restic"]), [])
        self.assertEqual(v.pruefe(["erneuern"]), [])                       # zweites Wort fehlt: kein Befund
        self.assertEqual(v.pruefe(["erneuern", "gpg"], erstes_wort=False), [])   # Meldungstext: nur Optionen

    def test_werte_nach_optionen(self):
        self.assertEqual(self.v["beispiel"].pruefe(["--nur", "irgendwas"]), [])

    def test_repo_passt_zur_hilfe(self):
        self.assertEqual(D.abweichungen(), [], "Doku/Aufrufe weichen von --help ab (python3 tests/doku_abgleich.py)")

    def test_links(self):
        self.assertEqual(D.kaputte_links(), [])


if __name__ == "__main__":
    unittest.main()
