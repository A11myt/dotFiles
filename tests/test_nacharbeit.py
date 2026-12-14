"""nacharbeit: einmalige Nacharbeiten nach Updates – Format der Skripte, Stand, Lauf mit Gegenprobe,
und die echten Nacharbeiten aus nacharbeiten/ in einem Wegwerf-$HOME (nötig → ausführen → nicht mehr nötig)."""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import _env

SCRIPT = _env.ROOT / "bin/.local/bin/nacharbeit"
ECHT = _env.ROOT / "nacharbeiten"

KOPF = "#!/usr/bin/env bash\n# titel: {titel}\n# pr: 7\n# Beschreibung von {titel}.\n#\n# noetig: Hinweis\n"
# Nacharbeit, die eine Marker-Datei in $HOME anlegt: nötig, solange sie fehlt
MARKER = KOPF + """set -euo pipefail
case ${{1-}} in
    noetig) [[ -e $HOME/{datei} ]] && exit 1; echo "{datei} fehlt" ;;
    ausfuehren) touch "$HOME/{datei}"; echo angelegt ;;
esac
"""
KAPUTT = KOPF + """case ${{1-}} in
    noetig) echo nötig ;;
    ausfuehren) echo "ging schief" >&2; exit 4 ;;
esac
"""
WIRKUNGSLOS = KOPF + """case ${{1-}} in
    noetig) echo immer ;;
    ausfuehren) echo "tut nichts" ;;
esac
"""
HAND = KOPF + """case ${{1-}} in
    noetig) echo nötig ;;
    ausfuehren) echo "Anleitung: mach X"; exit 3 ;;
esac
"""
SUDO = KOPF.replace("# pr: 7\n", "# pr: 7\n# sudo: ja\n") + """case ${{1-}} in
    noetig) [[ -e $HOME/sudo-erledigt ]] && exit 1; echo nötig ;;
    ausfuehren) touch "$HOME/sudo-erledigt" ;;
esac
"""


