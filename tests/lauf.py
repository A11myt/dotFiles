#!/usr/bin/env python3
"""Unit-Tests parallel je Modul ausführen – wie `python3 -m unittest discover -s tests`, aber schneller, mit Zeiten
und abgeschottet (eigenes $HOME, auf Wunsch ohne Netz).

Aufruf (aus dem Repo oder von überall):
  tests/lauf.py                      alle Module in tests/test_*.py, parallel (Standard: so viele wie Kerne)
  tests/lauf.py dotdoctor backup     nur Module, deren Name eines der Muster enthält
  tests/lauf.py -j 1                 nacheinander (zum Vergleich, wenn parallel etwas klemmt)
  tests/lauf.py --langsam 10         die 10 langsamsten Tests zeigen
  tests/lauf.py --json               Ergebnis als JSON (Module, Zahlen, langsamste Tests)
  tests/lauf.py --wiederholen 5      Flacker-Jagd: jedes Modul 5× (gleichzeitig, also unter Last) und je Test melden,
                                     ob er immer rot ist oder nur manchmal (flackert)

Jedes Modul läuft in einem eigenen Prozess (`unittest discover -p <modul>`), so stören sich Module nicht über
globalen Zustand. Jedes Modul bekommt ein eigenes, leeres $HOME (Caches bleiben die echten, damit nichts neu geladen
wird): Tests dürfen das echte Home nie anfassen. Was danach in diesem Home liegt, hätte das echte getroffen und wird
als ⚠ gemeldet (mit --streng als Fehler); --echtes-home schaltet das ab. Mit --ohne-netz läuft jedes Modul in
einem eigenen Netz-Namespace ohne Verbindung nach außen (unshare, ohne root): Tests, die heimlich Netz brauchen,
werden rot statt bei Netzausfall zu flackern. Die Laufzeiten des letzten Laufs liegen in
~/.cache/dotfiles-tests/dauer.json; lange Module starten zuerst, damit der Lauf nicht auf einen Nachzügler wartet.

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
import shutil
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
REAL_CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
CACHE = REAL_CACHE / "dotfiles-tests"
DAUER = CACHE / "dauer.json"

RAN = re.compile(r"^Ran (\d+) tests? in", re.M)
SUMMARY = re.compile(r"^(OK|FAILED|NO TESTS RAN)(?: \((.*)\))?\s*$", re.M)
DURATIONS = re.compile(r"\nSlowest test durations\n-+\n.*?(?=\n-{20,}\nRan )", re.S)
FAILED_TEST = re.compile(r"^(?:FAIL|ERROR): \S+ \(([^)]*)\)", re.M)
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
    res["rot"] = sorted(set(FAILED_TEST.findall(out)))
    if not res["ok"] and not res["rot"]:
        res["rot"] = ["(Modul lässt sich nicht laden oder bricht ab)"]
    res["langsam"] = [{"s": float(s), "test": tid} for s, _name, tid in SLOW.findall(out)]
    return res


def isoliert(env: dict, home: Path) -> dict:
    """Umgebung mit eigenem $HOME; XDG-Ordner folgen ihm, Caches (Downloads der Prüfstände) bleiben echt."""
    env = dict(env, HOME=str(home), XDG_CACHE_HOME=str(REAL_CACHE))
    for k in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME", "ZDOTDIR", "GNUPGHOME"):
        env.pop(k, None)
    env.setdefault("ARCHPROBE_CACHE", str(REAL_CACHE / "dotfiles-archprobe"))
    env.setdefault("NVIM_PROBE_CACHE", str(REAL_CACHE / "dotfiles-nvimprobe"))
    # git ohne ~/.gitconfig: Tests, die committen, brauchen trotzdem eine Identität
    for k, v in (("GIT_AUTHOR_NAME", "test"), ("GIT_AUTHOR_EMAIL", "test@example.invalid"),
                 ("GIT_COMMITTER_NAME", "test"), ("GIT_COMMITTER_EMAIL", "test@example.invalid")):
        env.setdefault(k, v)
    return env


def home_spuren(home: Path, grenze: int = 8) -> list[str]:
    """Dateien/Links, die ein Modul im eigenen $HOME hinterlassen hat (leere Ordner zählen nicht)."""
    out = []
    for p in sorted(home.rglob("*")):
        if p.is_symlink() or p.is_file():
            out.append("~/" + str(p.relative_to(home)))
            if len(out) >= grenze:
                out.append("…")
                break
    return out


# Eigener Netz-Namespace mit Loopback (lokale Testserver gehen), aber ohne Verbindung nach außen. Loopback
# einschalten darf nur root im Namespace – danach ein innerer User-Namespace, damit die Tests mit der eigenen UID
# laufen (Tests mit „nur als root“ sollen sich nicht anders verhalten).
OHNE_NETZ = ["unshare", "--net", "--map-root-user", "sh", "-c",
             'u=$1 g=$2; shift 2; ip link set lo up && exec unshare --user --map-user="$u" --map-group="$g" -- "$@"',
             "sh", str(os.getuid()), str(os.getgid())]


def netz_abschaltbar() -> bool:
    try:
        return subprocess.run([*OHNE_NETZ, "true"], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def run_module(f: str, env: dict, isolieren: bool = True, vorne: list[str] | None = None) -> dict:
    t0 = time.monotonic()
    home = Path(tempfile.mkdtemp(prefix=f"dotfiles-test-home-{f[5:-3]}-")) if isolieren else None
    if home:
        env = isoliert(env, home)
    cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", f, "--durations", "0"]
    p = subprocess.run([*(vorne or []), *cmd], cwd=ROOT, env=env, capture_output=True, text=True,
                       stdin=subprocess.DEVNULL)
    out = p.stdout + p.stderr
    res = parse(out, p.returncode)
    res.update(modul=f, rc=p.returncode, s=round(time.monotonic() - t0, 2), ausgabe=DURATIONS.sub("", out),
               home=home_spuren(home) if home else [])
    if home:
        shutil.rmtree(home, ignore_errors=True)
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


def run(files: list[str], jobs: int, report=None, isolieren: bool = True, vorne: list[str] | None = None) -> list[dict]:
    dauer = load_dauer()
    order = sorted(files, key=lambda f: -dauer.get(f, 1e6))      # Unbekannte zuerst, dann die langsamsten
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    results = []
    with cf.ThreadPoolExecutor(max_workers=jobs) as ex:
        futs = [ex.submit(run_module, f, env, isolieren, vorne) for f in order]
        for fut in cf.as_completed(futs):
            r = fut.result()
            results.append(r)
            if report:
                report(r)
    save_dauer(results)      # bei Wiederholungen gewinnt der zuletzt fertige Lauf – reicht für die Reihenfolge
    return sorted(results, key=lambda r: r["modul"])


def summary(results: list[dict], wall: float, jobs: int) -> dict:
    tot = {k: sum(r[k] for r in results) for k in ("tests", "failures", "errors", "skipped")}
    slow = sorted((t | {"modul": r["modul"]} for r in results for t in r["langsam"]), key=lambda t: -t["s"])
    spuren = {r["modul"]: r["home"] for r in results if r.get("home")}
    return {"ok": all(r["ok"] for r in results), **tot, "home": spuren, "module": len(results), "s": round(wall, 2),
            "jobs": jobs,
            "fehlgeschlagen": [r["modul"] for r in results if not r["ok"]], "langsam": slow}


def flackern(results: list[dict], n: int) -> dict[str, dict]:
    """Je Modul und Test zählen, in wie vielen der n Läufe er rot war: n → immer rot, weniger → flackert."""
    out: dict[str, dict] = {}
    for r in results:
        for t in r["rot"]:
            out.setdefault(r["modul"], {}).setdefault(t, 0)
            out[r["modul"]][t] += 1
    return {m: {t: {"rot": c, "von": n, "art": "immer rot" if c >= n else "flackert"} for t, c in ts.items()}
            for m, ts in sorted(out.items())}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tests/lauf.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("muster", nargs="*", help="nur Module, deren Dateiname das Muster enthält")
    ap.add_argument("-j", "--jobs", type=int, default=os.cpu_count() or 2, help="parallele Module")
    ap.add_argument("--langsam", type=int, default=0, metavar="N", help="die N langsamsten Tests zeigen")
    ap.add_argument("--json", action="store_true", help="Ergebnis als JSON")
    ap.add_argument("--echtes-home", action="store_true", help="Module mit dem echten $HOME laufen lassen")
    ap.add_argument("--ohne-netz", action="store_true", help="jedes Modul ohne Netz (eigener Netz-Namespace)")
    ap.add_argument("--streng", action="store_true", help="Spuren im $HOME sind ein Fehler statt ⚠")
    ap.add_argument("--wiederholen", type=int, default=1, metavar="N", help="jedes Modul N× (Flacker-Jagd)")
    a = ap.parse_args(argv)
    files = module_files(a.muster)
    if not files:
        print(f"keine Test-Module passen zu {' '.join(a.muster)}", file=sys.stderr)
        return 2
    if a.wiederholen < 1:
        ap.error("--wiederholen braucht N ≥ 1")
    files = [f for f in files for _ in range(a.wiederholen)]
    jobs = max(1, min(a.jobs, len(files)))

    def report(r: dict) -> None:
        if not r["ok"] and not a.json and a.wiederholen == 1:
            print(f"\n✗ {r['modul']} (Exit {r['rc']}, {fmt(r['s'])})\n{r['ausgabe'].rstrip()}\n", flush=True)

    t0 = time.monotonic()
    vorne = None
    if a.ohne_netz:
        if netz_abschaltbar():
            vorne = OHNE_NETZ
        elif not a.json:
            print("⚠ --ohne-netz: unshare --net geht hier nicht (User-Namespaces aus?) – Tests laufen mit Netz")
    results = run(files, jobs, report, not a.echtes_home, vorne)
    s = summary(results, time.monotonic() - t0, jobs)
    if a.streng and s["home"]:
        s["ok"] = False
        s["fehlgeschlagen"] = sorted(set(s["fehlgeschlagen"]) | set(s["home"]))
    if a.wiederholen > 1:
        return report_flackern(results, a.wiederholen, s, a.json)
    if a.json:
        print(json.dumps(s | {"module_einzeln": [{k: v for k, v in r.items() if k not in ("ausgabe", "langsam")}
                                                 for r in results]}, ensure_ascii=False, indent=1))
        return 0 if s["ok"] else 1
    if a.langsam:
        print("Langsamste Tests:")
        for t in s["langsam"][:a.langsam]:
            print(f"  {t['s']:7.2f}s  {t['modul'][:-3]}: {t['test']}")
    for m, spuren in s["home"].items():
        print(f"⚠ {m} schreibt ins $HOME (wäre ohne Isolation das echte): {', '.join(spuren)}")
    skipped = f", {s['skipped']} übersprungen" if s["skipped"] else ""
    if s["ok"]:
        print(f"{s['tests']} Tests in {s['module']} Modulen{skipped}, {fmt(s['s'])} mit -j{jobs}")
        return 0
    print(f"{len(s['fehlgeschlagen'])} von {s['module']} Modulen fehlgeschlagen: {' '.join(s['fehlgeschlagen'])} "
          f"({s['tests']} Tests, {s['failures']} Fehlschläge, {s['errors']} Fehler{skipped}, {fmt(s['s'])})")
    return 1


def report_flackern(results: list[dict], n: int, s: dict, as_json: bool) -> int:
    fl = flackern(results, n)
    if as_json:
        print(json.dumps({"ok": not fl, "wiederholungen": n, "s": s["s"], "rot": fl}, ensure_ascii=False, indent=1))
        return 0 if not fl else 1
    module = len({r["modul"] for r in results})
    if not fl:
        print(f"{module} Module je {n}× grün, nichts flackert ({fmt(s['s'])} mit -j{s['jobs']})")
        return 0
    for m, ts in fl.items():
        for t, v in sorted(ts.items()):
            zeichen = "✗" if v["art"] == "immer rot" else "≈"
            print(f"{zeichen} {m[:-3]}: {t} – {v['art']} ({v['rot']} von {n} Läufen rot)")
    beispiel = next(r for r in results if not r["ok"])
    print(f"\nAusgabe eines roten Laufs ({beispiel['modul']}):\n{beispiel['ausgabe'].rstrip()}")
    print(f"\n{sum(len(t) for t in fl.values())} Tests rot in {len(fl)} von {module} Modulen bei je {n} Läufen "
          f"({fmt(s['s'])} mit -j{s['jobs']})")
    return 1


if __name__ == "__main__":
    sys.exit(main())
