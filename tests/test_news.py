import unittest
from datetime import datetime, timezone

import _env

_env.setup()
import news  # noqa: E402

RSS = b'''<?xml version="1.0"?>
<rss version="2.0"><channel><title>Kanal</title>
<item><title>Erste &amp; beste</title><link> https://example.org/1 </link>
  <pubDate>Wed, 01 May 2024 10:00:00 +0200</pubDate></item>
<item><title><![CDATA[<b>Fett</b>   und
  umbrochen]]></title><link>https://example.org/2</link>
  <pubDate>Wed, 01 May 2024 10:00:00 -0000</pubDate></item>
<item><title></title><link>https://example.org/leer</link></item>
<item><title>Ohne Datum</title></item>
</channel></rss>'''

ATOM = b'''<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>Blog</title>
<link rel="self" href="https://blog.example/feed"/>
<entry><title type="html">Atom &amp;lt;3</title>
  <link rel="replies" href="https://blog.example/1#kommentare"/>
  <link rel="alternate" href="https://blog.example/1"/>
  <link rel="enclosure" href="https://blog.example/1.mp3"/>
  <updated>2024-05-01T08:00:00Z</updated></entry>
<entry><title>Nur Kommentar-Link</title>
  <link rel="replies" href="https://blog.example/2#k"/>
  <published>2024-05-01T10:00:00+02:00</published></entry>
</feed>'''

RDF = b'''<?xml version="1.0"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/"
         xmlns:dc="http://purl.org/dc/elements/1.1/">
<channel rdf:about="x"><title>RDF</title></channel>
<item rdf:about="https://rdf.example/1"><title>RDF-Meldung</title><link>https://rdf.example/1</link>
  <dc:date>2024-05-01T08:00:00+00:00</dc:date></item>
</rdf:RDF>'''

T = datetime(2024, 5, 1, 8, 0, tzinfo=timezone.utc).timestamp()


class When(unittest.TestCase):
    def test_formate(self):
        self.assertEqual(news.when("Wed, 01 May 2024 10:00:00 +0200"), T)
        self.assertEqual(news.when("Wed, 01 May 2024 08:00:00 GMT"), T)
        self.assertEqual(news.when("2024-05-01T08:00:00Z"), T)
        self.assertEqual(news.when("2024-05-01T10:00:00+02:00"), T)

    def test_ohne_zeitzone_ist_utc(self):
        """„-0000“ bzw. ISO ohne Offset nicht als Ortszeit (Europe/Berlin) lesen."""
        self.assertEqual(news.when("Wed, 01 May 2024 08:00:00 -0000"), T)
        self.assertEqual(news.when("2024-05-01T08:00:00"), T)

    def test_kaputt(self):
        for t in (None, "", "  ", "gestern", "2024-13-45"):
            self.assertEqual(news.when(t), 0.0, t)


class Parse(unittest.TestCase):
    def test_rss(self):
        items = news.parse(RSS, "Kanal")
        self.assertEqual([i["title"] for i in items], ["Erste & beste", "Fett und umbrochen", "Ohne Datum"])
        self.assertEqual(items[0]["link"], "https://example.org/1")
        self.assertEqual(items[0]["time"], T)
        self.assertEqual(items[1]["time"], T + 2 * 3600)
        self.assertEqual(items[2], {"title": "Ohne Datum", "link": "", "source": "Kanal", "time": 0.0})

    def test_atom_nimmt_alternate_link(self):
        items = news.parse(ATOM, "Blog")
        self.assertEqual(items[0]["title"], "Atom <3")
        self.assertEqual(items[0]["link"], "https://blog.example/1")
        self.assertEqual(items[0]["time"], T)
        # ohne alternate: irgendein Link ist besser als keiner
        self.assertEqual(items[1]["link"], "https://blog.example/2#k")
        self.assertEqual(items[1]["time"], T)

    def test_rdf(self):
        self.assertEqual(news.parse(RDF, "R"), [
            {"title": "RDF-Meldung", "link": "https://rdf.example/1", "source": "R", "time": T}])

    def test_hoechstens_per_feed(self):
        many = b"<rss><channel>" + b"".join(b"<item><title>%d</title></item>" % i for i in range(40)) + b"</channel></rss>"
        self.assertEqual(len(news.parse(many, "x")), news.PER_FEED)

    def test_kein_xml(self):
        with self.assertRaises(Exception):
            news.parse(b"<html><body>Fehler 503", "x")

    def test_kaputter_feed_wird_zur_meldung(self):
        out = news._safe({"name": "Weg", "url": "file:///gibt/es/nicht.xml"})
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0]["error"])
        self.assertEqual(out[0]["source"], "Weg")


if __name__ == "__main__":
    unittest.main()
