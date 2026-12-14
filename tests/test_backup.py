"""bin/backup gegen restic-/secret-tool-/notify-send-Attrappen (tests/fakes/) in einem Wegwerf-$HOME."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import _env

BACKUP = _env.ROOT / "bin/.local/bin/backup"
FAKES = _env.ROOT / "tests/fakes"


class BackupTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name) / "home"
        self.repo = Path(d.name) / "repo"
        (self.home / ".config/scripts").mkdir(parents=True)
        (self.home / ".config/backup").mkdir(parents=True)
        (self.home / ".config/scripts/log.sh").symlink_to(_env.ROOT / "scripts/.config/scripts/log.sh")
        (self.home / ".config/backup/excludes").write_text("")
        (self.repo / "latest").mkdir(parents=True)
        self.config(f'RESTIC_REPOSITORY="{self.repo}"\nSECRET_VARS=()\n')
        self.env = {"HOME": str(self.home), "PATH": f"{FAKES}:{os.environ['PATH']}", "FAKE_SECRET": "pw",
                    "TZ": os.environ.get("TZ", "Europe/Berlin")}

    def config(self, text: str) -> None:
        (self.home / ".config/backup/config").write_text(text)

    def file(self, rel: str, content: str, in_backup: bool = True, changed: bool = False) -> Path:
        """Datei in ~ anlegen und (optional) in den letzten Stand der Attrappe übernehmen."""
        p = self.home / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        os.utime(p, (1_700_000_000, 1_700_000_000))
        if in_backup:
            snap = self.repo / "latest" / str(p).lstrip("/")
            snap.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, snap)
        if changed:   # nach dem Backup bearbeitet → anderer Inhalt, neuere mtime
            p.write_text(content + " neu")
        return p

    def run_backup(self, *args: str, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run([str(BACKUP), *args], env={**self.env, **env}, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=60)

    def verify_state(self) -> dict:
        return json.loads((self.home / ".local/state/backup/last-verify").read_text())

    def calls(self) -> list[str]:
        return (self.repo / "calls.log").read_text().splitlines()

    def notifications(self) -> str:
        p = self.home / "notify.log"
        return p.read_text() if p.exists() else ""


class Verify(BackupTest):
    def test_ok_vergleicht_unveraenderte_dateien(self):
        self.file("docs/a.txt", "alpha")
        self.file("docs/b.txt", "beta")
        self.file("docs/c.txt", "gamma", changed=True)
        r = self.run_backup("verify")
        self.assertEqual(r.returncode, 0, r.stderr)
        st = self.verify_state()
        self.assertTrue(st["ok"])
        self.assertEqual((st["files"], st["compared"]), (3, 2))   # c.txt wurde nach dem Backup geändert
        self.assertEqual(st["subset"], "1%")
        self.assertIn("check --read-data-subset=1% --retry-lock 10m --quiet", self.calls())
        self.assertEqual(self.notifications(), "")

    def test_stichprobe_und_subset_aus_config(self):
        self.config(f'RESTIC_REPOSITORY="{self.repo}"\nVERIFY_DATA_SUBSET=5%\nVERIFY_SAMPLES=2\n')
        for i in range(6):
            self.file(f"f{i}.txt", f"inhalt {i}")
        r = self.run_backup("verify")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.verify_state()["files"], 2)
        self.assertEqual(sum(c.startswith("restore latest") for c in self.calls()), 2)
        self.assertTrue(any(c.startswith("check --read-data-subset=5%") for c in self.calls()))

    def test_leere_und_grosse_dateien_nicht_in_stichprobe(self):
        self.file("leer.txt", "")
        self.file("gross.bin", "x" * (20 << 20 | 1))
        self.file("klein.txt", "k")
        r = self.run_backup("verify")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.verify_state()["files"], 1)
        restores = [c for c in self.calls() if c.startswith("restore")]
        self.assertEqual(len(restores), 1)
        self.assertIn("klein.txt", restores[0])

    def test_musterzeichen_nicht_in_stichprobe(self):
        self.file("a[1].txt", "x")
        self.file("stern*.txt", "y")
        self.file("normal.txt", "z")
        r = self.run_backup("verify")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.verify_state()["files"], 1)

    def test_dateinamen_mit_leerzeichen(self):
        self.file("Mein Ordner/eine Datei.txt", "x")
        r = self.run_backup("verify")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.verify_state()["compared"], 1)

    def test_verfaelschter_inhalt_faellt_auf(self):
        self.file("docs/a.txt", "alpha")
        r = self.run_backup("verify", FAKE_RESTIC_CORRUPT="1")
        self.assertEqual(r.returncode, 1)
        st = self.verify_state()
        self.assertFalse(st["ok"])
        self.assertIn("Inhalt weicht vom Original ab", st["msg"])
        self.assertIn("Backup fehlgeschlagen", self.notifications())

    def test_check_fehler(self):
        self.file("a.txt", "a")
        r = self.run_backup("verify", FAKE_RESTIC_FAIL="check")
        self.assertEqual(r.returncode, 1)
        st = self.verify_state()
        self.assertFalse(st["ok"])
        self.assertIn("restic check", st["msg"])
        self.assertIn("simulierter Fehler", st["msg"])
        self.assertFalse(any(c.startswith("restore") for c in self.calls()))

    def test_restore_fehler(self):
        self.file("a.txt", "a")
        r = self.run_backup("verify", FAKE_RESTIC_FAIL="restore")
        self.assertEqual(r.returncode, 1)
        self.assertIn("Wiederherstellen fehlgeschlagen", self.verify_state()["msg"])

    def test_leerer_stand(self):
        r = self.run_backup("verify")
        self.assertEqual(r.returncode, 1)
        self.assertIn("keine Dateien", self.verify_state()["msg"])

    def test_ohne_passwort(self):
        r = self.run_backup("verify", FAKE_SECRET="")
        self.assertEqual(r.returncode, 1)
        self.assertIn("Kein restic-Passwort", r.stderr)
        self.assertFalse((self.home / ".local/state/backup/last-verify").exists())

    def test_nicht_eingerichtet(self):
        (self.home / ".config/backup/config").unlink()
        r = self.run_backup("verify")
        self.assertEqual(r.returncode, 0)
        self.assertIn("noch nicht eingerichtet", r.stdout)
        self.assertFalse((self.home / ".local/state/backup/last-verify").exists())

    def test_temp_ordner_wird_aufgeraeumt(self):
        self.file("a.txt", "a")
        tmp = self.home / "tmp"
        tmp.mkdir()
        self.run_backup("verify", TMPDIR=str(tmp))
        self.assertEqual(list(tmp.iterdir()), [])


class Run(BackupTest):
    def test_erfolg_setzt_stempel_und_duennt_woechentlich_aus(self):
        r = self.run_backup("run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.home / ".local/state/backup/last-success").exists())
        self.assertEqual(sum(c.startswith("forget") for c in self.calls()), 1)
        self.run_backup("run")
        self.assertEqual(sum(c.startswith("forget") for c in self.calls()), 1)   # erst wieder nach 7 Tagen

    def test_fehler_meldet_und_setzt_keinen_stempel(self):
        r = self.run_backup("run", FAKE_RESTIC_FAIL="backup")
        self.assertEqual(r.returncode, 1)
        self.assertFalse((self.home / ".local/state/backup/last-success").exists())
        self.assertIn("Backup fehlgeschlagen", self.notifications())

    def test_unbekannter_befehl(self):
        r = self.run_backup("quatsch")
        self.assertEqual(r.returncode, 2)
        self.assertIn("unbekannter Befehl: quatsch", r.stderr)
        self.assertIn("backup --help", r.stderr)

    def test_hilfe(self):
        r = self.run_backup("--help")
        self.assertEqual(r.returncode, 0)
        self.assertIn("backup verify", r.stdout)


class Init(BackupTest):
    def test_vorhandenes_repository_bekommt_kein_neues_passwort(self):
        secrets = self.home / "secrets"
        r = self.run_backup("init", FAKE_SECRET="", FAKE_SECRET_DIR=str(secrets))
        self.assertEqual(r.returncode, 1)
        self.assertIn("backup anbinden", r.stderr)
        self.assertFalse(secrets.exists())   # nichts in den Schlüsselbund geschrieben

    def test_neues_repository(self):
        shutil.rmtree(self.repo)
        secrets = self.home / "secrets"
        r = self.run_backup("init", FAKE_SECRET="", FAKE_SECRET_DIR=str(secrets))
        self.assertIn("Backup-Passwort erzeugt", r.stdout)
        self.assertTrue((secrets / "backup_restic-password").exists())


class Anbinden(BackupTest):
    def anbinden(self, pw: str, **env: str) -> subprocess.CompletedProcess:
        self.secrets = self.home / "secrets"
        return subprocess.run([str(BACKUP), "anbinden"], input=pw + "\n", capture_output=True, text=True, timeout=60,
                              env={**self.env, "FAKE_SECRET": "", "FAKE_SECRET_DIR": str(self.secrets),
                                   "FAKE_RESTIC_PASSWORD": "richtig", **env})

    def test_richtiges_passwort_wird_gespeichert(self):
        r = self.anbinden("richtig")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Angebunden", r.stdout)
        self.assertEqual((self.secrets / "backup_restic-password").read_text(), "richtig")
        self.assertIn("snapshots --compact --latest 3", self.calls())

    def test_falsches_passwort_wird_wieder_entfernt(self):
        r = self.anbinden("falsch")
        self.assertEqual(r.returncode, 1)
        self.assertIn("Passwort passt nicht", r.stderr)
        self.assertFalse((self.secrets / "backup_restic-password").exists())

    def test_tippfehler_im_ziel(self):
        self.config(f'RESTIC_REPOSITORY="{self.repo}-gibtsnicht"\n')
        r = self.anbinden("richtig")
        self.assertEqual(r.returncode, 1)
        self.assertIn("kein Repository", r.stderr)

    def test_ohne_config(self):
        (self.home / ".config/backup/config").unlink()
        r = self.anbinden("richtig")
        self.assertEqual(r.returncode, 1)
        self.assertIn("config.example", r.stderr)


class Zurueckholen(BackupTest):
    """Neuer Rechner: altes ~ liegt im Backup (ggf. unter anderem Benutzernamen), neues ~ ist frisch installiert."""

    def setUp(self):
        super().setUp()
        self.old = Path("/home/alt")
        (self.repo / "paths").write_text(f"{self.old}\n")
        self.dotfiles = self.home / "Workspace/dotfiles"
        (self.dotfiles / "zsh").mkdir(parents=True)
        (self.dotfiles / "zsh/.zshrc").write_text("# aus dem Repo\n")
        (self.home / ".zshrc").symlink_to("Workspace/dotfiles/zsh/.zshrc")
        self.liste(".ssh privat\nDokumente\nGibtsNicht\n")

    def liste(self, text: str) -> None:
        (self.home / ".config/backup/restore.list").write_text(text)

    def alt(self, rel: str, content: str = "x", mode: int = 0o644) -> None:
        p = self.repo / "latest" / str(self.old).lstrip("/") / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        p.chmod(mode)

    def run_zurueck(self, *args: str, **env) -> subprocess.CompletedProcess:
        return self.run_backup("zurueckholen", *args, DOTFILES_REPO=str(self.dotfiles), **env)

    def state(self) -> dict:
        return json.loads((self.home / ".local/state/backup/last-restore").read_text())

    def test_holt_liste_unter_altem_home_und_setzt_rechte(self):
        self.alt(".ssh/id_ed25519", "geheim", 0o644)
        self.alt(".ssh/config", "Host *")
        self.alt("Dokumente/Steuer/2026.pdf", "pdf")
        self.alt("Anderes/nicht.txt", "nein")
        r = self.run_zurueck()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.home / ".ssh/id_ed25519").read_text(), "geheim")
        self.assertEqual((self.home / ".ssh/id_ed25519").stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.home / ".ssh").stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.home / "Dokumente/Steuer/2026.pdf").read_text(), "pdf")
        self.assertFalse((self.home / "Anderes").exists())
        self.assertIn("nicht im Backup: ~/GibtsNicht", r.stdout)
        restore = [c for c in self.calls() if c.startswith("restore")]
        self.assertEqual(restore, [f"restore abc12345 --target {restore[0].split()[3]} "
                                   f"--include /home/alt/.ssh --include /home/alt/Dokumente "
                                   f"--include /home/alt/GibtsNicht --quiet"])
        st = self.state()
        self.assertEqual((st["neu"], st["snapshot"], st["missing"]), (3, "abc12345", ["GibtsNicht"]))
        self.assertEqual(list((self.home / ".local/state/backup").glob("zurueckholen.*")), [])

    def test_vorhandenes_bleibt_ausser_mit_ueberschreiben(self):
        self.alt(".ssh/known_hosts", "alt")
        (self.home / ".ssh").mkdir()
        (self.home / ".ssh/known_hosts").write_text("neu")
        r = self.run_zurueck()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.home / ".ssh/known_hosts").read_text(), "neu")
        self.assertIn("1 schon da (bleiben)", r.stdout)
        r = self.run_zurueck("--ueberschreiben")
        self.assertEqual((self.home / ".ssh/known_hosts").read_text(), "alt")
        self.assertIn("1 ersetzt", r.stdout)

    def test_links_ins_dotfiles_repo_werden_nie_angefasst(self):
        self.liste(".zshrc\n.config/zsh\n")
        self.alt(".zshrc", "alte zshrc")
        self.alt(".config/zsh/extra.zsh", "alt")
        (self.home / ".config/zsh").symlink_to(self.dotfiles / "zsh")   # gefalteter stow-Ordner
        r = self.run_zurueck("--ueberschreiben")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.home / ".zshrc").read_text(), "# aus dem Repo\n")
        self.assertFalse((self.dotfiles / "zsh/extra.zsh").exists())   # nicht ins Repo geschrieben
        self.assertIn("gehören den Dotfiles", r.stdout)

    def test_probe_aendert_nichts(self):
        self.alt("Dokumente/a.txt")
        r = self.run_zurueck("--probe")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("1 neu", r.stdout)
        self.assertIn("Probelauf", r.stdout)
        self.assertFalse((self.home / "Dokumente").exists())
        self.assertFalse((self.home / ".local/state/backup/last-restore").exists())

    def test_einzelne_pfade_statt_liste(self):
        self.alt("Musik/lied.mp3")
        self.alt("Dokumente/a.txt")
        r = self.run_zurueck(str(self.home / "Musik"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.home / "Musik/lied.mp3").exists())
        self.assertFalse((self.home / "Dokumente").exists())
        self.assertNotEqual(self.run_zurueck("/etc").returncode, 0)

    def test_pfad_mit_leerzeichen_und_symlink(self):
        self.liste("Mein Ordner\n")
        self.alt("Mein Ordner/a b.txt", "x")
        (self.repo / "latest/home/alt/Mein Ordner/link").symlink_to("a b.txt")
        r = self.run_zurueck()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.home / "Mein Ordner/link").readlink(), Path("a b.txt"))
        self.assertEqual((self.home / "Mein Ordner/link").read_text(), "x")

    def test_gleicher_benutzer_ohne_pfadangabe(self):
        (self.repo / "paths").unlink()   # Stand ohne eindeutigen Pfad → eigenes ~
        self.file("Dokumente/x.txt", "x", in_backup=True)
        (self.home / "Dokumente/x.txt").unlink()
        r = self.run_zurueck()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.home / "Dokumente/x.txt").read_text(), "x")

    def test_restore_fehler(self):
        r = self.run_zurueck(FAKE_RESTIC_FAIL="restore")
        self.assertEqual(r.returncode, 1)
        self.assertIn("restic restore fehlgeschlagen", r.stderr)

    def test_snapshot_und_host(self):
        self.alt("Dokumente/a.txt")
        r = self.run_zurueck("--snapshot", "deadbeef", "--host", "thinkpad")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("snapshots deadbeef --host thinkpad --json", self.calls())


if __name__ == "__main__":
    unittest.main()
