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


@unittest.skipUnless(shutil.which("ssh-keygen"), "ssh-keygen fehlt")
class GitHub(Base):
    def setUp(self):
        super().setUp()
        self.patch(CACHE=self.home / ".cache/zugaenge/github.json")
        self.ssh = self.home / ".ssh"
        self.ssh.mkdir()

    def key(self, name: str, ziel: Path | None = None) -> str:
        p = (ziel or self.ssh) / name
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "x", "-C", "c", "-f", str(p)], check=True)
        return p.with_name(name + ".pub").read_text().strip()

    def iso(self, tage_her: float) -> str:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - tage_her * TAG))

    def test_fingerabdruck_wie_ssh_keygen(self):
        pub = self.key("id_ed25519")
        r = subprocess.run(["ssh-keygen", "-l", "-E", "sha256", "-f", str(self.ssh / "id_ed25519.pub")],
                           capture_output=True, text=True, check=True)
        self.assertEqual(zugaenge.ssh_fp_aus_text(pub), r.stdout.split()[1])
        self.assertEqual(zugaenge.ssh_fp_aus_text("kaputt"), "")

    def test_abgleich(self):
        hier = self.key("id_ed25519")
        anderswo = self.home / "anderswo"
        anderswo.mkdir()
        alt = self.key("k", anderswo)
        api = {
            "user/keys": [{"id": 1, "key": hier, "title": "Laptop", "created_at": self.iso(100),
                           "last_used": self.iso(2)},
                          {"id": 2, "key": alt, "title": "Altes Netbook", "created_at": self.iso(900),
                           "last_used": self.iso(400)},
                          {"id": 3, "key": alt, "title": "Neu", "created_at": self.iso(10), "last_used": None},
                          {"id": 4, "key": alt, "title": "Vergessen", "created_at": self.iso(200), "last_used": None}],
            "user/ssh_signing_keys": None,
            "user/gpg_keys": [{"id": 9, "key_id": "1111222233334444", "name": "", "emails": [{"email": "x@y.z"}],
                               "subkeys": [], "created_at": self.iso(10), "expires_at": None}],
        }

        def gh_api(cmd, timeout=15):
            if cmd[:2] == ["gh", "api"]:
                d = api[cmd[-1]]
                return (0, json.dumps(d)) if d is not None else (1, '{"message":"Not Found"}')
            return self.fake_run(cmd, timeout)
        self.patch(run=gh_api)
        self.ausgaben["gpg"] = (0, gpg_zeilen(None, "F" * 40))
        inv = zugaenge.inventar([eintrag("ssh"), eintrag("gpg")], NOW)
        gh = zugaenge.github_daten(None)
        self.assertEqual(gh["fehlt"], {"signieren": "read:ssh_signing_key"})
        ab = zugaenge.github_abgleich(inv, gh, NOW)
        hier_e = [e for e in ab if e["gruppe"] == "hier"]
        fremd_e = {e["github_id"]: e for e in ab if e["gruppe"] == "fremd"}
        self.assertEqual(hier_e[0]["state"], "ok")
        self.assertIn("„Laptop“, zuletzt benutzt vor 2 Tagen", hier_e[0]["msg"])
        self.assertIn("GPG FFFFFFFFFFFFFFFF: nicht bei GitHub", hier_e[1]["msg"])
        self.assertEqual(fremd_e[2]["state"], "warn")                 # über ein Jahr unbenutzt
        self.assertIn("gh ssh-key delete 2", fremd_e[2]["detail"])
        self.assertEqual(fremd_e[3]["state"], "info")                 # frisch angelegt, noch nie benutzt
        self.assertEqual(fremd_e[4]["state"], "warn")                 # seit 200 Tagen nie benutzt
        self.assertIn("x@y.z", fremd_e[9]["msg"])
        self.assertTrue(any(e["gruppe"] == "rechte" and "read:ssh_signing_key" in e["detail"] for e in ab))
        self.assertIn("Bei GitHub, aber nicht auf diesem Gerät", zugaenge.github_text(ab, gh, NOW, farbe=False))

    def test_cache_und_offline(self):
        aufrufe = []

        def holer():
            aufrufe.append(1)
            return {"zeit": time.time(), "listen": {"auth": [], "signieren": [], "gpg": []}, "fehlt": {}}
        zugaenge.github_daten(zugaenge.GITHUB_EVERY, holer)
        zugaenge.github_daten(zugaenge.GITHUB_EVERY, holer)
        self.assertEqual(len(aufrufe), 1)                              # zweiter Aufruf aus dem Cache
        offline = {"zeit": time.time(), "listen": {"auth": None, "signieren": None, "gpg": None}, "fehlt": {}}
        self.assertEqual(zugaenge.github_daten(None, lambda: offline)["listen"]["auth"], [])   # alter Stand bleibt


