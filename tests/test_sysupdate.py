"""sysupdate: Vorabprüfung (Sperre, Akku, Platz, Arch-News, Snapshot, Neustart) und ein Lauf mit yay-/flatpak-Attrappen."""
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import _env

_loader = importlib.machinery.SourceFileLoader("sysupdate", str(_env.ROOT / "bin/.local/bin/sysupdate"))
_spec = importlib.util.spec_from_loader("sysupdate", _loader)
su = importlib.util.module_from_spec(_spec)
_loader.exec_module(su)

GIB = su.GIB


def states(findings):
    return [f[0] for f in findings]


class Tmp(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.tmp = Path(d.name)

    def write(self, rel, text):
        p = self.tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p


class Preflight(Tmp):
    def test_sperre(self):
        lock = self.tmp / "db.lck"
        self.assertEqual(su.lock_finding(lock)[0], "ok")
        lock.touch()
        self.assertEqual(su.lock_finding(lock)[0], "fail")

    def power(self, ac: str | None, cap: int | None):
        shutil.rmtree(self.tmp / "ps", ignore_errors=True)
        ps = self.tmp / "ps"
        ps.mkdir()
        if ac is not None:
            self.write("ps/AC/type", "Mains\n")
            self.write("ps/AC/online", ac + "\n")
        if cap is not None:
            self.write("ps/BAT0/type", "Battery\n")
            self.write("ps/BAT0/capacity", f"{cap}\n")
        return su.power_findings(ps)

    def test_akku(self):
        self.assertEqual(states(self.power("1", 10)), ["ok"])
        self.assertEqual(states(self.power("0", 10)), ["fail"])

    def test_akku_genug(self):
        self.assertEqual(states(self.power("0", 80)), ["warn"])

    def test_desktop_ohne_akku(self):
        self.assertEqual(self.power("1", None), [])

    def test_platz(self):
        free = {"/": 1 * GIB, "/boot": 100 * su.MIB}
        f = su.space_findings(lambda p: free[p], lambda p: p == "/boot")
        self.assertEqual(states(f), ["fail", "warn"])
        free = {"/": 20 * GIB}
        self.assertEqual(states(su.space_findings(lambda p: free[p], lambda p: False)), ["ok"])

    def test_news(self):
        news = [{"title": "Foo: manual intervention required", "link": "L1", "time": 200},
                {"title": "Neues Paket", "link": "L2", "time": 150},
                {"title": "Alt: manual intervention required", "link": "L0", "time": 50}]
        f = su.news_findings(news, 100, set())
        self.assertEqual(states(f), ["fail", "warn"])          # die alte Meldung zählt nicht mehr
        self.assertEqual(states(su.news_findings(news, 100, {"L1", "L2"})), ["ok", "ok"])
        self.assertEqual(states(su.news_findings([], 100, set())), ["ok"])
        self.assertEqual(states(su.news_findings(None, 100, set())), ["warn"])

    def test_news_ohne_update_im_log(self):
        with mock.patch.object(su, "last_upgrade", return_value=0):
            self.assertGreater(su.news_since(), time.time() - 15 * 86400)
        with mock.patch.object(su, "last_upgrade", return_value=123):
            self.assertEqual(su.news_since(), 123)

    def test_snapshot(self):
        hook = self.tmp / "hook"
        self.assertEqual(su.snapshot_finding((hook,))[0], "warn")
        hook.touch()
        self.assertEqual(su.snapshot_finding((hook,))[0], "ok")

    def test_neustart(self):
        self.write("mod/6.18.1-arch1-1/vmlinuz", "")
        self.assertEqual(su.reboot_pending(self.tmp / "mod", "6.18.1-arch1-1"), "")
        self.assertIn("6.18.1", su.reboot_pending(self.tmp / "mod", "6.17.9-arch1-1"))
        self.assertEqual(su.reboot_pending(self.tmp / "fehlt", "x"), "")


FAKE = """#!/bin/bash
echo "$(basename "$0") $*" >> "{log}"
{extra}
exit {rc}
"""


class Lauf(Tmp):
    """main() mit umgebogenen Systempfaden und Attrappen für yay, flatpak, systemctl."""

    def setUp(self):
        super().setUp()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.log = self.tmp / "aufrufe.log"
        self.etc = self.tmp / "etc"
        self.write("etc/alt.conf.pacnew", "")
        self.fake("yay", extra=f'touch "{self.etc}/neu.conf.pacnew"')
        self.fake("flatpak")
        self.fake("systemctl")
        self.write("pacman.log", "[2026-12-01T10:00:00+0100] [PACMAN] starting full system upgrade\n")
        self.write("hook", "")
        news = self.write("news.json", json.dumps([{"title": "Neu", "link": "L", "time": time.time()}]))
        self.state = self.tmp / "state"
        patches = [mock.patch.object(su, k, v) for k, v in {
            "PACMAN_LOCK": self.tmp / "db.lck", "PACMAN_LOG": self.tmp / "pacman.log", "MODULES": self.tmp / "mod",
            "POWER_SUPPLY": self.tmp / "ps", "ETC": self.etc, "AUTOSNAP": (self.tmp / "hook",),
            "STATE": self.state}.items()]
        patches.append(mock.patch.dict(os.environ, {"PATH": f"{self.bin}:/usr/bin:/bin", "SYSUPDATE_NEWS": str(news)}))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def fake(self, name, rc=0, extra=""):
        p = self.bin / name
        p.write_text(FAKE.format(log=self.log, rc=rc, extra=extra))
        p.chmod(0o755)

    def main(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = su.main(list(args))
        return rc, out.getvalue()

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_check_aendert_nichts(self):
        rc, out = self.main("--check")
        self.assertEqual(rc, 0, out)
        self.assertIn("Arch-News", out)
        self.assertFalse(any(c.startswith(("yay", "flatpak")) for c in self.calls()))

    def test_check_json(self):
        rc, out = self.main("--check", "--json")
        data = json.loads(out)
        self.assertFalse(data["blocked"])
        self.assertIn("warn", [r["state"] for r in data["results"]])

    def test_update(self):
        rc, out = self.main("--ja")
        self.assertEqual(rc, 0, out)
        self.assertEqual([c for c in self.calls() if not c.startswith("systemctl")],
                         ["yay -Syu", "flatpak update --noninteractive"])
        last = json.loads((self.state / "last.json").read_text())
        self.assertTrue(last["ok"])
        self.assertEqual(last["newPacnew"], [str(self.etc / "neu.conf.pacnew")])
        self.assertEqual(len(last["pacnew"]), 2)

    def test_fehlschlag_stoppt(self):
        self.fake("yay", rc=1)
        rc, out = self.main("--ja")
        self.assertEqual(rc, 1)
        self.assertNotIn("flatpak update --noninteractive", self.calls())
        self.assertFalse(json.loads((self.state / "last.json").read_text())["ok"])

    def test_sperre_blockiert(self):
        (self.tmp / "db.lck").touch()
        rc, out = self.main("--ja")
        self.assertEqual(rc, 1)
        self.assertNotIn("yay -Syu", self.calls())
        self.assertFalse((self.state / "last.json").exists())
        rc, out = self.main("--ja", "--trotzdem")
        self.assertEqual(rc, 0, out)
        self.assertTrue(json.loads((self.state / "last.json").read_text())["forced"])

    def test_eingriff_bis_gelesen(self):
        news = self.tmp / "news.json"
        news.write_text(json.dumps([{"title": "x requires manual intervention", "link": "L9", "time": time.time()}]))
        self.assertEqual(self.main("--check")[0], 1)
        self.assertEqual(self.main("--check", "--gelesen")[0], 0)
        self.assertEqual(self.main("--check")[0], 0)            # bleibt gemerkt
        self.assertIn("L9", (self.state / "news-gelesen").read_text())

    def test_nachfrage_nein(self):
        with mock.patch("builtins.input", return_value="n"):
            rc, out = self.main()
        self.assertEqual(rc, 1)
        self.assertNotIn("yay -Syu", self.calls())

    def test_unbekannte_option(self):
        self.assertEqual(su.main(["--quatsch"]), 2)


class Pacnew(Tmp):
    """sysupdate pacnew mit sudo-Attrappe (führt nur aus) und Antworten per input()."""

    def setUp(self):
        super().setUp()
        self.etc = self.tmp / "etc"
        self.sys = self.tmp / "system"
        self.write("system/MANIFEST", "pacman/pacman.conf  /etc/pacman.conf  -\n"
                                      "ts/t.json  /etc/timeshift/t.json  einmal,vorlage\n")
        self.write("system/pacman/pacman.conf", "repo\n")
        self.write("etc/pacman.conf", "repo\n")
        self.write("etc/pacman.conf.pacnew", "paket\n")
        self.write("etc/locale.gen", "alt\n")
        self.write("etc/locale.gen.pacnew", "neu\n")
        self.write("etc/weg.conf.pacsave", "gesichert\n")
        self.write("etc/timeshift/t.json.pacnew", "{}\n")
        bin_ = self.tmp / "bin"
        bin_.mkdir()
        (bin_ / "sudo").write_text('#!/bin/bash\nexec "$@"\n')
        (bin_ / "sudo").chmod(0o755)
        for p in [mock.patch.object(su, "ETC", self.etc), mock.patch.object(su, "SYSTEM", self.sys),
                  mock.patch.dict(os.environ, {"PATH": f"{bin_}:/usr/bin:/bin"})]:
            p.start()
            self.addCleanup(p.stop)

    def run_(self, answers, *args):
        out = io.StringIO()
        with redirect_stdout(out), mock.patch("builtins.input", side_effect=list(answers)):
            rc = su.main(["pacnew", *args])
        return rc, out.getvalue()

    def test_klassifizierung(self):
        m = su.read_manifest(self.sys / "MANIFEST")
        self.assertEqual(m, {"/etc/pacman.conf": "pacman/pacman.conf"})     # „einmal“ gehört dem Rechner
        e = su.classify(str(self.etc / "pacman.conf.pacnew"), self.etc, m)
        self.assertEqual((e["kind"], e["repo"], e["target"]), ("pacnew", "pacman/pacman.conf", str(self.etc / "pacman.conf")))
        self.assertIsNone(su.classify(str(self.etc / "weg.conf.pacsave"), self.etc, m)["repo"])

    def test_liste(self):
        rc, out = self.run_([], "--liste")
        self.assertEqual(rc, 1)
        self.assertIn("Repo: system/pacman/pacman.conf", out)
        self.assertEqual(len(out.splitlines()), 4)

    def test_abgleich(self):
        # Reihenfolge: locale.gen (übernehmen), pacman.conf (ins Repo), timeshift (behalten), weg.conf (löschen)
        rc, out = self.run_(["x", "ü", "n", "b", "l"])
        self.assertEqual(rc, 0, out)
        self.assertEqual((self.etc / "locale.gen").read_text(), "neu\n")
        self.assertEqual((self.etc / "locale.gen.vor-pacnew").read_text(), "alt\n")
        self.assertEqual((self.sys / "pacman/pacman.conf").read_text(), "paket\n")
        self.assertEqual((self.etc / "pacman.conf").read_text(), "repo\n")      # /etc erst mit install.sh --system
        self.assertIn("-repo", out)
        self.assertEqual(su.config_leftovers(self.etc), [])

    def test_ueberspringen(self):
        rc, out = self.run_(["s", "r", "s", "w"])
        self.assertEqual(rc, 0, out)
        self.assertEqual((self.sys / "pacman/pacman.conf").read_text(), "repo\n")
        self.assertEqual((self.etc / "weg.conf").read_text(), "gesichert\n")
        self.assertEqual(su.config_leftovers(self.etc), [str(self.etc / "locale.gen.pacnew"),
                                                         str(self.etc / "timeshift/t.json.pacnew")])

    def test_keine(self):
        for f in su.config_leftovers(self.etc):
            os.remove(f)
        self.assertEqual(self.run_([])[0], 0)


LOG = """[2026-12-01T10:00:00+0100] [PACMAN] Running 'pacman -Syu'
[2026-12-01T10:00:00+0100] [PACMAN] starting full system upgrade
[2026-12-01T10:00:05+0100] [ALPM] transaction started
[2026-12-01T10:00:06+0100] [ALPM] upgraded linux (6.17.9.arch1-1 -> 6.18.1.arch1-1)
[2026-12-01T10:00:06+0100] [ALPM] installed neu (1.0-1)
[2026-12-01T10:00:06+0100] [ALPM-SCRIPTLET] ==> Building initcpio
[2026-12-01T10:00:07+0100] [ALPM] transaction completed
[2026-12-05T09:00:00+0100] [PACMAN] Running 'pacman -S --config /etc/pacman.conf -- extra/mesa extra/foo'
[2026-12-05T09:00:01+0100] [ALPM] transaction started
[2026-12-05T09:00:02+0100] [ALPM] upgraded mesa (1:25.0.1-1 -> 1:25.1.0-1)
[2026-12-05T09:00:02+0100] [ALPM] upgraded linux (6.18.1.arch1-1 -> 6.18.2.arch1-1)
[2026-12-05T09:00:02+0100] [ALPM] removed alt (0.9-2)
[2026-12-05T09:00:03+0100] [ALPM] transaction interrupted
"""


class Verlauf(Tmp):
    def setUp(self):
        super().setUp()
        self.cache = self.tmp / "pkg"
        self.cache.mkdir()
        for f in ("linux-6.18.1.arch1-1-x86_64.pkg.tar.zst", "linux-6.18.1.arch1-1-x86_64.pkg.tar.zst.sig",
                  "linux-headers-6.18.1.arch1-1-x86_64.pkg.tar.zst", "mesa-1:25.0.1-1-x86_64.pkg.tar.zst"):
            (self.cache / f).touch()
        self.write("pacman.log", LOG)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.calls = self.tmp / "calls"
        (self.bin / "sudo").write_text(f'#!/bin/bash\necho "$*" >> "{self.calls}"\n')
        (self.bin / "sudo").chmod(0o755)
        for p in [mock.patch.object(su, "PACMAN_LOG", self.tmp / "pacman.log"),
                  mock.patch.object(su, "PKG_CACHE", self.cache),
                  mock.patch.dict(os.environ, {"PATH": f"{self.bin}:/usr/bin:/bin"})]:
            p.start()
            self.addCleanup(p.stop)

    def main(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = su.main(list(args))
        return rc, out.getvalue()

    def test_transaktionen(self):
        t = su.transactions(LOG)
        self.assertEqual(len(t), 2)
        self.assertEqual((t[0]["cmd"], t[0]["ok"]), ("pacman -Syu", True))
        self.assertEqual(t[0]["changes"][1], {"action": "installed", "name": "neu", "old": "", "new": "1.0-1"})
        self.assertFalse(t[1]["ok"])
        self.assertEqual(t[1]["changes"][2], {"action": "removed", "name": "alt", "old": "0.9-2", "new": ""})

    def test_cache(self):
        self.assertEqual(su.cached("linux", "6.18.1.arch1-1", self.cache).name, "linux-6.18.1.arch1-1-x86_64.pkg.tar.zst")
        self.assertIsNone(su.cached("linux", "6.17.9.arch1-1", self.cache))
        self.assertEqual(su.cached("mesa", "1:25.0.1-1", self.cache).name, "mesa-1:25.0.1-1-x86_64.pkg.tar.zst")

    def test_plan(self):
        files, problems = su.rollback_plan(["linux", "mesa", "neu"], su.transactions(LOG), self.cache)
        self.assertEqual([f.name.split("-")[0] for f in files], ["linux", "mesa"])
        self.assertEqual(len(problems), 1)
        self.assertIn("neu", problems[0])

    def test_verlauf(self):
        rc, out = self.main("verlauf")
        self.assertEqual(rc, 0)
        self.assertIn("mesa 1:25.0.1-1 → 1:25.1.0-1", out)
        self.assertIn("abgebrochen", out)
        self.assertLess(out.index("2026-12-05"), out.index("2026-12-01"))     # neueste zuerst
        self.assertEqual(len(json.loads(self.main("verlauf", "1", "--json")[1])), 1)

    def test_zurueck_paket(self):
        rc, out = self.main("zurueck", "linux", "--ja")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.calls.read_text().split(), ["pacman", "-U", str(self.cache / "linux-6.18.1.arch1-1-x86_64.pkg.tar.zst")])
        self.assertIn("IgnorePkg = linux", out)

    def test_zurueck_letzte_transaktion(self):
        rc, out = self.main("zurueck", "--ja")
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.calls.read_text().split()), 4)           # pacman -U mesa linux

    def test_zurueck_fehlt_im_cache(self):
        (self.cache / "mesa-1:25.0.1-1-x86_64.pkg.tar.zst").unlink()
        rc, out = self.main("zurueck", "--ja")
        self.assertEqual(rc, 1)
        self.assertIn("archive.archlinux.org/packages/m/mesa/", out)
        self.assertFalse(self.calls.exists())


if __name__ == "__main__":
    unittest.main()
