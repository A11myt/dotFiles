"""dotdoctor: Backup, Wache, Matugen-Ausgaben, stow-Links, Timer, Hyprland und System – mit Wegwerf-$HOME und sh-Attrappe."""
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


class QtctFindings(unittest.TestCase):
    """qt5ct/qt6ct: color_scheme_path ist absolut und muss unter dem aktuellen $HOME liegen."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name)

    def conf(self, name: str, scheme: str | None, create: bool = True) -> None:
        p = self.home / f".config/{name}/{name}.conf"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("[Appearance]\n" + (f"color_scheme_path={scheme}\n" if scheme else "") + "style=Fusion\n")
        if scheme and create and Path(scheme).is_relative_to(self.home):
            Path(scheme).parent.mkdir(parents=True, exist_ok=True)
            Path(scheme).write_text("[ColorScheme]")

    def states(self) -> list[tuple[str, str]]:
        return [(s, m) for s, m, _ in dotdoctor.qtct_findings(self.home)]

    def test_beide_ok(self):
        for n in ("qt5ct", "qt6ct"):
            self.conf(n, f"{self.home}/.config/{n}/colors/matugen.conf")
        self.assertEqual([s for s, _ in self.states()], ["ok", "ok"])

    def test_fremder_benutzer_ist_fehler(self):
        self.conf("qt5ct", "/home/jason/.config/qt5ct/colors/matugen.conf")
        self.conf("qt6ct", f"{self.home}/.config/qt6ct/colors/matugen.conf")
        found = dotdoctor.qtct_findings(self.home)
        self.assertEqual(found[0][0], "fail")
        self.assertIn("/home/jason", found[0][2])
        self.assertEqual(found[1][0], "ok")

    def test_schema_noch_nicht_gerendert_und_config_fehlt(self):
        self.conf("qt5ct", f"{self.home}/.config/qt5ct/colors/matugen.conf", create=False)
        self.assertEqual(self.states(), [("warn", "qt5ct: Farbschema fehlt (Matugen noch nicht gelaufen?)"),
                                         ("warn", "qt6ct.conf fehlt")])

    def test_ohne_color_scheme_path(self):
        self.conf("qt5ct", None)
        self.conf("qt6ct", None)
        self.assertEqual({s for s, _ in self.states()}, {"warn"})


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



def result(state: str, msg: str, section: str = "Backup", detail: tuple = ()) -> dict:
    return {"section": section, "state": state, "msg": msg, "detail": list(detail)}


class SysFake(FakeHome):
    """Zusätzlich /proc, /sys und /usr/lib/modules im Wegwerf-$HOME, ohne echte Wartezeiten."""

    def setUp(self):
        super().setUp()
        self.root = self.home / "root"
        for name, rel in (("PROC", "proc"), ("MODULES", "usr/lib/modules"),
                          ("ACPI_IRQS", "sys/firmware/acpi/interrupts"),
                          ("POWER_SUPPLY", "sys/class/power_supply")):
            p = mock.patch.object(dotdoctor, name, self.root / rel)
            p.start()
            self.addCleanup(p.stop)
        self.sleeps: list[float] = []
        self.on_sleep = lambda: None
        real_sleep = time.sleep

        def fake_sleep(s: float) -> None:
            # time.sleep ist global gepatcht: Auch subprocess.wait(timeout=…) schläft damit (0,0005 → 0,05 s), wenn
            # ein Befehl unter Last länger braucht. Nur Pausen aus dotdoctor selbst zählen, sonst flackert der Test.
            if sys._getframe(1).f_globals.get("__name__") != dotdoctor.__name__:
                return real_sleep(s)
            self.sleeps.append(s)
            self.on_sleep()
        p = mock.patch.object(dotdoctor.time, "sleep", fake_sleep)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(dotdoctor.shutil, "which", lambda c: f"/usr/bin/{c}" if c in self.tools else None)
        p.start()
        self.addCleanup(p.stop)
        self.tools: set[str] = set()


class Hyprland(SysFake):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("HYPRLAND_INSTANCE_SIGNATURE", None)
        self.answers["pgrep -x qs"] = (0, "4242")

    def hyprland(self, *args: str) -> None:
        self.write("root/proc/777/cmdline", "\0".join(("Hyprland", *args)) + "\0")
        self.answers["pgrep -x Hyprland"] = (0, "777")

    def test_ohne_session_nur_warnung(self):
        dotdoctor.check_hyprland()
        self.assertEqual(self.found(), [("warn", "nicht in einer Hyprland-Session, Live-Checks übersprungen"),
                                        ("ok", "Quickshell läuft ohne QML-Fehler")])
        self.assertFalse(any("hyprctl" in c for c in self.calls), self.calls)
        self.assertEqual(dotdoctor.failures, 0)

    def test_safe_mode(self):
        self.hyprland("--safe-mode")
        dotdoctor.check_hyprland()
        r = self.find("Safe Mode")
        self.assertEqual(r["state"], "fail")
        self.assertIn("hypr-session", r["detail"][0])
        dotdoctor.RESULTS.clear()
        self.hyprland("--config", "x")
        dotdoctor.check_hyprland()
        self.assertEqual(self.find("normalen Modus")["state"], "ok")

    def test_prozess_weg_zwischen_pgrep_und_proc(self):
        self.answers["pgrep -x Hyprland"] = (0, "999")      # /proc/999 gibt es nicht
        dotdoctor.check_hyprland()
        self.assertFalse([m for _, m in self.found() if "Modus" in m])

    def test_session_mit_config_fehlern_und_path_probe(self):
        os.environ["HYPRLAND_INSTANCE_SIGNATURE"] = "abc"
        self.answers["configerrors"] = (0, "hyprland.lua:3: unbekannte Option\n")
        dotdoctor.check_hyprland()
        r = self.find("Config-Fehler")
        self.assertEqual((r["state"], r["detail"]), ("fail", ["hyprland.lua:3: unbekannte Option"]))
        # Probe-Datei schreibt sonst Hyprland – hier bleibt sie leer → 20 Versuche, dann Warnung
        self.assertEqual(self.find("Hyprland-PATH")["state"], "warn")
        self.assertEqual(len(self.sleeps), 20)

    def test_path_probe_gefunden(self):
        os.environ["HYPRLAND_INSTANCE_SIGNATURE"] = "abc"
        probe = Path(f"/tmp/dotdoctor-path-{os.getuid()}")
        self.addCleanup(probe.unlink, missing_ok=True)
        self.on_sleep = lambda: probe.write_text("/home/x/.local/bin/wallthemes\n")
        dotdoctor.check_hyprland()
        self.assertEqual(self.find("Keybinds finden")["state"], "ok")
        self.assertEqual(self.find("keine Config-Fehler")["state"], "ok")
        self.assertEqual(len(self.sleeps), 1)
        self.assertFalse(probe.exists())

    def test_quickshell_aus_und_mit_qml_fehlern(self):
        self.answers["pgrep -x qs"] = (1, "")
        dotdoctor.check_hyprland()
        self.assertEqual(self.find("Quickshell läuft nicht")["state"], "fail")
        dotdoctor.RESULTS.clear()
        self.answers["pgrep -x qs"] = (0, "4242")
        self.write(".logs/quickshell.log", "INFO ok\n\x1b[31mERROR\x1b[0m Bar.qml:12: TypeError: x\nINFO weiter\n")
        dotdoctor.check_hyprland()
        r = self.find("Quickshell meldet 1 Fehler seit dem Start")
        self.assertEqual((r["state"], r["detail"]), ("warn", ["ERROR Bar.qml:12: TypeError: x"]))

    def test_qml_log_nur_seit_dem_start(self):
        log = ("── 2026-12-01 10:00:00 logrun: qs ──\nERROR alt.qml:1: TypeError: weg\n"
               "── 2026-12-02 09:00:00 logrun: qs ──\nINFO start\n"
               "\x1b[33mWARN\x1b[0m Bar.qml:3: ReferenceError: a is not defined\n"
               "WARN Bar.qml:3: ReferenceError: a is not defined\nINFO ok\n")
        self.assertEqual(dotdoctor.qml_log_errors(log), ["WARN Bar.qml:3: ReferenceError: a is not defined"])
        self.assertEqual(dotdoctor.qml_log_errors("INFO ok\nERROR x.qml:1: TypeError: y\n"),
                         ["ERROR x.qml:1: TypeError: y"])

    def test_matugen_lua(self):
        self.tools = {"lua"}
        dotdoctor.check_hyprland()
        self.assertEqual(self.find("matugen.lua fehlt")["state"], "fail")
        self.assertFalse(any(c.startswith("lua ") for c in self.calls))
        dotdoctor.RESULTS.clear()
        self.write(".config/hypr/themes/matugen.lua", "return {")
        self.answers["lua -e"] = (1, "matugen.lua:1: unexpected symbol")
        dotdoctor.check_hyprland()
        self.assertEqual(self.find("matugen.lua fehlerhaft")["detail"], ["matugen.lua:1: unexpected symbol"])
        dotdoctor.RESULTS.clear()
        self.answers["lua -e"] = (0, "")
        dotdoctor.check_hyprland()
        self.assertEqual(self.find("matugen.lua lädt")["state"], "ok")

    def test_ohne_lua_kein_lua_check(self):
        dotdoctor.check_hyprland()
        self.assertFalse([m for _, m in self.found() if "matugen.lua" in m])

    def test_hyprlock_braucht_matugen_conf(self):
        self.write(".config/hypr/hyprlock.conf", "source = ~/.config/hypr/themes/matugen.conf\n")
        self.write(".config/hypr/hypridle.conf", "general {}\n")
        dotdoctor.check_hyprland()
        self.assertEqual(self.find("hyprlock.conf sourced")["state"], "fail")
        self.assertNotIn("hypridle", str(self.found()))
        dotdoctor.RESULTS.clear()
        self.write(".config/hypr/themes/matugen.conf", "$primary = rgb(fff)\n")
        dotdoctor.check_hyprland()
        self.assertNotIn("sourced", str(self.found()))


class System(SysFake):
    RUNNING = "6.12.10-arch1-1"

    def setUp(self):
        super().setUp()
        p = mock.patch.object(dotdoctor.os, "uname", return_value=mock.Mock(release=self.RUNNING))
        p.start()
        self.addCleanup(p.stop)
        self.answers["pacman -Qdtq"] = (1, "")        # pacman: keine Waisen → rc 1, keine Ausgabe
        # check_failed_units ruft systemctl direkt (nicht über sh) – ohne Attrappe sähe der Test den echten Rechner
        self.failed_units: dict[str, tuple[int, str]] = {"system": (0, ""), "user": (0, "")}
        real_run = subprocess.run

        def fake_run(cmd, *a, **kw):
            if isinstance(cmd, list) and cmd[:1] == ["systemctl"] and "--failed" in cmd:
                rc, out = self.failed_units["user" if "--user" in cmd else "system"]
                return subprocess.CompletedProcess(cmd, rc, out, "")
            return real_run(cmd, *a, **kw)
        p = mock.patch.object(dotdoctor.subprocess, "run", fake_run)
        p.start()
        self.addCleanup(p.stop)

    def test_fehlgeschlagene_dienste(self):
        self.failed_units["system"] = (0, "reflector.service loaded failed failed Refresh mirrorlist\n")
        self.failed_units["user"] = (0, "backup.service loaded failed failed Backup\n")
        dotdoctor.check_failed_units()
        r = self.find("fehlgeschlagene Dienste")
        self.assertEqual(r["state"], "warn")
        detail = "\n".join(r["detail"]) if isinstance(r["detail"], list) else r["detail"]
        self.assertIn("reflector.service", detail)
        self.assertIn("backup.service loaded failed failed Backup (Benutzer)", detail)

    def test_systemd_nicht_erreichbar(self):
        self.failed_units["user"] = (1, "")
        dotdoctor.check_failed_units()
        self.assertEqual(self.found(), [("warn", "systemd (user) nicht erreichbar – fehlgeschlagene Dienste nicht geprüft")])

    def kernel(self, *versions: str) -> None:
        for v in versions:
            self.write(f"root/usr/lib/modules/{v}/vmlinuz", "")

    def states(self) -> dict[str, str]:
        return {m: s for s, m in self.found()}

    def test_frisch_gebootet_alles_ruhig(self):
        self.kernel(self.RUNNING)
        dotdoctor.check_system(updates=False)
        self.assertEqual(self.found(), [("ok", f"Kernel {self.RUNNING}"), ("ok", "keine fehlgeschlagenen Dienste"),
                                        ("ok", "keine .pacnew-Dateien"), ("ok", "keine verwaisten Pakete"),
                                        ("ok", "keine Fehler in ~/.logs heute")])
        self.assertEqual(self.sleeps, [])           # ohne ACPI-Zähler keine Wartezeit

    def test_neustart_noetig(self):
        self.kernel("6.12.11-arch1-1")
        (self.root / f"usr/lib/modules/{self.RUNNING}/extramodules").mkdir(parents=True)   # Reste ohne vmlinuz
        dotdoctor.check_system(updates=False)
        self.assertEqual(self.found()[0],
                         ("warn", f"Neustart nötig: läuft {self.RUNNING}, installiert 6.12.11-arch1-1"))

    def test_lts_kernel_ist_kein_neustart(self):
        """Früher: `pacman -Q linux` fehlte bei linux-lts → Fehlertext wurde als Version gelesen."""
        lts = "6.6.70-1-lts"
        self.kernel(lts, self.RUNNING)
        with mock.patch.object(dotdoctor.os, "uname", return_value=mock.Mock(release=lts)):
            dotdoctor.check_system(updates=False)
        self.assertEqual(self.found()[0], ("ok", f"Kernel {lts}"))

    def test_ohne_arch_kernel_layout_kein_befund(self):
        (self.root / f"usr/lib/modules/{self.RUNNING}/kernel").mkdir(parents=True)    # z. B. Debian: vmlinuz in /boot
        dotdoctor.check_system(updates=False)
        self.assertNotIn("Kernel", str(self.found()))
        self.assertNotIn("Neustart", str(self.found()))

    def test_acpi_interrupt_sturm(self):
        irq = self.root / "sys/firmware/acpi/interrupts"
        self.write("root/sys/firmware/acpi/interrupts/gpe69", "    1000  EN  enabled  unmasked\n")
        self.write("root/sys/firmware/acpi/interrupts/gpe0A", "       5  EN  enabled  unmasked\n")
        self.write("root/sys/firmware/acpi/interrupts/gpe_all", "  99999\n")   # Summe, kein GPE
        self.on_sleep = lambda: ((irq / "gpe69").write_text("    9000  EN  enabled  unmasked\n"),
                                 (irq / "gpe0A").write_text("      50  EN  enabled  unmasked\n"),
                                 (irq / "gpe_all").write_text("  999999\n"))
        dotdoctor.check_system(updates=False)
        r = self.find("ACPI-Interrupt-Sturm")
        self.assertEqual((r["state"], r["detail"]), ("warn", ["gpe69: 8000/s"]))
        self.assertEqual(self.sleeps, [1])

    def test_akku_ladegrenzen(self):
        self.write("root/sys/class/power_supply/BAT0/charge_control_end_threshold", "80\n")
        self.write("root/sys/class/power_supply/BAT1/charge_control_end_threshold", "100\n")
        self.write("root/sys/class/power_supply/AC/online", "1\n")
        dotdoctor.check_system(updates=False)
        r = self.find("Akku lädt bis 100 %")
        self.assertEqual(r["state"], "warn")
        self.assertIn("(BAT1)", r["msg"])
        dotdoctor.RESULTS.clear()
        self.write("root/sys/class/power_supply/BAT1/charge_control_end_threshold", "85\n")
        dotdoctor.check_system(updates=False)
        self.assertEqual(self.find("Akku-Ladegrenzen gesetzt")["msg"],
                         "Akku-Ladegrenzen gesetzt (BAT0 bis 80 %, BAT1 bis 85 %)")

    def test_akku_ohne_ladegrenze_wird_nicht_gemeldet(self):
        """Früher: „Akku-Ladegrenzen gesetzt ()“ als ✓, obwohl das Gerät gar keine Grenze kennt."""
        self.write("root/sys/class/power_supply/BAT0/capacity", "77\n")
        dotdoctor.check_system(updates=False)
        self.assertNotIn("Akku", str(self.found()))

    def test_pacnew_und_waisen(self):
        self.answers["pacnew"] = (0, "/etc/pacman.conf.pacnew")
        self.answers["pacman -Qdtq"] = (0, "libfoo\nlibbar")
        dotdoctor.check_system(updates=False)
        self.assertEqual(self.find(".pacnew-Dateien abgleichen")["detail"], ["/etc/pacman.conf.pacnew"])
        self.assertEqual(self.find("verwaiste Pakete")["msg"], "verwaiste Pakete: libfoo libbar")

    def test_pacman_fehler_sind_keine_waisen(self):
        """Früher: „verwaiste Pakete: bash: pacman: command not found“."""
        self.answers["pacman -Qdtq"] = (127, "bash: line 1: pacman: command not found")
        dotdoctor.check_system(updates=False)
        self.assertEqual(self.find("verwaisten Pakete")["state"], "ok")

    def test_fehler_in_logs_von_heute(self):
        today = f"{dotdoctor.datetime.now():%Y-%m-%d}.log"
        self.write(f".logs/weather/{today}", "[INFO] a\n[ERROR] b\n[ERROR] c\n")
        self.write(".logs/weather/2000-01-01.log", "[ERROR] alt\n")
        self.write(f".logs/news/{today}", "[INFO] alles gut\n")
        dotdoctor.check_system(updates=False)
        r = self.find("Fehler in ~/.logs heute")
        self.assertEqual((r["state"], r["detail"]), ("warn", ["weather: 2"]))

    def test_updates_nur_auf_wunsch(self):
        dotdoctor.check_system(updates=False)
        self.assertFalse(any("checkupdates" in c for c in self.calls))
        self.answers["checkupdates"] = (0, "linux 1 -> 2\nmesa 3 -> 4")
        dotdoctor.check_system(updates=True)
        s = self.states()
        self.assertEqual((s["Repo: 2 Updates"], s["AUR: aktuell"], s["Flatpak: aktuell"]), ("warn", "ok", "ok"))
        self.assertEqual(dotdoctor.failures, 0)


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


class RemoteMessage(unittest.TestCase):
    """Wache → fernmeldung: welche neuen Befunde aufs Handy gehen und wie die Meldung aussieht."""

    def test_stufen(self):
        neu = [result("warn", "Backup 4 Tage alt", "Backup")]
        self.assertIsNone(dotdoctor.remote_message(neu, "fail"))
        args = dotdoctor.remote_message(neu, "warn")
        self.assertEqual(args[:4], ["--prio", "normal", "--quelle", "dotdoctor"])
        self.assertEqual(args[-2], "Backup: Backup 4 Tage alt")
        self.assertIsNone(dotdoctor.remote_message([result("fail", "x")], "aus"))
        self.assertIsNone(dotdoctor.remote_message([], "warn"))

    def test_einzeln_mit_details(self):
        args = dotdoctor.remote_message([result("fail", "fehlgeschlagene Dienste", "Dienste", ("backup.service",))],
                                        "fail")
        self.assertEqual((args[1], args[-2], args[-1]), ("dringend", "Dienste: fehlgeschlagene Dienste", "backup.service"))

    def test_sammelmeldung_fail_zuerst(self):
        neu = [result("warn", "w", "Backup"), result("fail", "f", "Sicherheit"), result("fail", "g", "Backup")]
        args = dotdoctor.remote_message(neu, "warn")
        self.assertEqual(args[1], "dringend")
        self.assertEqual(args[-2], "dotdoctor: 3 neue Probleme (Sicherheit, Backup)")
        self.assertEqual(args[-1].splitlines(), ["✗ Sicherheit: f", "✗ Backup: g", "⚠ Backup: w"])
        # gleiche Lage → gleicher Schlüssel (Sperrfrist in fernmeldung), Zahlen egal
        again = dotdoctor.remote_message([result("fail", "g", "Backup"), result("fail", "f", "Sicherheit"),
                                          result("warn", "w", "Backup")], "warn")
        self.assertEqual(args[5], again[5])

    def test_stufe_aus_config(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "c.toml")
            self.assertEqual(dotdoctor.fern_level(p), "fail")
            p.write_text('[melden]\nwache = "warn"\n')
            self.assertEqual(dotdoctor.fern_level(p), "warn")
            p.write_text('[melden]\nwache = "quatsch"\n')
            self.assertEqual(dotdoctor.fern_level(p), "fail")
            self.assertEqual(dotdoctor.fern_level(dotdoctor.DOTFILES / "fernmeldung/.config/fernmeldung/config.toml"),
                             "fail")


class FernFindings(unittest.TestCase):
    def base(self, **kw) -> dict:
        return {"art": "ntfy", "eingerichtet": True, "puls_eingerichtet": True, "warteschlange": 0, "aelteste": None,
                "letzter_erfolg": NOW - 3600, "letzter_fehler": None, "puls": {"backup": {}}, **kw}

    def test_alles_gut(self):
        f = dotdoctor.fern_findings(self.base(), NOW)
        self.assertEqual([x[0] for x in f], ["ok", "ok"])
        self.assertIn("(backup)", f[1][1])

    def test_nicht_eingerichtet_und_aus(self):
        f = dotdoctor.fern_findings(self.base(eingerichtet=False), NOW)
        self.assertEqual((f[0][0], len(f)), ("warn", 1))
        self.assertEqual(dotdoctor.fern_findings(self.base(art="aus"), NOW)[0][0], "ok")
        self.assertEqual(dotdoctor.fern_findings(None, NOW)[0][0], "warn")

    def test_warteschlange_haengt(self):
        err = {"time": NOW - 60, "msg": "offline: Connection refused"}
        f = dotdoctor.fern_findings(self.base(warteschlange=2, aelteste=NOW - 3600, letzter_fehler=err), NOW)
        self.assertEqual(f[0][0], "ok")                                   # eine Stunde offline ist normal
        f = dotdoctor.fern_findings(self.base(warteschlange=2, aelteste=NOW - 1.5 * DAY, letzter_fehler=err), NOW)
        self.assertEqual(f[0][0], "warn")
        self.assertIn("Connection refused", f[0][2])
        f = dotdoctor.fern_findings(self.base(warteschlange=2, aelteste=NOW - 3 * DAY, letzter_fehler=err), NOW)
        self.assertEqual(f[0][0], "fail")

    def test_abgelehnt(self):
        f = dotdoctor.fern_findings(self.base(letzter_fehler={"time": NOW - 60, "msg": "HTTP 403 Forbidden"}), NOW)
        self.assertEqual((f[0][0], f[0][1]), ("warn", "letzte Meldung abgelehnt: HTTP 403 Forbidden"))
        # danach wieder erfolgreich → erledigt
        f = dotdoctor.fern_findings(self.base(letzter_fehler={"time": NOW - 7200, "msg": "HTTP 403"}), NOW)
        self.assertEqual(f[0][0], "ok")

    def test_ohne_totmannschalter(self):
        f = dotdoctor.fern_findings(self.base(puls_eingerichtet=False), NOW)
        self.assertEqual(f[1][0], "warn")


class Wochenbericht(unittest.TestCase):
    def test_alles_gruen(self):
        res = [result("ok", "letztes Backup vor 1.0 Tagen", "Backup"), result("ok", "Timer aktiv", "Backup"),
               result("ok", "letztes Update vor 3 Tagen", "Systemupdate"), result("ok", "x", "Hyprland")]
        title, text, prio = dotdoctor.report_message(res, "t470")
        self.assertEqual((title, prio), ("Wochenbericht t470: alles grün", "niedrig"))
        self.assertEqual(text.splitlines(), ["Backup: letztes Backup vor 1.0 Tagen",
                                             "Systemupdate: letztes Update vor 3 Tagen", "4 Prüfungen grün"])

    def test_probleme_zuerst(self):
        res = [result("warn", "Backup 4 Tage alt", "Backup"), result("ok", "y", "Systemupdate"),
               result("fail", "Firewall aus", "Sicherheit")]
        title, text, prio = dotdoctor.report_message(res, "pc")
        self.assertEqual((title, prio), ("Wochenbericht pc: 1 ✗, 1 ⚠", "normal"))
        self.assertEqual(text.splitlines(), ["✗ Sicherheit: Firewall aus", "⚠ Backup: Backup 4 Tage alt", "",
                                             "Systemupdate: y", "1 Prüfungen grün"])

    def test_viele_probleme_gekuerzt(self):
        res = [result("warn", f"p{i}", "X") for i in range(15)]
        _, text, _ = dotdoctor.report_message(res, "h")
        self.assertIn("… und 3 weitere (dotdoctor)", text)

    def test_abschaltbar(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "c.toml")
            self.assertTrue(dotdoctor.report_enabled(p))
            p.write_text("[melden]\nbericht = false\n")
            self.assertFalse(dotdoctor.report_enabled(p))


class Drift(unittest.TestCase):
    """Abschnitt „Abweichungen“: dotdrift --json → Befunde, und das Merken für die Wache."""
    DATA = {"areas": [
        {"area": "pakete", "title": "Pakete (packages/)", "skipped": [],
         "items": [{"kind": "neu", "name": "foo", "list": "pkglist.txt", "text": "installiert, fehlt in pkglist.txt"}]},
        {"area": "etc", "title": "Systemdateien", "skipped": [], "items": []},
        {"area": "dienste", "title": "Dienste", "skipped": ["systemctl nicht verfügbar"], "items": []},
        {"area": "home", "title": "Home", "skipped": [],
         "items": [{"kind": "übernommen", "name": "x"}, {"kind": "tot", "name": "~/a", "text": "t1"},
                   {"kind": "tot", "name": "~/b", "text": "t2"}]}]}

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = mock.patch.object(dotdoctor, "DRIFT_STATE", Path(d.name) / "drift.json")
        p.start()
        self.addCleanup(p.stop)
        self.runs = 0

    def runner(self):
        self.runs += 1
        return self.DATA

    def test_befunde(self):
        f = dotdoctor.drift_findings(self.DATA)
        self.assertEqual([(s, m) for s, m, _ in f], [
            ("warn", "Pakete (packages/): 1 Abweichung → dotdrift pakete"),
            ("ok", "Systemdateien: wie im Repo"),
            ("warn", "Home: 2 Abweichungen → dotdrift home")])
        self.assertEqual(f[0][2], "foo: installiert, fehlt in pkglist.txt")
        self.assertEqual(f[2][2], "~/a: t1\n~/b: t2")

    def test_geheimnis_ist_fehler(self):
        data = {"areas": [{"area": "home", "title": "Home", "skipped": [],
                           "items": [{"kind": "geheimnis", "name": "app/.env", "text": "x"}]}]}
        f = dotdoctor.drift_findings(data)
        self.assertEqual(f[0][:2], ("fail", "1 Datei im Repo-Arbeitsbaum sieht nach Zugangsdaten aus – nicht committen"))
        self.assertEqual(f[0][2], "app/.env")
        self.assertEqual(f[1][0], "warn")

    def test_wache_merkt_sich_das_ergebnis_eine_woche(self):
        week = dotdoctor.DRIFT_EVERY
        self.assertEqual(dotdoctor.drift_data(NOW, week, self.runner), self.DATA)
        self.assertEqual(dotdoctor.drift_data(NOW + week - 1, week, self.runner), self.DATA)
        self.assertEqual(self.runs, 1)
        dotdoctor.drift_data(NOW + week + 1, week, self.runner)
        self.assertEqual(self.runs, 2)

    def test_handlauf_prueft_immer_neu_und_fehler_bleibt_ungemerkt(self):
        dotdoctor.drift_data(NOW, None, self.runner)
        dotdoctor.drift_data(NOW, None, self.runner)
        self.assertEqual(self.runs, 2)
        dotdoctor.DRIFT_STATE.unlink()
        self.assertIsNone(dotdoctor.drift_data(NOW, 100, lambda: None))
        self.assertFalse(dotdoctor.DRIFT_STATE.exists())

    def test_kaputter_merker(self):
        dotdoctor.DRIFT_STATE.write_text("{kaputt")
        self.assertEqual(dotdoctor.drift_data(NOW, 100, self.runner), self.DATA)
        self.assertEqual(self.runs, 1)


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
            self.assertIn("Beheben: backup verify", notes)       # Aktion im Text (Knopf über systemd-run-Attrappe)
            self.assertTrue((home / ".local/state/dotdoctor/watch.json").exists())
            self.assertTrue((home / ".local/state/dotdoctor/drift.json").exists())   # dotdrift lief mit
            self.assertIn("-u critical -a dotdoctor Sicherheit: 1 Paket mit bekannter Sicherheitslücke", notes)
            self.assertNotIn("keine Firewall", notes)              # systemctl-Attrappe: alles aktiv
            self.run_watch(home)
            self.assertEqual((home / "notify.log").read_text(), notes)


class NacharbeitFindings(unittest.TestCase):
    @staticmethod
    def z(id_, status, sudo=False):
        return {"id": id_, "titel": f"Titel {id_}", "status": status, "sudo": sudo}

    def test_gemischt(self):
        zeilen = [self.z("0001-a", "erledigt"), self.z("0002-b", "fehler"), self.z("0003-c", "offen", sudo=True),
                  self.z("0004-d", "von-hand"), self.z("0005-e", "nicht-noetig")]
        f = dotdoctor.nacharbeit_findings(zeilen)
        self.assertEqual([(s, m) for s, m, _ in f],
                         [("fail", "Nacharbeiten: 1 fehlgeschlagen → nacharbeit zeige <id>"),
                          ("warn", "Nacharbeiten: 2 offen → nacharbeit lauf")])
        self.assertEqual(f[1][2], "0003-c: Titel 0003-c (sudo)\n0004-d: Titel 0004-d – von Hand")
        # Wache: nur Fehlschläge
        self.assertEqual(len(dotdoctor.nacharbeit_findings(zeilen, nur_fehler=True)), 1)

    def test_alles_erledigt_und_leer(self):
        self.assertEqual([m for _, m, _ in dotdoctor.nacharbeit_findings([self.z("0001-a", "nicht-noetig")])],
                         ["Nacharbeiten: alle 1 erledigt oder nicht nötig"])
        self.assertEqual(dotdoctor.nacharbeit_findings([]), [])


class AbnahmeFindings(unittest.TestCase):
    @staticmethod
    def z(id_, status, grund=""):
        return {"id": id_, "status": status, "grund": grund, "notiz": ""}

    def msgs(self, *args, **kw):
        return [(s, m) for s, m, _ in dotdoctor.abnahme_findings(*args, **kw)]

    def test_noch_nicht_begonnen(self):
        f = self.msgs([self.z("a", "offen"), self.z("b", "offen")], False)
        self.assertEqual(f, [("warn", "Abnahme auf diesem Rechner noch nicht begonnen (2 Prüfungen) → abnahme lauf")])

    def test_gemischt(self):
        zeilen = [self.z("a", "ok"), self.z("b", "fehler", "Exit-Code 1, erwartet 0"), self.z("c", "veraltet"),
                  self.z("d", "uebersprungen"), self.z("e", "offen")]
        f = dotdoctor.abnahme_findings(zeilen, True)
        self.assertEqual([m for _, m, _ in f], ["Abnahme: 1 Prüfung(en) fehlgeschlagen",
                                                "Abnahme: 1 Prüfung(en) wieder offen – Repo seitdem geändert",
                                                "Abnahme: 2 von 5 Prüfungen offen → abnahme lauf"])
        self.assertIn("b: Exit-Code 1, erwartet 0", f[0][2])
        self.assertEqual(f[2][2], "d, e")
        # Wache: nur Fehlschläge
        self.assertEqual([m for _, m, _ in dotdoctor.abnahme_findings(zeilen, True, nur_fehler=True)],
                         ["Abnahme: 1 Prüfung(en) fehlgeschlagen"])

    def test_alles_bestanden_und_leer(self):
        self.assertEqual(self.msgs([self.z("a", "ok")], True), [("ok", "Abnahme: alle 1 Prüfungen bestanden")])
        self.assertEqual(self.msgs([], True), [])

    def test_echter_katalog_ohne_stand(self):
        with tempfile.TemporaryDirectory() as d:
            env = {**os.environ, "HOME": d, "XDG_STATE_HOME": d}
            r = subprocess.run([sys.executable, str(_env.ROOT / "bin/.local/bin/dotdoctor"), "--abnahme", "--json"],
                               env=env, capture_output=True, text=True, timeout=60)
        res = json.loads(r.stdout)["results"]
        self.assertEqual(len(res), 1, res)
        self.assertIn("noch nicht begonnen", res[0]["msg"])


class SysupdateFindings(unittest.TestCase):
    """Abschnitt „Systemupdate“: Alter aus pacman.log, letzter sysupdate-Lauf aus last.json."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.state = Path(d.name)

    def last(self, **kw):
        (self.state / "last.json").write_text(json.dumps({"time": NOW - 2 * DAY, "duration": 600, **kw}))

    def states(self, upgrade):
        return [f[0] for f in dotdoctor.sysupdate_findings(self.state, upgrade, NOW)]

    def test_kein_arch(self):
        self.assertEqual(self.states(None), [])

    def test_alter(self):
        self.assertEqual(self.states(NOW - 3 * DAY), ["ok"])
        self.assertEqual(self.states(NOW - 40 * DAY), ["warn"])
        self.assertEqual(self.states(0), ["warn"])

    def test_fehlgeschlagen_bis_spaeteres_update(self):
        self.last(ok=False, steps=[{"cmd": "yay -Syu", "rc": 1}])
        f = dotdoctor.sysupdate_findings(self.state, int(NOW - 2 * DAY), NOW)
        self.assertEqual([x[0] for x in f], ["ok", "fail"])
        self.assertIn("yay -Syu: Exit 1", f[1][1])
        self.assertEqual(self.states(NOW - DAY), ["ok"])           # später lief ein Update durch

    def test_erzwungen(self):
        self.last(ok=True, forced=True)
        self.assertEqual(self.states(NOW - 2 * DAY), ["ok", "warn"])

    def test_kaputtes_json(self):
        (self.state / "last.json").write_text("{")
        self.assertEqual(self.states(NOW - DAY), ["ok"])

    def test_pacman_log(self):
        log = self.state / "pacman.log"
        log.write_text("[2026-12-01T10:00:00+0100] [PACMAN] starting full system upgrade\n"
                       "[2026-12-03T10:00:00+0100] [PACMAN] Running 'pacman -S foo'\n")
        with mock.patch.object(dotdoctor, "PACMAN_LOG", log):
            self.assertEqual(dotdoctor._last_upgrade(), int(dotdoctor.datetime.fromisoformat("2026-12-01T10:00:00+0100").timestamp()))
        with mock.patch.object(dotdoctor, "PACMAN_LOG", self.state / "fehlt"):
            self.assertIsNone(dotdoctor._last_upgrade())