class Notfall(Base):
    def setUp(self):
        super().setUp()
        self.patch(STATE=self.home / ".local/state/zugaenge", CACHE=self.home / ".cache/zugaenge/github.json")
        self.secrets.update({("backup", "restic-password"), ("service", "qs-mail", "account", "a@example.org")})
        self.write(".local/share/quickshell/mail.json", json.dumps([{"user": "a@example.org"}]))
        self.ausgaben["gh"] = (0, json.dumps({"hosts": {"github.com": [
            {"state": "success", "login": "ich", "host": "github.com", "tokenSource": "keyring"}]}}))

    def karte(self, now=NOW, gh=None):
        kat = katalog()
        return zugaenge.notfallkarte(zugaenge.inventar(kat, now), kat, gh, now, host="laptop")

    def test_aussen_bestaetigen(self):
        inv = zugaenge.mit_aussen(zugaenge.inventar([eintrag("restic")], NOW), {}, NOW)
        self.assertEqual(inv[0]["state"], "warn")
        self.assertIn("zugaenge bestaetigt restic", inv[0]["eintraege"][-1]["detail"])
        best = zugaenge.bestaetigen("restic", "Bitwarden", now=NOW - 10 * TAG)
        self.assertEqual(zugaenge.bestaetigt_laden(), best)
        inv = zugaenge.mit_aussen(zugaenge.inventar([eintrag("restic")], NOW), best, NOW)
        self.assertEqual(inv[0]["state"], "ok")
        self.assertIn("Bitwarden", inv[0]["eintraege"][-1]["msg"])
        inv = zugaenge.mit_aussen(zugaenge.inventar([eintrag("restic")], NOW + 400 * TAG), best, NOW + 400 * TAG)
        self.assertEqual(inv[0]["state"], "warn")                        # nach über einem Jahr neu bestätigen
        self.assertIsNone(zugaenge.aussen_eintrag({"aussen": True, "vorhanden": False, "id": "x"}, {}, NOW))

    def test_karte_reihenfolge_und_inhalt(self):
        gh = {"listen": {"auth": []}}
        k = self.karte(gh=gh)
        self.assertIn("# Notfallkarte: laptop verloren", k)
        sperren = k.split("## 2.")[0]
        self.assertLess(sperren.index("GitHub-CLI"), sperren.index("Postfach"))
        self.assertLess(sperren.index("Postfach"), sperren.index("restic"))
        self.assertIn("a@example.org", sperren)
        self.assertNotIn(GEHEIM, k)
        self.assertNotIn("Twitch", k)                                    # nicht eingerichtet → nicht auf der Karte
        self.assertIn("bootstrap.sh | bash", k)
        self.assertIn("restic-Backup-Passwort", k.split("## 2.")[1])

    def test_kartenstand(self):
        a, b = self.karte(NOW), self.karte(NOW + 3 * TAG)
        self.assertNotEqual(a, b)                                        # anderes Datum …
        self.assertEqual(zugaenge.karten_stand(a), zugaenge.karten_stand(b))   # … gleicher Stand
        self.assertEqual(zugaenge.karten_eintrag(a, {}, NOW)["state"], "warn")
        best = zugaenge.bestaetigen(zugaenge.KARTE, karte=zugaenge.karten_stand(a), now=NOW)
        self.assertEqual(zugaenge.karten_eintrag(b, best, NOW)["state"], "ok")
        self.secrets.add(("service", "qs-twitch", "key", "client_id"))  # neuer Zugang → Karte veraltet
        e = zugaenge.karten_eintrag(self.karte(), best, NOW)
        self.assertEqual(e["state"], "warn")
        self.assertIn("veraltet", e["msg"])

    @unittest.skipUnless(shutil.which("ssh-keygen"), "ssh-keygen fehlt")
    def test_karte_mit_github_id(self):
        p = self.home / ".ssh/id_ed25519"
        p.parent.mkdir()
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(p)], check=True)
        fp = zugaenge.ssh_fp_aus_text(p.with_suffix(".pub").read_text())
        k = self.karte(gh={"listen": {"auth": [{"id": 77, "titel": "Laptop", "fingerabdruck": fp}]}})
        self.assertIn(f"`~/.ssh/id_ed25519` {fp} – bei GitHub als „Laptop“ (`gh ssh-key delete 77`)", k)


