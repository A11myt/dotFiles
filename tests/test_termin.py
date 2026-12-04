import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from pathlib import Path

import _env

_env.setup()
import termin  # noqa: E402


class Termin(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        termin.VAULT = Path(self.tmp.name)
        termin.FOLDER = termin.VAULT / "Termine"

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, fn, *args) -> str:
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(fn(*args), 0)
        return buf.getvalue().strip()

    def listed(self) -> list[dict]:
        return json.loads(self.call(termin.list_all))

    def test_safe_name(self):
        self.assertEqual(termin.safe_name('a/b:c*?"<>|#^[]d'), "abcd")
        self.assertEqual(termin.safe_name("///"), "Termin")
        self.assertEqual(len(termin.safe_name("x" * 200)), 80)

    def test_frontmatter(self):
        fm = termin.frontmatter('---\ntitle: "Arzt: \\"Dr. X\\""\ndate: 2026-12-10\nallDay: false\n---\nText')
        self.assertEqual(fm, {"title": 'Arzt: "Dr. X"', "date": "2026-12-10", "allDay": "false"})
        self.assertEqual(termin.frontmatter("kein Frontmatter"), {})

    def test_add_and_list_timed(self):
        path = Path(self.call(termin.add, {"title": "Zahnarzt", "date": "2026-12-10", "start": "14:00",
                                           "location": "Praxis", "note": "Karte mitnehmen"}))
        self.assertEqual(path.name, "2026-12-10 Zahnarzt.md")
        self.assertIn("Karte mitnehmen", path.read_text())
        [e] = self.listed()
        self.assertEqual(datetime.fromtimestamp(e["start"]), datetime(2026, 12, 10, 14))
        self.assertEqual(e["end"] - e["start"], 3600)               # Ende fehlt → 1 h
        self.assertEqual((e["title"], e["location"], e["allDay"]), ("Zahnarzt", "Praxis", False))
        self.assertEqual(e["rel"], "Termine/2026-12-10 Zahnarzt.md")

    def test_add_is_idempotent_and_numbers_collisions(self):
        data = {"title": "Treffen", "date": "2026-12-10", "start": "10:00", "end": "11:00"}
        a = self.call(termin.add, data)
        self.assertEqual(self.call(termin.add, data), a)            # gleicher Termin → gleiche Datei
        b = self.call(termin.add, {**data, "start": "15:00", "end": "16:00"})
        self.assertTrue(b.endswith("2026-12-10 Treffen (2).md"))
        self.assertEqual(len(self.listed()), 2)

    def test_all_day_multi_day_across_dst(self):
        self.call(termin.add, {"title": "Urlaub", "date": "2026-10-23", "endDate": "2026-10-27", "allDay": True})
        [e] = self.listed()
        self.assertTrue(e["allDay"])
        self.assertEqual(datetime.fromtimestamp(e["start"]), datetime(2026, 10, 23))
        self.assertEqual(datetime.fromtimestamp(e["end"]), datetime(2026, 10, 28))   # exklusiv, trotz Zeitumstellung

    def test_end_before_start_wraps_to_next_day(self):
        self.call(termin.add, {"title": "Nachtschicht", "date": "2026-12-10", "start": "22:00", "end": "06:00"})
        [e] = self.listed()
        self.assertEqual(e["end"] - e["start"], 8 * 3600)

    def test_delete_only_inside_folder(self):
        path = self.call(termin.add, {"title": "Weg", "date": "2026-12-10"})
        outside = termin.VAULT / "wichtig.md"
        outside.write_text("bleibt")
        with redirect_stderr(io.StringIO()):
            self.assertEqual(termin.delete(str(outside)), 1)
        self.assertTrue(outside.exists())
        self.assertEqual(termin.delete(path), 0)
        self.assertEqual(self.listed(), [])


if __name__ == "__main__":
    unittest.main()
