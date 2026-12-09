"""dotdrift: Paketlisten gegen installierte Pakete (pacman/flatpak als Attrappe), /etc gegen system/MANIFEST
(auch im Rundlauf mit install.sh --system), Schreiben ins Repo, CLI."""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _env
from test_install import InstallBase

_loader = importlib.machinery.SourceFileLoader("dotdrift", str(_env.ROOT / "bin/.local/bin/dotdrift"))
_spec = importlib.util.spec_from_loader("dotdrift", _loader)
dotdrift = importlib.util.module_from_spec(_spec)
_loader.exec_module(dotdrift)


def inst(repo=(), aur=(), deps=(), aur_deps=(), flatpak=()):
    """Installierter Stand: repo/aur ausdrücklich, deps/aur_deps nur als Abhängigkeit."""
    return {"repo": set(repo), "aur": set(aur), "alle": set(repo) | set(aur) | set(deps) | set(aur_deps),
            "fremd": set(aur) | set(aur_deps), "flatpak": None if flatpak is None else set(flatpak)}


def lists(repo=(), aur=(), flatpak=()):
    return {"pkglist.txt": list(repo), "aur.txt": list(aur), "flatpak.txt": list(flatpak)}


def kinds(found):
    return sorted((f["kind"], f["name"], f["list"]) + ((f["from"],) if "from" in f else ()) for f in found)


class PackageDrift(unittest.TestCase):
    def test_alles_gleich(self):
        found, skipped = dotdrift.package_drift(lists(["git", "zsh"], ["yay"], ["md.obsidian.Obsidian"]),
                                                inst(["git", "zsh"], ["yay"], flatpak=["md.obsidian.Obsidian"]), [])
        self.assertEqual(found, [])
        self.assertEqual(skipped, [])

    def test_neu_und_fehlt(self):
        found, _ = dotdrift.package_drift(lists(["git", "alt"], ["yay"], ["a.B"]),
                                          inst(["git", "neu"], ["yay", "aurneu"], flatpak=["c.D"]), [])
        self.assertEqual(kinds(found), [
            ("fehlt", "a.B", "flatpak.txt"), ("fehlt", "alt", "pkglist.txt"),
            ("neu", "aurneu", "aur.txt"), ("neu", "c.D", "flatpak.txt"), ("neu", "neu", "pkglist.txt")])

    def test_abhaengigkeit_zaehlt_als_installiert(self):
        # steht in der Liste, ist aber nur als Abhängigkeit da (z. B. nach pacman -D --asdeps) → kein „fehlt“
        found, _ = dotdrift.package_drift(lists(["python"]), inst(deps=["python"], flatpak=[]), [])
        self.assertEqual(found, [])

    def test_abhaengigkeiten_sind_nicht_neu(self):
        found, _ = dotdrift.package_drift(lists(["git"]), inst(["git"], deps=["glibc"], flatpak=[]), [])
        self.assertEqual(found, [])

    def test_falsche_liste(self):
        # matugen-bin kommt aus dem AUR, steht aber in pkglist.txt; dart-sass ist inzwischen in den Repos
        found, _ = dotdrift.package_drift(lists(["matugen-bin"], ["dart-sass"]),
                                          inst(["dart-sass"], ["matugen-bin"], flatpak=[]), [])
        self.assertEqual(kinds(found), [("liste", "dart-sass", "pkglist.txt", "aur.txt"),
                                        ("liste", "matugen-bin", "aur.txt", "pkglist.txt")])

    def test_falsche_liste_auch_als_abhaengigkeit(self):
        found, _ = dotdrift.package_drift(lists(["foo-bin"]), inst(aur_deps=["foo-bin"], flatpak=[]), [])
        self.assertEqual(kinds(found), [("liste", "foo-bin", "aur.txt", "pkglist.txt")])

    def test_in_beiden_listen(self):
        found, _ = dotdrift.package_drift(lists(["yay"], ["yay"]), inst(aur=["yay"], flatpak=[]), [])
        self.assertEqual(kinds(found), [("liste", "yay", "aur.txt", "pkglist.txt")])

    def test_ignorieren(self):
        found, _ = dotdrift.package_drift(lists(["git", "steam"]),
                                          inst(["git", "texlive-full"], ["foo-debug", "bar-git"], flatpak=[]),
                                          ["texlive-*", "bar-git", "steam"])
        self.assertEqual(found, [])

    def test_ohne_pacman_und_flatpak(self):
        i = {"repo": None, "aur": None, "alle": None, "fremd": None, "flatpak": None}
        found, skipped = dotdrift.package_drift(lists(["git"], [], ["a.B"]), i, [])
        self.assertEqual(found, [])
        self.assertEqual(len(skipped), 2)

    def test_flatpak_fehlt_ohne_liste_kein_hinweis(self):
        _, skipped = dotdrift.package_drift(lists(["git"]), inst(["git"], flatpak=None), [])
        self.assertEqual(skipped, [])


