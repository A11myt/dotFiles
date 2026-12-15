"""dotdoctor-Aktionen: Regeln passen zu echten Meldungen, Argumente werden geprüft, Ausführung direkt/im Terminal."""
import importlib.machinery
import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _env

_loader = importlib.machinery.SourceFileLoader("dotdoctor_aktionen", str(_env.ROOT / "bin/.local/bin/dotdoctor"))
_spec = importlib.util.spec_from_loader("dotdoctor_aktionen", _loader)
dd = importlib.util.module_from_spec(_spec)
_loader.exec_module(dd)

NOW = 1_800_000_000.0
DAY = 86400


def echte_meldungen() -> list[tuple[str, str, str]]:
    """(Abschnitt, Meldung, Detail) – so weit möglich aus den Befund-Funktionen erzeugt, sonst wörtlich aus dotdoctor."""
    out = []
    with tempfile.TemporaryDirectory() as d:
        home = Path(d)
        (home / ".config/backup").mkdir(parents=True)
        (home / ".config/backup/config").write_text("x\n")
        out += [("Backup", m, det) for _, m, det in dd.backup_findings(home, NOW, lambda t: False)]
        st = home / ".local/state/backup"
        st.mkdir(parents=True)
        (st / "last-success").write_text("")
        (st / "last-verify").write_text(json.dumps({"time": NOW - 90 * DAY, "ok": False, "msg": "x"}))
        out += [("Backup", m, det) for _, m, det in dd.backup_findings(home, NOW + 20 * DAY, lambda t: True)]
        (st / "last-verify").write_text(json.dumps({"time": NOW - 90 * DAY, "ok": True}))
        out += [("Backup", m, det) for _, m, det in dd.backup_findings(home, NOW, lambda t: True)]
        sysst = home / "sysupdate"
        sysst.mkdir()
        out += [("Systemupdate", m, det) for _, m, det in dd.sysupdate_findings(sysst, 0, NOW)]
        (sysst / "last.json").write_text(json.dumps({"ok": False, "time": NOW - DAY, "steps": [{"cmd": "yay", "rc": 1}]}))
        out += [("Systemupdate", m, det) for _, m, det in dd.sysupdate_findings(sysst, int(NOW - 40 * DAY), NOW)]
        (sysst / "last.json").write_text(json.dumps({"ok": True, "forced": True, "time": NOW}))
        out += [("Systemupdate", m, det) for _, m, det in dd.sysupdate_findings(sysst, int(NOW), NOW)]
    drift = {"areas": [{"area": a, "title": a.title(), "items": [{"name": "x", "kind": "fehlt"}]}
                       for a in ("pakete", "etc", "dienste", "home")]}
    out += [("Abweichungen Rechner ↔ Repo", m, det) for _, m, det in dd.drift_findings(drift)]
    z = [{"id": "a", "status": "offen", "grund": "", "notiz": ""}]
    out += [("Abnahme", m, det) for _, m, det in dd.abnahme_findings(z, False)]
    out += [("Fernmeldung", m, det) for _, m, det in dd.fern_findings({"eingerichtet": False}, NOW)]
    out += [("Fernmeldung", m, det) for _, m, det in dd.fern_findings(
        {"eingerichtet": True, "warteschlange": 2, "aelteste": NOW - 3 * DAY, "letzter_fehler": {"msg": "x"}}, NOW)]
    out += [("Fernmeldung", m, det) for _, m, det in dd.fern_findings(
        {"eingerichtet": True, "letzter_fehler": {"time": NOW, "msg": "403"}}, NOW)]
    inv = [{"id": "restic", "name": "restic-Backup-Passwort", "art": "schluesselbund", "vorhanden": True,
            "eintraege": [{"state": "warn", "msg": "außerhalb des Geräts gesichert? noch nie bestätigt", "detail": "",
                           "aussen_bestaetigt": None}]},
           {"id": "gh", "name": "GitHub-CLI-Anmeldung", "art": "gh", "vorhanden": True,
            "eintraege": [{"state": "warn", "msg": "ich@github.com: Token im Klartext (~/.config/gh/hosts.yml)",
                           "detail": ""}]}]
    for karte in ({"state": "warn", "msg": "Notfallkarte noch nie abgelegt", "detail": ""},
                  {"state": "warn", "msg": "Notfallkarte veraltet (Zugänge haben sich seit 1.1.2026 geändert)",
                   "detail": ""}):
        out += [("Zugänge", m, det) for _, m, det in dd.zugaenge_findings(inv, karte, [])]
    # wörtlich (Befunde direkt in check_*-Funktionen mit Systemzugriff)
    src = (_env.ROOT / "bin/.local/bin/dotdoctor").read_text()
    for sec, msg in [
        ("Matugen / Theming", "kein wallthemes-Cache für das aktuelle Wallpaper (wallthemes build)"),
        ("Matugen / Theming", "Ausgaben weichen vom aktuellen Wallpaper ab (veraltet oder von Hand geändert)"),
        ("Matugen / Theming", "Caches ohne Bild (wallthemes clean)"),
        ("Hyprland", "Quickshell läuft nicht (Leiste/Benachrichtigungen fehlen) → qs-restart"),
        ("Hyprland", "Fehler seit dem Start → qs-check prüft den Repo-Stand"),
        ("Hyprland", "themes/matugen.lua fehlt → matugen neu laufen lassen (wallthemes)"),
        ("Dotfiles", "stow meldet Konflikte"),
        ("Dotfiles", "kaputte Symlinks"),
        ("System", ".pacnew-Dateien abgleichen: sysupdate pacnew"),
        ("System", "fehlgeschlagene Dienste"),
        ("Sicherheit", "zugänglich (dotdoctor --rechte repariert)"),
        ("Sicherheit", "Secret-Check vor Commits nicht aktiv – das Repo ist öffentlich"),
        ("Sicherheit", "hypridle läuft nicht → keine automatische Sperre"),
        ("Neuaufbau", "Fernmeldung noch nicht eingerichtet → fernmeldung einrichten (Ausfälle aufs Handy)"),
        ("Neuaufbau", "noch kein Backup von diesem Rechner → backup run"),
        ("Neuaufbau", "Backup von diesem Rechner noch nicht geprüft → nach backup run: backup verify"),
        ("Hardware", "kein gespeichertes Hardware-Profil (Hyprland/Quickshell nehmen Standardwerte)"),
        ("Hardware", "Pakete für diese Hardware fehlen: "),
    ]:
        assert msg in src, f"Meldung steht nicht (mehr) in dotdoctor: {msg}"
        out.append((sec, ("3 private Dateien/Ordner für andere " + msg) if sec == "Sicherheit" and "zugänglich" in msg
                    else ("Quickshell meldet 2 " + msg) if msg.startswith("Fehler seit") else
                    ("3 " + msg) if msg.startswith("Caches") else msg, ""))
    out.append(("Neuaufbau", "bootstrap.sh nicht fertig: daten offen → bootstrap.sh (macht dort weiter)", ""))
    out.append(("Sicherheit", "2 Pakete mit bekannter Sicherheitslücke, Update verfügbar (1 kritisch/hoch)", ""))
    out.append(("Hardware", "Hardware hat sich seit dem letzten Hyprland-Start geändert (neu: nvidia)", ""))
    out.append(("Dienste", "fehlgeschlagene Dienste", ""))
    z = [{"id": "0001-a", "titel": "a", "sudo": False, "status": "offen"},
         {"id": "0002-b", "titel": "b", "sudo": False, "status": "fehler"}]
    out += [("Nacharbeiten", m, det) for _, m, det in dd.nacharbeit_findings(z)]
    # Neovim: Meldungen kommen aus nvimpflege
    nvp_src = _env.ROOT / "bin/.local/bin/nvimpflege"
    lo = importlib.machinery.SourceFileLoader("nvimpflege_aktionen", str(nvp_src))
    nvp = importlib.util.module_from_spec(importlib.util.spec_from_loader("nvimpflege_aktionen", lo))
    lo.exec_module(nvp)
    with tempfile.TemporaryDirectory() as d:
        cfg = Path(d) / "nvim"
        cfg.mkdir()
        (cfg / "lazy-lock.json").write_text('{"a.nvim": {"commit": "x"}}')
        (Path(d) / "data/lazy/b.nvim").mkdir(parents=True)
        s = nvp.stand(cfg, Path(d) / "data", Path(d))
    s["nvim"] = True
    lock = "lazy-lock.json im Repo geändert, nicht committet"
    assert lock in nvp_src.read_text()
    s["hinweise"].append(lock + " (:Lazy update?)")
    out += [("Neovim", m, det) for _, m, det in dd.nvim_findings(s)]
    # Bildschirme: kein Profil angewendet, Laptop-Bildschirm trotz offenem Deckel aus
    mons = [{"name": "eDP-1", "intern": True, "aus": True}, {"name": "DP-3", "intern": False, "aus": False}]
    for z in ({"monitore": mons, "aktiv": "", "auto": "a", "quelle": ""},
              {"monitore": mons, "aktiv": "a", "auto": "a", "quelle": "auto", "deckel_zu": True}):
        out += [("Bildschirme", m, det) for _, m, det in dd.bildschirm_findings(z, "", [], "offen")]
    return out


