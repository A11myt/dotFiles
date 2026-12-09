"""dotdoctor, Abschnitt „Sicherheit“: Rechte privater Dateien, SSH-Schlüssel, ss-Ausgabe, sshd-Config, Befunde."""
import base64
import os
import time
import importlib.machinery
import importlib.util
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import _env

_loader = importlib.machinery.SourceFileLoader("dotdoctor_sec", str(_env.ROOT / "bin/.local/bin/dotdoctor"))
_spec = importlib.util.spec_from_loader("dotdoctor_sec", _loader)
dd = importlib.util.module_from_spec(_spec)
_loader.exec_module(dd)


B, E = "-----BEGIN ", "-----END "      # getrennt, damit der Secret-Hook die Attrappen nicht für Schlüssel hält


def openssh_key(cipher: str) -> str:
    raw = b"openssh-key-v1\0" + len(cipher).to_bytes(4, "big") + cipher.encode() + b"\0" * 40
    b = base64.b64encode(raw).decode()
    return B + "OPENSSH PRIVATE KEY-----\n" + b + "\n" + E + "OPENSSH PRIVATE KEY-----\n"


class Home(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name)
        self.home.chmod(0o700)

    def put(self, rel: str, text: str, mode: int) -> Path:
        p = self.home / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.parent.chmod(0o700)
        p.write_text(text)
        p.chmod(mode)
        return p

    def findings(self):
        return dd.home_security_findings(self.home)

    def test_alles_privat(self):
        self.put(".ssh/id_ed25519", openssh_key("aes256-ctr"), 0o600)
        self.put(".ssh/id_ed25519.pub", "ssh-ed25519 AAAA x", 0o644)
        self.put(".ssh/known_hosts", "x", 0o644)
        self.put(".local/share/quickshell/mail.json", "{}", 0o600)
        f = self.findings()
        self.assertEqual([s for s, *_ in f], ["ok", "ok"])
        self.assertIn("Passphrase (1)", f[1][1])

    def test_offene_rechte_und_reparatur(self):
        self.put(".local/share/quickshell/mail.json", "{}", 0o644)
        self.put(".ssh/deploy", openssh_key("aes256-ctr"), 0o644)     # Name egal, Kopf zählt
        (self.home / ".ssh").chmod(0o755)
        f = self.findings()
        self.assertEqual(f[0][0], "fail")
        self.assertIn("3 private Dateien/Ordner", f[0][1])
        self.assertIn("chmod 600 ~/.local/share/quickshell/mail.json  (jetzt 644)", f[0][2])
        self.assertIn("chmod 700 ~/.ssh", f[0][2])
        done = dd.fix_permissions(self.home)
        self.assertEqual(len(done), 3)
        self.assertEqual((self.home / ".ssh/deploy").stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.findings()[0][0], "ok")
        self.assertEqual(dd.fix_permissions(self.home), [])

    def test_nur_lesbarer_ordner_ist_warnung(self):
        self.home.chmod(0o755)
        f = self.findings()
        self.assertEqual(f[0][0], "warn")
        self.assertIn("chmod 700 ~ ", f[0][2])

    def test_schluessel_ohne_passphrase(self):
        self.put(".ssh/id_ed25519", openssh_key("none"), 0o600)
        f = self.findings()
        self.assertEqual(f[-1][0], "warn")
        self.assertIn("ohne Passphrase: id_ed25519", f[-1][1])

    def test_git_credentials(self):
        self.put(".git-credentials", "https://u:t@github.com", 0o600)
        self.assertTrue(any("Klartext" in m for _, m, _ in self.findings()))

    def test_pem_formate(self):
        self.assertFalse(dd.key_protected(B + "RSA PRIVATE KEY-----\nMII\n"))
        self.assertTrue(dd.key_protected(B + "RSA PRIVATE KEY-----\nProc-Type: 4,ENCRYPTED\n"))
        self.assertTrue(dd.key_protected(B + "ENCRYPTED PRIVATE KEY-----\nMII\n"))
        self.assertIsNone(dd.key_protected(B + "OPENSSH PRIVATE KEY-----\n!!!\n"))

    @unittest.skipUnless(shutil.which("ssh-keygen"), "ssh-keygen fehlt")
    def test_echte_schluessel(self):
        for pw, want in (("", False), ("geheim123", True)):
            p = self.home / f"k{len(pw)}"
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", pw, "-f", str(p)], check=True)
            self.assertIs(dd.key_protected(p.read_text()), want)


