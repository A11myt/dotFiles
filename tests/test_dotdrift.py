"""dotdrift: Paketlisten gegen installierte Pakete (pacman/flatpak als Attrappe), Schreiben der Listen, CLI."""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _env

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


if __name__ == "__main__":
    unittest.main()
