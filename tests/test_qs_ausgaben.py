"""Vertrag zwischen den Skripten und den Beispielausgaben des Quickshell-Prüfstands (tests/qs_ausgaben.toml).

Der Prüfstand füttert das QML mit festen Beispielen. Ändert ein Skript sein Ausgabeformat (Feld umbenannt,
neues Feld, Zahl statt Text), prüfte der Prüfstand sonst gegen ein Fantasieformat. Hier laufen die Skripte
ohne Netz in einem Wegwerf-$HOME (Feeds/Kalender als Dateien, wallhaven mit Attrappe) und ihre Ausgabe muss
dieselbe Struktur haben wie das Beispiel: gleiche Felder (in Listen: Vereinigung über alle Einträge), gleiche
Typen (Zahl, Text, Wahrheitswert, Liste, Objekt; null passt zu allem). Felder, die das Skript nur manchmal
liefert und die hier nicht entstehen, stehen in OPTIONAL.

Netz und Schlüsselbund sind Attrappen: weather.sh/forecast.sh bekommen ein curl, das eine aufgezeichnete
Open-Meteo-Antwort liefert (oder scheitert); twitch.py (Helix und decapi) und mail.py (IMAP) laufen im Prozess mit
ersetztem Abruf. forecast.sh reicht die Open-Meteo-Antwort unverändert durch – dort prüft der Vertrag, dass jedes
Feld, das die Seitenleiste liest, angefragt wird und im Beispiel steht. health.py läuft mit dem echten dotdoctor
im Wegwerf-$HOME und dem Arch-Feed als Datei.

Ohne Vertrag (fremde Programme): checkupdates, cliphist, pactl, readlink – deren Beispiele folgen den Quellen im
Kommentar.
"""
import email.message
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import _env

_env.setup()
import mail  # noqa: E402
import twitch  # noqa: E402
import wallhaven  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "quickshell/.config/quickshell/scripts"
SAMPLES = tomllib.loads((Path(__file__).parent / "qs_ausgaben.toml").read_text(encoding="utf-8"))

# Felder, die im Beispiel stehen, aber beim Lauf hier nicht entstehen (Pfad → Grund)
OPTIONAL = {
    "termine": {"events[].path": "nur Obsidian-Termine", "events[].rel": "nur Obsidian-Termine"},
    "nachrichten": {},
    "farben": {"colors[]": "Quellfarben gibt es erst mit Wallpaper (matugen)"},
    "mail": {"accounts[].mails[]": "ohne IMAP-Server keine Mails"},
    "twitch": {"channels[].unknown": "nur decapi, wenn ein Kanal nicht abfragbar war"},
    "gesundheit": {"doctor[].seit": "erst ab dem zweiten dotdoctor-Lauf (Verlauf)",
                   "doctor[].aktion": "nur bei Befunden mit hinterlegter Reparatur"},
}


def shape(v):
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        return "string"
    if v is None:
        return "null"
    if isinstance(v, list):
        el = None
        for x in v:
            el = merge(el, shape(x))
        return ["list", el]
    return {k: shape(x) for k, x in v.items()}


def merge(a, b):
    if a is None or a == "null":
        return b
    if b is None or b == "null":
        return a
    if isinstance(a, dict) and isinstance(b, dict):
        return {k: merge(a.get(k), b.get(k)) for k in {**a, **b}}
    if isinstance(a, list) and isinstance(b, list):
        return ["list", merge(a[1], b[1])]
    return a if a == b else f"{a}|{b}"