@unittest.skipUnless(shutil.which("ssh-keygen"), "ssh-keygen fehlt")
class Erneuern(unittest.TestCase):
    """Schlüsselwechsel mit echtem ssh-keygen, gh/ssh/secret-tool als Attrappe."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name)
        self.ssh = self.home / ".ssh"
        self.ssh.mkdir()
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "alt-pw", "-f", str(self.ssh / "id_ed25519")],
                       check=True)
        self.alt_pub = (self.ssh / "id_ed25519.pub").read_text()
        self.bund = {("ssh-key", str(self.ssh / "id_ed25519")): "alt-pw"}
        self.gh_keys = [{"id": 5, "key": self.alt_pub, "title": "Laptop alt", "created_at": "2020-01-01T00:00:00Z",
                         "last_used": None}]
        self.aufrufe = []
        self.ssh_ok = True
        for k, v in {"HOME": self.home, "run": self.fake, "CACHE": self.home / ".cache/zugaenge/github.json"}.items():
            old = getattr(zugaenge, k)
            setattr(zugaenge, k, v)
            self.addCleanup(setattr, zugaenge, k, old)

    def fake(self, cmd, timeout=15, eingabe=None, env=None, mit_fehler=False):
        self.aufrufe.append(cmd)
        if cmd[0] == "ssh-keygen":
            r = subprocess.run(cmd, capture_output=True, text=True)
            return r.returncode, r.stdout
        if cmd[0] == "secret-tool":
            attrs = tuple(a for a in cmd[2:] if not a.startswith("--label"))
            if cmd[1] == "store":
                self.bund[attrs] = eingabe
                return 0, ""
            if cmd[1] == "clear":
                self.bund.pop(attrs, None)
                return 0, ""
            return (0, self.bund[attrs]) if attrs in self.bund else (1, "")
        if cmd[:3] == ["gh", "ssh-key", "add"]:
            self.gh_keys.append({"id": 6, "key": Path(cmd[3]).read_text(), "title": cmd[5], "created_at": None,
                                 "last_used": None})
            return 0, ""
        if cmd[:3] == ["gh", "ssh-key", "delete"]:
            self.gh_keys = [k for k in self.gh_keys if str(k["id"]) != cmd[3]]
            return 0, ""
        if cmd[:2] == ["gh", "api"]:
            return (0, json.dumps(self.gh_keys)) if cmd[-1] == "user/keys" else (1, "")
        if cmd[0] == "ssh":
            self.assertEqual(env["SSH_ASKPASS_REQUIRE"], "force")
            return (1, "Hi ich! You've successfully authenticated, but GitHub does not provide shell access.") \
                if self.ssh_ok else (255, "Permission denied (publickey).")
        return 0, ""

    def erneuern(self, **kw):
        out = []
        rc = zugaenge.ssh_erneuern(ausgabe=out.append, now=NOW, host="laptop", **kw)
        return rc, "\n".join(out)

    def test_probe_aendert_nichts(self):
        rc, out = self.erneuern(probe=True)
        self.assertEqual(rc, 0)
        self.assertIn("„Laptop alt“ (id 5)", out)
        self.assertEqual(sorted(p.name for p in self.ssh.iterdir()), ["id_ed25519", "id_ed25519.pub"])
        self.assertFalse(any(c[:3] == ["gh", "ssh-key", "add"] for c in self.aufrufe))

    def test_erfolg(self):
        rc, out = self.erneuern(ja=True)
        self.assertEqual(rc, 0, out)
        archiv = self.ssh / "archiv" / f"id_ed25519-{time.strftime('%Y-%m-%d', time.localtime(NOW))}"
        self.assertEqual(archiv.with_name(archiv.name + ".pub").read_text(), self.alt_pub)
        neu_pub = (self.ssh / "id_ed25519.pub").read_text()
        self.assertNotEqual(neu_pub, self.alt_pub)
        self.assertFalse((self.ssh / "id_ed25519.neu").exists())
        neu_pw = self.bund[("ssh-key", str(self.ssh / "id_ed25519"))]
        self.assertNotEqual(neu_pw, "alt-pw")
        self.assertEqual(self.bund[("ssh-key", str(archiv))], "alt-pw")          # alte Passphrase umgehängt
        self.assertNotIn(("ssh-key", str(self.ssh / "id_ed25519.neu")), self.bund)
        self.assertNotIn(neu_pw, out)
        self.assertFalse(any(neu_pw in " ".join(c) for c in self.aufrufe if c[0] != "ssh-keygen"))
        self.assertEqual([k["id"] for k in self.gh_keys], [6])                   # alter bei GitHub entfernt
        self.assertEqual(zugaenge.ssh_schutz((self.ssh / "id_ed25519").read_text()), True)

    def test_alter_bleibt_bei_github_ohne_zustimmung(self):
        rc = zugaenge.ssh_erneuern(frage=lambda f: "j" if f.startswith("Weiter") else "n",
                                   ausgabe=lambda *_: None, now=NOW, host="laptop")
        self.assertEqual(rc, 0)
        self.assertEqual(sorted(k["id"] for k in self.gh_keys), [5, 6])

    def test_fehlschlag_laesst_alten_in_betrieb(self):
        self.ssh_ok = False
        rc, out = self.erneuern(ja=True)
        self.assertEqual(rc, 1)
        self.assertIn("klappt nicht", out)
        self.assertEqual((self.ssh / "id_ed25519.pub").read_text(), self.alt_pub)
        self.assertEqual(sorted(p.name for p in self.ssh.iterdir()), ["id_ed25519", "id_ed25519.pub"])
        self.assertEqual(self.bund, {("ssh-key", str(self.ssh / "id_ed25519")): "alt-pw"})
        self.assertEqual([k["id"] for k in self.gh_keys], [5])                   # neuer wieder entfernt


class DotdoctorAbschnitt(unittest.TestCase):
    def setUp(self):
        from test_dotdoctor import dotdoctor
        self.dd = dotdoctor

    def z(self, zid, art, *eintraege):
        return {"id": zid, "name": zid.title(), "art": art, "vorhanden": True, "eintraege": list(eintraege)}

    def test_nur_was_zu_tun_ist(self):
        e = lambda state, msg, **kw: {"state": state, "msg": msg, "detail": "d", **kw}   # noqa: E731
        inv = [self.z("restic", "schluesselbund", e("ok", "da"), e("warn", "noch nie bestätigt", aussen_bestaetigt=None)),
               self.z("ssh", "ssh", e("warn", "id_a: ohne Passphrase", typ="ED25519"),
                      e("warn", "id_rsa: RSA 2048", typ="RSA")),
               self.z("git-credentials", "datei", e("warn", "vorhanden")),
               self.z("mail", "schluesselbund", e("warn", "Schlüsselbund nicht erreichbar (…)"))]
        ab = [{"gruppe": "fremd", "state": "warn", "msg": "Anmelde-Schlüssel „Alt“", "detail": "gh ssh-key delete 2"},
              {"gruppe": "fremd", "state": "info", "msg": "Anmelde-Schlüssel „Neu“", "detail": ""}]
        msgs = [m for _, m, _ in self.dd.zugaenge_findings(inv, {"state": "ok", "msg": "", "detail": ""}, ab)]
        self.assertEqual(msgs, ["Zugänge: Schlüsselbund nicht erreichbar – Einträge nicht prüfbar",
                                "Restic: noch nie bestätigt → zugaenge bestaetigt restic",
                                "Ssh: id_rsa: RSA 2048",
                                "GitHub: Anmelde-Schlüssel „Alt“"])
        wache = self.dd.zugaenge_findings(inv + [self.z("gpg", "gpg", e("warn", "ich: läuft in 3 Tagen ab"))], None,
                                          ab, nur_wache=True)
        self.assertEqual([m for _, m, _ in wache], ["Gpg: ich: läuft in 3 Tagen ab", "GitHub: Anmelde-Schlüssel „Alt“"])
        ok = self.dd.zugaenge_findings([self.z("gh", "gh", e("ok", "x"))], {"state": "ok", "msg": "", "detail": ""}, [])
        self.assertEqual(ok, [("ok", "Zugänge: 1 auf diesem Gerät, nichts offen, Notfallkarte aktuell", "")])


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
            r = subprocess.run([str(TOOL), "bestaetigt", "ssh"], capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 2)                    # nur Zugänge mit aussen = true
            r = subprocess.run([str(TOOL), "bestaetigt", "restic", "Passwortmanager"], capture_output=True,
                               text=True, env=env)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Passwortmanager", (Path(d) / ".local/state/zugaenge/bestaetigt.json").read_text())
            r = subprocess.run([str(TOOL), "notfall"], capture_output=True, text=True, env=env, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            karte = Path(d) / ".local/state/zugaenge/notfallkarte.md"
            self.assertEqual(karte.stat().st_mode & 0o777, 0o600)
            self.assertNotIn(GEHEIM, karte.read_text())
            r = subprocess.run([str(TOOL), "notfall", "--diff"], capture_output=True, text=True, env=env, timeout=60)
            self.assertIn("keine Änderung", r.stdout)


if __name__ == "__main__":
    time.tzset()
    unittest.main()
