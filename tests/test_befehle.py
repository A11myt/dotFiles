"""packages/befehle.txt: jedes aufgerufene Programm hat ein Paket, und das Paket wird installiert.

Sonst fehlt nach einem Neuaufbau (bootstrap.sh) still ein Programm – die Taste tut nichts, der Hook
scheitert im Hintergrund. Gesammelt werden die Aufrufe von tests/befehle.py (Hyprland-Config über den
Prüfstand, hypridle, Matugen-Hooks, QML, Python- und Shell-Skripte, systemd-User-Units).
"""
import shutil
import tempfile
import unittest
from pathlib import Path

import _env
import befehle

ROOT = _env.ROOT
PACKAGES = ROOT / "packages"
# Abhängigkeiten des Metapakets „base“ (pacman -Si base)
BASE = set("""bash bzip2 coreutils file filesystem findutils gawk gcc-libs gettext glibc grep gzip iproute2 iputils
licenses pacman pciutils procps-ng psmisc sed shadow systemd systemd-sysvcompat tar util-linux xz""".split())


def listed() -> set:
    out = set()
    for f in ("pkglist.txt", "aur.txt", "flatpak.txt"):
        for line in (PACKAGES / f).read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if line:
                out.add(line)
    return out


def list_problems(entries: dict, pkgs: set) -> list:
    bad = []
    for cmd, (pkg, via) in sorted(entries.items()):
        if not pkg:
            bad.append(f"{cmd}: kein Paket angegeben")
        elif via:
            if via not in pkgs and via not in BASE:
                bad.append(f"{cmd}: {pkg} soll über {via} kommen, {via} steht aber in keiner Paketliste")
        elif pkg not in pkgs and pkg not in BASE:
            bad.append(f"{cmd}: Paket {pkg} steht in keiner Paketliste (packages/*.txt) und gehört nicht zu base")
    return bad


class Befehle(unittest.TestCase):
    def test_packages_are_installed(self):
        self.assertEqual(list_problems(befehle.read_list(), listed()), [])

    @unittest.skipUnless(any(shutil.which(n) for n in ("luajit", "lua5.1", "lua")), "kein Lua-Interpreter")
    def test_every_called_program_listed(self):
        found = befehle.collect()
        self.assertIn("hyprctl", found)    # Sammler funktioniert noch
        self.assertIn("cliphist", found)
        self.assertIn("restic", found)     # aus bin/backup (Shell-Skript)
        self.assertNotIn("log_info", found)   # Funktion aus dem eingebundenen log.sh
        self.assertIn("docs/abnahme.toml:firewall-syntax", found["nft"])   # Abnahme-Katalog
        known = set(befehle.read_list())
        missing = [f"{c} (z. B. {sorted(w)[0]})" for c, w in sorted(found.items()) if c not in known]
        self.assertEqual(missing, [], "in packages/befehle.txt eintragen (befehl paket)")

    def test_no_duplicates(self):
        seen = []
        for line in (PACKAGES / "befehle.txt").read_text(encoding="utf-8").splitlines():
            f = line.split("#", 1)[0].split()
            if f:
                self.assertNotIn(f[0], seen, f"{f[0]} doppelt")
                seen.append(f[0])

    def test_list_problems(self):
        out = list_problems({"a": ("pa", ""), "b": ("grep", ""), "c": ("python", "fehlt"), "d": ("python", "pb"),
                             "e": ("", "")}, {"pa", "pb"})
        self.assertEqual([p.split(":")[0] for p in out], ["c", "e"])

    def test_read_list(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "b.txt"
            p.write_text("# Kopf\nqs quickshell\npython3  python  python-dateutil  # Kommentar\n\n")
            self.assertEqual(befehle.read_list(p), {"qs": ("quickshell", ""), "python3": ("python", "python-dateutil")})


class ShellParser(unittest.TestCase):
    def test_simple_and_chains(self):
        self.assertEqual(befehle.shell_commands("brightnessctl -q set +5% && qs ipc call osd brightness"),
                         {"brightnessctl", "qs"})
        self.assertEqual(befehle.shell_commands("A=1 B=2 setsid foo -x | bar; baz 2>&1 >/dev/null"),
                         {"foo", "bar", "baz"})

    def test_nested(self):
        self.assertEqual(befehle.shell_commands("W=$(readlink -e x || echo y); ~/.config/matugen/wallpaper.sh \"$W\""),
                         {"readlink"})
        self.assertEqual(befehle.shell_commands("alacritty --class t -e bash -c 'yay -Syu; read -rsn1'"),
                         {"alacritty", "bash", "yay"})
        self.assertEqual(befehle.shell_commands('x="$(xdg-user-dir PICTURES)/a"'), {"xdg-user-dir"})

    def test_keywords_case_functions(self):
        self.assertEqual(befehle.shell_commands("if [ \"$(hyprctl getoption x | jq -r .str)\" = m ]; then L=d; fi"),
                         {"hyprctl", "jq"})
        self.assertEqual(befehle.shell_commands("case $x in a|b) foo;; *) bar | baz ;; esac"), {"foo", "bar", "baz"})
        self.assertEqual(befehle.shell_commands("f() { curl x; }\nf\ncommand -v satty >/dev/null"), {"curl", "satty"})
        self.assertEqual(befehle.shell_commands("/usr/bin/gnome-keyring-daemon --start  # Kommentar mit 'x"),
                         {"gnome-keyring-daemon"})

    def test_expansions_arrays_arithmetic(self):
        self.assertEqual(befehle.shell_commands('snap=${2:?--snapshot braucht eine ID}; shift; foo'), {"foo"})
        self.assertEqual(befehle.shell_commands("n=$((n + 1)); (( n > 3 )) && bar"), {"bar"})
        self.assertEqual(befehle.shell_commands('args=(\n  --host "x y"\n  eins zwei\n)\nbaz "${args[@]}"'), {"baz"})
        self.assertEqual(befehle.shell_commands('"${CMD}" -x; for f in a b; do break; done'), set())

    def test_sourced_functions(self):
        funcs = befehle.sourced_functions('LOG_TOOL=x source "$HOME/.config/scripts/log.sh"\nlog_info hi')
        self.assertIn("log_info", funcs)
        self.assertEqual(befehle.sourced_functions('source "$CONF"'), set())

    def test_shell_files(self):
        files = befehle.shell_files()
        self.assertIn("bin/.local/bin/backup", files)
        self.assertIn("quickshell/.config/quickshell/scripts/record.sh", files)
        self.assertFalse([f for f in files if f.startswith(befehle.SHELL_SKIP)])


if __name__ == "__main__":
    unittest.main()
