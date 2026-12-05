"""twitch.py: Helix (mit Token-Cache), decapi-Ersatz und Cache in main() – ohne Netz und Schlüsselbund."""
import io
import json
import sys
import tempfile
import time
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import _env

_env.setup()
import twitch  # noqa: E402


def stream(login, viewers, title="T", game="G"):
    return {"user_login": login, "viewer_count": viewers, "title": title, "game_name": game,
            "started_at": "2026-12-05T17:00:00Z"}


class Fake:
    """Ersatz für twitch.get: beantwortet Token- und Streams-Anfragen und merkt sich alle Aufrufe."""

    def __init__(self, live=(), reject=()):
        self.live, self.reject, self.calls, self.issued = list(live), set(reject), [], 0

    def __call__(self, url, headers=None, data=None, timeout=8):
        self.calls.append((url, headers or {}))
        if url.startswith("https://id.twitch.tv/oauth2/token"):
            self.issued += 1
            return json.dumps({"access_token": f"tok{self.issued}", "expires_in": 3600})
        if url.startswith("https://api.twitch.tv/helix/streams?"):
            if headers["Authorization"].removeprefix("Bearer ") in self.reject:
                raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, None)
            logins = {p.split("=", 1)[1] for p in url.split("?", 1)[1].split("&")}
            return json.dumps({"data": [s for s in self.live if s["user_login"].lower() in logins]})
        raise AssertionError(url)

    def streams_calls(self):
        return [c for c in self.calls if "/helix/streams" in c[0]]


