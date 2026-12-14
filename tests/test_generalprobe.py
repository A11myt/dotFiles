"""Generalprobe Neuaufbau: frisches $HOME → bootstrap.sh → install.sh → Backup anbinden und zurückholen → grün.

Anders als test_bootstrap.py (Attrappen für install.sh, backup und dotdoctor) laufen hier die echten Skripte aus
einer Kopie des Arbeitsstands: bootstrap.sh klont sie mit echtem git, install.sh verlinkt mit stow (echtes GNU stow,
falls installiert, sonst die Attrappe), backup spricht mit der restic-Attrappe, dotdoctor zeigt den Abschnitt
„Neuaufbau“. Nur pacman/sudo (Grundpakete) und secret-tool/restic sind Attrappen; Pakete und /etc bleiben außen vor
(--nur-links), dafür gibt es test_install.py.

Die Wahrheit „altes Backup“: ein Stand des ThinkPads mit dem alten $HOME /home/jason – Fotos, Kalender/Postfächer
und eine .zshrc, die den Dotfiles gehört und deshalb nicht zurückkommen darf.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import _env

FAKES = _env.ROOT / "tests/fakes"
STOW = os.environ.get("STOW") or shutil.which("stow")
OLD_HOME = "/home/jason"
PASSWORT = "geheim"


class Generalprobe(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        base = Path(d.name)
        self.home = base / "home"
        self.home.mkdir()
        self.dir = self.home / "Workspace/Github/dotfiles"
        self.secrets = base / "schluesselbund"
        self.answers = base / "antworten"

        # „GitHub“: Arbeitsstand (auch Uncommittetes) als frisches Repo
        self.github = base / "github"
        files = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=_env.ROOT,
                               capture_output=True, text=True, check=True).stdout.split("\0")
        for f in filter(None, files):
            src = _env.ROOT / f
            if src.is_file():
                (self.github / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, self.github / f)
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
        for cmd in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "stand"]):
            subprocess.run([*git, *cmd], cwd=self.github, check=True, capture_output=True)
        self.script = base / "bootstrap.sh"          # außerhalb jedes Klons, wie bei curl | bash
        shutil.copy2(_env.ROOT / "bootstrap.sh", self.script)

        # Attrappen: pacman/sudo, restic, secret-tool, systemctl, notify-send – stow echt, sonst Attrappe
        self.bin = base / "bin"
        self.bin.mkdir()
        for f in [*(FAKES / "bootstrap").iterdir(),
                  *(FAKES / n for n in ("restic", "secret-tool", "systemctl", "notify-send"))]:
            (self.bin / f.name).symlink_to(f)
        (self.bin / "stow").symlink_to(STOW if STOW and os.access(STOW, os.X_OK) else FAKES / "install/stow")

        # altes Backup
        self.restic = base / "restic"
        latest = self.restic / "latest" / OLD_HOME.lstrip("/")
        for rel, text in {"Pictures/urlaub/foto.jpg": "JPEG", "Documents/steuer.pdf": "PDF",
                          ".local/share/quickshell/calendars.json": json.dumps([{"name": "Privat", "url": "x"}]),
                          ".local/share/quickshell/mail.json": json.dumps([{"name": "Mail", "host": "imap.example.org",
                                                                            "user": "ich@example.org"}]),
                          ".zshrc": "# alte, nicht verlinkte zshrc\n"}.items():
            (latest / rel).parent.mkdir(parents=True, exist_ok=True)
            (latest / rel).write_text(text)
        (self.restic / "paths").write_text(OLD_HOME + "\n")

        self.env = {"HOME": str(self.home), "USER": "jason", "LANG": "C.UTF-8", "GIT_CONFIG_GLOBAL": "/dev/null",
                    "PATH": f"{self.bin}:{os.environ['PATH']}", "DOTFILES_URL": str(self.github),
                    "BOOTSTRAP_TTY": str(self.answers), "FAKE_SECRET_DIR": str(self.secrets),
                    "FAKE_RESTIC_PASSWORD": PASSWORT, "TZ": os.environ.get("TZ", "Europe/Berlin")}
        for k in ("XDG_STATE_HOME", "XDG_CONFIG_HOME", "WAYLAND_DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE"):
            self.env.pop(k, None)

    def call(self, *cmd: str, antworten: str = "", **env: str) -> subprocess.CompletedProcess:
        self.answers.write_text(antworten)
        r = subprocess.run(list(cmd), env={**self.env, **env}, capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=300)
        return r

    def bootstrap(self, *args: str, **kw) -> subprocess.CompletedProcess:
        return self.call("bash", str(self.script), *args, **kw)

    def tool(self, name: str, *args: str, **kw) -> subprocess.CompletedProcess:
        """Programm über den Link in ~/.local/bin – so, wie es nach dem Neuaufbau aufgerufen wird."""
        return self.call(str(self.home / ".local/bin" / name), *args, **kw)

    def test_vom_frischen_home_bis_alles_gruen(self):
        # 1. Konsole nach archinstall: alles bis „installieren“, dann Hinweis auf Neustart
        r = self.bootstrap("--ja", "--nur-links")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("sudo reboot", r.stdout)
        for rel in (".zshrc", ".local/bin/backup", ".local/bin/dotdoctor", ".config/backup/restore.list"):
            self.assertTrue((self.home / rel).resolve().is_relative_to(self.dir.resolve()), rel)
        r = self.bootstrap("status")
        self.assertRegex(r.stdout, r"daten +offen")
        self.assertIn("Schlüsselbund „login“ fehlt", r.stdout)

        # 2. Nach dem Login: restic-Ziel, Passwort, „ja“ (per --ja) → Daten zurück
        # --ohne-nvim: nvimpflege restore holte sonst mit dem echten nvim alle Plugins und Mason (test_nvimpflege.py)
        r = self.bootstrap("--ja", "--nur-links", "--ohne-nvim", antworten=f"{self.restic}\n{PASSWORT}\n",
                           WAYLAND_DISPLAY="wayland-1")
        self.assertIn("Neovim übersprungen (--ohne-nvim)", r.stdout)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Angebunden", r.stdout)
        self.assertEqual((self.home / "Pictures/urlaub/foto.jpg").read_text(), "JPEG")
        self.assertEqual((self.home / "Documents/steuer.pdf").read_text(), "PDF")
        mail = self.home / ".local/share/quickshell/mail.json"
        self.assertEqual(mail.stat().st_mode & 0o077, 0, "privat: nur für mich lesbar")
        self.assertTrue((self.home / ".zshrc").is_symlink(), "Dotfiles-Link darf nicht überschrieben werden")
        self.assertEqual((self.secrets / "backup_restic-password").read_text(), PASSWORT)
        self.assertIn("Neuaufbau", r.stdout)

        # 3. Was jetzt noch offen ist, sagt status – genau die Handgriffe, die fehlen
        r = self.tool("dotdoctor", "--neuaufbau")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        offen = [line for line in r.stdout.splitlines() if "⚠" in line]
        self.assertEqual(len(offen), 4, r.stdout)
        for text in ("Schlüsselbund", "Wallpaper", "backup run", "backup verify"):
            self.assertIn(text, r.stdout)
        self.assertIn("Daten zurückgeholt: 4 Dateien", r.stdout)       # ohne .zshrc: gehört den Dotfiles
        self.assertIn("1 Kalender, 1 Postfächer", r.stdout)

        # 4. Handgriffe erledigen: anmelden (Schlüsselbund) – erst dann fällt das fehlende Mail-Passwort auf
        (self.home / ".local/share/keyrings").mkdir(parents=True)
        (self.home / ".local/share/keyrings/login.keyring").write_text("")
        r = self.tool("dotdoctor", "--neuaufbau")
        self.assertIn("1 Postfächer ohne Passwort", r.stdout)
        self.assertIn("ich@example.org", r.stdout)
        # Mail-Passwort (SUPER+I), Wallpaper (SUPER+W), eigenes Backup
        (self.secrets / "service_qs-mail_account_ich@example.org").write_text("pw")
        (self.home / ".cache/wallpaper-picker").mkdir(parents=True)
        (self.home / ".cache/wallpaper-picker/current").write_text("")
        for cmd in ("run", "verify"):
            r = self.tool("backup", cmd)
            self.assertEqual(r.returncode, 0, f"backup {cmd}: " + r.stdout + r.stderr)

        # 5. grün: einmal „abgeschlossen“, danach schweigt der Abschnitt
        r = self.tool("dotdoctor", "--neuaufbau")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Neuaufbau abgeschlossen", r.stdout)
        self.assertNotIn("⚠", r.stdout)
        r = self.bootstrap("status")
        self.assertIn("Neuaufbau abgeschlossen am", r.stdout)
        self.assertNotRegex(r.stdout, r"offen")
        r = self.tool("dotdoctor", "--neuaufbau")
        self.assertEqual(r.stdout.strip(), "Kein Neuaufbau offen.")


if __name__ == "__main__":
    unittest.main()
