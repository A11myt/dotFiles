"""install.sh mit echtem GNU stow statt der Attrappe (übersprungen, wenn kein stow installiert ist).

test_install.py prüft install.sh gegen eine stow-Attrappe. Die eigene Konfliktsuche in install.sh (find_conflicts)
ahmt stow aber nur nach – hier wird sie gegen das echte stow gehalten:
  - Szenarien in einem Wegwerf-$HOME: Meldet install.sh einen Konflikt genau dann, wenn `stow --simulate` scheitert?
  - Wiederholbarkeit: zweiter Lauf mit echtem stow ändert in $HOME nichts.

Auf Arch und in CI (apt: stow) läuft das automatisch mit; anderes stow über STOW=/pfad/zu/stow.
"""
import os
import shutil
import subprocess
import unittest

from test_install import InstallBase

STOW = os.environ.get("STOW") or shutil.which("stow")
PERL_TOOLS = ["perl", "ln", "readlink", "ls"]


@unittest.skipUnless(STOW and os.access(STOW, os.X_OK), "echtes stow nicht installiert")
class RealStowTest(InstallBase):
    def setUp(self):
        super().setUp()
        (self.bin / "stow").unlink()
        (self.bin / "stow").symlink_to(STOW)
        for t in PERL_TOOLS:
            if (w := shutil.which(t)) and not (self.bin / t).exists():
                (self.bin / t).symlink_to(w)

    def stow_simulate(self) -> subprocess.CompletedProcess:
        """Echtes stow im Probelauf mit genau den Paketen aus install.sh."""
        pkgs = subprocess.run(["bash", "-c", "source <(grep '^STOW_PKGS=' install.sh); echo \"${STOW_PKGS[@]}\""],
                              cwd=self.repo, capture_output=True, text=True, check=True).stdout.split()
        return subprocess.run([STOW, "--simulate", f"--target={self.home}", *pkgs], cwd=self.repo, env=self.env,
                              capture_output=True, text=True, timeout=60)

    def assert_agrees(self, expect_conflict: bool) -> None:
        """install.sh -n und stow --simulate kommen zum selben Ergebnis (und zum erwarteten)."""
        out = self.ok("-n")
        ours = "keine Konflikte" not in out
        st = self.stow_simulate()
        theirs = st.returncode != 0
        self.assertEqual(ours, expect_conflict, "install.sh: " + out)
        self.assertEqual(theirs, expect_conflict, "stow: " + st.stderr)

    # ── Wiederholbarkeit ──────────────────────────────────────────
    def test_echtes_stow_zweimal(self):
        out = self.ok()
        self.assertIn("keine Konflikte", out)
        for rel in (".zshrc", ".local/bin/dotdoctor", ".config/alacritty/alacritty.toml"):
            self.assert_linked(rel)
        before = self.tree()
        self.ok()
        self.assertEqual(self.tree(), before)
        self.assert_agrees(False)

    def test_frisches_home_sammelordner_bleiben_echt(self):
        # stow faltet sonst ~/.local als Ganzes ins Repo (Paket bin) – Programme schrieben dann ins Repo
        self.ok()
        for d in (".config", ".local", ".local/share", ".local/state"):
            self.assertFalse((self.home / d).is_symlink(), d)
            self.assertTrue((self.home / d).is_dir(), d)
        self.assertTrue((self.home / ".local/bin").is_symlink())

    def test_gefalteter_ordner_wird_gemeldet(self):
        (self.home / ".local").symlink_to(os.path.relpath(self.repo / "bin/.local", self.home))
        out = self.ok()
        self.assertIn("⚠ ~/.local ist ein Link ins Repo", out)

    # ── Konfliktsuche == stow ─────────────────────────────────────
    def test_leeres_home(self):
        self.assert_agrees(False)

    def test_fremde_datei(self):
        (self.home / ".zshrc").write_text("alt")
        self.assert_agrees(True)

    def test_fremder_ordner_link(self):
        (self.home / "woanders").mkdir()
        (self.home / ".config").mkdir()
        (self.home / ".config/alacritty").symlink_to(self.home / "woanders")
        self.assert_agrees(True)

    def test_datei_statt_ordner(self):
        (self.home / ".local").write_text("kein Ordner")
        self.assert_agrees(True)

    def test_eigene_dateien_in_echtem_ordner(self):
        (self.home / ".config/fremd").mkdir(parents=True)
        (self.home / ".config/fremd/x.conf").write_text("x")
        (self.home / ".config/alacritty").mkdir()
        (self.home / ".config/alacritty/eigenes.toml").write_text("x")
        self.assert_agrees(False)

    def test_ordner_statt_datei(self):
        (self.home / ".zshrc").mkdir()
        self.assert_agrees(True)

    def test_toter_link_ins_repo(self):
        """Nach git pull/Umbenennen: alter Link zeigt ins Repo, Ziel gibt es nicht mehr – stow ersetzt ihn."""
        (self.home / ".zshrc").symlink_to(self.rel(self.repo / "zsh/.zshrc-alt", self.home))
        self.assert_agrees(False)
        self.ok()
        self.assert_linked(".zshrc")

    def test_absoluter_link_ins_repo(self):
        """stow kennt nur relative Links – ein absoluter gehört ihm nicht, auch wenn das Ziel stimmt."""
        (self.home / ".zshrc").symlink_to(self.repo / "zsh/.zshrc")
        self.assert_agrees(True)

    def test_link_in_anderes_paket(self):
        """Link ins Repo, aber auf eine Datei eines anderen Pakets: für stow ein Konflikt."""
        (self.home / ".zshrc").symlink_to(self.rel(self.repo / "tmux/.config/tmux/tmux.conf", self.home))
        self.assert_agrees(True)

    def test_gefalteter_ordner_wird_aufgefaltet(self):
        """~/.config/systemd/user als gefalteter Link auf ein Paket; weitere Pakete teilen den Ordner."""
        unit_dir = self.home / ".config/systemd"
        unit_dir.mkdir(parents=True)
        (unit_dir / "user").symlink_to(self.rel(self.repo / "matugen/.config/systemd/user", unit_dir))
        self.assert_agrees(False)
        self.ok()
        self.assertFalse((unit_dir / "user").is_symlink())
        self.assertTrue((unit_dir / "user/backup.timer").is_file())

    @staticmethod
    def rel(path, start) -> str:
        return os.path.relpath(path, start)

    def test_konflikte_wegsichern(self):
        (self.home / ".zshrc").write_text("alt")
        (self.home / ".local").write_text("kein Ordner")
        self.ok("--move-conflicts")
        self.assert_linked(".zshrc")
        self.assert_linked(".local/bin/dotdoctor")
        self.assert_agrees(False)


if __name__ == "__main__":
    unittest.main()
