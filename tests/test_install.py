"""install.sh in einem Wegwerf-$HOME: Probelauf, Konflikte, Wiederholbarkeit (idempotent), Systemdateien.

Läuft auf einer Kopie des Repos (Attrappen schreiben durch gefaltete Ordner-Links ins Repo, z. B. matugen nach
quickshell/…/colors.json) mit einem eigenen PATH aus Attrappen (tests/fakes/install: stow mit Ordner-Falten, sudo, git, matugen, yay,
flatpak) und den nötigen Grundwerkzeugen – echtes stow, git oder sudo wird nie aufgerufen. /etc liegt unter
$INSTALL_SYSROOT im Wegwerf-Ordner.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import _env
from hwfake import FakeSys, t470

FAKES = _env.ROOT / "tests/fakes"
TOOLS = ["bash", "env", "realpath", "dirname", "find", "sort", "grep", "xargs", "cat", "date", "mkdir", "mv", "cmp",
         "install", "rm", "mktemp", "python3", "basename", "head", "tr", "readlink", "sed", "comm"]


class InstallBase(unittest.TestCase):
    """Wegwerf-$HOME, Repo-Kopie und Attrappen-PATH; die Tests stehen in den Unterklassen."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        base = Path(d.name)
        self.home = base / "home"
        self.root = base / "root"
        self.bin = base / "bin"
        self.repo = base / "repo"
        files = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=_env.ROOT,
                               capture_output=True, text=True, check=True).stdout.split("\0")
        for f in filter(None, files):
            src = _env.ROOT / f
            if src.is_file():
                (self.repo / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, self.repo / f)
        for p in (self.home, self.root, self.bin):
            p.mkdir()
        for f in (FAKES / "install").iterdir():
            (self.bin / f.name).symlink_to(f)
        (self.bin / "systemctl").symlink_to(FAKES / "systemctl")
        for t in TOOLS:
            if (w := shutil.which(t)) and not (self.bin / t).exists():
                (self.bin / t).symlink_to(w)
        # Hardware wie das ThinkPad T470 (hwprofil liest /sys und /proc von dort)
        t470(FakeSys(base / "hw"))
        self.env = {"HOME": str(self.home), "PATH": str(self.bin), "USER": "jason", "INSTALL_SYSROOT": str(self.root),
                    "LANG": "C.UTF-8", "HWPROFIL_ROOT": str(base / "hw")}

    def run_install(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([str(self.repo / "install.sh"), *args], env=self.env, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=120)

    def ok(self, *args: str) -> str:
        r = self.run_install(*args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def log(self, name: str) -> list[str]:
        p = self.home / f"{name}.log"
        return p.read_text().splitlines() if p.exists() else []

    def tree(self) -> dict[str, str]:
        """Alle Einträge unter $HOME (ohne Protokolle der Attrappen) mit Linkziel."""
        out = {}
        for p in sorted(self.home.rglob("*")):
            rel = str(p.relative_to(self.home))
            if rel.endswith(".log") or rel == ".fake-hookspath":
                continue
            out[rel] = os.readlink(p) if p.is_symlink() else ("dir" if p.is_dir() else p.read_text())
        return out

    def assert_linked(self, rel: str) -> None:
        p = self.home / rel
        self.assertTrue(p.exists(), rel)
        self.assertEqual(p.resolve(), (self.repo / self.pkg_of(rel) / rel).resolve())

    @staticmethod
    def pkg_of(rel: str) -> str:
        return {".zshrc": "zsh", ".local/bin/dotdoctor": "bin",
                ".config/alacritty/alacritty.toml": "alacritty"}[rel]


class InstallTest(InstallBase):
    # ── Grundlauf ─────────────────────────────────────────────────
    def test_frisches_home(self):
        out = self.ok()
        self.assertIn("keine Konflikte", out)
        for rel in (".zshrc", ".local/bin/dotdoctor", ".config/alacritty/alacritty.toml"):
            self.assert_linked(rel)
        stow = self.log("stow")
        self.assertEqual(len(stow), 2)
        self.assertTrue(stow[0].startswith("--simulate"))
        self.assertEqual((self.home / ".fake-hookspath").read_text().strip(), "hooks")
        self.assertEqual(self.log("matugen"), ["color hex #ff6a00"])
        self.assertEqual(self.log("sudo"), [])

    def test_zweiter_lauf_aendert_nichts(self):
        self.ok()
        before = self.tree()
        git_calls = len(self.log("git"))
        out = self.ok()
        self.assertEqual(self.tree(), before)
        self.assertIn("keine Konflikte", out)
        self.assertIn("schon aktiv", out)
        self.assertIn("schon vorhanden", out)
        self.assertEqual(len(self.log("matugen")), 1, "Farbschema darf nicht neu erzeugt werden")
        new_git = self.log("git")[git_calls:]
        self.assertFalse([c for c in new_git if "config core.hooksPath" in c], new_git)

    def test_hilfe_und_unbekannte_option(self):
        self.assertIn("--dry-run", self.ok("--help"))
        r = self.run_install("--sytem")
        self.assertEqual(r.returncode, 2)
        self.assertIn("Unbekannte Option: --sytem", r.stderr)
        self.assertEqual(self.log("stow"), [])

    # ── Konflikte ─────────────────────────────────────────────────
    def test_konflikt_bricht_ab(self):
        (self.home / ".zshrc").write_text("alt")
        r = self.run_install()
        self.assertEqual(r.returncode, 1)
        self.assertIn("~/.zshrc", r.stdout)
        self.assertIn("--move-conflicts", r.stdout)
        self.assertEqual(self.log("stow"), [], "stow darf bei Konflikt gar nicht erst laufen")
        self.assertEqual((self.home / ".zshrc").read_text(), "alt")

    def test_konflikte_wegsichern(self):
        (self.home / ".zshrc").write_text("alt")
        (self.home / ".config/alacritty").mkdir(parents=True)
        (self.home / ".config/alacritty/alacritty.toml").write_text("alt-toml")
        (self.home / ".config/alacritty/eigenes.toml").write_text("bleibt")
        out = self.ok("--move-conflicts")
        self.assertIn("2 Datei(en)", out)
        self.assert_linked(".zshrc")
        self.assert_linked(".config/alacritty/alacritty.toml")
        self.assertEqual((self.home / ".config/alacritty/eigenes.toml").read_text(), "bleibt")
        [saved] = list((self.home / ".dotfiles-backup").iterdir())
        self.assertEqual((saved / ".zshrc").read_text(), "alt")
        self.assertEqual((saved / ".config/alacritty/alacritty.toml").read_text(), "alt-toml")

    def test_fremder_ordner_link_ist_konflikt(self):
        elsewhere = self.home / "woanders"
        elsewhere.mkdir()
        (self.home / ".config").mkdir()
        (self.home / ".config/alacritty").symlink_to(elsewhere)
        r = self.run_install()
        self.assertEqual(r.returncode, 1)
        self.assertIn("~/.config/alacritty\n", r.stdout)

    def test_datei_statt_ordner_ist_konflikt(self):
        (self.home / ".local").write_text("keine Ordner")
        r = self.run_install()
        self.assertEqual(r.returncode, 1)
        self.assertIn("~/.local\n", r.stdout)

    def test_absoluter_link_ins_repo_ist_konflikt(self):
        """stow kennt nur relative Links: ein absoluter Link, selbst aufs richtige Ziel, gehört ihm nicht."""
        (self.home / ".zshrc").symlink_to(self.repo / "zsh/.zshrc")
        r = self.run_install()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("~/.zshrc\n", r.stdout)

    def test_link_auf_anderes_paket_ist_konflikt(self):
        (self.home / ".zshrc").symlink_to(os.path.relpath(self.repo / "tmux/.config/tmux/tmux.conf", self.home))
        r = self.run_install()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("~/.zshrc\n", r.stdout)

    def test_toter_link_ins_repo_wird_ersetzt(self):
        (self.home / ".zshrc").symlink_to(os.path.relpath(self.repo / "zsh/.zshrc-alt", self.home))
        self.assertIn("keine Konflikte", self.ok())
        self.assert_linked(".zshrc")

    def test_ordner_link_wird_aufgefaltet(self):
        """~/.config/systemd/user war von stow auf ein Paket gefaltet; weitere Pakete teilen den Ordner: kein Konflikt."""
        unit_dir = self.home / ".config/systemd"
        unit_dir.mkdir(parents=True)
        (unit_dir / "user").symlink_to(os.path.relpath(self.repo / "matugen/.config/systemd/user", unit_dir))
        self.assertIn("keine Konflikte", self.ok())
        self.assertFalse((unit_dir / "user").is_symlink())
        for unit in ("wallthemes-auto.timer", "backup.timer", "session-save.timer"):
            self.assertTrue((unit_dir / "user" / unit).is_file(), unit)

    def test_eigene_dateien_in_echtem_ordner_stoeren_nicht(self):
        (self.home / ".config/fremd").mkdir(parents=True)
        (self.home / ".config/fremd/x.conf").write_text("x")
        self.ok()
        self.assert_linked(".config/alacritty/alacritty.toml")
        self.assertEqual((self.home / ".config/fremd/x.conf").read_text(), "x")

    # ── Probelauf ─────────────────────────────────────────────────
    def test_probelauf_aendert_nichts(self):
        out = self.ok("--dry-run", "--system", "--packages")
        self.assertEqual(self.tree(), {})
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertIn("[probe] stow --target=", out)
        self.assertIn("[probe] sudo pacman -S --needed", out)
        self.assertIn("[probe] git -C", out)
        self.assertIn("[probe] systemctl --user enable backup.timer", out)
        self.assertIn("[probe] matugen color hex", out)
        self.assertIn("neu: /etc/greetd/config.toml", out)
        self.assertIn("Probelauf beendet", out)
        self.assertEqual([c for c in self.log("stow") if not c.startswith("--simulate")], [])
        for tool in ("sudo", "yay", "flatpak", "matugen", "systemctl"):
            self.assertEqual(self.log(tool), [], tool)
        self.assertFalse((self.home / ".fake-hookspath").exists())

    def test_probelauf_zeigt_konflikte_ohne_abbruch(self):
        (self.home / ".zshrc").write_text("alt")
        out = self.ok("-n")
        self.assertIn("~/.zshrc", out)
        self.assertIn("würden sie nach ~/.dotfiles-backup/ verschoben", out)
        self.assertEqual(self.log("stow"), [], "stow --simulate würde am bekannten Konflikt scheitern")
        self.assertEqual((self.home / ".zshrc").read_text(), "alt")

    def test_probelauf_ohne_stow(self):
        (self.bin / "stow").unlink()
        out = self.ok("--dry-run")
        self.assertIn("[probe] sudo pacman -S --needed --noconfirm stow", out)
        self.assertIn("keine Konflikte", out)

    # ── Systemdateien ─────────────────────────────────────────────
    def installs(self) -> list[str]:
        return [c for c in self.log("sudo") if c.startswith("install -Dm644")]

    def test_system_zweimal(self):
        out = self.ok("--system")
        self.assertIn("neu: /etc/pacman.conf", out)
        conf = self.root / "etc/pacman.conf"
        self.assertEqual(conf.read_bytes(), (_env.ROOT / "system/pacman/pacman.conf").read_bytes())
        self.assertTrue((self.root / "etc/timeshift/timeshift.json").exists())
        self.assertIn("systemctl enable greetd.service", self.log("sudo"))
        self.assertIn("systemctl enable --now nftables.service", self.log("sudo"))
        self.assertTrue((self.root / "etc/nftables.conf").exists())
        self.assertIn("--user enable backup-verify.timer", self.log("systemctl"))
        first = len(self.installs())
        manifest = (_env.ROOT / "system/MANIFEST").read_text(encoding="utf-8").splitlines()
        self.assertEqual(first, sum(1 for l in manifest if l.strip() and not l.startswith("#")))   # jede Datei einmal

        out = self.ok("--system")
        self.assertEqual(len(self.installs()), first, "zweiter Lauf darf keine Systemdatei neu schreiben")
        self.assertIn("unverändert: /etc/pacman.conf", out)

    def test_system_aktualisiert_mit_sicherung_timeshift_bleibt(self):
        self.ok("--system")
        conf = self.root / "etc/pacman.conf"
        conf.write_text("lokal geändert\n")
        ts = self.root / "etc/timeshift/timeshift.json"
        ts.write_text('{"backup_device_uuid": "neu"}\n')
        out = self.ok("--system")
        self.assertIn("aktualisiert: /etc/pacman.conf", out)
        self.assertEqual(conf.read_bytes(), (_env.ROOT / "system/pacman/pacman.conf").read_bytes())
        self.assertEqual((self.root / "etc/pacman.conf.vor-install").read_text(), "lokal geändert\n")
        self.assertEqual(ts.read_text(), '{"backup_device_uuid": "neu"}\n')
        self.assertIn("vorhanden, bleibt: /etc/timeshift/timeshift.json", out)

    # ── Vorlagen (home-templates/, @HOME@) ────────────────────────
    QT5 = ".config/qt5ct/qt5ct.conf"

    def test_vorlagen_mit_echtem_home(self):
        out = self.ok()
        self.assertIn(f"neu: ~/{self.QT5}", out)
        for n in ("qt5ct", "qt6ct"):
            conf = self.home / f".config/{n}/{n}.conf"
            self.assertFalse(conf.is_symlink(), "fontgen/qt5ct schreiben hinein – darf kein Link ins Repo sein")
            text = conf.read_text()
            self.assertIn(f"color_scheme_path={self.home}/.config/{n}/colors/matugen.conf\n", text)
            self.assertNotIn("@HOME@", text)
            self.assertNotIn("/home/jason", text)
        self.assertEqual(oct((self.home / self.QT5).stat().st_mode & 0o777), "0o644")

    def test_vorlage_wird_nicht_ueberschrieben(self):
        self.ok()
        conf = self.home / self.QT5
        conf.write_text(conf.read_text().replace("Iosevka", "Andere"))   # wie fontgen
        changed = conf.read_text()
        out = self.ok()
        self.assertIn(f"vorhanden, bleibt: ~/{self.QT5}", out)
        self.assertEqual(conf.read_text(), changed)

    def nacharbeit_qt(self, was: str) -> subprocess.CompletedProcess:
        """Nacharbeit 0003 (alte qt-Links) gegen die Repo-Kopie – install.sh überspringt solche Links nur."""
        env = {**self.env, "PATH": os.environ["PATH"], "DOTFILES_REPO": str(self.repo)}
        return subprocess.run(["bash", str(self.repo / "nacharbeiten/0003-alte-qt-links.sh"), was], env=env,
                              capture_output=True, text=True, timeout=60)

    def test_alter_gefalteter_qt_link_wird_echter_ordner(self):
        old = self.repo / "qt/.config/qt5ct"            # Stand vor home-templates: Paket „qt“, Farben von Matugen
        (old / "colors").mkdir(parents=True)
        (old / "colors/matugen.conf").write_text("farben")
        (self.home / ".config").mkdir()
        (self.home / ".config/qt5ct").symlink_to(old)
        (self.home / ".config/qt6ct").symlink_to(self.repo / "qt/.config/qt6ct")   # Ziel gibt es nicht mehr
        out = self.ok()
        self.assertIn("~/.config/qt5ct ist ein alter Link ins Repo – ~/.config/qt5ct/qt5ct.conf übersprungen", out)
        self.assertEqual(list(old.iterdir()), [old / "colors"], "install.sh schreibt nicht ins Repo")
        self.assertEqual(self.nacharbeit_qt("noetig").returncode, 0)
        r = self.nacharbeit_qt("ausfuehren")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.nacharbeit_qt("noetig").returncode, 1)
        for n in ("qt5ct", "qt6ct"):
            d = self.home / f".config/{n}"
            self.assertTrue(d.is_dir() and not d.is_symlink(), n)
            self.assertIn(f"color_scheme_path={self.home}/.config/{n}/colors/matugen.conf\n", (d / f"{n}.conf").read_text())
        self.assertEqual((self.home / ".config/qt5ct/colors/matugen.conf").read_text(), "farben")
        self.assertEqual(list(old.iterdir()), [])
        self.assertIn("vorhanden, bleibt", self.ok())

    def test_link_in_aktuelles_paket_wird_nicht_ausgeraeumt(self):
        gtk = self.repo / "gtk/.config/gtk-3.0"
        before = sorted(p.name for p in gtk.iterdir())
        (self.home / ".config").mkdir()
        (self.home / ".config/qt5ct").symlink_to(gtk)
        out = self.ok()
        self.assertIn("ist ein stow-Ordnerlink (Paket gtk)", out)
        self.assertTrue((self.home / ".config/qt5ct").is_symlink())
        self.assertEqual(sorted(p.name for p in gtk.iterdir()), before)

    def test_alter_datei_link_wird_datei(self):
        (self.home / ".config/qt5ct").mkdir(parents=True)
        (self.home / self.QT5).symlink_to(self.repo / "qt" / self.QT5)   # nach git pull ins Leere
        out = self.ok()
        self.assertIn(f"~/{self.QT5} ist ein alter Link ins Repo", out)
        self.assertTrue((self.home / self.QT5).is_symlink())
        self.assertEqual(self.nacharbeit_qt("ausfuehren").returncode, 0)
        self.assertFalse((self.home / self.QT5).is_symlink())
        self.assertIn(str(self.home), (self.home / self.QT5).read_text())
        self.assertEqual(self.nacharbeit_qt("noetig").returncode, 1)

    def test_fremde_datei_bleibt(self):
        (self.home / ".config/qt5ct").mkdir(parents=True)
        (self.home / self.QT5).write_text("eigene")
        self.ok()
        self.assertEqual((self.home / self.QT5).read_text(), "eigene")

    def test_probelauf_zeigt_vorlagen(self):
        old = self.repo / "qt/.config/qt5ct/colors"
        old.mkdir(parents=True)
        (self.home / ".config").mkdir()
        (self.home / ".config/qt5ct").symlink_to(old.parent)
        out = self.ok("-n")
        self.assertIn("neu: ~/.config/qt6ct/qt6ct.conf", out)
        self.assertIn("~/.config/qt5ct ist ein alter Link ins Repo", out)
        self.assertIn("[probe] install -Dm644", out)
        self.assertTrue((self.home / ".config/qt5ct").is_symlink(), "Probelauf darf nichts ändern")

    def test_timeshift_schliesst_eigenes_home_aus(self):
        self.ok("--system")
        ts = json.loads((self.root / "etc/timeshift/timeshift.json").read_text())
        self.assertIn(f"{self.home}/**", ts["exclude"])
        self.assertNotIn("@HOME@", json.dumps(ts))

    def test_timeshift_bekommt_uuid_der_root_partition(self):
        self.env["INSTALL_ROOT_UUID"] = "1234abcd-0000-4000-8000-000000000001"
        self.ok("--system")
        ts = json.loads((self.root / "etc/timeshift/timeshift.json").read_text())
        self.assertEqual(ts["backup_device_uuid"], "1234abcd-0000-4000-8000-000000000001")

    def test_timeshift_ohne_ermittelbare_uuid_bleibt_leer(self):
        self.env["INSTALL_ROOT_UUID"] = ""
        self.ok("--system")
        ts = json.loads((self.root / "etc/timeshift/timeshift.json").read_text())
        self.assertEqual(ts["backup_device_uuid"], "")   # Timeshift fragt dann beim ersten Start

    # ── Pakete ────────────────────────────────────────────────────
    def test_pakete(self):
        (self.bin / "makepkg").write_text("#!/bin/sh\nexit 1\n")   # darf nicht nötig sein: yay ist da
        self.ok("--packages")
        self.assertTrue(any(c.startswith("pacman -S --needed --noconfirm -") for c in self.log("sudo")))
        self.assertEqual(self.log("yay"), ["-S --needed --noconfirm -"])
        self.assertTrue(self.log("flatpak")[0].startswith("install -y flathub"))

    def test_pakete_schalten_fehlende_repos_vorher_ein(self):
        # frisches archinstall: multilib aus – steam/lib32-* aus pkglist.txt gäbe es sonst nicht (archprobe pakete)
        conf = self.root / "etc/pacman.conf"
        conf.parent.mkdir(parents=True)
        conf.write_text("[options]\nArchitecture = auto\n\n[core]\nInclude = x\n\n[extra]\nInclude = x\n"
                        "\n#[multilib]\n#Include = x\n")
        out = self.ok("--packages")
        self.assertIn("fehlende Repos: multilib", out)
        self.assertEqual(conf.read_text(), (self.repo / "system/pacman/pacman.conf").read_text())
        sudo = self.log("sudo")
        i_sy = sudo.index("pacman -Sy")
        i_s = next(i for i, c in enumerate(sudo) if c.startswith("pacman -S --needed"))
        self.assertLess(i_sy, i_s)
        # zweiter Lauf: Repos stimmen, pacman.conf bleibt unangetastet
        (self.home / "sudo.log").unlink()
        out = self.ok("--packages")
        self.assertNotIn("fehlende Repos", out)
        self.assertNotIn("pacman -Sy", self.log("sudo"))


if __name__ == "__main__":
    unittest.main()
