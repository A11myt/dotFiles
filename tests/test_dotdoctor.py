"""dotdoctor: Abschnitt „Backup“ (backup_findings) mit Wegwerf-$HOME und Timer-Attrappe."""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import _env

_loader = importlib.machinery.SourceFileLoader("dotdoctor", str(_env.ROOT / "bin/.local/bin/dotdoctor"))
_spec = importlib.util.spec_from_loader("dotdoctor", _loader)
dotdoctor = importlib.util.module_from_spec(_spec)
_loader.exec_module(dotdoctor)

NOW = 1_800_000_000.0
DAY = 86400


class BackupFindings(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name)
        self.state = self.home / ".local/state/backup"
        self.state.mkdir(parents=True)
        (self.home / ".config/backup").mkdir(parents=True)
        (self.home / ".config/backup/config").write_text("RESTIC_REPOSITORY=x\n")
        self.timers = {"backup.timer", "backup-verify.timer"}

    def last_success(self, days_ago: float) -> None:
        p = self.state / "last-success"
        p.write_text("2026-12-01T03:00:00+01:00\n")
        t = NOW - days_ago * DAY
        os.utime(p, (t, t))

    def verify(self, days_ago: float, ok: bool = True, **extra) -> None:
        v = {"time": NOW - days_ago * DAY, "ok": ok, "msg": "ok" if ok else "Inhalt weicht ab: /x",
             "files": 5, "compared": 3, "subset": "1%", "seconds": 40, **extra}
        (self.state / "last-verify").write_text(json.dumps(v))

    def findings(self) -> list[tuple[str, str, str]]:
        return dotdoctor.backup_findings(self.home, NOW, lambda t: t in self.timers)

    def states(self) -> list[str]:
        return [f[0] for f in self.findings()]

    def test_nicht_eingerichtet(self):
        (self.home / ".config/backup/config").unlink()
        f = self.findings()
        self.assertEqual(len(f), 1)
        self.assertEqual(f[0][0], "warn")
        self.assertIn("kein Backup", f[0][1])

    def test_alles_gut(self):
        self.last_success(0.5)
        self.verify(10)
        f = self.findings()
        self.assertEqual([s for s, _, _ in f], ["ok", "ok", "ok"])
        self.assertIn("vor 0.5 Tagen", f[0][1])
        self.assertIn("5 Dateien wiederhergestellt, 3 mit Original verglichen (1% der Daten)", f[1][1])

    def test_backup_alter_warnt_dann_fehler(self):
        self.verify(1)
        self.last_success(4)
        self.assertEqual(self.states()[0], "warn")
        self.last_success(15)
        self.assertEqual(self.states()[0], "fail")
        self.assertIn("backup.timer", self.findings()[0][2])

    def test_nie_gelaufen_nie_geprueft(self):
        f = self.findings()
        self.assertEqual([s for s, _, _ in f], ["warn", "warn", "ok"])
        self.assertIn("noch nie erfolgreich", f[0][1])
        self.assertIn("noch nie probeweise", f[1][1])

    def test_pruefung_fehlgeschlagen(self):
        self.last_success(1)
        self.verify(2, ok=False)
        state, msg, detail = self.findings()[1]
        self.assertEqual(state, "fail")
        self.assertIn("fehlgeschlagen", msg)
        self.assertIn("Inhalt weicht ab: /x", detail)

    def test_pruefung_veraltet(self):
        self.last_success(1)
        self.verify(50)
        self.assertEqual(self.states()[1], "warn")

    def test_pruefung_unlesbar(self):
        self.last_success(1)
        for text in ("{kaputt", "[]", '{"time": 1}'):
            with self.subTest(text=text):
                (self.state / "last-verify").write_text(text)
                state, msg, _ = self.findings()[1]
                self.assertEqual(state, "warn")
                self.assertIn("unlesbar", msg)

    def test_timer_aus(self):
        self.last_success(1)
        self.verify(1)
        self.timers = {"backup.timer"}
        state, msg, _ = self.findings()[-1]
        self.assertEqual(state, "warn")
        self.assertIn("backup-verify.timer", msg)
        self.assertNotIn("backup.timer,", msg)

    def test_report_zaehlt_fehler_und_landet_im_json(self):
        p = self.state / "last-success"
        p.write_text("x")
        t = time.time() - 20 * DAY     # check_backup rechnet mit der echten Uhr
        os.utime(p, (t, t))
        dotdoctor.RESULTS.clear()
        dotdoctor.failures = 0
        orig = dotdoctor.HOME, dotdoctor.sh, dotdoctor.JSON
        self.addCleanup(lambda: [setattr(dotdoctor, k, v) for k, v in zip(("HOME", "sh", "JSON"), orig)])
        dotdoctor.JSON = True
        dotdoctor.HOME = self.home
        dotdoctor.sh = lambda cmd: (0, "")
        dotdoctor.check_backup()
        self.assertEqual(dotdoctor.failures, 1)
        self.assertTrue(all(r["section"] == "Backup" for r in dotdoctor.RESULTS))
        self.assertEqual(dotdoctor.RESULTS[0]["state"], "fail")


