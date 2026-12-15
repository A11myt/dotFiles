"""Auswertung der Arch-Probe (tests/archprobe.py) ohne Netz und Container: pacman-Ausgaben, Konflikte, AUR.

Der echte Lauf gegen ein Arch-Rootfs (Download ~130 MB) läuft nur mit ARCHPROBE=1 bzw. `./check.sh --arch`.
"""
import os
import unittest

import _env
import archprobe as ap

SI = """Repository      : extra
Name            : pipewire-pulse
Version         : 1:1.4.0-1
Provides        : pulse-native-provider
Conflicts With  : pulseaudio
Replaces        : None

Name            : pulseaudio
Version         : 17.0-3
Provides        : pulse-native-provider
Conflicts With  : None

Name            : mkinitcpio
Version         : 40-1
Provides        : initramfs
Conflicts With  : mdadm<4.3-2  systemd<255
                  extra-alt

Name            : mdadm
Version         : 4.3-2
Provides        : None
Conflicts With  : None

Name            : iptables
Version         : 1:1.8.11-2
Provides        : iptables-nft
Conflicts With  : iptables-nft
"""


def fake_vercmp(pairs):
    # nur die Fälle aus SI: 4.3-2 gegen 4.3-2 → gleich
    return [0 if a == b else (-1 if a < b else 1) for a, b in pairs]