class Tmp(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        for name, p in (("TOKEN", self.dir / "cache/twitch-token.json"), ("CACHE", self.dir / "qs-twitch.json")):
            patcher = mock.patch.object(twitch, name, p)
            patcher.start()
            self.addCleanup(patcher.stop)

    def helix(self, channels, fake):
        with mock.patch.object(twitch, "get", fake):
            return twitch.helix(channels, "cid", "csec")


class Helix(Tmp):
    def test_live_und_offline(self):
        fake = Fake([stream("Alice", 42, "Hallo", "Chess")])
        out = self.helix(["alice", "bob"], fake)
        self.assertEqual(out[0], {"login": "alice", "live": True, "title": "Hallo", "game": "Chess",
                                  "viewers": 42, "since": "2026-12-05T17:00:00Z"})
        self.assertEqual(out[1], {"login": "bob", "live": False, "title": "", "game": "", "viewers": 0, "since": ""})
        self.assertEqual(fake.streams_calls()[0][1]["Client-Id"], "cid")

    def test_token_wird_gespeichert_und_wiederverwendet(self):
        fake = Fake()
        self.helix(["a"], fake)
        self.helix(["a"], fake)
        self.assertEqual(fake.issued, 1)
        self.assertEqual(json.loads(twitch.TOKEN.read_text())["token"], "tok1")
        self.assertEqual(twitch.TOKEN.stat().st_mode & 0o777, 0o600)

    def test_abgelaufener_oder_kaputter_token(self):
        twitch.TOKEN.parent.mkdir(parents=True)
        for content in (json.dumps({"token": "alt", "expires": time.time() + 30}), "{kaputt"):
            twitch.TOKEN.write_text(content)
            fake = Fake()
            self.helix(["a"], fake)
            self.assertEqual(fake.issued, 1, content)

    def test_widerrufener_token_wird_erneuert(self):
        """401 mit gültig aussehendem Cache-Token: einmal neu holen statt bis zum Ablauf zu scheitern."""
        twitch.TOKEN.parent.mkdir(parents=True)
        twitch.TOKEN.write_text(json.dumps({"token": "alt", "expires": time.time() + 86400}))
        fake = Fake([stream("a", 1)], reject={"alt"})
        self.assertTrue(self.helix(["a"], fake)[0]["live"])
        self.assertEqual(fake.issued, 1)
        self.assertEqual(json.loads(twitch.TOKEN.read_text())["token"], "tok1")

    def test_andere_http_fehler_werden_weitergereicht(self):
        def boom(url, headers=None, data=None, timeout=8):
            if "oauth2" in url:
                return json.dumps({"access_token": "t", "expires_in": 3600})
            raise urllib.error.HTTPError(url, 500, "Server", {}, None)
        with self.assertRaises(urllib.error.HTTPError):
            self.helix(["a"], boom)

    def test_ohne_kanaele_keine_anfrage(self):
        fake = Fake()
        self.assertEqual(self.helix([], fake), [])
        self.assertEqual(fake.calls, [])

    def test_mehr_als_100_kanaele(self):
        channels = [f"k{i}" for i in range(150)]
        fake = Fake([stream("k149", 5)])
        out = self.helix(channels, fake)
        self.assertEqual(len(fake.streams_calls()), 2)
        self.assertEqual(len(out), 150)
        self.assertTrue(out[149]["live"])


class Decapi(unittest.TestCase):
    def test_status_titel_spiel(self):
        answers = {"uptime/alice": "1 hour, 2 minutes", "title/alice": "Hallo ", "game/alice": "Chess",
                   "uptime/bob": "bob is offline"}

        def fake(url, headers=None, data=None, timeout=8):
            key = url.removeprefix("https://decapi.me/twitch/")
            if key == "uptime/carol":
                raise OSError("weg")
            return answers[key]
        with mock.patch.object(twitch, "get", fake):
            a, b, c = twitch.decapi(["alice", "bob", "carol"])
        self.assertEqual(a, {"login": "alice", "live": True, "title": "Hallo", "game": "Chess", "viewers": 0,
                             "since": "1 hour, 2 minutes"})
        self.assertFalse(b["live"])
        self.assertEqual(b["since"], "")
        self.assertTrue(c["unknown"])
        self.assertFalse(c["live"])


class Main(Tmp):
    def main(self, *argv, secrets=("", ""), helix=None, decapi=None):
        sec = dict(zip(("client_id", "client_secret"), secrets))
        buf = io.StringIO()
        with mock.patch.object(sys, "argv", ["twitch.py", *argv]), \
                mock.patch.object(twitch, "secret", sec.get), \
                mock.patch.object(twitch, "helix", helix or mock.Mock(side_effect=AssertionError)), \
                mock.patch.object(twitch, "decapi", decapi or mock.Mock(side_effect=AssertionError)), \
                redirect_stdout(buf):
            self.assertEqual(twitch.main(), 0)
        return json.loads(buf.getvalue())

    def ch(self, login, live, viewers=0):
        return {"login": login, "live": live, "title": "", "game": "", "viewers": viewers, "since": ""}

    def test_sortierung_und_quelle(self):
        decapi = mock.Mock(return_value=[self.ch("c", False), self.ch("b", True, 3), self.ch("a", True, 9)])
        d = self.main('[" A ", "b", "", "c"]', decapi=decapi)
        decapi.assert_called_once_with(["a", "b", "c"])
        self.assertEqual(d["source"], "decapi")
        self.assertEqual([c["login"] for c in d["channels"]], ["a", "b", "c"])

    def test_helix_mit_schluesseln(self):
        helix = mock.Mock(return_value=[self.ch("a", False)])
        d = self.main('["a"]', secrets=("id", "sec"), helix=helix)
        helix.assert_called_once_with(["a"], "id", "sec")
        self.assertEqual(d["source"], "helix")

    def test_cache(self):
        decapi = mock.Mock(return_value=[self.ch("a", True, 1)])
        first = self.main('["a"]', decapi=decapi)
        self.assertEqual(self.main('["a"]'), first)            # aus dem Cache, decapi-Attrappe schlägt sonst an
        self.main('["a"]', "--refresh", decapi=decapi)         # erzwingt neue Abfrage
        self.assertEqual(decapi.call_count, 2)
        self.main('["a", "b"]', decapi=mock.Mock(return_value=[]))   # andere Kanalliste → nicht aus dem Cache

    def test_fehler_wird_gemeldet_und_nicht_gecacht(self):
        d = self.main('["a"]', decapi=mock.Mock(side_effect=OSError("weg")))
        self.assertEqual(d["error"], "OSError")
        self.assertEqual(d["channels"], [])
        self.assertFalse(twitch.CACHE.exists())


if __name__ == "__main__":
    unittest.main()