def result(state: str, msg: str, section: str = "Backup", detail: tuple = ()) -> dict:
    return {"section": section, "state": state, "msg": msg, "detail": list(detail)}


class NewProblems(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.file = Path(d.name) / "state/watch.json"

    def new(self, *results: dict) -> list[str]:
        return [r["msg"] for r in dotdoctor.new_problems(list(results), self.file)]

    def test_erst_neu_dann_still(self):
        r = result("warn", "letztes Backup vor 4 Tagen")
        self.assertEqual(self.new(r, result("ok", "Timer aktiv")), ["letztes Backup vor 4 Tagen"])
        self.assertEqual(self.new(result("warn", "letztes Backup vor 5 Tagen")), [])   # nur das Alter ist anders

    def test_verschaerfung_wird_gemeldet(self):
        self.new(result("warn", "letztes Backup vor 4 Tagen"))
        self.assertEqual(self.new(result("fail", "letztes Backup vor 15 Tagen")), ["letztes Backup vor 15 Tagen"])

    def test_wiederkehr_nach_behebung(self):
        r = result("fail", "fehlgeschlagene Dienste", "Dienste", ("backup.service loaded failed",))
        self.assertEqual(len(self.new(r)), 1)
        self.assertEqual(self.new(result("ok", "keine fehlgeschlagenen Dienste", "Dienste")), [])
        self.assertEqual(len(self.new(r)), 1)

    def test_anderer_dienst_ist_neu(self):
        self.new(result("warn", "fehlgeschlagene Dienste", "Dienste", ("a.service failed",)))
        self.assertEqual(len(self.new(result("warn", "fehlgeschlagene Dienste", "Dienste", ("b.service failed",)))), 1)

    def test_kaputte_zustandsdatei(self):
        self.file.parent.mkdir(parents=True)
        for text in ("{kaputt", "42"):
            with self.subTest(text=text):
                self.file.write_text(text)
                self.assertEqual(self.new(result("warn", "x")), ["x"])


class Watch(unittest.TestCase):
    """dotdoctor --notify als Prozess: Wegwerf-$HOME, Attrappen für systemctl und notify-send."""

    def run_watch(self, home: Path) -> subprocess.CompletedProcess:
        env = {"HOME": str(home), "PATH": f"{_env.ROOT / 'tests/fakes'}:{os.environ['PATH']}"}
        return subprocess.run([sys.executable, str(_env.ROOT / "bin/.local/bin/dotdoctor"), "--notify"],
                              env=env, capture_output=True, text=True, timeout=60)

    def test_meldet_einmal_und_schweigt_dann(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            (home / ".config/backup").mkdir(parents=True)
            (home / ".config/backup/config").write_text("RESTIC_REPOSITORY=x\n")
            r = self.run_watch(home)
            self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
            notes = (home / "notify.log").read_text()
            self.assertIn("Backup: Backup eingerichtet, aber noch nie erfolgreich gelaufen", notes)
            self.assertIn("noch nie probeweise wiederhergestellt", notes)
            self.assertTrue((home / ".local/state/dotdoctor/watch.json").exists())
            self.run_watch(home)
            self.assertEqual((home / "notify.log").read_text(), notes)


if __name__ == "__main__":
    unittest.main()
