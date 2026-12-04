import unittest
from datetime import datetime, timedelta, timezone

import _env

_env.setup()
import ical_events as ic  # noqa: E402

BERLIN = ic.zone("Europe/Berlin")
LO = datetime(2026, 9, 1, tzinfo=timezone.utc)
HI = LO + timedelta(days=300)


def cal(*events: str) -> str:
    body = "".join(f"BEGIN:VEVENT\r\n{e.strip()}\r\nEND:VEVENT\r\n" for e in events)
    return f"BEGIN:VCALENDAR\r\n{body}END:VCALENDAR\r\n"


def local(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, BERLIN)


def run(*events: str) -> list[dict]:
    return sorted(ic.events(cal(*events), "Test", LO, HI), key=lambda e: e["start"])


class Parsing(unittest.TestCase):
    def test_unfold(self):
        self.assertEqual(ic.unfold("SUMMARY:Lan\r\n g\r\n\tes\r\nUID:1\r\n"), ["SUMMARY:Langes", "UID:1"])

    def test_prop_simple(self):
        self.assertEqual(ic.prop("DTSTART;TZID=Europe/Berlin:20260101T100000"),
                         ("DTSTART", {"TZID": "Europe/Berlin"}, "20260101T100000"))

    def test_prop_quoted_colon_and_semicolon(self):
        name, params, value = ic.prop('LOCATION;ALTREP="https://x.example/a;b":Raum 1')
        self.assertEqual((name, value), ("LOCATION", "Raum 1"))
        self.assertEqual(params["ALTREP"], '"https://x.example/a;b"')

    def test_prop_value_with_colon(self):
        self.assertEqual(ic.prop("SUMMARY:Treffen: Planung")[2], "Treffen: Planung")

    def test_text_unescape(self):
        self.assertEqual(ic.text(r"a\, b\; c\nd\Ne"), "a, b; c\nd\ne")
        self.assertEqual(ic.text(r"C:\\new"), "C:\\new")          # escapter Backslash, kein Zeilenumbruch

    def test_duration(self):
        self.assertEqual(ic.duration("PT1H30M"), timedelta(minutes=90))
        self.assertEqual(ic.duration("P1W2D"), timedelta(days=9))
        self.assertEqual(ic.duration("-PT15M"), timedelta(minutes=-15))
        self.assertEqual(ic.duration("Unsinn"), timedelta(hours=1))

    def test_when(self):
        dt, all_day = ic.when("20261201T080000Z", {})
        self.assertEqual((dt, all_day), (datetime(2026, 12, 1, 8, tzinfo=timezone.utc), False))
        dt, _ = ic.when("20260701T080000", {"TZID": "America/New_York"})
        self.assertEqual(dt.astimezone(timezone.utc).hour, 12)
        dt, all_day = ic.when("20261224", {"VALUE": "DATE"})
        self.assertTrue(all_day)
        self.assertEqual((dt.year, dt.month, dt.day, dt.hour), (2026, 12, 24, 0))

    def test_unknown_tzid_falls_back_to_local(self):
        self.assertIs(ic.zone("W. Europe Standard Time"), ic.LOCAL)