class WriteLists(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)

    def test_uebernehmen_ist_danach_ohne_abweichung(self):
        before = lists(["git", "alt", "matugen-bin"], ["yay"], ["a.B"])
        i = inst(["git", "neu"], ["yay", "matugen-bin"], flatpak=["c.D"])
        found, _ = dotdrift.package_drift(before, i, [])
        after = dotdrift.updated_lists(before, found)
        self.assertEqual(after, {"pkglist.txt": ["git", "neu"], "aur.txt": ["matugen-bin", "yay"],
                                 "flatpak.txt": ["c.D"]})
        self.assertEqual(dotdrift.package_drift(after, i, [])[0], [])

    def test_schreiben_nur_geaenderte(self):
        (self.dir / "pkglist.txt").write_text("git\nzsh\n")
        (self.dir / "aur.txt").write_text("yay\n")
        changed = dotdrift.write_lists(self.dir, {"pkglist.txt": ["git", "zsh"], "aur.txt": ["paru", "yay"],
                                                  "flatpak.txt": []})
        self.assertEqual(changed, ["aur.txt", "flatpak.txt"])
        self.assertEqual((self.dir / "aur.txt").read_text(), "paru\nyay\n")
        self.assertEqual((self.dir / "flatpak.txt").read_text(), "")

    def test_liste_lesen_ohne_kommentare(self):
        (self.dir / "ignore.txt").write_text("# Kopf\n\ntexlive-*  # groß\n  steam\n")
        self.assertEqual(dotdrift.read_list(self.dir / "ignore.txt"), ["texlive-*", "steam"])
        self.assertEqual(dotdrift.read_list(self.dir / "fehlt.txt"), [])


FAKE_PACMAN = """#!/usr/bin/env bash
case "$1" in
  -Qqen) printf 'git\\nneu\\n' ;;
  -Qqem) printf 'yay\\n' ;;
  -Qqm)  printf 'yay\\n' ;;
  -Qq)   printf 'git\\nneu\\nyay\\nglibc\\n' ;;
  *) exit 1 ;;
esac
"""


