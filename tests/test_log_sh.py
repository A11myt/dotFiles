"""scripts/.config/scripts/log.sh: Werkzeugname, Pfad, Format und Anhängen – mit Wegwerf-$HOME."""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import _env

LOG_SH = _env.ROOT / "scripts/.config/scripts/log.sh"
LINE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} \[(INFO |WARN |ERROR)\] (.*)$")


class LogShTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name)
        self.env = {"HOME": str(self.home), "PATH": os.environ["PATH"], "TZ": "Europe/Berlin"}

    def bash(self, script: str, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", "-c", script], env={**self.env, **env}, capture_output=True, text=True,
                              check=True, timeout=30)

    def today(self) -> str:
        return subprocess.run(["date", "+%Y-%m-%d"], env=self.env, capture_output=True, text=True).stdout.strip()

    def lines(self, tool: str) -> list[str]:
        return (self.home / ".logs" / tool / f"{self.today()}.log").read_text().splitlines()

    def test_log_tool_bestimmt_ordner_und_format(self):
        r = self.bash(f'LOG_TOOL=mein-tool source "{LOG_SH}"; log_info "hallo welt"; log_warn achtung; '
                      'log_error "kaputt: 1" zwei')
        self.assertEqual(r.stdout + r.stderr, "", "log.sh darf nichts auf die Konsole schreiben")
        got = [LINE.match(x).groups() for x in self.lines("mein-tool")]
        self.assertEqual(got, [("INFO ", "hallo welt"), ("WARN ", "achtung"), ("ERROR", "kaputt: 1 zwei")])

    def test_haengt_an(self):
        for msg in ("eins", "zwei"):
            self.bash(f'LOG_TOOL=t source "{LOG_SH}"; log_info {msg}')
        self.assertEqual([LINE.match(x).group(2) for x in self.lines("t")], ["eins", "zwei"])

    def test_name_ohne_log_tool_aus_aeusserem_skript(self):
        script = self.home / "werkzeug.sh"
        script.write_text(f'#!/usr/bin/env bash\nsource "{LOG_SH}"\nlog_info aus-skript\n')
        script.chmod(0o755)
        subprocess.run([str(script)], env=self.env, check=True, timeout=30)
        self.assertEqual(len(self.lines("werkzeug")), 1)

    def test_leeres_log_tool_faellt_auf_skriptnamen_zurueck(self):
        script = self.home / "anders"
        script.write_text(f'#!/usr/bin/env bash\nLOG_TOOL=""\nsource "{LOG_SH}"\nlog_warn x\n')
        script.chmod(0o755)
        subprocess.run([str(script)], env=self.env, check=True, timeout=30)
        self.assertIn("[WARN ] x", self.lines("anders")[0])

    def test_unter_set_u_und_set_e(self):
        self.bash(f'set -euo pipefail; LOG_TOOL=streng source "{LOG_SH}"; log_info ok')
        self.assertEqual(len(self.lines("streng")), 1)

    def test_sonderzeichen_unveraendert(self):
        self.bash(f'LOG_TOOL=t source "{LOG_SH}"; log_info "100 % \\\\n \\$HOME *"')
        self.assertEqual(LINE.match(self.lines("t")[0]).group(2), "100 % \\n $HOME *")


if __name__ == "__main__":
    unittest.main()
