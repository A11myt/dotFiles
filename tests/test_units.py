"""systemd-User-Units der stow-Pakete (statisch) und unit-failed (gegen Attrappen).

Laufen lassen lassen sich die Units hier nicht; geprüft wird, dass sie zusammenpassen:
OnFailure überall, Timer ↔ Service, ExecStart-Ziele existieren, install.sh (system/UNITS) aktiviert alles,
und – wenn vorhanden – `systemd-analyze verify` meldet nichts.
"""
import configparser
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import _env

ROOT = _env.ROOT
BIN = ROOT / "bin/.local/bin"
FAKES = ROOT / "tests/fakes"
UNITS = sorted(p for p in ROOT.glob("*/.config/systemd/user/*") if p.suffix in (".service", ".timer"))
NOTIFY = "notify-failure@.service"


def parse(p: Path) -> configparser.ConfigParser:
    c = configparser.ConfigParser(strict=False, interpolation=None, delimiters=("=",))
    c.optionxform = str
    c.read(p)
    return c


class Units(unittest.TestCase):
    def test_units_gefunden(self):
        names = {p.name for p in UNITS}
        self.assertIn("backup.service", names)
        self.assertIn(NOTIFY, names)

    def test_jeder_dienst_meldet_fehlschlag(self):
        for p in UNITS:
            if p.suffix != ".service" or p.name == NOTIFY:
                continue
            with self.subTest(unit=p.name):
                self.assertEqual(parse(p).get("Unit", "OnFailure", fallback=""), "notify-failure@%n.service")

    def test_timer_hat_dienst(self):
        for p in UNITS:
            if p.suffix != ".timer":
                continue
            with self.subTest(unit=p.name):
                target = parse(p).get("Timer", "Unit", fallback=p.stem + ".service")
                self.assertTrue((p.parent / target).exists(), f"{target} fehlt neben {p.name}")

    def test_execstart_ziele_existieren(self):
        for p in UNITS:
            for key in ("ExecStart", "ExecCondition", "ExecStartPre", "ExecStopPost"):
                cmd = parse(p).get("Service", key, fallback="") if p.suffix == ".service" else ""
                m = re.match(r"-?%h/\.local/bin/(\S+)", cmd)
                if not m:
                    continue
                with self.subTest(unit=p.name, key=key):
                    self.assertTrue(os.access(BIN / m.group(1), os.X_OK), f"{m.group(1)} fehlt in bin/")

    def test_install_sh_aktiviert_alles_mit_install_abschnitt(self):
        """install.sh --system aktiviert, was in system/UNITS steht (Ebene user)."""
        enabled = {f[1] for line in (ROOT / "system/UNITS").read_text().splitlines()
                   if len(f := line.split("#", 1)[0].split()) >= 2 and f[0] == "user"}
        for p in UNITS:
            if not parse(p).has_section("Install"):
                continue
            with self.subTest(unit=p.name):
                self.assertIn(p.name, enabled)

    def test_totmannschalter_pulse(self):
        """Backup, Prüfung und Wache melden Start und Ergebnis; ein Puls-Fehler (-) lässt den Dienst nie scheitern."""
        for name in ("backup", "backup-verify", "dotdoctor-watch"):
            p = next(u for u in UNITS if u.name == f"{name}.service")
            with self.subTest(unit=p.name):
                svc = parse(p)["Service"]
                self.assertEqual(svc.get("ExecStartPre"), f"-%h/.local/bin/fernmeldung puls {name} start")
                self.assertEqual(svc.get("ExecStopPost"), f"-%h/.local/bin/fernmeldung puls {name} --systemd")

    @unittest.skipUnless(shutil.which("systemd-analyze"), "systemd-analyze fehlt")
    def test_systemd_analyze_verify(self):
        with tempfile.TemporaryDirectory() as d:
            units, binl = Path(d, "units"), Path(d, "bin")
            units.mkdir()
            binl.mkdir()
            for b in BIN.iterdir():
                (binl / b.name).symlink_to(b)
            for p in UNITS:
                (units / p.name).write_text(p.read_text().replace("%h/.local/bin", str(binl)))
            files = sorted(str(u) for u in units.iterdir())
            r = subprocess.run(["systemd-analyze", "--user", "verify", "--man=no", *files], capture_output=True,
                               text=True, env={**os.environ, "SYSTEMD_UNIT_PATH": f"{units}:"}, timeout=60)
            # auch Warnungen („Unknown key …, ignoring“) zählen – systemd ignoriert solche Zeilen still
            out = "\n".join(l for l in (r.stdout + r.stderr).splitlines()
                            if "Failed to connect" not in l and "bus" not in l.lower())
            self.assertEqual((r.returncode, out), (0, ""))


class UnitFailed(unittest.TestCase):
    def test_meldet_mit_logzeilen(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            (home / ".config/scripts").mkdir(parents=True)
            (home / ".config/scripts/log.sh").symlink_to(ROOT / "scripts/.config/scripts/log.sh")
            env = {"HOME": d, "PATH": f"{FAKES}:{os.environ['PATH']}",
                   "FAKE_JOURNAL": "backup: restic backup (Exit 1)", "FAKE_DESCRIPTION": "Tägliches Backup"}
            r = subprocess.run([str(BIN / "unit-failed"), "backup.service"], env=env, capture_output=True,
                               text=True, timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)
            note = (home / "notify.log").read_text()
            self.assertIn("Fehlgeschlagen: Tägliches Backup", note)
            self.assertIn("restic backup (Exit 1)", note)
            self.assertIn("journalctl --user -u backup.service", note)
            logs = list((home / ".logs/unit-failed").glob("*.log"))
            self.assertEqual(len(logs), 1)
            self.assertIn("[ERROR] backup.service fehlgeschlagen", logs[0].read_text())

    def test_fernmeldung_bekommt_den_fehlschlag(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            (home / ".config/scripts").mkdir(parents=True)
            (home / ".config/scripts/log.sh").symlink_to(ROOT / "scripts/.config/scripts/log.sh")
            fake = home / "fern"
            fake.write_text('#!/bin/sh\nfor a; do printf "%s\\n" "$a"; done > "$HOME/fern.args"\nexit 3\n')
            fake.chmod(0o755)
            env = {"HOME": d, "PATH": f"{FAKES}:{os.environ['PATH']}", "FERNMELDUNG": str(fake),
                   "FAKE_JOURNAL": "restic: Exit 1", "FAKE_DESCRIPTION": "Tägliches Backup"}
            r = subprocess.run([str(BIN / "unit-failed"), "backup.service"], env=env, capture_output=True,
                               text=True, timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)   # nicht eingerichtet (Exit 3) stört nicht
            args = (home / "fern.args").read_text()
            for part in ("senden", "--prio\ndringend", "--quelle\ndienst", "dienst|backup.service",
                         "Fehlgeschlagen: Tägliches Backup", "restic: Exit 1"):
                self.assertIn(part, args)


if __name__ == "__main__":
    unittest.main()
