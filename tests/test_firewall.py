"""Firewall (system/nftables/nftables.conf): statische Prüfung der Regeln und der Einbindung in MANIFEST/UNITS/Paketliste.

Echte Syntaxprüfung braucht root (`sudo nft -c -f system/nftables/nftables.conf`); läuft hier nur, wenn die Tests als
root laufen und nft da ist.
"""
import os
import re
import shutil
import subprocess
import unittest

import _env

CONF = _env.ROOT / "system/nftables/nftables.conf"


def rules() -> list[str]:
    """Regelzeilen ohne Kommentare und Leerzeilen."""
    out = []
    for line in CONF.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            out.append(line)
    return out


def chain(name: str) -> list[str]:
    out, depth = [], 0
    for r in rules():
        if not out and not re.match(rf"chain {name}\b", r):
            continue
        out.append(r)
        depth += r.count("{") - r.count("}")
        if depth <= 0:
            break
    return out


class Regeln(unittest.TestCase):
    def test_kopf_und_klammern(self):
        self.assertTrue(CONF.read_text(encoding="utf-8").startswith("#!/usr/bin/nft -f\n"))
        body = "\n".join(rules())
        self.assertEqual(body.count("{"), body.count("}"))

    def test_fremde_tabellen_bleiben(self):
        """Docker/VirtualBox legen eigene Tabellen an – ein Neuladen darf sie nicht löschen."""
        body = "\n".join(rules())
        self.assertNotIn("flush ruleset", body)
        tables = re.findall(r"^(?:delete|flush|destroy) table (\S+ \S+)", body, re.M)
        self.assertEqual(tables, ["inet dotfiles"])
        self.assertFalse(chain("forward"), "forward-Kette würde Container-Netze sperren")

    def test_eingehend_zu(self):
        c = chain("input")
        self.assertTrue(c, "keine input-Kette")
        self.assertRegex(c[1], r"^type filter hook input priority \S+; policy drop;$")
        self.assertIn("ct state { established, related } accept", c)
        self.assertIn("iif lo accept", c)
        self.assertIn("meta l4proto ipv6-icmp accept", c)      # ohne ICMPv6 kein IPv6

    def test_keine_offenen_dienste(self):
        for r in chain("input"):
            if "dport" in r:
                self.assertIn("dport 546", r, f"offener Port ohne Absprache: {r}")
            self.assertNotRegex(r, r"^accept$|policy accept")

    def test_eingebunden(self):
        manifest = (_env.ROOT / "system/MANIFEST").read_text(encoding="utf-8")
        self.assertRegex(manifest, r"(?m)^nftables/nftables\.conf\s+/etc/nftables\.conf\s+-")
        units = (_env.ROOT / "system/UNITS").read_text(encoding="utf-8")
        self.assertRegex(units, r"(?m)^system\s+nftables\.service\s+now\b")
        self.assertIn("nftables", (_env.ROOT / "packages/pkglist.txt").read_text().split())

    @unittest.skipUnless(shutil.which("nft") and os.geteuid() == 0, "braucht nft und root")
    def test_nft_syntax(self):
        r = subprocess.run(["nft", "-c", "-f", str(CONF)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
