#!/usr/bin/env python3
"""System-Gesundheit für das Dashboard: dotdoctor, Updates (von der Leiste), Arch-News
seit dem letzten Systemupdate. Ausgabe JSON, außerdem in ~/.cache/quickshell/health.json.

  health.py            neu prüfen (dotdoctor, Abschnitte parallel; Arch-News aus dem Cache von news.py)

Hängt dotdoctor länger als DOCTOR_TIMEOUT, steht statt der Befunde ein ✗ „dotdoctor hängt“ im Widget (sonst drehte
der Prüf-Kreisel dort endlos). QS_ARCH_FEED (JSON wie ARCH_FEED) ersetzt den Feed – für den Vertragstest ohne Netz.
"""
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HOME = Path.home()
HERE = Path(__file__).resolve().parent
OUT = HOME / ".cache/quickshell/health.json"
PACMAN_LOG = Path("/var/log/pacman.log")
ARCH_FEED = [{"name": "Arch Linux", "url": "https://archlinux.org/feeds/news/"}]
DOCTOR = HOME / ".local/bin/dotdoctor"
DOCTOR_TIMEOUT = 120


def last_upgrade(log: Path = PACMAN_LOG) -> int:
    """Zeitpunkt des letzten `pacman -Syu` aus /var/log/pacman.log (0 = unbekannt)."""
    try:
        lines = log.read_text(errors="replace").splitlines()
    except OSError:
        return 0
    for line in reversed(lines):
        if "starting full system upgrade" in line:
            m = re.match(r"\[([^\]]+)\]", line)
            if m:
                try:
                    return int(datetime.fromisoformat(m.group(1)).timestamp())
                except ValueError:
                    return 0
    return 0


def doctor_results(cmd: list[str], timeout: float) -> tuple[list[dict], int]:
    """dotdoctor --json → (Befunde, Laufzeit in ms). Hängt oder scheitert es, ein ✗-Befund statt der Liste."""
    start = time.monotonic()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return [{"section": "dotdoctor", "state": "fail", "msg": f"dotdoctor hängt (nach {timeout:g} s abgebrochen)",
                 "detail": ["im Terminal: dotdoctor --zeiten zeigt den langsamen Abschnitt"]}], round(timeout * 1000)
    except OSError as e:
        return [{"section": "dotdoctor", "state": "fail", "msg": "dotdoctor nicht gefunden", "detail": [str(e)]}], 0
    ms = round((time.monotonic() - start) * 1000)
    try:
        data = json.loads(r.stdout)
        return data["results"], int(data.get("dauer_ms", ms))
    except (ValueError, KeyError, TypeError):
        return [{"section": "dotdoctor", "state": "fail", "msg": "dotdoctor lieferte kein Ergebnis",
                 "detail": r.stderr.splitlines()[-3:]}], ms


def main() -> int:
    doctor, doctor_ms = doctor_results([str(DOCTOR), "--json"], DOCTOR_TIMEOUT)

    try:
        updates = json.loads((HOME / ".cache/quickshell/updates.json").read_text())
    except (OSError, ValueError):
        updates = {"time": 0, "pkgs": [], "reboot": ""}

    since = last_upgrade()
    news = []
    try:
        feed = os.environ.get("QS_ARCH_FEED") or json.dumps(ARCH_FEED)
        n = subprocess.run([sys.executable, "-I", str(HERE / "news.py"), feed],
                           capture_output=True, text=True, timeout=20)
        news = [x for x in json.loads(n.stdout) if not x.get("error") and x["time"] > since][:5]
    except (subprocess.TimeoutExpired, ValueError):
        pass

    out = {"time": int(time.time()), "doctor": doctor, "doctorMs": doctor_ms, "updates": updates,
           "lastUpgrade": since, "archNews": news}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False))
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