class Programs(unittest.TestCase):
    """Abschnitt „Programme“: fehlende Befehle aus packages/befehle.txt mit Paket und Installationsbefehl."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.repo = Path(d.name)
        (self.repo / "packages").mkdir()
        (self.repo / "packages/befehle.txt").write_text(
            "# Kopf\nhyprctl hyprland\nmatugen matugen-bin\ngsettings glib2 nautilus  # über nautilus\n"
            "awww awww\nawww-daemon awww\n/opt/fehlt/agent  polkit-gnome\n")
        (self.repo / "packages/aur.txt").write_text("matugen-bin\n")

    def findings(self, have: set[str]):
        return dotdoctor.programs_findings(self.repo, which=lambda c: f"/usr/bin/{c}" if c in have else None)

    def test_ohne_liste_kein_abschnitt(self):
        (self.repo / "packages/befehle.txt").unlink()
        self.assertIsNone(self.findings(set()))

    def test_alles_da(self):
        (self.repo / "packages/befehle.txt").write_text("hyprctl hyprland\nsh bash\n")
        [(state, msg, _)] = self.findings({"hyprctl", "sh"})
        self.assertEqual(state, "ok")
        self.assertIn("alle 2", msg)

    def test_fehlende_mit_installationsbefehl(self):
        [(state, msg, detail)] = self.findings({"hyprctl"})
        self.assertEqual(state, "warn")
        self.assertIn("5 Programme fehlen", msg)
        lines = detail.splitlines()
        # Repo-Pakete über pacman, AUR über yay; „über“-Paket statt der Abhängigkeit (sonst ausdrücklich installiert)
        self.assertEqual(lines[0], "sudo pacman -S --needed awww nautilus polkit-gnome")
        self.assertEqual(lines[1], "yay -S --needed matugen-bin")
        self.assertIn("awww: awww, awww-daemon", lines)
        self.assertIn("glib2: gsettings", lines)

    def test_absoluter_pfad(self):
        exe = self.repo / "agent"
        exe.write_text("#!/bin/sh\n")
        exe.chmod(0o755)
        (self.repo / "packages/befehle.txt").write_text(f"{exe} polkit-gnome\n")
        self.assertEqual(self.findings(set())[0][0], "ok")

    def test_echte_liste_ist_lesbar(self):
        entries = dotdoctor.read_befehle(_env.ROOT / "packages/befehle.txt")
        self.assertEqual(entries["gsettings"], ("glib2", "nautilus"))
        self.assertTrue(all(pkg for pkg, _ in entries.values()))


if __name__ == "__main__":
    unittest.main()


class Neuaufbau(unittest.TestCase):
    """Abschnitt „Neuaufbau“: offene Handgriffe nach bootstrap.sh, verschwindet, sobald alles erledigt ist."""
    START = "2026-12-01T10:00:00+01:00"

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name)
        self.state = self.home / ".local/state/bootstrap"
        self.state.mkdir(parents=True)
        self.secrets: set[str] = set()

    def schritte(self, *steps: str) -> None:
        (self.state / "erledigt").write_text("".join(f"{s} {self.START}\n" for s in steps))

    def datei(self, rel: str, text: str = "", mtime: float | None = None) -> Path:
        p = self.home / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        if mtime is not None:
            os.utime(p, (mtime, mtime))
        return p

    def alles_erledigt(self) -> None:
        self.schritte(*dotdoctor.BOOTSTRAP_STEPS)
        start = datetime_ts(self.START)
        self.datei(".local/share/keyrings/login.keyring")
        self.datei(".local/state/backup/last-restore", json.dumps({"neu": 40, "ersetzt": 2, "snapshot": "ab12"}))
        self.datei(".local/share/quickshell/calendars.json", json.dumps([{"name": "Privat", "url": "x"}]))
        self.datei(".local/share/quickshell/mail.json", json.dumps([{"user": "ich@example.org"}]))
        self.secrets.add("ich@example.org")
        self.secrets.add("url")                                   # fernmeldung
        self.datei(".cache/wallpaper-picker/current")
        self.datei(".config/backup/config", "RESTIC_REPOSITORY=x\n")
        self.datei(".local/state/backup/last-success", "x\n", mtime=start + 3600)
        self.datei(".local/state/backup/last-verify", json.dumps({"ok": True, "time": start + 7200}))

    def findings(self):
        return dotdoctor.rebuild_findings(self.home, self.state,
                                          lambda *a: a[-1] in self.secrets)

    def offen(self) -> list[str]:
        return [m for s, m, _ in self.findings() if s != "ok"]

    def test_fernmeldung(self):
        self.alles_erledigt()
        self.secrets.discard("url")
        self.assertEqual(self.offen(), [])                         # nie genutzt → Entscheidung, kein offener Punkt
        self.datei(".local/state/fernmeldung/status.json", "{}")   # aus dem Backup: der alte Rechner hat gemeldet
        self.assertEqual(len(self.offen()), 1)
        self.assertIn("fernmeldung einrichten", self.offen()[0])
        self.datei(".config/fernmeldung/config.toml", '[ziel]\nart = "aus"\n')
        self.assertEqual(self.offen(), [])

    def test_ohne_bootstrap_kein_abschnitt(self):
        self.assertIsNone(self.findings())

    def test_fertig_marker_blendet_aus(self):
        self.schritte("pruefen")
        (self.state / "fertig").write_text("x\n")
        self.assertIsNone(self.findings())

    def test_alles_erledigt(self):
        self.alles_erledigt()
        self.assertEqual(self.offen(), [])
        self.assertTrue(any("42 Dateien aus Stand ab12" in m for _, m, _ in self.findings()))

    def test_frisch_nach_installieren(self):
        self.schritte("pruefen", "grundpakete", "repo", "installieren")
        offen = "\n".join(self.offen())
        for text in ("daten, abschluss offen", "Schlüsselbund", "Daten noch nicht zurückgeholt", "keine Konten",
                     "kein Wallpaper", "kein Backup eingerichtet"):
            self.assertIn(text, offen)

    def test_zurueckgeholter_backup_stand_zaehlt_nicht_als_eigener_lauf(self):
        self.alles_erledigt()
        start = datetime_ts(self.START)
        os.utime(self.home / ".local/state/backup/last-success", (start - 86400, start - 86400))
        self.datei(".local/state/backup/last-verify", json.dumps({"ok": True, "time": start - 86400}))
        self.assertEqual(self.offen(), ["noch kein Backup von diesem Rechner → backup run",
                                        "Backup von diesem Rechner noch nicht geprüft → nach backup run: backup verify"])

    def test_fehlgeschlagene_pruefung_ist_offen(self):
        self.alles_erledigt()
        self.datei(".local/state/backup/last-verify", json.dumps({"ok": False, "time": datetime_ts(self.START) + 9}))
        self.assertEqual(len(self.offen()), 1)

    def test_postfach_ohne_passwort(self):
        self.alles_erledigt()
        self.secrets.discard("ich@example.org")
        f = [x for x in self.findings() if x[0] != "ok"]
        self.assertEqual(len(f), 1)
        self.assertIn("Postfächer ohne Passwort", f[0][1])
        self.assertEqual(f[0][2], "ich@example.org")

    def test_ohne_daten_ist_kein_punkt(self):
        self.alles_erledigt()
        (self.home / ".local/state/backup/last-restore").unlink()
        (self.state / "ohne-daten").write_text("x\n")
        self.assertEqual(self.offen(), [])

    def test_kaputte_dateien_stoeren_nicht(self):
        self.alles_erledigt()
        self.datei(".local/state/backup/last-restore", "{kaputt")
        self.datei(".local/share/quickshell/mail.json", "{kaputt")
        self.datei(".local/state/backup/last-verify", "[]")
        self.assertEqual(self.offen(), ["Backup von diesem Rechner noch nicht geprüft → nach backup run: backup verify"])

    def run_cli(self) -> subprocess.CompletedProcess:
        env = {**os.environ, "HOME": str(self.home)}
        env.pop("XDG_STATE_HOME", None)
        return subprocess.run([sys.executable, str(_env.ROOT / "bin/.local/bin/dotdoctor"), "--neuaufbau"],
                              env=env, capture_output=True, text=True, timeout=30)

    def test_cli_offen_exit_1(self):
        self.schritte("pruefen")
        r = self.run_cli()
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("Neuaufbau", r.stdout)
        self.assertFalse((self.state / "fertig").exists())

    def test_cli_alles_erledigt_setzt_marker_und_schweigt_danach(self):
        self.alles_erledigt()
        self.secrets.clear()
        (self.home / ".local/share/quickshell/mail.json").write_text("[]")   # echtes secret-tool nicht befragen
        self.datei(".config/fernmeldung/config.toml", '[ziel]\nart = "aus"\n')
        r = self.run_cli()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Neuaufbau abgeschlossen", r.stdout)
        self.assertTrue((self.state / "fertig").exists())
        r = self.run_cli()
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "Kein Neuaufbau offen."))


def datetime_ts(iso: str) -> float:
    from datetime import datetime
    return datetime.fromisoformat(iso).timestamp()


class Abschnitte(unittest.TestCase):
    """Registry ABSCHNITTE: --nur, Exit-Regeln, Laufzeiten, abgestürzte Prüfung, Zeitlimit für Befehle."""

    def setUp(self):
        dotdoctor.RESULTS.clear()
        dotdoctor.ZEITEN.clear()
        self.addCleanup(dotdoctor.RESULTS.clear)
        self.addCleanup(dotdoctor.ZEITEN.clear)
        for name in ("failures", "JSON", "ABSCHNITTE"):
            self.addCleanup(setattr, dotdoctor, name, getattr(dotdoctor, name))
        dotdoctor.failures, dotdoctor.JSON = 0, True

    def fake(self, **checks):
        """Abschnitte durch Attrappen ersetzen: name → (Liste von (state, msg), Exit-Regel)."""
        def make(name, found):
            def fn(_opts):
                dotdoctor.section(name.title())
                for state, msg in found:
                    dotdoctor.report(state, msg)
            return fn
        dotdoctor.ABSCHNITTE = {n: (make(n, f), regel) for n, (f, regel) in checks.items()}

    def test_parse_nur(self):
        self.assertEqual(dotdoctor.parse_nur("sicherheit,backup"), ["sicherheit", "backup"])
        self.assertEqual(dotdoctor.parse_nur("sich, back,sich"), ["sicherheit", "backup"])   # Präfix, doppelt
        self.assertEqual(dotdoctor.parse_nur("system"), ["system"])      # exakter Name schlägt Präfix (sysupdate)
        for bad in ("s", "gibtsnicht", "", None):
            with self.assertRaises(ValueError):
                dotdoctor.parse_nur(bad)

    def test_einzelflags_sind_abschnitte(self):
        self.assertLessEqual(set(dotdoctor.EINZELFLAGS), set(dotdoctor.ABSCHNITTE))

    def test_nur_laeuft_in_fester_reihenfolge_mit_zeiten(self):
        self.fake(a=([("ok", "a1")], "fail"), b=([("warn", "b1"), ("ok", "b2")], "fail"), c=([], "fail"))
        n = dotdoctor.run_all(False, ["c", "a"])
        self.assertEqual(n, 0)
        self.assertEqual([z["id"] for z in dotdoctor.ZEITEN], ["a", "c"])
        self.assertTrue(all(isinstance(z["dauer_ms"], int) for z in dotdoctor.ZEITEN))
        self.assertEqual([(r["abschnitt"], r["msg"]) for r in dotdoctor.RESULTS], [("a", "a1")])

    def test_exit_regeln(self):
        self.fake(streng=([("warn", "w")], "befund"), normal=([("warn", "w")], "fail"), still=([("fail", "f")], "nie"))
        for nur, rc in ((["normal"], 0), (["streng"], 1), (["still"], 0), (["normal", "streng"], 1)):
            with self.subTest(nur=nur):
                dotdoctor.RESULTS.clear(), dotdoctor.ZEITEN.clear()
                dotdoctor.failures = 0
                dotdoctor.run_all(False, nur)
                self.assertEqual(dotdoctor.exit_code(nur), rc)
        dotdoctor.failures = 1                       # Gesamtlauf: nur ✗ zählt, egal in welchem Abschnitt
        self.assertEqual(dotdoctor.exit_code(None), 1)

    def test_abgestuerzte_pruefung_wird_befund(self):
        def kaputt(_opts):
            raise KeyError("x")
        self.fake(davor=([("ok", "läuft")], "fail"), danach=([("ok", "läuft auch")], "fail"))
        dotdoctor.ABSCHNITTE = {"davor": dotdoctor.ABSCHNITTE["davor"], "kaputt": (kaputt, "fail"),
                                "danach": dotdoctor.ABSCHNITTE["danach"]}
        dotdoctor.run_all(False)
        self.assertEqual([(r["section"], r["state"]) for r in dotdoctor.RESULTS],
                         [("Davor", "ok"), ("kaputt", "fail"), ("Danach", "ok")])
        self.assertIn("KeyError", dotdoctor.RESULTS[1]["msg"])
        self.assertEqual(dotdoctor.failures, 1)

    def test_haengender_befehl_bricht_ab(self):
        dotdoctor.section("Test")
        with mock.patch.object(dotdoctor, "SH_TIMEOUT", 0.3):
            t = time.monotonic()
            rc, out = dotdoctor.sh("sleep 5 | cat")       # Pipe: auch das Kind von bash muss weg
        self.assertLess(time.monotonic() - t, 3)
        self.assertEqual((rc, out), (dotdoctor.TIMEOUT_RC, ""))
        self.assertEqual(dotdoctor.RESULTS[-1]["state"], "warn")
        self.assertIn("Befehl hängt", dotdoctor.RESULTS[-1]["msg"])

    def langsam(self, dauer: dict[str, float]):
        """Abschnitte, die unterschiedlich lange brauchen und zwischendurch melden (verschränkt in Threads)."""
        def make(name, sek):
            def fn(_opts):
                dotdoctor.section(name.title())
                dotdoctor.report("ok", f"{name} vorher")
                time.sleep(sek)
                dotdoctor.report("warn" if name == "b" else "ok", f"{name} nachher", "Detail")
            return fn
        dotdoctor.ABSCHNITTE = {n: (make(n, s), "fail") for n, s in dauer.items()}

    def test_parallel_schneller_und_in_fester_reihenfolge(self):
        self.addCleanup(setattr, dotdoctor, "PARALLEL", dotdoctor.PARALLEL)
        dotdoctor.PARALLEL = True
        self.langsam({"a": 0.6, "b": 0.1, "c": 0.4, "d": 0.0})      # a wird zuletzt fertig
        t = time.monotonic()
        n = dotdoctor.run_all(False)
        self.assertLess(time.monotonic() - t, 1.0)                    # seriell: 1,1 s
        self.assertEqual(n, 1)
        self.assertEqual([(r["section"], r["abschnitt"], r["msg"]) for r in dotdoctor.RESULTS],
                         [(n.title(), n, f"{n} {w}") for n in "abcd" for w in ("vorher", "nachher")])
        self.assertEqual([z["id"] for z in dotdoctor.ZEITEN], list("abcd"))
        self.assertGreaterEqual(dotdoctor.ZEITEN[0]["dauer_ms"], 550)
        self.assertLess(dotdoctor.DAUER_MS, 1000)

    def test_parallel_und_seriell_gleiche_ausgabe(self):
        import contextlib
        import io
        self.addCleanup(setattr, dotdoctor, "PARALLEL", dotdoctor.PARALLEL)
        dotdoctor.JSON = False
        out = {}
        for parallel in (True, False):
            dotdoctor.RESULTS.clear(), dotdoctor.ZEITEN.clear()
            dotdoctor.PARALLEL = parallel
            self.langsam({"a": 0.2, "b": 0.0, "c": 0.1})
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                dotdoctor.run_all(False)
            out[parallel] = (buf.getvalue(), list(dotdoctor.RESULTS))
        self.assertEqual(out[True], out[False])
        self.assertIn("\033[1mB\033[0m\n  \033[32m✓\033[0m b vorher", out[True][0])

    def test_abschnitt_aendert_globale_listen_erst_beim_zusammenfuehren(self):
        self.fake(a=([("fail", "kaputt")], "fail"))
        buf = dotdoctor.run_section("a", {})
        self.assertEqual((dotdoctor.RESULTS, dotdoctor.failures), ([], 0))
        self.assertEqual(dotdoctor._merge(buf), 1)
        self.assertEqual((len(dotdoctor.RESULTS), dotdoctor.failures), (1, 1))

    def test_zeiten_text(self):
        text = dotdoctor.zeiten_text([{"id": "a", "dauer_ms": 100, "befunde": 0},
                                      {"id": "b", "dauer_ms": 2500, "befunde": 1}], 2510)
        zeilen = text.splitlines()
        self.assertIn("b", zeilen[1])                  # langsamster zuerst
        self.assertIn("2.60 s  Summe", zeilen[-2])
        self.assertIn("2.51 s  gesamt", zeilen[-1])

    def test_cli_nur_und_liste(self):
        dd = str(_env.ROOT / "bin/.local/bin/dotdoctor")
        with tempfile.TemporaryDirectory() as d:
            env = {**os.environ, "HOME": d, "XDG_STATE_HOME": d}
            r = subprocess.run([sys.executable, dd, "--nur", "backup,matugen", "--json"], env=env,
                               capture_output=True, text=True, timeout=60)
            data = json.loads(r.stdout)
            self.assertEqual([z["id"] for z in data["abschnitte"]], ["matugen", "backup"])
            self.assertEqual({r["abschnitt"] for r in data["results"]}, {"matugen", "backup"})
            r = subprocess.run([sys.executable, dd, "--nur", "quatsch"], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)
            self.assertIn("--liste", r.stderr)
            r = subprocess.run([sys.executable, dd, "--liste"], env=env, capture_output=True, text=True)
            self.assertEqual([l.split()[0] for l in r.stdout.splitlines()], list(dotdoctor.ABSCHNITTE))


class Verlauf(unittest.TestCase):
    """Befund-Verlauf: seit wann offen, wann behoben – nur für Abschnitte, die gelaufen sind."""

    def r(self, abschnitt, msg, state="warn"):
        return {"section": abschnitt.title(), "abschnitt": abschnitt, "state": state, "msg": msg, "detail": []}

    def test_seit_bleibt_und_behoben_nur_wenn_abschnitt_lief(self):
        v = {"offen": {}, "behoben": []}
        v = dotdoctor.verlauf_aktualisieren(v, [self.r("backup", "letztes Backup vor 4 Tagen"),
                                                self.r("sicherheit", "keine Firewall aktiv"),
                                                self.r("system", "Kernel 6.1", "ok")], {"backup", "sicherheit"}, NOW)
        self.assertEqual(len(v["offen"]), 2)
        # Tag 2: Backup ist ✗ geworden (andere Zahl, gleicher Befund), Sicherheit lief nicht mit (--nur backup)
        v = dotdoctor.verlauf_aktualisieren(v, [self.r("backup", "letztes Backup vor 15 Tagen", "fail")], {"backup"},
                                            NOW + DAY)
        e = v["offen"]["backup|letztes Backup vor # Tagen"]
        self.assertEqual((e["seit"], e["zuletzt"], e["state"]), (NOW, NOW + DAY, "fail"))
        self.assertIn("sicherheit|keine Firewall aktiv", v["offen"])
        self.assertEqual(v["behoben"], [])
        # Tag 3: alles lief, beides weg → behoben mit Zeitraum
        v = dotdoctor.verlauf_aktualisieren(v, [], {"backup", "sicherheit"}, NOW + 2 * DAY)
        self.assertEqual(v["offen"], {})
        self.assertEqual(sorted((e["abschnitt"], e["seit"], e["bis"]) for e in v["behoben"]),
                         [("backup", NOW, NOW + 2 * DAY), ("sicherheit", NOW, NOW + 2 * DAY)])

    def test_behoben_ist_begrenzt(self):
        v = {"offen": {f"a|m{i}": {"abschnitt": "a", "section": "A", "state": "warn", "msg": f"m{i}", "seit": 1,
                                  "zuletzt": 1} for i in range(80)}, "behoben": []}
        v = dotdoctor.verlauf_aktualisieren(v, [], {"a"}, NOW)
        self.assertEqual(len(v["behoben"]), dotdoctor.VERLAUF_BEHOBEN_MAX)

    def test_kaputte_datei(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "verlauf.json"
            for inhalt in ("", "[]", '{"offen": 1}', "kein json"):
                p.write_text(inhalt)
                self.assertEqual(dotdoctor.verlauf_laden(p), {"offen": {}, "behoben": []})

    def test_report_ergaenzt_seit_und_bericht_nennt_alter(self):
        self.addCleanup(setattr, dotdoctor, "VERLAUF_OFFEN", {})
        self.addCleanup(dotdoctor.RESULTS.clear)
        self.addCleanup(setattr, dotdoctor, "failures", dotdoctor.failures)
        self.addCleanup(setattr, dotdoctor, "SECTION", dotdoctor.SECTION)
        dotdoctor.VERLAUF_OFFEN = {"Backup|letztes Backup vor # Tagen": {"seit": NOW - 5 * DAY}}
        with mock.patch.object(dotdoctor, "JSON", True):
            dotdoctor.section("Backup")
            dotdoctor.report("warn", "letztes Backup vor 6 Tagen")
            dotdoctor.report("warn", "ganz neu")
        self.assertEqual([r.get("seit") for r in dotdoctor.RESULTS], [NOW - 5 * DAY, None])
        _, text, _ = dotdoctor.report_message(dotdoctor.RESULTS, "t470", NOW)
        self.assertIn("Backup: letztes Backup vor 6 Tagen (seit 5 Tagen)", text)
        self.assertIn("Backup: ganz neu\n", text + "\n")

    def test_dauer(self):
        self.assertEqual([dotdoctor._dauer(s) for s in (5, 600, 7200, DAY, 3 * DAY)],
                         ["1 min", "10 min", "2 h", "1 Tag", "3 Tagen"])

    def test_cli_schreibt_verlauf_und_zeigt_ihn(self):
        dd = str(_env.ROOT / "bin/.local/bin/dotdoctor")
        with tempfile.TemporaryDirectory() as d:
            env = {**os.environ, "HOME": d, "XDG_STATE_HOME": d}
            run = lambda *a: subprocess.run([sys.executable, dd, *a], env=env, capture_output=True, text=True,  # noqa: E731
                                            timeout=60)
            run("--nur", "backup")
            v = json.loads(run("--verlauf", "--json").stdout)
            self.assertEqual([e["abschnitt"] for e in v["offen"].values()], ["backup"])
            first = json.loads(run("--nur", "backup", "--json").stdout)["results"]
            self.assertTrue(all("seit" in r for r in first if r["state"] != "ok"), first)
            self.assertIn("kein Backup", run("--verlauf").stdout)