class Events(unittest.TestCase):
    def test_single_event(self):
        [e] = run("UID:1\nSUMMARY:Zahnarzt\\, kurz\nLOCATION:Praxis\n"
                  "DTSTART;TZID=Europe/Berlin:20261210T140000\nDTEND;TZID=Europe/Berlin:20261210T143000")
        self.assertEqual(e["title"], "Zahnarzt, kurz")
        self.assertEqual(e["location"], "Praxis")
        self.assertEqual(local(e["start"]), datetime(2026, 12, 10, 14, tzinfo=BERLIN))
        self.assertEqual(e["end"] - e["start"], 1800)
        self.assertFalse(e["allDay"])

    def test_default_end(self):
        [timed] = run("UID:1\nDTSTART:20261210T140000Z")
        [allday] = run("UID:2\nDTSTART;VALUE=DATE:20261210")
        self.assertEqual(timed["end"] - timed["start"], 3600)
        self.assertEqual(allday["end"] - allday["start"], 86400)
        self.assertEqual(timed["title"], "(ohne Titel)")

    def test_duration_property(self):
        [e] = run("UID:1\nDTSTART:20261210T140000Z\nDURATION:PT2H")
        self.assertEqual(e["end"] - e["start"], 7200)

    def test_outside_window_and_cancelled(self):
        self.assertEqual(run("UID:1\nDTSTART:20200101T100000Z"), [])
        self.assertEqual(run("UID:1\nDTSTART:20261210T100000Z\nSTATUS:CANCELLED"), [])

    def test_all_day_across_dst_stays_on_midnight(self):
        # Fenster beginnt im Sommer (CEST), Termin liegt im Winter (CET) und umgekehrt
        for day in ("20261020", "20261224", "20270605"):
            [e] = run(f"UID:{day}\nDTSTART;VALUE=DATE:{day}")
            start = local(e["start"])
            self.assertEqual((start.strftime("%Y%m%d"), start.hour), (day, 0), day)

    def test_floating_weekly_keeps_wall_clock_across_dst(self):
        evs = run("UID:1\nSUMMARY:Sport\nDTSTART:20261007T180000\nDTEND:20261007T190000\nRRULE:FREQ=WEEKLY;COUNT=30")
        self.assertEqual(len(evs), 30)
        self.assertEqual({local(e["start"]).hour for e in evs}, {18})

    def test_tzid_weekly_keeps_wall_clock_across_dst(self):
        evs = run("UID:1\nDTSTART;TZID=Europe/Berlin:20261007T090000\nRRULE:FREQ=WEEKLY;COUNT=30")
        self.assertEqual({local(e["start"]).hour for e in evs}, {9})

    def test_until_as_date(self):
        evs = run("UID:1\nDTSTART;TZID=Europe/Berlin:20261201T090000\nRRULE:FREQ=DAILY;UNTIL=20261205")
        self.assertEqual([local(e["start"]).day for e in evs], [1, 2, 3, 4, 5])

    def test_until_local_datetime(self):
        evs = run("UID:1\nDTSTART;TZID=Europe/Berlin:20261201T090000\nRRULE:FREQ=DAILY;UNTIL=20261203T090000")
        self.assertEqual(len(evs), 3)

    def test_exdate(self):
        evs = run("UID:1\nDTSTART;TZID=Europe/Berlin:20261201T090000\nRRULE:FREQ=DAILY;COUNT=4\n"
                  "EXDATE;TZID=Europe/Berlin:20261202T090000,20261203T090000")
        self.assertEqual([local(e["start"]).day for e in evs], [1, 4])

    def test_exdate_all_day(self):
        evs = run("UID:1\nDTSTART;VALUE=DATE:20261201\nRRULE:FREQ=DAILY;COUNT=3\nEXDATE;VALUE=DATE:20261202")
        self.assertEqual([local(e["start"]).day for e in evs], [1, 3])

    def test_recurrence_override_moves_and_cancels(self):
        series = "UID:s\nSUMMARY:Jour fixe\nDTSTART;TZID=Europe/Berlin:20261201T100000\nRRULE:FREQ=DAILY;COUNT=3"
        moved = ("UID:s\nSUMMARY:Jour fixe (verschoben)\nRECURRENCE-ID;TZID=Europe/Berlin:20261202T100000\n"
                 "DTSTART;TZID=Europe/Berlin:20261202T150000")
        cancelled = "UID:s\nRECURRENCE-ID;TZID=Europe/Berlin:20261203T100000\nDTSTART;TZID=Europe/Berlin:20261203T100000\nSTATUS:CANCELLED"
        evs = run(series, moved, cancelled)
        self.assertEqual([(local(e["start"]).day, local(e["start"]).hour, e["title"]) for e in evs],
                         [(1, 10, "Jour fixe"), (2, 15, "Jour fixe (verschoben)")])

    def test_broken_rrule_shows_first_occurrence(self):
        [e] = run("UID:1\nDTSTART:20261210T100000Z\nRRULE:FREQ=KAPUTT")
        self.assertEqual(e["start"], int(datetime(2026, 12, 10, 10, tzinfo=timezone.utc).timestamp()))


if __name__ == "__main__":
    unittest.main()