class ArchprobeAuswertung(unittest.TestCase):
    def test_fehlende_namen_und_sonstige_fehler(self):
        out = ("error: failed to reopen stdin for reading: (No such device or address)\n"
               "error: target not found: steam\nerror: target not found: lib32-vulkan-intel\n"
               "error: failed to prepare transaction (could not satisfy dependencies)\n"
               "error: database 'multilib' is not valid\n")
        r = ap.parse_pacman_errors(out)
        self.assertEqual(r["fehlt"], ["steam", "lib32-vulkan-intel"])
        self.assertEqual(r["sonst"], ["database 'multilib' is not valid"])

    def test_konflikte_auch_ueber_provides_und_mit_version(self):
        pkgs = ap.parse_si(SI)
        self.assertEqual(pkgs["mkinitcpio"]["conflicts"],
                         [("mdadm", "<", "4.3-2"), ("systemd", "<", "255"), ("extra-alt", None, None)])
        c = ap.find_conflicts(pkgs, vercmp=fake_vercmp)
        # pipewire-pulse schließt pulseaudio aus; mdadm 4.3-2 ist nicht < 4.3-2; iptables ↔ sich selbst zählt nicht
        self.assertEqual(c, ["pipewire-pulse ↔ pulseaudio"])
        pkgs["mdadm"]["version"] = "4.2-1"
        self.assertIn("mdadm ↔ mkinitcpio", ap.find_conflicts(pkgs, vercmp=fake_vercmp))

    def test_aur(self):
        info = {"a": {"Name": "a", "Maintainer": "x", "OutOfDate": None},
                "b": {"Name": "b", "Maintainer": None, "OutOfDate": 1700000000},
                "yay": {"Name": "yay", "Maintainer": "x"}}
        r = ap.check_aur(["a", "b", "weg", "yay"], info, in_repos={"a", "yay"})
        self.assertEqual(r["fehlt"], ["weg"])
        self.assertEqual(r["verwaist"], ["b"])
        self.assertEqual(r["veraltet"], ["b"])
        self.assertEqual(r["in_repos"], ["a"])   # yay selbst ist die Ausnahme (bootstrappt install.sh)
        self.assertFalse(r["ok"])

    def test_befehle(self):
        entries = {"gtk-update-icon-cache": ("gtk3", "blueman"), "ls": ("coreutils", ""), "matugen": ("matugen-bin", ""),
                   "obsidian": ("md.obsidian.Obsidian", ""), "weg": ("weg", ""), "nft": ("nftables", ""),
                   "/usr/lib/x/agent": ("polkit-x", "")}
        owners = {"usr/bin/gtk-update-icon-cache": {"gtk-update-icon-cache"}, "usr/bin/ls": {"coreutils"},
                  "usr/bin/matugen": {"matugen"}, "usr/bin/nft": {"nftables"}, "usr/lib/x/agent": {"polkit-x"}}
        r = ap.check_befehle(entries, owners, closure={"coreutils", "gtk-update-icon-cache", "polkit-x"},
                             aur={"matugen-bin"}, flatpak={"md.obsidian.Obsidian"})
        self.assertEqual(r["falsches_paket"], ["gtk-update-icon-cache: kommt aus gtk-update-icon-cache, nicht aus gtk3"])
        self.assertEqual([m.split(":")[0] for m in r["nicht_installiert"]], ["nft"])
        self.assertEqual([m.split(":")[0] for m in r["unbekannt"]], ["weg"])
        self.assertEqual([m.split(":")[0] for m in r["hinweis"]], ["matugen"])   # nur Hinweis, kein Fehler
        self.assertEqual(ap.command_path("/usr/lib/x/agent"), ["usr/lib/x/agent"])
        self.assertEqual(ap.command_path("nft"), ["usr/bin/nft", "usr/sbin/nft"])

    def test_flatpak(self):
        katalog = {("summary", "a"): {}, ("appstream", "a"): {}, ("summary", "alt"): {}}
        r = ap.check_flatpak(["a", "alt", "weg"], lookup=lambda k, i: katalog.get((k, i)))
        self.assertEqual(r, {"fehlt": ["weg"], "eol": ["alt"]})

    def test_system_hilfen(self):
        pam = (_env.ROOT / "system/pam.d/greetd").read_text()
        self.assertIn("pam_gnome_keyring.so", ap.pam_modules(pam))
        self.assertNotIn("pam_securetty.so", ap.pam_modules("# auth required pam_securetty.so\n"))
        out = ("   unverändert: /etc/a\n   neu: /etc/b\n   aktualisiert: /etc/c (alte Fassung: /etc/c.vor-install)\n"
               "   vorhanden, bleibt: /etc/d\n")
        self.assertEqual([l.split(":")[0] for l in ap.install_changes(out)], ["neu", "aktualisiert"])
        self.assertIn(("system", "greetd.service"), ap.units())
        self.assertTrue(all(dst.startswith("/etc/") for _, dst, _ in ap.manifest()))

    def test_absturz_erkennen(self):
        out = ("  ✓ Links öffnen mit bash: line 1: xdg-mime: command not found\n  ⚠ 45 Programme fehlen\n"
               "Traceback (most recent call last):\n/x/y: line 3: z: unbound variable\n")
        self.assertEqual(len(ap.crash_lines(out)), 3)
        self.assertEqual(ap.crash_lines("  ⚠ kein Backup von ~ eingerichtet\n"), [])

    def test_bericht(self):
        res = [("pakete", 0, "\x1b[32m✓\x1b[0m pkglist.txt löst sich auf\n\x1b[33m⚠\x1b[0m aur.txt: x verwaist\n"),
               ("system", 1, "\x1b[31m✗\x1b[0m nft -c -f /etc/nftables.conf:\n/etc/nftables.conf:39: Error\n"),
               ("home", 2, "archprobe: Probe nicht möglich: kein Netz\n")]
        md = ap.bericht(res, "Repo-Stand abc")
        self.assertIn("| `pakete` | ✓ grün |", md)
        self.assertIn("| `system` | ✗ Befund |", md)
        self.assertIn("| `home` | – nicht möglich |", md)
        self.assertIn("- ⚠ aur.txt: x verwaist", md)
        self.assertIn("/etc/nftables.conf:39: Error", md)   # Details zum Befund im Codeblock
        self.assertNotIn("\x1b", md)

    def test_pacman_conf_fuer_container(self):
        conf = (_env.ROOT / "system/pacman/pacman.conf").read_text()
        out = ap.pacman_conf_for_probe(conf)
        self.assertNotRegex(out, r"(?m)^DownloadUser")
        self.assertIn("[options]\nDisableSandboxFilesystem\nDisableSandboxSyscalls\n", out)
        self.assertRegex(out, r"(?m)^\[multilib\]$")   # Repos bleiben wie auf dem Rechner

    def test_paketlisten_lesen(self):
        names = ap.listed(_env.ROOT / "packages/pkglist.txt")
        self.assertIn("base", names)
        self.assertFalse([n for n in names if " " in n or n.startswith("#")])

    def test_pruefsumme_aus_liste(self):
        sums = "abc  archlinux-x86_64.iso\nDEF  archlinux-bootstrap-x86_64.tar.zst\n"
        self.assertEqual(ap.expected_sha(sums), "def")
        with self.assertRaises(ap.ProbeUnmoeglich):
            ap.expected_sha("abc  andere.iso\n")


