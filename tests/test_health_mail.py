"""health.py (letztes Systemupdate aus pacman.log) und mail.py (Kopfzeilen dekodieren)."""
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import _env

_env.setup()
import health  # noqa: E402
import mail  # noqa: E402

LOG = """\
[2019-03-01 09:00] [PACMAN] starting full system upgrade
[2024-05-01T10:12:33+0200] [PACMAN] Running 'pacman -Syu'
[2024-05-01T10:12:33+0200] [PACMAN] starting full system upgrade
[2024-05-01T10:13:00+0200] [ALPM] upgraded linux (6.8.1-1 -> 6.8.2-1)
[2024-05-03T18:00:00+0200] [PACMAN] Running 'pacman -S htop'
[2024-05-03T18:00:01+0200] [ALPM] installed htop (3.3.0-1)
"""


class LastUpgrade(unittest.TestCase):
    def log(self, text: str) -> Path:
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = Path(d.name) / "pacman.log"
        p.write_text(text)
        return p

    def test_letztes_syu_zaehlt(self):
        want = datetime(2024, 5, 1, 8, 12, 33, tzinfo=timezone.utc).timestamp()
        self.assertEqual(health.last_upgrade(self.log(LOG)), want)

    def test_altes_format_ohne_zeitzone(self):
        """Ältere pacman-Versionen schrieben „[YYYY-MM-DD HH:MM]“ in Ortszeit."""
        want = datetime(2019, 3, 1, 9, 0).timestamp()   # TZ=Europe/Berlin (siehe _env)
        self.assertEqual(health.last_upgrade(self.log(LOG.splitlines()[0] + "\n")), want)

    def test_unbekannt(self):
        self.assertEqual(health.last_upgrade(self.log("[2024-05-03T18:00:00+0200] [ALPM] installed htop\n")), 0)
        self.assertEqual(health.last_upgrade(self.log("[kaputt] [PACMAN] starting full system upgrade\n")), 0)
        self.assertEqual(health.last_upgrade(Path("/gibt/es/nicht/pacman.log")), 0)


class MailDecode(unittest.TestCase):
    def test_encoded_words(self):
        self.assertEqual(mail.decode("=?UTF-8?B?R3LDvMOfZQ==?="), "Grüße")
        self.assertEqual(mail.decode("=?iso-8859-1?Q?M=FCller?= <m@example.org>"), "Müller <m@example.org>")
        self.assertEqual(mail.decode("  schlicht  "), "schlicht")

    def test_leer_und_kaputt(self):
        self.assertEqual(mail.decode(""), "")
        self.assertEqual(mail.decode(None), "")
        # unbekannter Zeichensatz: lieber Rohtext als Absturz
        self.assertEqual(mail.decode("=?x-unbekannt?Q?abc?="), "=?x-unbekannt?Q?abc?=")


if __name__ == "__main__":
    unittest.main()
