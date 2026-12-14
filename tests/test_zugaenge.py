"""zugaenge: Katalog docs/zugaenge.toml, Inventar aus nachgebautem $HOME (Schlüsselbund-Attrappe, echte
SSH-Testschlüssel, gpg-/gh-Ausgaben) – und dass nie ein geheimer Wert in der Ausgabe landet."""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import time
import tomllib
import unittest
from pathlib import Path

import _env

TOOL = _env.ROOT / "bin/.local/bin/zugaenge"
_loader = importlib.machinery.SourceFileLoader("zugaenge", str(TOOL))
_spec = importlib.util.spec_from_loader("zugaenge", _loader)
zugaenge = importlib.util.module_from_spec(_spec)
_loader.exec_module(zugaenge)

GEHEIM = "GEHEIM-wert-1234"
NOW = 1_800_000_000.0
TAG = 86400


def katalog() -> list[dict]:
    return tomllib.loads((_env.ROOT / "docs/zugaenge.toml").read_text())["zugang"]


def eintrag(kid: str) -> dict:
    return next(z for z in katalog() if z["id"] == kid)


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name)
        self.secrets: set[tuple[str, ...]] | None = set()      # None = secret-tool fehlt
        self.ausgaben: dict[str, tuple[int, str]] = {}
        self.patch(HOME=self.home, run=self.fake_run)

    def patch(self, **kw):
        for k, v in kw.items():
            old = getattr(zugaenge, k)
            setattr(zugaenge, k, v)
            self.addCleanup(setattr, zugaenge, k, old)

    def fake_run(self, cmd, timeout=15):
        if cmd[0] == "secret-tool":
            if self.secrets is None:
                return 127, ""
            return (0, GEHEIM) if tuple(cmd[2:]) in self.secrets else (1, "")
        if cmd[0] == "ssh-keygen" and shutil.which("ssh-keygen"):
            r = subprocess.run(cmd, capture_output=True, text=True)
            return r.returncode, r.stdout
        return self.ausgaben.get(cmd[0], (127, ""))

    def write(self, rel: str, text: str, mode: int = 0o600) -> Path:
        p = self.home / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        p.chmod(mode)
        return p


class Katalog(unittest.TestCase):
    def test_repo_katalog_gueltig(self):
        data = tomllib.loads((_env.ROOT / "docs/zugaenge.toml").read_text())
        self.assertEqual(zugaenge.katalog_fehler(data), [])

    def test_fehler_werden_erkannt(self):
        z = {"id": "X y", "name": "n", "art": "tresor", "wofuer": "w", "widerrufen": "w", "erneuern": "e", "foo": 1}
        f = "\n".join(zugaenge.katalog_fehler({"zugang": [z, dict(z)]}))
        for teil in ("unbekanntes Feld 'foo'", "id nur aus", "art muss", "id doppelt"):
            self.assertIn(teil, f)
        z = {"id": "a", "name": "n", "art": "schluesselbund", "attribute": ["service", "{konto}", "x"],
             "wofuer": "w", "widerrufen": "w", "erneuern": "e"}
        f = "\n".join(zugaenge.katalog_fehler({"zugang": [z]}))
        self.assertIn("Paaren", f)
        self.assertIn("{konto} ohne", f)
        self.assertEqual(zugaenge.katalog_fehler({}), ["keine [[zugang]]-Einträge"])

    def test_nur_attribute_keine_werte(self):
        """Öffentliches Repo: der Katalog darf keine Adressen/Tokens enthalten, nur Attributnamen."""
        text = (_env.ROOT / "docs/zugaenge.toml").read_text()
        self.assertNotRegex(text, r"@[a-z0-9-]+\.[a-z]{2,}")         # keine Mail-Adressen
        self.assertNotRegex(text, r"(ghp_|github_pat_|hc-ping\.com/[0-9a-f-]{8})")


