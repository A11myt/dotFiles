"""bootstrap.sh gegen pacman-/sudo-Attrappen (tests/fakes/bootstrap) in einem Wegwerf-$HOME.

Das „GitHub-Repo“ ist ein lokales Git-Repo mit einer install.sh-Attrappe (protokolliert ihre Argumente); geklont wird
mit echtem git. Rückfragen kommen aus einer Datei (BOOTSTRAP_TTY) statt vom Terminal.
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import _env

BOOTSTRAP = _env.ROOT / "bootstrap.sh"
FAKES = _env.ROOT / "tests/fakes/bootstrap"

FAKE_INSTALL = r'''#!/usr/bin/env bash
printf '%s\n' "$*" >> "$HOME/install.log"
if [[ " $* " == *" --dry-run "* ]]; then
    [[ -n ${FAKE_KONFLIKT:-} ]] && printf '   Diese Dateien in ~ stehen den Links im Weg:\n     ~/.zshrc\n'
    echo "Probelauf beendet"
    exit 0
fi
[[ -n ${FAKE_INSTALL_FAIL:-} ]] && exit 1
echo "Fertig"
'''

FAKE_BACKUP = r'''#!/usr/bin/env bash
# backup-Attrappe: protokolliert, liest bei „anbinden“ eine Zeile (Passwort) von stdin
printf '%s\n' "$*" >> "$HOME/backup.log"
[[ ${FAKE_BACKUP_FAIL:-} == "$1" ]] && exit 1
case $1 in
anbinden) read -r pw || true; printf '%s\n' "$pw" >> "$HOME/backup-pw.log" ;;
zurueckholen) [[ $2 == --probe ]] || { mkdir -p "$HOME/.local/state/backup"; echo '{}' > "$HOME/.local/state/backup/last-restore"; } ;;
esac
'''


def sh(*args: str, cwd: Path) -> None:
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


class BootstrapTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        base = Path(d.name)
        self.home = base / "home"
        self.home.mkdir()
        self.src = base / "github"
        (self.src / "bin/.local/bin").mkdir(parents=True)
        (self.src / "install.sh").write_text(FAKE_INSTALL)
        (self.src / "install.sh").chmod(0o755)
        doc = self.src / "bin/.local/bin/dotdoctor"
        doc.write_text('#!/usr/bin/env bash\necho "dotdoctor${1:+ $1}" >> "$HOME/dotdoctor.log"\n'
                       '[[ $1 == --neuaufbau ]] && { echo "Abschnitt Neuaufbau"; exit "${FAKE_OFFEN:-0}"; }\nexit 0\n')
        doc.chmod(0o755)
        (self.src / "bin/.local/bin/backup").write_text(FAKE_BACKUP)
        (self.src / "bin/.local/bin/backup").chmod(0o755)
        sh("git", "init", "-q", "-b", "main", cwd=self.src)
        sh("git", "add", ".", cwd=self.src)
        sh("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init", cwd=self.src)
        # Kopie außerhalb jedes Klons: aus dem echten Repo gestartet würde bootstrap.sh dieses Repo samt echter
        # install.sh nehmen
        self.script = base / "bootstrap.sh"
        shutil.copy2(BOOTSTRAP, self.script)
        self.answers = base / "antworten"
        self.dir = self.home / "Workspace/Github/dotfiles"
        self.env = {"HOME": str(self.home), "PATH": f"{FAKES}:{os.environ['PATH']}", "USER": "jason",
                    "DOTFILES_URL": str(self.src), "BOOTSTRAP_TTY": str(self.answers), "LANG": "C.UTF-8",
                    "GIT_CONFIG_GLOBAL": "/dev/null"}

    def run_bs(self, *args: str, antworten: str | None = None, **env: str) -> subprocess.CompletedProcess:
        if antworten is not None:
            self.answers.write_text(antworten)
        elif self.answers.exists():
            self.answers.unlink()
        return subprocess.run(["bash", str(self.script), *args], env={**self.env, **env}, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=60)

    def sitzung(self, *args: str, antworten: str | None = None, **env: str) -> subprocess.CompletedProcess:
        """Zweiter Aufruf nach Neustart und grafischem Login."""
        return self.run_bs(*args, antworten=antworten, WAYLAND_DISPLAY="wayland-1", **env)

    def config(self, text: str = 'RESTIC_REPOSITORY="sftp:x"\n') -> Path:
        c = self.home / ".config/backup/config"
        c.parent.mkdir(parents=True, exist_ok=True)
        c.write_text(text)
        return c

    def log(self, name: str) -> list[str]:
        p = self.home / f"{name}.log"
        return p.read_text().splitlines() if p.exists() else []

    def erledigt(self) -> list[str]:
        p = self.home / ".local/state/bootstrap/erledigt"
        return [line.split()[0] for line in p.read_text().splitlines()] if p.exists() else []


class Ablauf(BootstrapTest):
    def test_vom_frischen_arch_bis_fertig(self):
        r = self.run_bs("--ja")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((self.dir / ".git").is_dir())
        self.assertEqual(self.log("pacman"), ["-S --needed --noconfirm git base-devel"])
        self.assertIn("-v", self.log("sudo"))
        self.assertEqual(self.log("install"), ["--dry-run --packages --system", "--packages --system"])
        # Konsole, noch kein Login: wartet bei „daten“ auf Neustart
        self.assertEqual(self.erledigt(), ["pruefen", "grundpakete", "repo", "installieren"])
        self.assertIn("sudo reboot", r.stdout)
        self.assertEqual(self.log("backup"), [])
        self.assertEqual(self.log("dotdoctor"), [])
        # nach dem Login: Ziel eingeben, Passwort, „ja“ zum Zurückholen
        r = self.sitzung(antworten="sftp:u1@u1.your-storagebox.de:23/restic\ngeheim\n\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("installieren – schon erledigt", r.stdout)
        self.assertIn('RESTIC_REPOSITORY="sftp:u1@u1.your-storagebox.de:23/restic"',
                      (self.home / ".config/backup/config").read_text())
        self.assertIn("kein SSH-Schlüssel", r.stdout)
        self.assertEqual(self.log("backup"), ["anbinden", "zurueckholen --probe", "zurueckholen"])
        self.assertEqual(self.log("backup-pw"), ["geheim"])
        self.assertEqual(self.log("dotdoctor"), ["dotdoctor", "dotdoctor --neuaufbau"])
        self.assertEqual(self.erledigt()[-2:], ["daten", "abschluss"])
        self.assertIn("Neuaufbau abgeschlossen", r.stdout)

    def test_per_curl_pipe_mit_rueckfrage_aus_dem_terminal(self):
        self.answers.write_text("j\n")
        r = subprocess.run(["bash", "-s"], input=BOOTSTRAP.read_text(), env=self.env, capture_output=True, text=True,
                           timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((self.dir / ".git").is_dir())   # Standardort, nicht der Klon, aus dem der Test läuft
        self.assertEqual(self.log("install")[-1], "--packages --system")

    def test_zweiter_lauf_ueberspringt_erledigtes(self):
        self.run_bs("--ja", "--ohne-daten")
        r = self.run_bs("--ja")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.log("install")), 2)   # nicht noch einmal installiert
        self.assertIn("installieren – schon erledigt", r.stdout)

    def test_fehler_bei_install_macht_beim_naechsten_mal_dort_weiter(self):
        r = self.run_bs("--ja", FAKE_INSTALL_FAIL="1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("install.sh fehlgeschlagen", r.stderr)
        self.assertEqual(self.erledigt(), ["pruefen", "grundpakete", "repo"])
        r = self.run_bs("--ja", "--ohne-daten")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("repo – schon erledigt", r.stdout)
        self.assertEqual(self.erledigt()[-1], "abschluss")

    def test_ab_schritt_wiederholt(self):
        self.run_bs("--ja", "--ohne-daten")
        r = self.run_bs("--ja", "--ohne-daten", "--ab", "installieren")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.log("install")), 4)
        self.assertEqual(self.log("dotdoctor"), ["dotdoctor", "dotdoctor --neuaufbau"] * 2)
        self.assertNotEqual(self.run_bs("--ab", "quatsch").returncode, 0)

    def test_grundpakete_schon_da(self):
        (self.home / "pacman.installed").write_text("git\nbase-devel\n")
        r = self.run_bs("--ja")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.log("pacman"), [])

    def test_nur_links(self):
        r = self.run_bs("--ja", "--nur-links")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.log("install"), ["--dry-run", ""])

    def test_status(self):
        self.run_bs("--ja", FAKE_INSTALL_FAIL="1")
        r = self.run_bs("status")
        self.assertRegex(r.stdout, r"✓.*repo")
        self.assertRegex(r.stdout, r"installieren +offen")
        self.assertIn("Abschnitt Neuaufbau", r.stdout)       # offene Handgriffe kommen von dotdoctor --neuaufbau
        self.assertIn("dotdoctor --programme", self.log("dotdoctor"))   # fehlende Programme
        self.assertIn("dotdoctor --hardware", self.log("dotdoctor"))    # Treiber passend zur Hardware
        self.assertEqual(r.returncode, 0)

    def test_status_vor_dem_ersten_lauf(self):
        r = self.run_bs("status")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout, r"pruefen +offen")
        self.assertEqual(self.log("dotdoctor"), [])

    def test_abschluss_mit_offenen_handgriffen(self):
        r = self.run_bs("--ja", "--ohne-daten", FAKE_OFFEN="1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("bootstrap.sh fertig", r.stdout)

    def test_fertig_merkt_abschluss(self):
        self.run_bs("--ja", "--ohne-daten")
        n = len(self.log("dotdoctor"))
        r = self.run_bs("fertig")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.home / ".local/state/bootstrap/fertig").exists())
        r = self.run_bs("status")
        self.assertIn("Neuaufbau abgeschlossen am", r.stdout)
        self.assertEqual(len(self.log("dotdoctor")), n)   # abgeschlossen: dotdoctor wird nicht mehr gefragt


class Daten(BootstrapTest):
    def setUp(self):
        super().setUp()
        self.run_bs("--ja")   # bis „installieren“

    def test_vorhandene_config_wird_genommen(self):
        self.config()
        r = self.sitzung("--ja")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.log("backup"), ["anbinden", "zurueckholen --probe", "zurueckholen"])

    def test_b2_fragt_zugangsdaten_ab(self):
        r = self.sitzung(antworten="b2:eimer:thinkpad\npw\nn\n", FAKE_OFFEN="1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("SECRET_VARS=(B2_ACCOUNT_ID B2_ACCOUNT_KEY)", (self.home / ".config/backup/config").read_text())
        self.assertEqual(self.log("backup"), ["anbinden", "zurueckholen --probe"])   # „n“ → nicht zurückgeholt
        self.assertIn("bootstrap.sh fertig", r.stdout)   # Daten offen → Hinweis auf den Abschnitt „Neuaufbau“

    def test_leeres_ziel_ueberspringt(self):
        r = self.sitzung(antworten="\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.log("backup"), [])
        self.assertFalse((self.home / ".config/backup/config").exists())
        self.assertEqual(self.erledigt()[-1], "abschluss")

    def test_rclone_ohne_remote(self):
        r = self.sitzung(antworten="rclone:gdrive:restic\n")
        self.assertEqual(r.returncode, 1)
        self.assertIn("rclone config", r.stderr)
        self.assertFalse((self.home / ".config/backup/config").exists())

    def test_anbinden_scheitert_bleibt_offen(self):
        self.config()
        r = self.sitzung("--ja", FAKE_BACKUP_FAIL="anbinden")
        self.assertEqual(r.returncode, 1)
        self.assertIn("anbinden fehlgeschlagen", r.stderr)
        self.assertNotIn("daten", self.erledigt())
        r = self.sitzung("--ja")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("daten", self.erledigt())

    def test_ohne_daten(self):
        r = self.run_bs("--ja", "--ohne-daten")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.erledigt()[-2:], ["daten", "abschluss"])
        self.assertEqual(self.log("backup"), [])
        self.assertTrue((self.home / ".local/state/bootstrap/ohne-daten").exists())   # dotdoctor: Daten kein Punkt


class Rueckfragen(BootstrapTest):
    def test_ohne_terminal_und_ohne_ja_bricht_ab(self):
        r = self.run_bs()
        self.assertEqual(r.returncode, 1)
        self.assertIn("--ja", r.stderr)
        self.assertEqual(self.log("install"), ["--dry-run --packages --system"])

    def test_nein_bricht_vor_dem_installieren_ab(self):
        r = self.run_bs(antworten="n\n")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.log("install"), ["--dry-run --packages --system"])
        self.assertNotIn("installieren", self.erledigt())

    def test_konflikte_wegschieben_nach_rueckfrage(self):
        r = self.run_bs(antworten="j\n", FAKE_KONFLIKT="1")   # eine Zeile je Frage: hier nur die erste
        self.assertEqual(r.returncode, 1)                      # zweite Frage (installieren?) bekommt EOF → nein
        self.assertEqual(len(self.log("install")), 1)
        r = self.run_bs(antworten="\n\n", FAKE_KONFLIKT="1")   # leere Antwort = ja
        self.assertEqual(self.log("install")[-1], "--packages --system --move-conflicts")

    def test_konflikte_nicht_wegschieben(self):
        r = self.run_bs(antworten="n\n", FAKE_KONFLIKT="1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("selbst wegräumen", r.stderr)


class Repo(BootstrapTest):
    def test_vorhandener_klon_wird_aktualisiert(self):
        sh("git", "clone", "-q", str(self.src), str(self.dir), cwd=self.home)
        (self.src / "neu.txt").write_text("x")
        sh("git", "add", ".", cwd=self.src)
        sh("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "neu", cwd=self.src)
        r = self.run_bs("--ja")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.dir / "neu.txt").exists())

    def test_lokale_aenderungen_bleiben(self):
        sh("git", "clone", "-q", str(self.src), str(self.dir), cwd=self.home)
        (self.dir / "lokal.txt").write_text("x")
        r = self.run_bs("--ja")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("lokale Änderungen", r.stdout)

    def test_fremder_ordner_bricht_ab(self):
        self.dir.mkdir(parents=True)
        (self.dir / "irgendwas").write_text("x")
        r = self.run_bs("--ja")
        self.assertEqual(r.returncode, 1)
        self.assertIn("kein Git-Klon", r.stderr)

    def test_eigenes_ziel(self):
        ziel = self.home / "dots"
        r = self.run_bs("--ja", "--dir", str(ziel))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((ziel / "install.sh").exists())

    def test_aus_einem_klon_gestartet_nimmt_diesen_klon(self):
        klon = self.home / "anderswo"
        sh("git", "clone", "-q", str(self.src), str(klon), cwd=self.home)
        shutil.copy2(BOOTSTRAP, klon / "bootstrap.sh")
        r = subprocess.run(["bash", str(klon / "bootstrap.sh"), "--ja"], env=self.env, capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self.dir.exists())
        self.assertIn(f"Repo: {klon}", r.stdout)


class Probe(BootstrapTest):
    def test_probe_aendert_nichts(self):
        r = self.run_bs("--probe")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self.dir.exists())
        self.assertEqual(self.log("pacman"), [])
        self.assertEqual(self.log("sudo"), [])
        self.assertEqual(self.erledigt(), [])
        self.assertIn("[probe] git clone", r.stdout)

    def test_probe_mit_klon_zeigt_install_probelauf(self):
        sh("git", "clone", "-q", str(self.src), str(self.dir), cwd=self.home)
        r = self.run_bs("--probe")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.log("install"), ["--dry-run --packages --system"])


class Voraussetzungen(BootstrapTest):
    def test_ohne_pacman(self):
        bin_ = self.home / "bin"
        bin_.mkdir()
        for t in ("bash", "dirname", "realpath", "grep", "date", "mkdir", "mv"):
            (bin_ / t).symlink_to(shutil.which(t))
        r = self.run_bs("--ja", PATH=str(bin_))
        self.assertEqual(r.returncode, 1)
        self.assertIn("kein Arch", r.stderr)

    def test_sudo_geht_nicht(self):
        r = self.run_bs("--ja", FAKE_SUDO_FAIL="1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("wheel", r.stderr)


if __name__ == "__main__":
    unittest.main()