class Cli(unittest.TestCase):
    """Ganzer Aufruf mit pacman-/flatpak-Attrappe auf dem PATH und Repo-Kopie der Paketlisten."""
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        root = Path(d.name)
        self.repo = root / "repo"
        (self.repo / "packages").mkdir(parents=True)
        (self.repo / "packages/pkglist.txt").write_text("alt\ngit\n")
        (self.repo / "packages/aur.txt").write_text("yay\n")
        bindir = root / "bin"
        bindir.mkdir()
        (bindir / "pacman").write_text(FAKE_PACMAN)
        (bindir / "pacman").chmod(0o755)
        (bindir / "flatpak").write_text("#!/bin/sh\nexit 0\n")   # keine Flatpaks installiert, keine Liste
        (bindir / "flatpak").chmod(0o755)
        self.env = {**os.environ, "DOTFILES_REPO": str(self.repo), "PATH": f"{bindir}:/usr/bin:/bin"}

    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(_env.ROOT / "bin/.local/bin/dotdrift"), *args],
                              capture_output=True, text=True, env=self.env)

    def test_json(self):
        r = self.run_cli("--json")
        self.assertEqual(r.returncode, 1, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data["drift"], 2)
        self.assertEqual(kinds(data["areas"][0]["items"]),
                         [("fehlt", "alt", "pkglist.txt"), ("neu", "neu", "pkglist.txt")])

    def test_text_und_write(self):
        r = self.run_cli("pakete")
        self.assertEqual(r.returncode, 1)
        self.assertIn("installiert, fehlt in pkglist.txt", r.stdout)
        self.assertIn("--write", r.stdout)
        r = self.run_cli("pakete", "--write")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((self.repo / "packages/pkglist.txt").read_text(), "git\nneu\n")
        r = self.run_cli("pakete")
        self.assertEqual(r.returncode, 0)
        self.assertIn("keine Abweichung", r.stdout)

    def test_falscher_aufruf(self):
        self.assertEqual(self.run_cli("quatsch").returncode, 2)
        self.assertEqual(self.run_cli("--write").returncode, 2)
        self.assertEqual(self.run_cli("--help").returncode, 0)


class EtcDrift(unittest.TestCase):
    HOME = "/home/tester"

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        base = Path(d.name)
        self.system = base / "system"
        self.root = base / "root"
        (self.system / "pacman").mkdir(parents=True)
        (self.system / "timeshift").mkdir()
        (self.system / "app").mkdir()
        (self.system / "pacman/pacman.conf").write_text("[options]\nColor\n")
        (self.system / "timeshift/timeshift.json").write_text('{"exclude": ["@HOME@/**"]}\n')
        (self.system / "app/app.conf").write_text("cache=@HOME@/.cache\n")
        (self.system / "MANIFEST").write_text(
            "# Kommentar\n"
            "pacman/pacman.conf        /etc/pacman.conf             -\n"
            "timeshift/timeshift.json  /etc/timeshift/timeshift.json einmal,vorlage  ⚠ Hinweis mit Leerzeichen\n"
            "app/app.conf              /etc/app.conf                vorlage\n")
        (self.root / "etc/timeshift").mkdir(parents=True)

    def put(self, dst, text):
        (self.root / dst.lstrip("/")).write_text(text)

    def drift(self):
        return dotdrift.etc_drift(self.system, str(self.root), self.HOME)

    def test_manifest(self):
        m = dotdrift.read_manifest(self.system / "MANIFEST")
        self.assertEqual([(e["src"], e["dst"], e["einmal"], e["vorlage"]) for e in m], [
            ("pacman/pacman.conf", "/etc/pacman.conf", False, False),
            ("timeshift/timeshift.json", "/etc/timeshift/timeshift.json", True, True),
            ("app/app.conf", "/etc/app.conf", False, True)])

    def test_alles_fehlt(self):
        self.assertEqual(sorted((i["kind"], i["name"]) for i in self.drift()), [
            ("fehlt", "/etc/app.conf"), ("fehlt", "/etc/pacman.conf"), ("fehlt", "/etc/timeshift/timeshift.json")])

    def test_gleich_mit_vorlage_und_einmal(self):
        self.put("/etc/pacman.conf", "[options]\nColor\n")
        self.put("/etc/app.conf", f"cache={self.HOME}/.cache\n")
        self.put("/etc/timeshift/timeshift.json", '{"backup_device_uuid": "auf dem Rechner gewählt"}\n')
        self.assertEqual(self.drift(), [])

    def test_geaendert_mit_diff_und_pacnew(self):
        self.put("/etc/pacman.conf", "[options]\nColor\nParallelDownloads = 5\n")
        self.put("/etc/pacman.conf.pacnew", "neu vom Paket\n")
        self.put("/etc/app.conf", f"cache={self.HOME}/.cache\n")
        self.put("/etc/timeshift/timeshift.json", "{}\n")
        found = self.drift()
        self.assertEqual([i["kind"] for i in found], ["pacnew", "geändert"])
        self.assertIn("+ParallelDownloads = 5", found[1]["diff"])

    def test_write_uebernimmt_und_macht_vorlage_wieder_allgemein(self):
        self.put("/etc/pacman.conf", "[options]\n")
        self.put("/etc/app.conf", f"cache={self.HOME}/.cache2\n")
        self.put("/etc/timeshift/timeshift.json", "{}\n")
        written = dotdrift.write_etc(self.system, str(self.root), self.HOME, self.drift())
        self.assertEqual(sorted(written), ["system/app/app.conf", "system/pacman/pacman.conf"])
        self.assertEqual((self.system / "pacman/pacman.conf").read_text(), "[options]\n")
        self.assertEqual((self.system / "app/app.conf").read_text(), "cache=@HOME@/.cache2\n")
        self.assertEqual((self.system / "timeshift/timeshift.json").read_text(), '{"exclude": ["@HOME@/**"]}\n')
        self.assertEqual(self.drift(), [])

    def test_unlesbar(self):
        if os.geteuid() == 0:
            self.skipTest("root darf alles lesen")
        self.put("/etc/pacman.conf", "x\n")
        (self.root / "etc/pacman.conf").chmod(0)
        self.put("/etc/app.conf", f"cache={self.HOME}/.cache\n")
        self.put("/etc/timeshift/timeshift.json", "{}\n")
        self.assertEqual([i["kind"] for i in self.drift()], ["unlesbar"])