SS = """\
udp UNCONN 0      0                               0.0.0.0:5355 0.0.0.0:*
udp UNCONN 0      0                         127.0.0.53%lo:53   0.0.0.0:*
udp UNCONN 0      0      [fe80::be24:11ff:fe51:f9c3]%eth0:546     [::]:*
udp UNCONN 0      0                     0.0.0.0%wlan0:68   0.0.0.0:*
tcp LISTEN 0      5                               0.0.0.0:8080 0.0.0.0:* users:(("python3",pid=1652421,fd=7))
tcp LISTEN 0      128                                [::1]:631    [::]:*
tcp LISTEN 0      128                                 [::]:22     [::]:*
tcp LISTEN 0      128                                    *:1716       *:* users:(("kdeconnectd",pid=9,fd=3))
"""


class System(unittest.TestCase):
    def test_parse_listening(self):
        got = dd.parse_listening(SS)
        self.assertIn(("tcp", "0.0.0.0", 8080, "python3"), got)
        self.assertIn(("tcp", "::", 22, ""), got)
        self.assertIn(("tcp", "*", 1716, "kdeconnectd"), got)
        self.assertNotIn(631, [p for *_, p, _ in got])
        self.assertNotIn(53, [p for *_, p, _ in got])

    def findings(self, units=(), ss=SS, enc=None, sshd=None, locker=True):
        return dd.system_security_findings(lambda u: u in units, dd.parse_listening(ss),
                                           enc or {"/": True}, sshd or {}, locker)

    def by(self, f, text):
        hits = [x for x in f if text in x[1]]
        self.assertEqual(len(hits), 1, f)
        return hits[0]

    def test_ohne_firewall(self):
        f = self.findings()
        self.assertEqual(self.by(f, "keine Firewall")[0], "warn")
        ports = self.by(f, "lauschen im Netz")
        self.assertEqual(ports[0], "warn")
        self.assertIn("4 Ports", ports[1])                  # 5355, 8080, 22, 1716 – DHCP zählt nicht
        self.assertIn("tcp 8080 (python3)", ports[2])

    def test_mit_firewall(self):
        f = self.findings(units={"nftables.service"})
        self.assertEqual(self.by(f, "Firewall aktiv")[:2], ("ok", "Firewall aktiv (nftables)"))
        self.assertEqual(self.by(f, "Firewall filtert")[0], "ok")

    def test_keine_ports(self):
        f = self.findings(ss="udp UNCONN 0 0 0.0.0.0%wlan0:68 0.0.0.0:*\n")
        self.assertEqual(self.by(f, "keine Dienste")[0], "ok")

    def test_sshd(self):
        self.assertFalse([x for x in self.findings() if "SSH" in x[1]])
        f = self.findings(units={"sshd.service"})
        self.assertIn("PasswordAuthentication no", self.by(f, "SSH-Server")[2])
        f = self.findings(units={"sshd.service"}, sshd={"passwordauthentication": "no"})
        self.assertEqual(self.by(f, "SSH-Server")[0], "ok")
        f = self.findings(units={"sshd.service"}, sshd={"passwordauthentication": "no", "permitrootlogin": "yes"})
        self.assertIn("PermitRootLogin no", self.by(f, "SSH-Server")[2])

    def test_sshd_config_erster_treffer(self):
        with tempfile.TemporaryDirectory() as d:
            etc = Path(d)
            (etc / "sshd_config.d").mkdir()
            (etc / "sshd_config.d/10-haertung.conf").write_text("PasswordAuthentication no\n")
            (etc / "sshd_config").write_text("Include /etc/ssh/sshd_config.d/*.conf\n#PermitRootLogin yes\n"
                                             "PasswordAuthentication yes\nUsePAM yes\nMatch User x\n  PermitRootLogin yes\n")
            o = dd.sshd_options(etc)
        self.assertEqual(o["passwordauthentication"], "no")
        self.assertEqual(o["usepam"], "yes")
        self.assertNotIn("permitrootlogin", o)
        self.assertNotIn("include", o)

    def test_verschluesselung_und_sperre(self):
        f = self.findings(enc={"/": False, "/home": None}, locker=False)
        self.assertEqual(self.by(f, "unverschlüsselt")[0], "warn")
        self.assertFalse([x for x in f if "/home" in x[1]])
        self.assertEqual(self.by(f, "hypridle")[0], "warn")
        self.assertEqual(self.by(self.findings(), "verschlüsselt (LUKS)")[0], "ok")


