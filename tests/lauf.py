#!/usr/bin/env python3
"""Unit-Tests parallel je Modul ausführen – wie `python3 -m unittest discover -s tests`, aber schneller und mit Zeiten.

Aufruf (aus dem Repo oder von überall):
  tests/lauf.py                      alle Module in tests/test_*.py, parallel (Standard: so viele wie Kerne)
  tests/lauf.py dotdoctor backup     nur Module, deren Name eines der Muster enthält
  tests/lauf.py -j 1                 nacheinander (zum Vergleich, wenn parallel etwas klemmt)
  tests/lauf.py --langsam 10         die 10 langsamsten Tests zeigen
  tests/lauf.py --json               Ergebnis als JSON (Module, Zahlen, langsamste Tests)

Jedes Modul läuft in einem eigenen Prozess (`unittest discover -p <modul>`), so stören sich Module nicht über
globalen Zustand. Die Laufzeiten des letzten Laufs liegen in ~/.cache/dotfiles-tests/dauer.json; lange Module
starten zuerst, damit der Lauf nicht auf einen Nachzügler wartet.

Exit-Code: 0 = alle grün, 1 = mindestens ein Modul fehlgeschlagen, 2 = falscher Aufruf.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "dotfiles-tests"
DAUER = CACHE / "dauer.json"

RAN = re.compile(r"^Ran (\d+) tests? in", re.M)
SUMMARY = re.compile(r"^(OK|FAILED|NO TESTS RAN)(?: \((.*)\))?\s*$", re.M)
DURATIONS = re.compile(r"\nSlowest test durations\n-+\n.*?(?=\n-{20,}\nRan )", re.S)
SLOW = re.compile(r"^(\d+\.\d+)s\s+(\S+) \(([^)]*)\)", re.M)


def module_files(muster: list[str]) -> list[str]:
    files = sorted(p.name for p in TESTS.glob("test_*.py"))
    if muster:
        files = [f for f in files if any(m in f for m in muster)]
    return files


def parse(out: str, rc: int) -> dict:
    """Ausgabe von `unittest discover --durations 0` auswerten."""
    ran = RAN.findall(out)
    res = {"tests": int(ran[-1]) if ran else 0, "failures": 0, "errors": 0, "skipped": 0,
           "expected_failures": 0, "unexpected_successes": 0}
    m = SUMMARY.findall(out)
    if m:
        for part in (m[-1][1] or "").split(","):
            if "=" in part:
                k, v = part.strip().split("=", 1)
                if k in res:
                    res[k] = int(v)
    res["ok"] = rc == 0 or (rc == 5 and res["tests"] == 0)   # 5: Modul ohne Tests (Python ≥ 3.12)
    res["langsam"] = [{"s": float(s), "test": tid} for s, _name, tid in SLOW.findall(out)]
    return res


def run_module(f: str, env: dict) -> dict:
    t0 = time.monotonic()
    p = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", f, "--durations", "0"],
                       cwd=ROOT, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    out = p.stdout + p.stderr
    res = parse(out, p.returncode)
    res.update(modul=f, rc=p.returncode, s=round(time.monotonic() - t0, 2), ausgabe=DURATIONS.sub("", out))
    return res


def load_dauer() -> dict[str, float]:
    try:
        return {k: float(v) for k, v in json.loads(DAUER.read_text()).items()}
    except (OSError, ValueError, AttributeError):
        return {}


def save_dauer(results: list[dict]) -> None:
    d = load_dauer()
    d.update({r["modul"]: r["s"] for r in results})
    try:
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = DAUER.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=1, sort_keys=True))
        tmp.replace(DAUER)
    except OSError:
        pass


def fmt(s: float) -> str:
    return f"{int(s // 60)}m{s % 60:04.1f}s" if s >= 60 else f"{s:.1f}s"


def run(files: list[str], jobs: int, report=None) -> list[dict]:
    dauer = load_dauer()
    order = sorted(files, key=lambda f: -dauer.get(f, 1e6))      # Unbekannte zuerst, dann die langsamsten
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    results = []
    with cf.ThreadPoolExecutor(max_workers=jobs) as ex:
        futs = [ex.submit(run_module, f, env) for f in order]
        for fut in cf.as_completed(futs):
            r = fut.result()
            results.append(r)
            if report:
                report(r)
    save_dauer(results)
    return sorted(results, key=lambda r: r["modul"])


def summary(results: list[dict], wall: float, jobs: int) -> dict:
    tot = {k: sum(r[k] for r in results) for k in ("tests", "failures", "errors", "skipped")}
    slow = sorted((t | {"modul": r["modul"]} for r in results for t in r["langsam"]), key=lambda t: -t["s"])
    return {"ok": all(r["ok"] for r in results), **tot, "module": len(results), "s": round(wall, 2), "jobs": jobs,
            "fehlgeschlagen": [r["modul"] for r in results if not r["ok"]], "langsam": slow}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tests/lauf.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("muster", nargs="*", help="nur Module, deren Dateiname das Muster enthält")
    ap.add_argument("-j", "--jobs", type=int, default=os.cpu_count() or 2, help="parallele Module")
    ap.add_argument("--langsam", type=int, default=0, metavar="N", help="die N langsamsten Tests zeigen")
    ap.add_argument("--json", action="store_true", help="Ergebnis als JSON")
    a = ap.parse_args(argv)
    files = module_files(a.muster)
    if not files:
        print(f"keine Test-Module passen zu {' '.join(a.muster)}", file=sys.stderr)
        return 2
    jobs = max(1, min(a.jobs, len(files)))

    def report(r: dict) -> None:
        if not r["ok"] and not a.json:
            print(f"\n✗ {r['modul']} (Exit {r['rc']}, {fmt(r['s'])})\n{r['ausgabe'].rstrip()}\n", flush=True)

    t0 = time.monotonic()
    results = run(files, jobs, report)
    s = summary(results, time.monotonic() - t0, jobs)
    if a.json:
        print(json.dumps(s | {"module_einzeln": [{k: v for k, v in r.items() if k not in ("ausgabe", "langsam")}
                                                 for r in results]}, ensure_ascii=False, indent=1))
        return 0 if s["ok"] else 1
    if a.langsam:
        print("Langsamste Tests:")
        for t in s["langsam"][:a.langsam]:
            print(f"  {t['s']:7.2f}s  {t['modul'][:-3]}: {t['test']}")
    skipped = f", {s['skipped']} übersprungen" if s["skipped"] else ""
    if s["ok"]:
        print(f"{s['tests']} Tests in {s['module']} Modulen{skipped}, {fmt(s['s'])} mit -j{jobs}")
        return 0
    print(f"{len(s['fehlgeschlagen'])} von {s['module']} Modulen fehlgeschlagen: {' '.join(s['fehlgeschlagen'])} "
          f"({s['tests']} Tests, {s['failures']} Fehlschläge, {s['errors']} Fehler{skipped}, {fmt(s['s'])})")
    return 1


if __name__ == "__main__":
    sys.exit(main())