class Regeln(unittest.TestCase):
    def test_jede_regel_passt_zu_einer_echten_meldung(self):
        msgs = echte_meldungen()
        for sec, pattern, aid in dd.REGELN:
            with self.subTest(regel=pattern):
                self.assertIn(aid, dd.AKTIONEN)
                self.assertTrue(any(s == sec and re.search(pattern, m) for s, m, _ in msgs),
                                f"Regel {sec!r}/{pattern!r} passt zu keiner Meldung – Text in dotdoctor geändert?")

    def test_beispiele(self):
        self.assertEqual(dd.aktion_fuer("Backup", "letztes Backup vor 4 Tagen"), "backup-run")
        self.assertEqual(dd.aktion_fuer("Abweichungen Rechner ↔ Repo", "Pakete: 3 Abweichungen → dotdrift pakete"),
                         "dotdrift:pakete")
        self.assertIsNone(dd.aktion_fuer("Backup", "letztes Backup vor 4 Tagen".upper()))
        self.assertIsNone(dd.aktion_fuer("Hyprland", "letztes Backup vor 4 Tagen"))   # Abschnitt zählt

    def test_zugaenge(self):
        self.assertEqual(dd.aktion_fuer("Zugänge", "restic-Backup-Passwort: außerhalb … → zugaenge bestaetigt restic"),
                         "zugang-bestaetigen:restic")
        self.assertEqual(dd.aktion("zugang-bestaetigen:restic")["befehl"][-1], "restic")
        self.assertIsNone(dd.aktion("zugang-bestaetigen:x;rm"))

    def test_dienst_nur_wenn_eindeutig_ein_benutzerdienst(self):
        f = dd.aktion_fuer
        self.assertEqual(f("System", "fehlgeschlagene Dienste", "backup.service loaded failed failed Backup (Benutzer)"),
                         "dienst-neustart:backup.service")
        self.assertIsNone(f("System", "fehlgeschlagene Dienste", "sshd.service loaded failed failed SSH"))
        self.assertIsNone(f("System", "fehlgeschlagene Dienste", "a.service x (Benutzer)\nb.service x (Benutzer)"))

    def test_programme_im_repo_vorhanden(self):
        eigene = {p.name for p in (_env.ROOT / "bin/.local/bin").iterdir()} | {"qs-restart"}
        fremd = {"systemctl", "git", "hyprctl", "bash"}
        for aid, a in dd.AKTIONEN.items():
            with self.subTest(aktion=aid):
                exe = a["cmd"][0]
                if exe.startswith("@REPO@/"):
                    self.assertTrue((_env.ROOT / exe.removeprefix("@REPO@/")).exists(), exe)
                else:
                    self.assertIn(exe, eigene | fremd)
                self.assertIn(a["art"], ("sicher", "terminal"))
                self.assertEqual("{arg}" in " ".join(a["cmd"]), "arg" in a)