class ArchprobeHw(unittest.TestCase):
    def test_hw_listen_einzeln_und_zusammen(self):
        calls = []

        def resolve(pkgs):
            calls.append(sorted(pkgs))
            fehlt = [p for p in pkgs if p == "gibtsnicht"]
            konflikt = ["a und b"] + (["nvidia-utils und x"] if "nvidia-utils" in pkgs else [])
            return {"fehlt": fehlt, "konflikt": konflikt, "ziele": 100 + len(pkgs)}

        hw = {"cpu-intel": ["intel-ucode"], "gpu-nvidia": ["nvidia-utils", "gibtsnicht", "git"]}
        res = ap.check_hw(["git"], {"konflikt": ["a und b"], "ziele": 101}, hw, resolve)
        self.assertEqual(sorted(res), ["hw/ alle zusammen", "hw/cpu-intel.txt", "hw/gpu-nvidia.txt"])
        self.assertEqual(res["hw/cpu-intel.txt"], {"fehlt": [], "konflikt": [], "ziele": 1, "ok": True})
        self.assertEqual(res["hw/gpu-nvidia.txt"]["fehlt"], ["gibtsnicht"])
        self.assertEqual(res["hw/gpu-nvidia.txt"]["konflikt"], ["nvidia-utils und x"])   # nur, was neu ist
        self.assertFalse(res["hw/ alle zusammen"]["ok"])
        self.assertIn(["gibtsnicht", "git", "intel-ucode", "nvidia-utils"], calls)    # git nicht doppelt

    def test_repo_hat_hw_listen(self):
        self.assertIn("gpu-intel", ap.hw_lists())


class Schalter(unittest.TestCase):
    def test_nur_der_echte_lauf_haengt_an_archprobe(self):
        """Der Schalter stand nach einer Einfügung über der falschen Klasse: Der echte Lauf (Netz, ~2 min) lief in
        jedem Unit-Test-Lauf und flackerte bei Netzfehlern, die reinen Auswertungs-Tests wurden übersprungen."""
        self.assertFalse(getattr(ArchprobeHw, "__unittest_skip__", False))
        if os.environ.get("ARCHPROBE") != "1":
            self.assertTrue(getattr(ArchprobeEcht, "__unittest_skip__", False))


@unittest.skipUnless(os.environ.get("ARCHPROBE") == "1", "echter Arch-Lauf nur mit ARCHPROBE=1 (./check.sh --arch)")
class ArchprobeEcht(unittest.TestCase):
    def test_pakete(self):
        self.assertEqual(ap.main(["pakete"]), 0)

    def test_befehle(self):
        self.assertEqual(ap.main(["befehle"]), 0)

    def test_system(self):
        self.assertEqual(ap.main(["system"]), 0)

    def test_home(self):
        self.assertEqual(ap.main(["home"]), 0)

    def test_bootstrap(self):
        self.assertEqual(ap.main(["bootstrap"]), 0)


if __name__ == "__main__":
    unittest.main()