def lade_modul():
    loader = importlib.machinery.SourceFileLoader("nacharbeit_mod", str(SCRIPT))
    spec = importlib.util.spec_from_loader("nacharbeit_mod", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class NacharbeitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "home"
        self.repo = self.tmp / "repo"
        self.home.mkdir()
        (self.repo / "nacharbeiten").mkdir(parents=True)
        self.env = {**os.environ, "HOME": str(self.home), "DOTFILES_REPO": str(self.repo)}
        self.env.pop("XDG_STATE_HOME", None)

    def skript(self, name, vorlage, **kw):
        p = self.repo / "nacharbeiten" / name
        p.write_text(vorlage.format(titel=name, **kw))
        p.chmod(0o755)
        return p

    def run_(self, *args):
        return subprocess.run([str(SCRIPT), *args], env=self.env, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=60)

    def stand(self):
        p = self.home / ".local/state/nacharbeit/stand.json"
        return json.loads(p.read_text()) if p.exists() else {}

    def test_liste_offen_und_nicht_noetig(self):
        self.skript("0001-eins.sh", MARKER, datei="eins")
        self.skript("0002-zwei.sh", MARKER, datei="zwei")
        (self.home / "zwei").touch()
        r = self.run_("liste", "--json")
        self.assertEqual(r.returncode, 10, r.stderr)
        daten = json.loads(r.stdout)
        self.assertEqual([n["status"] for n in daten["nacharbeiten"]], ["offen", "nicht-noetig"])
        self.assertEqual(daten["nacharbeiten"][0]["details"], ["eins fehlt"])
        self.assertEqual(self.stand(), {}, "liste merkt sich nichts")
        self.assertIn("1 offen", self.run_("kurz").stdout)

    def test_lauf_ja_fuehrt_aus_und_merkt(self):
        self.skript("0001-eins.sh", MARKER, datei="eins")
        r = self.run_("lauf", "--ja")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((self.home / "eins").exists())
        self.assertEqual(self.stand()["0001-eins"]["status"], "erledigt")
        # erledigt wird nie wieder geprüft – auch wenn die Bedingung wieder zuträfe
        (self.home / "eins").unlink()
        r = self.run_()
        self.assertEqual(r.returncode, 0)
        self.assertIn("erledigt", r.stdout)
        self.assertEqual(self.run_("kurz").stdout, "")

    def test_probe_aendert_nichts(self):
        self.skript("0001-eins.sh", MARKER, datei="eins")
        r = self.run_("lauf", "--probe")
        self.assertEqual(r.returncode, 10)
        self.assertIn("Probelauf", r.stdout)
        self.assertFalse((self.home / "eins").exists())
        self.assertEqual(self.stand(), {})

    def test_ohne_terminal_und_ohne_ja_wird_nicht_gefragt_sondern_ausgefuehrt(self):
        # dotupdate/Timer laufen ohne Terminal: dort zählt wie --ja (kein Hängen an input())
        self.skript("0001-eins.sh", MARKER, datei="eins")
        self.assertEqual(self.run_("lauf").returncode, 0)
        self.assertTrue((self.home / "eins").exists())

    def test_nicht_noetig_wird_gemerkt(self):
        self.skript("0001-eins.sh", MARKER, datei="eins")
        (self.home / "eins").touch()
        self.assertEqual(self.run_("lauf", "--ja").returncode, 0)
        self.assertEqual(self.stand()["0001-eins"]["status"], "nicht-noetig")

    def test_fehlschlag_und_wirkungslos(self):
        self.skript("0001-kaputt.sh", KAPUTT)
        self.skript("0002-wirkungslos.sh", WIRKUNGSLOS)
        r = self.run_("lauf", "--ja")
        self.assertEqual(r.returncode, 1)
        st = self.stand()
        self.assertEqual(st["0001-kaputt"]["status"], "fehler")
        self.assertIn("ging schief", st["0001-kaputt"]["ausgabe"])
        self.assertEqual(st["0002-wirkungslos"]["status"], "fehler")
        self.assertIn("weiter nötig", st["0002-wirkungslos"]["notiz"])
        self.assertEqual(self.run_().returncode, 1)
        self.assertIn("fehlgeschlagen", self.run_("kurz").stdout)

    def test_von_hand_und_setze(self):
        self.skript("0001-hand.sh", HAND)
        r = self.run_("lauf", "--ja")
        self.assertEqual(r.returncode, 10)
        self.assertIn("Anleitung: mach X", r.stdout)
        self.assertEqual(self.stand()["0001-hand"]["status"], "von-hand")
        self.assertEqual(self.run_("setze", "1", "erledigt").returncode, 0)
        self.assertEqual(self.run_().returncode, 0)
        self.assertEqual(self.run_("setze", "hand", "offen").returncode, 0)
        self.assertNotIn("0001-hand", self.stand())

    def test_sudo_nicht_mit_ja(self):
        self.skript("0001-root.sh", SUDO)
        r = self.run_("lauf", "--ja")
        self.assertEqual(r.returncode, 10)
        self.assertIn("braucht sudo", r.stdout)
        self.assertFalse((self.home / "sudo-erledigt").exists())
        # ausdrücklich gewählt (ohne --ja, ohne Terminal) läuft sie
        self.assertEqual(self.run_("lauf", "0001").returncode, 0)
        self.assertTrue((self.home / "sudo-erledigt").exists())

    def test_auswahl_und_fehler_im_aufruf(self):
        self.skript("0001-eins.sh", MARKER, datei="eins")
        self.assertEqual(self.run_("lauf", "--ja", "0002").returncode, 2)
        self.assertEqual(self.run_("zeige", "gibts-nicht").returncode, 2)
        self.assertEqual(self.run_("setze", "1", "vielleicht").returncode, 2)
        self.assertEqual(self.run_("lauf", "--alle").returncode, 2)
        r = self.run_("zeige", "eins")
        self.assertIn("Beschreibung von 0001-eins.sh", r.stdout)
        self.assertIn("nötig", r.stdout)

    def test_neu_legt_gueltige_vorlage_an(self):
        self.skript("0003-alt.sh", MARKER, datei="x")
        r = self.run_("neu", "alte-links")
        self.assertEqual(r.returncode, 0, r.stderr)
        neu = self.repo / "nacharbeiten/0004-alte-links.sh"
        self.assertTrue(neu.exists())
        self.assertEqual(lade_modul().skript_fehler(self.repo / "nacharbeiten"), [])
        subprocess.run(["bash", "-n", str(neu)], check=True)
        self.assertEqual(self.run_("neu", "Falsch Name").returncode, 2)
        # die Vorlage ist „nicht nötig“, bis jemand noetig ausfüllt
        self.assertEqual(json.loads(self.run_("liste", "--json").stdout)["nacharbeiten"][1]["status"], "nicht-noetig")

    def test_formfehler_werden_erkannt(self):
        self.skript("0001-eins.sh", MARKER, datei="x")
        self.skript("0001-doppelt.sh", MARKER, datei="y")
        (self.repo / "nacharbeiten/0002-ohne-titel.sh").write_text("#!/usr/bin/env bash\necho\n")
        (self.repo / "nacharbeiten/falsch.sh").write_text("#!/usr/bin/env bash\n")
        fehler = "\n".join(lade_modul().skript_fehler(self.repo / "nacharbeiten"))
        for teil in ("Nummer 0001 doppelt", "'# titel:' fehlt", "nicht ausführbar", "falsch.sh: Name", "'noetig)' fehlt"):
            self.assertIn(teil, fehler)


class EchteNacharbeitenTest(unittest.TestCase):
    """Die Nacharbeiten im Repo: gültiges Format, in einem frischen $HOME nicht nötig, und wo sie etwas finden,
    erledigt ein Lauf es so, dass die Gegenprobe „nicht nötig“ meldet."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.env = {**os.environ, "HOME": str(self.home), "DOTFILES_REPO": str(_env.ROOT)}
        self.env.pop("XDG_STATE_HOME", None)

    def nacharbeit(self, name, was):
        return subprocess.run(["bash", str(ECHT / name), was], env=self.env, capture_output=True, text=True,
                              timeout=60)

    def test_format(self):
        self.assertEqual(lade_modul().skript_fehler(ECHT), [])

    def test_frisches_home_braucht_nichts(self):
        r = subprocess.run([str(SCRIPT), "liste", "--json"], env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual({n["status"] for n in json.loads(r.stdout)["nacharbeiten"]}, {"nicht-noetig"})

    def test_absolute_links_werden_relativ(self):
        ziel = _env.ROOT / "zsh/.zshrc"
        (self.home / ".config").mkdir()
        (self.home / ".zshrc").symlink_to(ziel)
        (self.home / ".config/hypr").symlink_to(_env.ROOT / "hypr/.config/hypr")
        (self.home / "fremd").symlink_to("/etc/hostname")
        self.assertEqual(self.nacharbeit("0001-absolute-links.sh", "noetig").returncode, 0)
        r = self.nacharbeit("0001-absolute-links.sh", "ausfuehren")
        self.assertEqual(r.returncode, 0, r.stderr)
        for link, ziel_ in ((".zshrc", ziel), (".config/hypr", _env.ROOT / "hypr/.config/hypr")):
            self.assertFalse(os.readlink(self.home / link).startswith("/"), link)
            self.assertEqual((self.home / link).resolve(), ziel_.resolve())
        self.assertEqual(os.readlink(self.home / "fremd"), "/etc/hostname")
        self.assertEqual(self.nacharbeit("0001-absolute-links.sh", "noetig").returncode, 1)

    def test_local_link_nur_mit_anleitung(self):
        (self.home / ".local").symlink_to(_env.ROOT / "bin/.local")
        r = self.nacharbeit("0002-local-link.sh", "noetig")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("$HOME/.local →", r.stdout)
        r = self.nacharbeit("0002-local-link.sh", "ausfuehren")
        self.assertEqual(r.returncode, 3)
        self.assertIn("nacharbeit setze 0002 erledigt", r.stdout)
        self.assertTrue((self.home / ".local").is_symlink(), "ändert nichts")


if __name__ == "__main__":
    unittest.main()