def diff(sample, real, optional: dict, path: str = "") -> list[str]:
    """Abweichungen der Struktur; leer = passt."""
    if sample is None or real is None or "null" in (sample, real):
        return []
    if isinstance(sample, dict) and isinstance(real, dict):
        out = []
        for k in sorted({**sample, **real}):
            p = f"{path}.{k}" if path else k
            if k not in sample:
                out.append(f"{p}: liefert das Skript, fehlt im Beispiel")
            elif k not in real:
                if p not in optional:
                    out.append(f"{p}: steht im Beispiel, das Skript liefert es nicht")
            else:
                out += diff(sample[k], real[k], optional, p)
        return out
    if isinstance(sample, list) and isinstance(real, list):
        if sample[1] is None or real[1] is None:   # leere Liste passt
            if real[1] is None and sample[1] is not None and path + "[]" not in optional:
                return [f"{path}[]: Skript lieferte hier eine leere Liste – Vertrag nicht prüfbar"]
            return []
        return diff(sample[1], real[1], optional, path + "[]")
    return [] if sample == real else [f"{path or '(oben)'}: Beispiel {sample}, Skript {real}"]


def sample_json(name: str):
    return json.loads(SAMPLES[name]["ausgabe"].replace("@HOME@", "/home/nutzer"))


class ShapeTest(unittest.TestCase):
    def test_diff(self):
        s = shape({"a": 1, "b": [{"x": "t"}, {"x": "u", "y": True}], "c": None})
        self.assertEqual(diff(s, shape({"a": 2.5, "b": [{"x": "v", "y": False}], "c": "z"}), {}), [])
        got = diff(s, shape({"a": "1", "b": [{"x": "v", "z": 1}], "d": 0}), {"b[].y": ""})
        self.assertEqual(got, ["a: Beispiel number, Skript string", "b[].z: liefert das Skript, fehlt im Beispiel",
                               "c: steht im Beispiel, das Skript liefert es nicht",
                               "d: liefert das Skript, fehlt im Beispiel"])


# Aufgezeichnete Antwort von Open-Meteo auf die Anfrage in weather.sh (current_weather=true)
OPEN_METEO_CURRENT = {"latitude": 49.66, "longitude": 9.0, "generationtime_ms": 0.05, "utc_offset_seconds": 0,
                      "timezone": "GMT", "elevation": 140.0,
                      "current_weather_units": {"time": "iso8601", "temperature": "°C", "weathercode": "wmo code"},
                      "current_weather": {"time": "2026-12-13T08:00", "interval": 900, "temperature": 11.6,
                                          "windspeed": 9.4, "winddirection": 240, "is_day": 1, "weathercode": 0}}

CURL = """#!/bin/sh
# curl-Attrappe: gibt $FAKE_CURL aus und merkt sich die URL in $FAKE_CURL_LOG; ohne $FAKE_CURL: Exit 7 (kein Netz)
for a; do url=$a; done
[ -n "$FAKE_CURL_LOG" ] && printf '%s\\n' "$url" >> "$FAKE_CURL_LOG"
[ -n "$FAKE_CURL" ] || exit 7
cat "$FAKE_CURL"
"""


def qml_reads(text: str, var: str) -> set[str]:
    """Felder, die das QML von `var` liest (var.feld, var?.feld)."""
    return set(re.findall(rf"\b{re.escape(var)}\??\.([A-Za-z_][A-Za-z0-9_]*)", text))


class ContractTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="qsvertrag-"))
        self.home = self.tmp / "home"
        (self.home / ".config").mkdir(parents=True)
        (self.home / ".local").mkdir()
        (self.home / ".config/fontgen").symlink_to(ROOT / "fontgen/.config/fontgen")
        (self.home / ".config/matugen").symlink_to(ROOT / "matugen/.config/matugen")
        (self.home / ".local/bin").symlink_to(ROOT / "bin/.local/bin")
        fake = self.tmp / "fakebin"
        fake.mkdir()
        (fake / "fc-list").write_text("#!/bin/sh\necho Inter\n")
        (fake / "fc-list").chmod(0o755)
        (fake / "curl").write_text(CURL)
        (fake / "curl").chmod(0o755)
        (self.home / ".config/scripts").symlink_to(ROOT / "scripts/.config/scripts")
        self.env = {**os.environ, "HOME": str(self.home), "XDG_RUNTIME_DIR": str(self.tmp),
                    "XDG_CONFIG_HOME": str(self.home / ".config"), "XDG_CACHE_HOME": str(self.home / ".cache"),
                    "PATH": f"{fake}:{ROOT / 'tests/fakes'}:{os.environ.get('PATH', '/usr/bin')}",
                    "QS_WEATHER_CACHE": str(self.tmp / "qs-weather.json"), "FAKE_CURL_LOG": str(self.tmp / "curl.log")}

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_script(self, *argv, interp=(sys.executable, "-I")) -> object:
        r = subprocess.run([*interp, *map(str, argv)], capture_output=True, text=True,
                           env=self.env, cwd=self.tmp, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        return json.loads(r.stdout)

    def check(self, name: str, real) -> None:
        problems = diff(shape(sample_json(name)), shape(real), OPTIONAL.get(name, {}))
        self.assertEqual(problems, [], f"Beispiel [{name}] in tests/qs_ausgaben.toml passt nicht zum Skript:\n"
                         + "\n".join(problems) + f"\nechte Ausgabe: {json.dumps(real, ensure_ascii=False)[:600]}")

    def test_wallthemes_fontgen_nightlight_state(self):
        for name, tool in (("farben", "wallthemes"), ("schrift", "fontgen"), ("nachtlicht", "nightlight")):
            with self.subTest(tool=tool):
                self.check(name, self.run_script(self.home / ".local/bin" / tool, "state"))

    def test_fernmeldung_status(self):
        st = self.home / ".local/state/fernmeldung"
        st.mkdir(parents=True)
        (st / "status.json").write_text(json.dumps({"letzter_erfolg": 1797112800.5, "puls": {"backup": {
            "time": 1797112800.5, "art": "ok"}}, "letzter_fehler": {"time": 1797116400.0, "msg": "offline: x"}}))
        (st / "warteschlange.json").write_text(json.dumps([{"title": "a", "time": 1797116400.0}]))
        self.env["FAKE_SECRET"] = "https://ntfy.example.org/thema"
        self.check("fernmeldung", self.run_script(self.home / ".local/bin/fernmeldung", "status", "--json"))

    def test_werkzeuge_json(self):
        """Felder, die der Launcher liest, liefert werkzeuge --json mit denselben Namen (Inhalte hängen von den Hilfen ab)."""
        real = self.run_script(self.home / ".local/bin/werkzeuge", "--json")
        smp = sample_json("werkzeuge")
        self.assertEqual(real["format"], smp["format"])
        self.assertEqual(set(real["befehle"][0]), set(smp["befehle"][0]))
        self.assertEqual(set(real["befehle"][0]["aufrufe"][0]), set(smp["befehle"][0]["aufrufe"][0]))

    def test_news(self):
        rss = self.tmp / "feed.xml"
        rss.write_text('<?xml version="1.0"?><rss version="2.0"><channel><title>t</title><item><title>Neu</title>'
                       '<link>https://example.org/1</link><pubDate>Sun, 13 Dec 2026 08:00:00 +0100</pubDate>'
                       '</item></channel></rss>')
        feeds = [{"name": "heise", "url": rss.as_uri()}, {"name": "kaputt", "url": (self.tmp / "fehlt.xml").as_uri()}]
        self.check("nachrichten", self.run_script(SCRIPTS / "news.py", json.dumps(feeds), "--refresh"))

    @unittest.skipIf(subprocess.run([sys.executable, "-c", "import dateutil"], capture_output=True).returncode,
                     "python-dateutil fehlt")
    def test_ical_events(self):
        start = (datetime.now() + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
        day = (datetime.now() + timedelta(days=3)).strftime("%Y%m%d")
        ics = self.tmp / "privat.ics"
        ics.write_text("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:1\r\nSUMMARY:Zahnarzt\r\nLOCATION:Praxis\r\n"
                       f"DTSTART:{start:%Y%m%dT%H%M%S}\r\nDTEND:{start + timedelta(hours=1):%Y%m%dT%H%M%S}\r\n"
                       "END:VEVENT\r\nBEGIN:VEVENT\r\nUID:2\r\nSUMMARY:Urlaub\r\n"
                       f"DTSTART;VALUE=DATE:{day}\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
        cals = self.tmp / "calendars.json"
        cals.write_text(json.dumps([{"name": "Privat", "url": str(ics)},
                                    {"name": "Arbeit", "url": str(self.tmp / "fehlt.ics")}]))
        real = self.run_script(SCRIPTS / "ical_events.py", cals)
        self.assertEqual(len(real["events"]), 2, real)
        self.check("termine", real)

    def test_mail_without_server(self):
        accounts = self.tmp / "mail.json"
        accounts.write_text(json.dumps([{"name": "Privat", "user": "nutzer@example.org", "host": "imap.invalid",
                                         "web": "https://mail.example.org"}]))
        real = self.run_script(SCRIPTS / "mail.py", accounts, "--refresh")
        self.assertIn("error", real["accounts"][0])
        self.check("mail", real)

    def test_health(self):
        """health.py mit echtem dotdoctor (Wegwerf-$HOME → Befunde aus allen Abschnitten), Updates aus dem Cache der
        Leiste und Arch-News als Datei-Feed; Ergebnis landet auch in ~/.cache/quickshell/health.json."""
        rss = self.tmp / "arch.xml"
        rss.write_text('<?xml version="1.0"?><rss version="2.0"><channel><title>Arch</title><item><title>Eingriff nötig'
                       '</title><link>https://archlinux.org/news/x/</link><pubDate>Sun, 13 Dec 2026 08:00:00 +0100'
                       '</pubDate></item></channel></rss>')
        self.env["QS_ARCH_FEED"] = json.dumps([{"name": "Arch Linux", "url": rss.as_uri()}])
        cache = self.home / ".cache/quickshell"
        cache.mkdir(parents=True)
        (cache / "updates.json").write_text(json.dumps({"time": 1797118000, "reboot": "", "pkgs": [
            {"name": "linux", "from": "6.12.1.arch1-1", "to": "6.12.2.arch1-1", "aur": False, "important": True}]}))
        real = self.run_script(SCRIPTS / "health.py")
        self.assertEqual(json.loads((cache / "health.json").read_text()), real)
        self.assertGreater(len(real["doctor"]), 5, real["doctor"])
        self.assertTrue(all(r.get("abschnitt") for r in real["doctor"]), real["doctor"])
        self.assertTrue(any(r.get("aktion") for r in real["doctor"]), "kein Befund mit Aktion im Wegwerf-$HOME")
        self.assertEqual([n["title"] for n in real["archNews"]], ["Eingriff nötig"])
        self.check("gesundheit", real)

    def test_health_dotdoctor_haengt(self):
        import health
        fake = self.tmp / "dotdoctor"
        fake.write_text("#!/bin/sh\nsleep 30\n")
        fake.chmod(0o755)
        t = datetime.now()
        doctor, ms = health.doctor_results([str(fake), "--json"], 0.5)
        self.assertLess((datetime.now() - t).total_seconds(), 5)
        self.assertEqual((len(doctor), doctor[0]["state"], ms), (1, "fail", 500))
        self.assertIn("hängt", doctor[0]["msg"])
        fake.write_text("#!/bin/sh\necho kaputt; exit 1\n")
        doctor, _ = health.doctor_results([str(fake), "--json"], 5)
        self.assertEqual(doctor[0]["msg"], "dotdoctor lieferte kein Ergebnis")
        doctor, _ = health.doctor_results([str(self.tmp / "fehlt")], 5)
        self.assertEqual(doctor[0]["msg"], "dotdoctor nicht gefunden")

    def test_wallhaven_search(self):
        hit = {"id": "abc123", "thumbs": {"small": "https://th.wallhaven.cc/small/ab/abc123.jpg"},
               "path": "https://w.wallhaven.cc/full/ab/wallhaven-abc123.jpg", "resolution": "2560x1440",
               "file_size": 1234}
        api = {"data": [hit], "meta": {"current_page": 1, "last_page": 4}}
        buf = io.StringIO()
        with mock.patch.object(wallhaven, "get", lambda url, timeout=15: json.dumps(api).encode()), redirect_stdout(buf):
            wallhaven.search("wald", 1)
        self.check("wallhaven", json.loads(buf.getvalue()))

    @unittest.skipUnless(shutil.which("jq"), "jq fehlt")
    def test_weather(self):
        """weather.sh mit aufgezeichneter Open-Meteo-Antwort; ohne Netz der Platzhalter (gleiches Format)."""
        resp = self.tmp / "open-meteo.json"
        resp.write_text(json.dumps(OPEN_METEO_CURRENT))
        self.env["FAKE_CURL"] = str(resp)
        real = self.run_script(SCRIPTS / "weather.sh", "--refresh", interp=("bash",))
        self.assertEqual(real, sample_json("wetter"))   # Beispiel = genau diese Antwort (12 °C, Code 0, Tag)
        self.assertEqual(json.loads((self.tmp / "qs-weather.json").read_text()), real)
        del self.env["FAKE_CURL"]
        (self.tmp / "qs-weather.json").unlink()
        self.check("wetter", self.run_script(SCRIPTS / "weather.sh", "--refresh", interp=("bash",)))
        self.assertIn("current_weather=true", (self.tmp / "curl.log").read_text())

    def test_forecast_fields(self):
        """Jedes Feld, das die Seitenleiste aus der Vorhersage liest, fragt forecast.sh an und steht im Beispiel;
        das Skript reicht die Antwort unverändert durch (ohne Netz: {})."""
        resp = self.tmp / "forecast.json"
        resp.write_text(SAMPLES["vorhersage"]["ausgabe"])
        self.env["FAKE_CURL"] = str(resp)
        self.assertEqual(self.run_script(SCRIPTS / "forecast.sh", "--refresh", interp=("bash",)),
                         sample_json("vorhersage"))
        url = (self.tmp / "curl.log").read_text().split()[-1]
        params = dict(p.split("=", 1) for p in url.split("?", 1)[1].split("&"))
        del self.env["FAKE_CURL"]
        (self.tmp / "runtime-leer").mkdir()
        self.env["XDG_RUNTIME_DIR"] = str(self.tmp / "runtime-leer")
        self.assertEqual(self.run_script(SCRIPTS / "forecast.sh", "--refresh", interp=("bash",)), {})

        qml = (ROOT / "quickshell/.config/quickshell/panels/Sidebar.qml").read_text(encoding="utf-8")
        smp = sample_json("vorhersage")
        hours = qml[qml.index("property var hours:"):qml.index("property var days:")]
        days = qml[qml.index("property var days:"):qml.index("property real weekMin")]
        gelesen = {"current": qml_reads(qml, "wx.current"),
                   "hourly": qml_reads(hours, "h") - {"time"},
                   "daily": (qml_reads(days, "d") | qml_reads(qml, "wx.daily")) - {"time"}}
        for block, felder in gelesen.items():
            with self.subTest(block=block):
                self.assertTrue(felder, f"keine gelesenen Felder für {block} gefunden – Muster veraltet?")
                angefragt = set(params[block].split(","))
                self.assertEqual(felder - angefragt, set(), "liest die Seitenleiste, fragt forecast.sh nicht an")
                self.assertEqual(felder - set(smp[block]), set(), "liest die Seitenleiste, fehlt im Beispiel")
                self.assertEqual(angefragt - set(smp[block]), set(), "fragt forecast.sh an, fehlt im Beispiel")

    def twitch_run(self, secrets: dict, fake_get) -> dict:
        buf = io.StringIO()
        with mock.patch.object(twitch, "CACHE", self.tmp / "qs-twitch.json"), \
                mock.patch.object(twitch, "TOKEN", self.tmp / "twitch-token.json"), \
                mock.patch.object(twitch, "secret", lambda k: secrets.get(k, "")), \
                mock.patch.object(twitch, "get", fake_get), \
                mock.patch.object(sys, "argv", ["twitch.py", '["kanal1", "kanal2"]', "--refresh"]), \
                redirect_stdout(buf):
            self.assertEqual(twitch.main(), 0)
        return json.loads(buf.getvalue())

    def test_twitch_helix(self):
        def get(url, headers=None, data=None, timeout=8):
            if url.startswith("https://id.twitch.tv/"):
                return json.dumps({"access_token": "tok", "expires_in": 3600, "token_type": "bearer"})
            self.assertIn("/helix/streams?", url)
            return json.dumps({"data": [{"id": "1", "user_id": "9", "user_login": "kanal1", "user_name": "Kanal1",
                                         "game_id": "5", "game_name": "Celeste", "type": "live", "title": "Speedrun",
                                         "viewer_count": 1234, "started_at": "2026-12-13T07:00:00Z",
                                         "language": "de", "thumbnail_url": "", "tag_ids": [], "tags": [],
                                         "is_mature": False}], "pagination": {}})
        real = self.twitch_run({"client_id": "cid", "client_secret": "csec"}, get)
        self.check("twitch", real)
        self.assertEqual(real["source"], "helix")

    def test_twitch_decapi(self):
        """Ersatzweg ohne Schlüsselbund: gleiches Format (since ist dort die Laufzeit als Text)."""
        antworten = {"uptime/kanal1": "2 hours, 3 minutes", "title/kanal1": "Speedrun", "game/kanal1": "Celeste",
                     "uptime/kanal2": "kanal2 is offline"}
        real = self.twitch_run({}, lambda url, headers=None, data=None, timeout=8:
                               antworten[url.removeprefix("https://decapi.me/twitch/")])
        self.check("twitch", real)
        self.assertEqual((real["source"], [c["live"] for c in real["channels"]]), ("decapi", [True, False]))

    def test_mail_with_mails(self):
        """mail.py mit IMAP-Attrappe: Postfach mit zwei ungelesenen Mails (Beispiel hat beide Felder gefüllt)."""
        def header(frm, subj, date):
            m = email.message.Message()
            m["From"], m["Subject"], m["Date"] = frm, subj, date
            return m.as_bytes()
        mails = {b"7": header("Anna <anna@example.org>", "=?utf-8?q?Grillen_am_Samstag=3F?=",
                              "Sun, 13 Dec 2026 08:00:00 +0100"),
                 b"9": header("bahn@example.org", "Ihre Fahrkarte", "Sun, 13 Dec 2026 07:00:00 +0100")}

        class Imap:
            def __init__(self, host, port, timeout=None):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def login(self, user, pw):
                return "OK", [b""]

            def select(self, box, readonly=False):
                return "OK", [b"2"]

            def search(self, charset, crit):
                return "OK", [b" ".join(mails)]

            def fetch(self, i, what):
                return "OK", [(b"hdr", mails[i])]

        cfg = self.tmp / "mail.json"
        cfg.write_text(json.dumps([{"name": "Privat", "user": "nutzer@example.org", "web": "https://mail.example.org"}]))
        buf = io.StringIO()
        with mock.patch.object(mail, "CACHE", self.tmp / "qs-mail.json"), \
                mock.patch.object(mail, "password", lambda user: "geheim"), \
                mock.patch.object(mail.imaplib, "IMAP4_SSL", Imap), \
                mock.patch.object(sys, "argv", ["mail.py", str(cfg), "--refresh"]), redirect_stdout(buf):
            self.assertEqual(mail.main(), 0)
        real = json.loads(buf.getvalue())
        self.assertEqual([m["subject"] for m in real["accounts"][0]["mails"]], ["Ihre Fahrkarte", "Grillen am Samstag?"])
        problems = diff(shape(sample_json("mail")), shape(real), {"accounts[].error": "nur bei gestörtem Postfach"})
        self.assertEqual(problems, [], "\n".join(problems))


if __name__ == "__main__":
    unittest.main()