class EtcRundlauf(InstallBase):
    """install.sh --system schreibt nach /etc, dotdrift etc findet danach nichts; Handänderung → --write → Repo."""

    def dotdrift(self, *args):
        env = {**self.env, "DOTFILES_REPO": str(self.repo), "PATH": f"{self.bin}:/usr/bin:/bin"}
        return subprocess.run([sys.executable, str(self.repo / "bin/.local/bin/dotdrift"), "etc", *args],
                              capture_output=True, text=True, env=env)

    def test_rundlauf(self):
        r = self.dotdrift("--json")
        self.assertEqual(r.returncode, 1)
        self.assertTrue(all(i["kind"] == "fehlt" for i in json.loads(r.stdout)["areas"][0]["items"]))

        self.ok("--system")
        r = self.dotdrift()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("keine Abweichung", r.stdout)

        conf = self.root / "etc/xdg/reflector/reflector.conf"
        conf.write_text(conf.read_text() + "--country Austria\n")
        r = self.dotdrift()
        self.assertEqual(r.returncode, 1)
        self.assertIn("+--country Austria", r.stdout)
        r = self.dotdrift("--write")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("system/reflector/reflector.conf", r.stdout)
        self.assertTrue((self.repo / "system/reflector/reflector.conf").read_text().endswith("--country Austria\n"))
        self.assertEqual(self.dotdrift().returncode, 0)


def fake_systemctl(states: dict, enabled_user=(), err=""):
    """run_raw-Attrappe: is-enabled liefert states[(ebene, unit)] (fehlt → not-found), list-unit-files enabled_user."""
    calls = []

    def runner(cmd):
        calls.append(cmd)
        level = "user" if "--user" in cmd else "system"
        if "list-unit-files" in cmd:
            return 0, "".join(f"{u} enabled enabled\n" for u in enabled_user), ""
        if err:
            return 1, "", err
        state = states.get((level, cmd[-1]), "not-found")
        return (0 if state in dotdrift.ENABLED_OK else 1), state + "\n", ""
    runner.calls = calls
    return runner


UNITS = [{"level": "system", "unit": "greetd.service", "now": False},
         {"level": "user", "unit": "backup.timer", "now": False},
         {"level": "user", "unit": "nightlight.timer", "now": False},
         {"level": "user", "unit": "ssh-agent.socket", "now": True}]