class Schluesselbund(Base):
    def test_postfaecher_aus_mail_json(self):
        self.write(".local/share/quickshell/mail.json",
                   json.dumps([{"name": "A", "user": "a@example.org"}, {"name": "B", "user": "b@example.org"}]))
        self.secrets.add(("service", "qs-mail", "account", "a@example.org"))
        es = zugaenge.pruefe(eintrag("mail"), NOW)
        self.assertEqual([e["state"] for e in es], ["ok", "warn"])
        self.assertIn("secret-tool store", es[1]["detail"])
        self.assertIn("account b@example.org", es[1]["detail"])

    def test_ohne_mail_json_nicht_eingerichtet(self):
        es = zugaenge.pruefe(eintrag("mail"), NOW)
        self.assertEqual(len(es), 1)
        self.assertEqual(es[0]["state"], "info")
        self.assertFalse(es[0]["vorhanden"])

    def test_backup_secret_vars_aus_bash(self):
        self.write(".config/backup/config", "# SECRET_VARS=(FALSCH)\nRESTIC_REPOSITORY=b2:x\n"
                                            "SECRET_VARS=(B2_ACCOUNT_ID  B2_ACCOUNT_KEY)\n")
        self.secrets.add(("backup", "B2_ACCOUNT_ID"))
        es = zugaenge.pruefe(eintrag("backup-ziel"), NOW)
        self.assertEqual([(e["konto"], e["state"]) for e in es], [("B2_ACCOUNT_ID", "ok"), ("B2_ACCOUNT_KEY", "warn")])

    def test_secret_tool_fehlt_eine_zeile(self):
        self.secrets = None
        es = zugaenge.pruefe(eintrag("fernmeldung"), NOW)
        self.assertEqual(len(es), 1)
        self.assertEqual(es[0]["state"], "info")              # optionaler Zugang → nur Info
        self.assertEqual(zugaenge.pruefe(eintrag("restic"), NOW)[0]["state"], "warn")

    def test_wert_landet_nie_in_der_ausgabe(self):
        self.secrets.update({("backup", "restic-password"), ("service", "qs-twitch", "key", "client_id")})
        inv = zugaenge.inventar(katalog(), NOW)
        self.assertNotIn(GEHEIM, json.dumps(inv))
        self.assertNotIn(GEHEIM, zugaenge.text(inv, farbe=False))
        self.assertEqual(next(z for z in inv if z["id"] == "restic")["state"], "ok")


class Dateien(Base):
    def test_kalender_zaehlt_ohne_adressen(self):
        self.write(".local/share/quickshell/calendars.json",
                   json.dumps([{"name": "Privat", "url": "https://example.org/geheim/basic.ics"}]), 0o644)
        e = zugaenge.pruefe(eintrag("kalender"), NOW)[0]
        self.assertEqual(e["state"], "warn")                   # lesbar für andere
        self.assertIn("1 Eintrag", e["msg"])
        self.assertNotIn("geheim", json.dumps(e))

    def test_klartext_dateien(self):
        self.assertEqual(zugaenge.pruefe(eintrag("git-credentials"), NOW)[0]["state"], "ok")
        self.write(".git-credentials", "https://x:tok@github.com\n")
        e = zugaenge.pruefe(eintrag("git-credentials"), NOW)[0]
        self.assertEqual(e["state"], "warn")
        self.assertNotIn("tok@", json.dumps(e))


@unittest.skipUnless(shutil.which("ssh-keygen"), "ssh-keygen fehlt")
class Ssh(Base):
    def key(self, name: str, passphrase: str = "", typ: str = "ed25519", alter_tage: int = 10) -> Path:
        p = self.home / ".ssh" / name
        p.parent.mkdir(exist_ok=True)
        cmd = ["ssh-keygen", "-q", "-t", typ, "-N", passphrase, "-C", "test", "-f", str(p)]
        if typ == "rsa":
            cmd[4:4] = ["-b", "2048"]
        subprocess.run(cmd, check=True)
        t = NOW - alter_tage * TAG
        os.utime(p, (t, t))
        return p

    def test_passphrase_und_schluesselbund(self):
        p = self.key("id_ed25519", "pass-wort")
        self.secrets.add(("ssh-key", str(p)))
        self.key("ohne", "", alter_tage=6 * 366)
        es = {e["datei"]: e for e in zugaenge.pruefe(eintrag("ssh"), NOW)}
        gut, ohne = es["~/.ssh/id_ed25519"], es["~/.ssh/ohne"]
        self.assertEqual(gut["state"], "ok")
        self.assertTrue(gut["passphrase"] and gut["im_schluesselbund"])
        self.assertTrue(gut["fingerabdruck"].startswith("SHA256:"))
        self.assertIn("Passphrase im Schlüsselbund", gut["msg"])
        self.assertEqual(ohne["state"], "warn")
        self.assertIn("ohne Passphrase", ohne["detail"])
        self.assertIn("Jahre alt", ohne["detail"])

    def test_kurzer_rsa(self):
        self.key("id_rsa", "x", typ="rsa")
        e = zugaenge.pruefe(eintrag("ssh"), NOW)[0]
        self.assertEqual((e["typ"], e["bits"], e["state"]), ("RSA", 2048, "warn"))

    def test_keine_schluessel(self):
        (self.home / ".ssh").mkdir()
        (self.home / ".ssh/known_hosts").write_text("x\n")
        self.assertEqual(zugaenge.pruefe(eintrag("ssh"), NOW)[0]["state"], "warn")