class Aktion(unittest.TestCase):
    def test_katalog_fuer_die_vervollstaendigung(self):
        """dotdoctor --katalog (zsh: dotdoctor --beheben <Tab>): jede angebotene id lässt sich auch ausführen."""
        ids = [aid for aid, _ in dd.katalog()]
        self.assertEqual(ids[0], "sicher")
        self.assertIn("dotdrift:etc", ids)
        self.assertNotIn("dotdrift", ids)                      # nur mit Argument gültig
        self.assertIn("zugang-bestaetigen:", ids)              # freies Argument: nur der Anfang
        for aid in ids[1:]:
            if not aid.endswith(":"):
                self.assertIsNotNone(dd.aktion(aid), aid)
        self.assertEqual(len(ids), len(set(ids)))

    def test_argument_wird_geprueft(self):
        self.assertIsNotNone(dd.aktion("dotdrift:pakete"))
        for bad in ("dotdrift", "dotdrift:pakete;rm -rf ~", "dotdrift:../x", "backup-run:x", "gibtsnicht",
                    "dienst-neustart:a b.service", "dienst-neustart:--all"):
            with self.subTest(bad=bad):
                self.assertIsNone(dd.aktion(bad))

    def test_repo_pfad_eingesetzt(self):
        a = dd.aktion("install-system")
        self.assertEqual(a["befehl"][0], f"{dd.DOTFILES}/install.sh")
        self.assertNotIn("@REPO@", a["text"])