class UnitsDrift(unittest.TestCase):
    def test_alles_aktiv(self):
        r = fake_systemctl({("system", "greetd.service"): "enabled", ("user", "backup.timer"): "enabled",
                            ("user", "nightlight.timer"): "enabled", ("user", "ssh-agent.socket"): "static"},
                           enabled_user=["backup.timer", "nightlight.timer"])
        self.assertEqual(dotdrift.units_drift(UNITS, {"backup.timer", "nightlight.timer"}, r), ([], []))

    def test_aus_linked_maskiert_fehlt(self):
        # backup.timer ist per stow verlinkt, aber nicht aktiviert → systemd sagt „linked“
        r = fake_systemctl({("system", "greetd.service"): "disabled", ("user", "backup.timer"): "linked",
                            ("user", "ssh-agent.socket"): "masked"})
        found, skipped = dotdrift.units_drift(UNITS, set(), r)
        self.assertEqual([(i["kind"], i["name"]) for i in found], [
            ("aus", "greetd.service"), ("aus", "backup.timer"), ("fehlt", "nightlight.timer"),
            ("maskiert", "ssh-agent.socket")])
        self.assertIn("sudo systemctl enable --now greetd.service", found[0]["text"])
        self.assertIn("systemctl --user enable --now backup.timer", found[1]["text"])
        self.assertEqual(skipped, [])

    def test_neu_nur_aus_dem_repo(self):
        r = fake_systemctl({("system", "greetd.service"): "enabled", ("user", "backup.timer"): "enabled",
                            ("user", "nightlight.timer"): "enabled", ("user", "ssh-agent.socket"): "enabled"},
                           enabled_user=["backup.timer", "nightlight.timer", "spotifyd.service", "session-save.timer"])
        found, _ = dotdrift.units_drift(UNITS, {"backup.timer", "nightlight.timer", "session-save.timer"}, r)
        self.assertEqual([(i["kind"], i["name"]) for i in found], [("neu", "session-save.timer")])

    def test_benutzerinstanz_nicht_erreichbar(self):
        r = fake_systemctl({}, err="Failed to connect to bus: No medium found")
        found, skipped = dotdrift.units_drift(UNITS, {"backup.timer"}, r)
        self.assertEqual(found, [])
        self.assertEqual(len(skipped), 2)       # system und user je einmal, nicht pro Unit
        self.assertFalse(any("list-unit-files" in c for c in r.calls))

    def test_ohne_systemctl(self):
        found, skipped = dotdrift.units_drift(UNITS, set(), lambda cmd: None)
        self.assertEqual(found, [])
        self.assertEqual(skipped, ["systemctl nicht verfügbar – Dienste nicht geprüft"])

    def test_units_datei_und_write(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "UNITS"
            p.write_text("# Kopf\nsystem  greetd.service   # Login\nuser    ssh-agent.socket  now\n")
            self.assertEqual(dotdrift.read_units(p), [{"level": "system", "unit": "greetd.service", "now": False},
                                                      {"level": "user", "unit": "ssh-agent.socket", "now": True}])
            self.assertEqual(dotdrift.write_units(p, [{"kind": "aus", "name": "x.timer", "level": "user"}]), [])
            self.assertEqual(dotdrift.write_units(p, [{"kind": "neu", "name": "y.timer", "level": "user"}]),
                             ["system/UNITS"])
            self.assertEqual([u["unit"] for u in dotdrift.read_units(p)], ["greetd.service", "ssh-agent.socket",
                                                                           "y.timer"])


class HomeDrift(unittest.TestCase):
    """Wegwerf-Repo mit git und Wegwerf-$HOME: nicht committet, nicht verlinkt, tote Links."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        base = Path(d.name)
        self.repo, self.home = base / "repo", base / "home"
        self.home.mkdir()
        for f, text in {"install.sh": "STOW_PKGS=(app zsh)\n", "app/.config/app/a.conf": "a\n",
                        "app/.config/app/b.conf": "b\n", "app/README.md": "doku\n", "zsh/.zshrc": "z\n",
                        ".gitignore": "app/.config/app/cache/\n"}.items():
            (self.repo / f).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / f).write_text(text)
        git = ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run(git[:3] + ["init", "-q"], check=True)
        subprocess.run(git + ["add", "-A"], check=True)
        subprocess.run(git + ["commit", "-qm", "x"], check=True)
        # wie stow: ~/.config/app gefaltet, ~/.zshrc einzeln
        (self.home / ".config").mkdir()
        (self.home / ".config/app").symlink_to(os.path.relpath(self.repo / "app/.config/app", self.home / ".config"))
        (self.home / ".zshrc").symlink_to(os.path.relpath(self.repo / "zsh/.zshrc", self.home))

    def test_alles_sauber(self):
        pkgs = dotdrift.stow_pkgs(self.repo)
        self.assertEqual(pkgs, ["app", "zsh"])
        self.assertEqual(dotdrift.repo_changes(self.repo, pkgs), [])
        self.assertEqual(dotdrift.unlinked(self.repo, self.home, pkgs), [])
        self.assertEqual(dotdrift.dead_links(self.repo, self.home), [])

    def test_programm_schreibt_ins_repo(self):
        (self.home / ".config/app/neu.conf").write_text("vom Programm\n")      # landet über den Ordner-Link im Repo
        (self.home / ".config/app/a.conf").write_text("geändert\n")
        (self.home / ".config/app/cache").mkdir()
        (self.home / ".config/app/cache/x").write_text("ignoriert\n")
        found = dotdrift.repo_changes(self.repo, ["app", "zsh"])
        self.assertEqual(sorted((i["kind"], i["name"]) for i in found), [
            ("geändert", "app/.config/app/a.conf"), ("unversioniert", "app/.config/app/neu.conf")])

    def test_geheimnis_im_arbeitsbaum(self):
        shutil.copytree(_env.ROOT / "hooks", self.repo / "hooks")
        token = "gh" + "p_" + "A" * 36                    # zusammengesetzt, sonst schlägt der Hook hier selbst an
        (self.home / ".config/app/auth.json").write_text(f'{{"token": "{token}"}}\n')
        (self.home / ".config/app/b.conf").write_text("b\nkey=" + token + "\n")
        (self.home / ".config/app/.env").write_text("X=1\n")
        (self.home / ".config/app/harmlos.conf").write_text("ghp_kurz\n")
        (self.home / ".config/app/bild.bin").write_bytes(b"\0\1" + token.encode())
        found = {i["name"]: i["kind"] for i in dotdrift.repo_changes(self.repo, ["app"])}
        self.assertEqual(found["app/.config/app/auth.json"], "geheimnis")
        self.assertEqual(found["app/.config/app/b.conf"], "geheimnis")      # geänderte Datei zählt auch
        self.assertEqual(found["app/.config/app/.env"], "geheimnis")        # Dateiname reicht
        self.assertEqual(found["app/.config/app/harmlos.conf"], "unversioniert")
        self.assertEqual(found["app/.config/app/bild.bin"], "unversioniert")

    def test_ohne_muster_datei(self):
        self.assertEqual(dotdrift.secret_patterns(self.repo), (None, None))
        (self.home / ".config/app/.env").write_text("X=1\n")
        self.assertEqual(dotdrift.repo_changes(self.repo, ["app"])[0]["kind"], "unversioniert")

    def test_nicht_verlinkt(self):
        (self.home / ".zshrc").unlink()
        (self.home / ".zshrc").write_text("Standard-zshrc\n")
        found = dotdrift.unlinked(self.repo, self.home, ["app", "zsh"])
        self.assertEqual([(i["name"], i["detail"]) for i in found], [("zsh", ["~/.zshrc"])])

    def test_toter_link(self):
        (self.home / ".config/old.conf").symlink_to(os.path.relpath(self.repo / "app/old.conf", self.home / ".config"))
        (self.home / ".config/fremd").symlink_to("/nirgendwo")          # tot, aber nicht ins Repo → egal
        found = dotdrift.dead_links(self.repo, self.home)
        self.assertEqual([i["name"] for i in found], ["~/.config/old.conf"])


if __name__ == "__main__":
    unittest.main()