class Sysctl(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.proc = Path(d.name)
        self.conf = _env.ROOT / "system/sysctl/99-haertung.conf"
        self.want = dd.read_sysctl_conf(self.conf)
        for k, v in self.want.items():
            f = self.proc / k.replace(".", "/")
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(v + "\n")

    def test_repo_datei_lesbar(self):
        self.assertEqual(self.want["kernel.kptr_restrict"], "2")
        self.assertGreater(len(self.want), 10)
        self.assertNotIn("net.ipv4.ip_forward", self.want)      # Docker braucht Weiterleitung
        self.assertNotIn("kernel.unprivileged_userns_clone", self.want)   # Flatpak/Chromium brauchen sie

    def test_wirksam(self):
        f = dd.sysctl_findings(self.conf, self.proc)
        self.assertEqual(f[0][0], "ok")

    def test_abweichung_und_unbekannt(self):
        (self.proc / "kernel/dmesg_restrict").write_text("0\n")
        (self.proc / "dev/tty/ldisc_autoload").unlink()
        f = dd.sysctl_findings(self.conf, self.proc)
        self.assertEqual(f[0][0], "warn")
        self.assertIn("1 von", f[0][1])
        self.assertIn("kernel.dmesg_restrict = 0 (soll 1)", f[0][2])

    def test_ohne_datei(self):
        self.assertEqual(dd.sysctl_findings(self.proc / "fehlt.conf", self.proc), [])


AUDIT = "openssl\tHigh risk\t3.4.1-1\tCVE-2025-1\ncurl\tMedium risk\t8.12.0-1\tCVE-2025-2\nlibtiff\tLow risk\t\tCVE-2025-3\n"


class Audit(unittest.TestCase):
    def test_fehlt(self):
        f = dd.audit_findings(None)
        self.assertEqual(f[0][0], "warn")
        self.assertIn("pacman -S --needed arch-audit", f[0][2])

    def test_dringend_mit_update(self):
        f = dd.audit_findings(AUDIT)
        self.assertEqual(f[0][0], "fail")
        self.assertIn("2 Pakete mit bekannter Sicherheitslücke, Update verfügbar (1 kritisch/hoch)", f[0][1])
        self.assertEqual(f[0][2].splitlines()[:2], ["sudo pacman -Syu", "openssl → 3.4.1-1 (high)"])
        self.assertEqual(f[1], ("ok", "1 Paket mit Lücke ohne Update (abwarten)", "libtiff"))

    def test_nur_mittel(self):
        f = dd.audit_findings("curl\tMedium risk\t8.12.0-1\tCVE-2025-2\n")
        self.assertEqual([x[0] for x in f], ["warn"])

    def test_sauber(self):
        self.assertEqual([x[0] for x in dd.audit_findings("")], ["ok"])

    def test_cache(self):
        with tempfile.TemporaryDirectory() as d:
            orig = dd.AUDIT_CACHE, dd.PACMAN_DB
            self.addCleanup(lambda: (setattr(dd, "AUDIT_CACHE", orig[0]), setattr(dd, "PACMAN_DB", orig[1])))
            dd.AUDIT_CACHE, dd.PACMAN_DB = Path(d) / "c/audit.txt", Path(d) / "pacman"
            dd.PACMAN_DB.mkdir()
            os.utime(dd.PACMAN_DB, (1000, 1000))
            calls = []

            def runner(out=AUDIT):
                calls.append(1)
                return out
            now = time.time()
            self.assertEqual(dd.audit_output(now, runner), AUDIT)
            self.assertEqual(dd.audit_output(now + 60, runner), AUDIT)
            self.assertEqual(len(calls), 1, "zweiter Aufruf aus dem Cache")
            self.assertEqual(dd.audit_output(now + dd.AUDIT_EVERY + 1, runner), AUDIT)
            self.assertEqual(len(calls), 2, "Cache abgelaufen")
            os.utime(dd.PACMAN_DB)                            # pacman hat etwas installiert
            os.utime(dd.AUDIT_CACHE, (now - 10, now - 10))
            dd.audit_output(now, runner)
            self.assertEqual(len(calls), 3, "nach pacman neu abfragen")
            self.assertIsNone(dd.audit_output(now + 2 * dd.AUDIT_EVERY, lambda: None))


if __name__ == "__main__":
    unittest.main()
