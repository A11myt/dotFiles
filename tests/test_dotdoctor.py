"""dotdoctor: Backup, Wache, Matugen-Ausgaben, stow-Links und Timer – mit Wegwerf-$HOME und sh-Attrappe."""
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
from unittest import mock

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


class FakeHome(unittest.TestCase):
    """Wegwerf-$HOME für die check_*-Funktionen: Pfade und sh() von dotdoctor umbiegen, Befunde einsammeln."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name)
        names = ("HOME", "DOTFILES", "MATUGEN_CFG", "WALLTHEMES", "CURRENT_WALL", "sh", "JSON", "failures")
        orig = {k: getattr(dotdoctor, k) for k in names}
        self.addCleanup(lambda: [setattr(dotdoctor, k, v) for k, v in orig.items()])
        self.addCleanup(dotdoctor.RESULTS.clear)
        env = mock.patch.dict(os.environ, {"HOME": str(self.home)})     # expand("~/…") nutzt $HOME
        env.start()
        self.addCleanup(env.stop)
        dotdoctor.HOME = self.home
        dotdoctor.DOTFILES = self.home / "dotfiles"
        dotdoctor.MATUGEN_CFG = self.home / ".config/matugen/config.toml"
        dotdoctor.WALLTHEMES = self.home / ".local/share/wallthemes"
        dotdoctor.CURRENT_WALL = self.home / ".cache/wallpaper-picker/current"
        dotdoctor.JSON = True
        dotdoctor.failures = 0
        dotdoctor.RESULTS.clear()
        self.calls: list[str] = []
        self.answers: dict[str, tuple[int, str]] = {}    # Teilstring im Befehl → (rc, Ausgabe)
        dotdoctor.sh = self.fake_sh

    def fake_sh(self, cmd: str) -> tuple[int, str]:
        self.calls.append(cmd)
        for part, answer in self.answers.items():
            if part in cmd:
                return answer
        return 0, ""

    def write(self, rel: str, text: str) -> Path:
        p = self.home / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def found(self) -> list[tuple[str, str]]:
        return [(r["state"], r["msg"]) for r in dotdoctor.RESULTS]

    def find(self, text: str) -> dict:
        hits = [r for r in dotdoctor.RESULTS if text in r["msg"]]
        self.assertEqual(len(hits), 1, f"{text!r} nicht eindeutig in {self.found()}")
        return hits[0]


class Matugen(FakeHome):
    CONFIG = """
[templates.alacritty]
input_path = '~/tpl/alacritty.toml'
output_path = '~/.config/alacritty/colors/matugen.toml'

