"""dotupdate: holt nur per fast-forward, bricht bei lokalen Änderungen/Konflikten ab, ändert mit --check nichts."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import _env

SCRIPT = _env.ROOT / "bin/.local/bin/dotupdate"
FAKE_INSTALL = """#!/bin/bash
echo "lauf $*" >> "$(dirname "$0")/.install.log"
if [[ $1 == --dry-run ]]; then cat "$(dirname "$0")/probe.txt"; fi
"""


class DotupdateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.env = {**os.environ, "HOME": str(self.tmp), "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": "/dev/null"}
        self.origin, self.up, self.repo = self.tmp / "origin.git", self.tmp / "up", self.tmp / "repo"
        self.git("init", "-q", "--bare", "-b", "main", str(self.origin))
        self.git("clone", "-q", str(self.origin), str(self.up))
        (self.up / "install.sh").write_text(FAKE_INSTALL)
        (self.up / "install.sh").chmod(0o755)
        (self.up / "probe.txt").write_text("keine Konflikte\n")
        (self.up / ".gitignore").write_text(".install.log\n")
        self.commit(self.up, "start")
        self.git("-C", str(self.up), "push", "-q", "origin", "HEAD:main")
        self.git("clone", "-q", str(self.origin), str(self.repo))
        self.env["DOTFILES_REPO"] = str(self.repo)

    def git(self, *args):
        subprocess.run(["git", *args], check=True, env=self.env, capture_output=True)

    def commit(self, where, msg):
        self.git("-C", str(where), "add", "-A")
        self.git("-C", str(where), "commit", "-q", "-m", msg)

    def neu_upstream(self, probe="keine Konflikte\n", datei="neu.txt"):
        (self.up / "probe.txt").write_text(probe)
        (self.up / datei).parent.mkdir(parents=True, exist_ok=True)
        (self.up / datei).write_text(probe)
        self.commit(self.up, "neu")
        self.git("-C", str(self.up), "push", "-q", "origin", "HEAD:main")

    def run_(self, *args):
        return subprocess.run([str(SCRIPT), *args], env=self.env, capture_output=True, text=True)

    def log(self):
        p = self.repo / ".install.log"
        return p.read_text() if p.exists() else ""

    def test_aktuell(self):
        r = self.run_()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Aktuell", r.stdout)
        self.assertEqual(self.log(), "")

    def test_check_aendert_nichts(self):
        self.neu_upstream()
        r = self.run_("--check")
        self.assertEqual(r.returncode, 10, r.stderr)
        self.assertIn("neu", r.stdout)
        self.assertFalse((self.repo / "neu.txt").exists())

    def test_update_verlinkt(self):
        self.neu_upstream()
        r = self.run_()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.repo / "neu.txt").exists())
        self.assertEqual(self.log(), "lauf --dry-run\nlauf \n")

    def test_konflikt_verlinkt_nicht(self):
        self.neu_upstream("Diese Dateien in ~ stehen den Links im Weg:\n")
        r = self.run_()
        self.assertEqual(r.returncode, 1)
        self.assertIn("Konflikte", r.stderr)
        self.assertEqual(self.log(), "lauf --dry-run\n")

    def test_lokale_aenderung_bricht_ab(self):
        self.neu_upstream()
        (self.repo / "probe.txt").write_text("lokal\n")
        r = self.run_()
        self.assertEqual(r.returncode, 1)
        self.assertIn("lokale Änderungen", r.stderr)
        self.assertFalse((self.repo / "neu.txt").exists())

    def test_eigene_commits_bricht_ab(self):
        self.neu_upstream()
        (self.repo / "eigen.txt").write_text("x")
        self.commit(self.repo, "eigen")
        r = self.run_()
        self.assertEqual(r.returncode, 1)
        self.assertIn("erst pushen", r.stderr)

    def test_quickshell_geaendert_ruft_qs_check(self):
        """Neues QML → qs-check --schnell aus dem Repo; meldet es Fehler, zeigt dotupdate den Weg zurück."""
        qc = self.up / "bin/.local/bin/qs-check"
        qc.parent.mkdir(parents=True)
        qc.write_text('#!/bin/sh\necho "qs-check $* repo=$DOTFILES_REPO"\nexit 1\n')
        qc.chmod(0o755)
        self.neu_upstream(datei="quickshell/.config/quickshell/shell.qml")
        r = self.run_()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"qs-check --schnell repo={self.repo}", r.stdout)
        self.assertIn("qs-check meldet Probleme", r.stdout)
        self.assertIn("reset --hard", r.stdout)

    def test_system_nur_hinweis_ohne_yes(self):
        self.neu_upstream(datei="system/x.conf")
        r = self.run_()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("dotupdate --yes", r.stdout)
        self.assertEqual(self.log(), "lauf --dry-run\nlauf \n")

    def test_yes_zieht_system_und_pakete_nach(self):
        self.neu_upstream(datei="system/x.conf")
        self.neu_upstream(datei="packages/pkglist.txt")
        r = self.run_("--yes")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.log(), "lauf --dry-run\nlauf \nlauf --system --packages\n")

    def test_neovim_lock_geaendert_gibt_hinweis(self):
        self.neu_upstream(datei="nvim/.config/nvim/lazy-lock.json")
        r = self.run_()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("nvimpflege restore", r.stdout)

    def test_nacharbeiten_laufen_nach_dem_update(self):
        """Neue Nacharbeit im Update → läuft ohne Rückfrage (--ja); eine mit sudo bleibt offen und wird genannt."""
        na = self.up / "bin/.local/bin/nacharbeit"
        na.parent.mkdir(parents=True)
        shutil.copy(SCRIPT.parent / "nacharbeit", na)
        (self.up / "nacharbeiten").mkdir()
        kopf = "#!/usr/bin/env bash\n# titel: {t}\n{sudo}# Beschreibung.\n"
        rumpf = ('case $1 in noetig) [[ -e $HOME/{t} ]] && exit 1; echo fehlt ;; '
                 'ausfuehren) touch "$HOME/{t}" ;; esac\n')
        for name, sudo in (("0001-marker", ""), ("0002-root", "# sudo: ja\n")):
            p = self.up / f"nacharbeiten/{name}.sh"
            p.write_text(kopf.format(t=name, sudo=sudo) + rumpf.format(t=name))
            p.chmod(0o755)
        self.neu_upstream()
        r = self.run_("--check")
        self.assertEqual(r.returncode, 10, r.stderr)
        self.assertIn("Bringt 2 Nacharbeit(en) mit:", r.stdout)
        self.assertIn("0001-marker: 0001-marker\n", r.stdout)
        self.assertIn("0002-root: 0002-root (sudo", r.stdout)
        self.assertFalse((self.tmp / "0001-marker").exists())
        r = self.run_()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.tmp / "0001-marker").exists(), r.stdout)
        self.assertFalse((self.tmp / "0002-root").exists())
        self.assertIn("erledigt", r.stdout)
        self.assertIn("Nacharbeiten offen", r.stdout)
        stand = json.loads((self.tmp / ".local/state/nacharbeit/stand.json").read_text())
        self.assertEqual(stand["0001-marker"]["status"], "erledigt")


if __name__ == "__main__":
    unittest.main()