def gpg_zeilen(ablauf: float | None, fpr: str = "A" * 40, gueltig: str = "u") -> str:
    return "\n".join([
        f"sec:{gueltig}:255:22:{fpr[-16:]}:{int(NOW - 400 * TAG)}:{int(ablauf) if ablauf else ''}:::::scESC:::+:::23::0:",
        f"fpr:::::::::{fpr}:",
        "uid:u::::1::X::Ich <ich@example.org>::::::::::0:",
        "ssb:u:255:18:BBBBBBBBBBBBBBBB:1::::::e:::+:::23:",
        "fpr:::::::::" + "B" * 40 + ":",
    ])


class Gpg(Base):
    def test_ablauf(self):
        self.ausgaben["gpg"] = (0, gpg_zeilen(NOW + 10 * TAG) + "\n" + gpg_zeilen(None, "C" * 40) + "\n"
                                + gpg_zeilen(NOW - TAG, "D" * 40) + "\n" + gpg_zeilen(None, "E" * 40, "r"))
        es = zugaenge.pruefe(eintrag("gpg"), NOW)
        self.assertEqual([e["state"] for e in es], ["warn", "ok", "info", "info"])
        self.assertEqual(es[0]["fingerabdruck"], "A" * 40)          # nicht der des Unterschlüssels
        self.assertIn("in 10 Tagen", es[0]["msg"])
        self.assertIn("--quick-set-expire " + "A" * 40, es[0]["detail"])
        self.assertIn("abgelaufen", es[2]["msg"])
        self.assertIn("widerrufen", es[3]["msg"])

    def test_ohne_gpg(self):
        self.assertEqual(zugaenge.pruefe(eintrag("gpg"), NOW)[0]["msg"], "gpg nicht installiert")


class Gh(Base):
    def status(self, **e):
        konto = {"state": "success", "active": True, "host": "github.com", "login": "ich",
                 "tokenSource": "keyring", "scopes": "repo, read:org"} | e
        self.ausgaben["gh"] = (0, json.dumps({"hosts": {"github.com": [konto]}}))

    def test_schluesselbund_ok(self):
        self.status()
        e = zugaenge.pruefe(eintrag("gh"), NOW)[0]
        self.assertEqual(e["state"], "ok")
        self.assertIn("Token im Schlüsselbund", e["msg"])

    def test_klartext_warnt(self):
        self.status(tokenSource=str(self.home / ".config/gh/hosts.yml"))
        e = zugaenge.pruefe(eintrag("gh"), NOW)[0]
        self.assertEqual(e["state"], "warn")
        self.assertIn("~/.config/gh/hosts.yml", e["msg"])
        self.assertIn("--secure-storage", e["detail"])

    def test_nicht_angemeldet(self):
        self.ausgaben["gh"] = (1, json.dumps({"hosts": {}}))
        self.assertEqual(zugaenge.pruefe(eintrag("gh"), NOW)[0]["state"], "warn")


class Cli(unittest.TestCase):
    def test_json_und_exit(self):
        with tempfile.TemporaryDirectory() as d:
            env = os.environ | {"HOME": d, "PATH": f"{_env.ROOT}/tests/fakes:{os.environ['PATH']}",
                                "FAKE_SECRET": GEHEIM, "DOTFILES_REPO": str(_env.ROOT)}
            r = subprocess.run([str(TOOL), "--json"], capture_output=True, text=True, env=env, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            data = json.loads(r.stdout)
            self.assertEqual(data["format"], 1)
            self.assertNotIn(GEHEIM, r.stdout)
            self.assertEqual({z["id"] for z in data["zugaenge"]}, {z["id"] for z in katalog()})
            r = subprocess.run([str(TOOL), "zeige", "restic"], capture_output=True, text=True, env=env, timeout=60)
            self.assertIn("restic key add", r.stdout)
            r = subprocess.run([str(TOOL), "zeige", "gibtsnicht"], capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    time.tzset()
    unittest.main()