class Ausfuehren(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = mock.patch.object(dd, "AKTIONEN_LOG", Path(d.name) / "a.jsonl")
        p.start()
        self.addCleanup(p.stop)

    def log(self):
        return [json.loads(l) for l in dd.AKTIONEN_LOG.read_text().splitlines()]

    def test_terminal_aktion_ohne_tty_oeffnet_terminal(self):
        popen, run = mock.Mock(), mock.Mock()
        with mock.patch.dict("os.environ", {"TERMINAL": "foot"}):
            self.assertEqual(dd.run_aktion("sysupdate", popen=popen, run=run, tty=False), 0)
        run.assert_not_called()
        argv = popen.call_args[0][0]
        self.assertEqual(argv[:4], ["foot", "-e", "bash", "-c"])
        self.assertIn("sysupdate", argv[4])
        self.assertIn("read -rp", argv[4])
        self.assertEqual(self.log()[-1]["wie"], "terminal")

    def test_sichere_aktion_laeuft_direkt(self):
        popen, run = mock.Mock(), mock.Mock(return_value=mock.Mock(returncode=3))
        self.assertEqual(dd.run_aktion("fern-nachsenden", popen=popen, run=run, tty=False), 3)
        popen.assert_not_called()
        self.assertEqual(run.call_args[0][0][-1], "nachsenden")
        self.assertEqual(self.log()[-1], {"time": mock.ANY, "id": "fern-nachsenden", "rc": 3, "wie": "direkt"})

    def test_unbekannt(self):
        with mock.patch("sys.stderr"):
            self.assertEqual(dd.run_aktion("rm", popen=mock.Mock(), run=mock.Mock(), tty=True), 2)

    def test_offene_aktionen_einmal_und_fehler_zuerst(self):
        r = lambda st, aid: {"state": st, "msg": aid, "aktion": {"id": aid}}
        res = [r("warn", "a"), {"state": "ok", "msg": "x"}, r("fail", "b"), r("warn", "a")]
        self.assertEqual([x["aktion"]["id"] for x in dd.offene_aktionen(res)], ["b", "a"])


class Wache(unittest.TestCase):
    R = {"section": "Backup", "state": "fail", "msg": "letztes Backup vor 15 Tagen", "detail": ["Log: ~/.logs/backup/"],
         "aktion": {"id": "backup-run", "titel": "Jetzt sichern", "art": "sicher", "text": "backup run"}}

    def test_benachrichtigung_mit_knopf_ausserhalb_des_dienstes(self):
        argv = dd.notify_cmd(self.R, systemd_run=True)
        self.assertEqual(argv[:5], ["systemd-run", "--user", "--quiet", "--collect", "--"])
        i = argv.index("dotdoctor-aktion")
        self.assertTrue(argv[i + 1].endswith("/.local/bin/dotdoctor"))
        self.assertEqual(argv[i + 2], "backup-run")
        self.assertIn("-u", argv[i + 3:])
        self.assertIn("Beheben: backup run", argv[-1])
        self.assertIn('--action=beheben=Beheben', argv[argv.index("-c") + 1])

    def test_ohne_aktion_oder_systemd_run_schlicht(self):
        plain = {k: v for k, v in self.R.items() if k != "aktion"}
        self.assertEqual(dd.notify_cmd(plain, True)[0], "notify-send")
        argv = dd.notify_cmd(self.R, systemd_run=False)
        self.assertEqual(argv[0], "notify-send")
        self.assertIn("Beheben: backup run", argv[-1])

    def test_fernmeldung_nennt_befehl(self):
        args = dd.remote_message([self.R], "fail")
        self.assertIn("Beheben: dotdoctor --beheben backup-run (backup run)", args[-1])
        two = dict(self.R, section="Dienste", aktion=None)
        args = dd.remote_message([self.R, two], "fail")
        self.assertIn("✗ Backup: letztes Backup vor 15 Tagen → backup-run", args[-1])
        self.assertIn("✗ Dienste: letztes Backup vor 15 Tagen\n", args[-1] + "\n")


class Heilen(unittest.TestCase):
    def befund(self, aid, art="sicher", state="warn"):
        return {"section": "X", "state": state, "msg": aid, "aktion": {"id": aid, "titel": aid, "art": art, "text": aid}}

    def run_heilen(self, results, erlaubt, verlauf=(), now=NOW):
        calls = []
        done = dd.heilen(results, set(erlaubt), now, list(verlauf), lambda aid: calls.append(aid) or 0)
        return calls, done

    def test_nur_freigegebene_und_sichere(self):
        res = [self.befund("hwprofil"), self.befund("backup-run"), self.befund("sysupdate", "terminal"),
               self.befund("dienst-neustart:a.service")]
        calls, _ = self.run_heilen(res, {"hwprofil", "sysupdate", "dienst-neustart"})
        self.assertEqual(calls, ["hwprofil", "dienst-neustart:a.service"])

    def test_sperre_nach_lauf_und_nach_fehler(self):
        res = [self.befund("hwprofil")]
        ok = [{"id": "hwprofil", "wie": "heilen", "rc": 0, "time": NOW - 3600}]
        self.assertEqual(self.run_heilen(res, {"hwprofil"}, ok)[0], [])
        self.assertEqual(self.run_heilen(res, {"hwprofil"}, ok, NOW + DAY)[0], ["hwprofil"])
        bad = [{"id": "hwprofil", "wie": "heilen", "rc": 1, "time": NOW - 2 * DAY}]
        self.assertEqual(self.run_heilen(res, {"hwprofil"}, bad)[0], [])
        self.assertEqual(self.run_heilen(res, {"hwprofil"}, bad, NOW + 2 * DAY)[0], ["hwprofil"])
        hand = [{"id": "hwprofil", "wie": "direkt", "rc": 1, "time": NOW}]          # Handläufe sperren nicht
        self.assertEqual(self.run_heilen(res, {"hwprofil"}, hand)[0], ["hwprofil"])

    def test_config(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "heilen.toml"
            self.assertEqual(dd.heilen_erlaubt(p), set())
            p.write_text('[heilen]\naktionen = ["fern-nachsenden", "sysupdate", "gibtsnicht", 3, "dienst-neustart:x.service"]\n')
            self.assertEqual(dd.heilen_erlaubt(p), {"fern-nachsenden", "dienst-neustart:x.service"})
            p.write_text("kaputt [")
            self.assertEqual(dd.heilen_erlaubt(p), set())


if __name__ == "__main__":
    unittest.main()