[templates.gtk3]
input_path = '~/tpl/gtk3.css'
output_path = '~/.config/gtk-3.0/colors.css'
post_hook = 'gsettings set org.gnome.desktop.interface gtk-theme adw-gtk3-{{mode}}'
"""

    def setUp(self):
        super().setUp()
        self.write(".config/matugen/config.toml", self.CONFIG)
        self.write("tpl/alacritty.toml", "bg = '{{colors.surface.default.hex}}'")
        self.write("tpl/gtk3.css", "@define-color bg {{colors.surface.default.hex}};")
        self.out_a = self.write(".config/alacritty/colors/matugen.toml", "bg = '#101010'")
        self.out_g = self.write(".config/gtk-3.0/colors.css", "@define-color bg #101010;")

    def wallpaper(self, files: dict[Path, str]) -> None:
        """Aktuelles Wallpaper „wald“ mit wallthemes-Cache, der die Ausgaben unter files/<absoluter Pfad> spiegelt."""
        img = self.write("Bilder/wald.jpg", "jpg")
        cache = dotdoctor.WALLTHEMES / "wald"
        self.write(str((cache / "image").relative_to(self.home)), str(img))
        for dest, text in files.items():
            c = cache / "files" / str(dest).lstrip("/")
            c.parent.mkdir(parents=True, exist_ok=True)
            c.write_text(text)
        dotdoctor.CURRENT_WALL.parent.mkdir(parents=True, exist_ok=True)
        dotdoctor.CURRENT_WALL.symlink_to(cache)

    def test_alles_gerendert_und_aktuell(self):
        self.wallpaper({self.out_a: self.out_a.read_text(), self.out_g: self.out_g.read_text()})
        dotdoctor.check_matugen()
        self.assertEqual({s for s, _ in self.found()}, {"ok"}, self.found())
        self.assertIn("config.toml gültig, 2 Templates", self.found()[0][1])
        self.assertIn("(wald)", self.found()[-1][1])
        self.assertEqual(dotdoctor.failures, 0)

    def test_ausgabe_fehlt_und_platzhalter(self):
        self.out_a.unlink()
        self.out_g.write_text("@define-color bg {{colors.surface.default.hex}};")
        dotdoctor.check_matugen()
        r = self.find("Ausgabe fehlt")
        self.assertEqual(r["state"], "fail")
        self.assertIn("alacritty:", r["detail"][0])
        self.assertEqual(self.find("ungerenderte Platzhalter")["detail"], [f"gtk3: {self.out_g}"])
        self.assertEqual(dotdoctor.failures, 2)

    def test_quelle_fehlt(self):
        (self.home / "tpl/gtk3.css").unlink()
        dotdoctor.check_matugen()
        r = self.find("Template-Quelle fehlt")
        self.assertEqual((r["state"], r["detail"]), ("fail", [f"gtk3: {self.home}/tpl/gtk3.css"]))

    def test_template_ohne_pfade_stuerzt_nicht_ab(self):
        self.write(".config/matugen/config.toml", self.CONFIG + "\n[templates.kaputt]\npost_hook = 'x'\n")
        dotdoctor.check_matugen()
        r = self.find("Template-Quelle fehlt")
        self.assertIn("kaputt: input_path/output_path fehlt", r["detail"][0])

    def test_veraltet_gegen_wallpaper_cache(self):
        self.wallpaper({self.out_a: "bg = '#ffffff'", self.out_g: self.out_g.read_text()})
        dotdoctor.check_matugen()
        r = self.find("weichen vom aktuellen Wallpaper ab")
        self.assertEqual((r["state"], r["detail"]), ("warn", [f"alacritty: {self.out_a}"]))

    def test_ohne_cache_nur_warnung(self):
        dotdoctor.check_matugen()
        self.assertEqual(self.find("kein wallthemes-Cache")["state"], "warn")
        self.assertEqual(dotdoctor.failures, 0)

    def test_config_kaputt(self):
        self.write(".config/matugen/config.toml", "[templates")
        dotdoctor.check_matugen()
        self.assertEqual(len(dotdoctor.RESULTS), 1)
        self.assertEqual(dotdoctor.RESULTS[0]["state"], "fail")
        self.assertIn("nicht lesbar", dotdoctor.RESULTS[0]["msg"])

    def test_hook_mit_unbekanntem_platzhalter(self):
        self.write(".config/matugen/config.toml",
                   self.CONFIG.replace("adw-gtk3-{{mode}}", "{{colors.primary.default.hex}}"))
        dotdoctor.check_matugen()
        self.assertEqual(self.find("Hook mit Platzhalter")["state"], "warn")

    def test_wallthemes_regeln(self):
        self.write(".config/matugen/wallthemes.toml", '[defer]\ngtk3 = "x"\n')
        dotdoctor.check_matugen()
        self.assertEqual(self.find("Hintergrund-Regeln passen")["state"], "ok")
        dotdoctor.RESULTS.clear()
        self.write(".config/matugen/wallthemes.toml", '[defer]\nalacritty = "x"\nfehlt = "y"\n')
        dotdoctor.check_matugen()
        r = self.find("Regeln ohne passendes Template")
        self.assertEqual(r["detail"], ["fehlt: kein Template", "alacritty: Template ohne post_hook"])

    def test_verwaister_cache(self):
        self.write(".local/share/wallthemes/weg/image", str(self.home / "geloescht.jpg"))
        dotdoctor.check_matugen()
        self.assertEqual(self.find("Caches ohne Bild")["msg"], "1 Caches ohne Bild (wallthemes clean)")


class Dotfiles(FakeHome):
    def setUp(self):
        super().setUp()
        self.write("dotfiles/install.sh", "#!/bin/bash\nSTOW_PKGS=(bin zsh hypr)\n")
        (self.home / ".config").mkdir()
        (self.home / ".local/bin").mkdir(parents=True)

    def test_sauber(self):
        dotdoctor.check_dotfiles()
        self.assertEqual(self.found(), [("ok", "stow: 3 Pakete sauber verlinkt"),
                                        ("ok", "keine kaputten Symlinks in ~/.config, ~/.local/bin"),
                                        ("ok", "Dotfiles-Repo sauber")])
        stow = next(c for c in self.calls if "stow" in c)
        self.assertIn("--no", stow)
        self.assertTrue(stow.endswith("bin zsh hypr 2>&1"), stow)

    def test_stow_konflikt(self):
        self.answers["stow"] = (1, "WARNING! stowing zsh would cause conflicts:\n"
                                   "  * existing target is neither a link nor a directory: .zshrc\n"
                                   "All operations aborted.")
        dotdoctor.check_dotfiles()
        r = self.find("stow meldet Konflikte")
        self.assertEqual(r["state"], "fail")
        self.assertEqual(len(r["detail"]), 2)
        self.assertIn(".zshrc", r["detail"][1])

    def test_stow_fehler_ohne_konfliktzeile(self):
        self.answers["stow"] = (127, "bash: stow: Kommando nicht gefunden")
        dotdoctor.check_dotfiles()
        self.assertEqual(self.find("stow meldet")["detail"], ["bash: stow: Kommando nicht gefunden"])

    def test_kaputte_symlinks(self):
        (self.home / ".config/weg").symlink_to(self.home / "dotfiles/gibtsnicht")
        (self.home / ".local/bin/alt").symlink_to("/nirgends/alt")
        (self.home / ".config/gut").symlink_to(self.home / "dotfiles/install.sh")
        dotdoctor.check_dotfiles()
        r = self.find("kaputte Symlinks")
        self.assertEqual((r["state"], r["detail"]),
                         ("warn", [str(self.home / ".config/weg"), str(self.home / ".local/bin/alt")]))

    def test_frisches_home_ohne_local_bin(self):
        (self.home / ".local/bin").rmdir()
        dotdoctor.check_dotfiles()
        self.assertEqual(self.find("kaputten Symlinks")["state"], "ok")

    def test_uncommittete_aenderungen(self):
        self.answers["status --porcelain"] = (0, " M zsh/.zshrc\n?? neu.txt")
        dotdoctor.check_dotfiles()
        self.assertEqual(self.find("uncommittete")["msg"], "2 uncommittete Änderungen im Repo")

    def test_install_ohne_stow_pkgs(self):
        self.write("dotfiles/install.sh", "#!/bin/bash\n")
        dotdoctor.check_dotfiles()
        self.assertEqual(self.found(), [("fail", "STOW_PKGS in install.sh nicht gefunden")])

    def test_pfad_mit_leerzeichen_wird_gequotet(self):
        dotdoctor.DOTFILES = self.home / "mein repo"
        self.write("mein repo/install.sh", "STOW_PKGS=(bin)\n")
        dotdoctor.check_dotfiles()
        self.assertTrue(all("'" + str(self.home / "mein repo") + "'" in c for c in self.calls), self.calls)

    def test_repo_wird_aus_eigenem_pfad_erkannt(self):
        self.assertEqual(dotdoctor._find_dotfiles(), _env.ROOT)


class DesktopTimer(FakeHome):
    def timers(self, inactive: set[str]) -> dict:
        for t in ("session-save.timer", "wallthemes-auto.timer", "nightlight.timer"):
            self.answers[f"is-active --quiet {t}"] = (3 if t in inactive else 0, "")
        self.answers["qs ipc show"] = (0, "target lock\ntarget launcher\n")
        with mock.patch.object(dotdoctor.shutil, "which", return_value="/usr/bin/x"):
            dotdoctor.check_desktop()
        return self.find("Timer")

    def test_alle_aktiv(self):
        self.assertEqual(self.timers(set())["state"], "ok")

    def test_einer_aus(self):
        r = self.timers({"nightlight.timer"})
        self.assertEqual(r["state"], "warn")
        self.assertIn("Timer nicht aktiv: nightlight.timer →", r["msg"])

    def test_private_dateien(self):
        self.write(".local/share/quickshell/mail.json", "{}").chmod(0o644)
        self.timers(set())
        r = self.find("mail.json")
        self.assertEqual(r["state"], "fail")
        self.assertIn("chmod 600", r["msg"])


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
