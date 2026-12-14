"""Stand der Datenquellen der Oberfläche (Wetter, Nachrichten, Mail, Twitch, Kalender, Wallhaven).

Jedes Skript, das etwas aus dem Netz holt, meldet nach einem echten Abruf (nicht bei einem Treffer im eigenen Cache)
seinen Stand in eine kleine JSON-Datei. `quellen` (bin/.local/bin) und dotdoctor lesen sie und sagen, warum ein
Widget leer ist oder seit wann es alte Daten zeigt.

  Datei:  ${XDG_STATE_HOME:-~/.local/state}/quickshell/quellen/<name>.json
  Felder: quelle, stand ("ok" | "teilweise" | "fehler"), zeit (Unix-Zeit des Abrufs),
          letzter_erfolg (Unix-Zeit des letzten Abrufs mit Stand ok/teilweise, sonst null), meldung, aus_cache

Aus Python:  sys.path.append(str(Path(__file__).resolve().parent)); import quelle; quelle.setze("wetter", "ok")
             (die Skripte laufen mit `python3 -I`, das den Skript-Ordner nicht in sys.path legt)
Aus Bash:    python3 -I "$(dirname "$0")/quelle.py" setze <name> <stand> [meldung] [--aus-cache]

Fehler beim Schreiben werden verschluckt: Der Stand ist Beiwerk, das Widget soll deswegen nie leer bleiben.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

STAENDE = ("ok", "teilweise", "fehler")


def ordner() -> Path:
    if os.environ.get("QS_QUELLEN_DIR"):          # nur für Tests (tests/_env.py)
        return Path(os.environ["QS_QUELLEN_DIR"])
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local/state")
    return Path(base) / "quickshell/quellen"


def lies(name: str) -> dict | None:
    try:
        d = json.loads((ordner() / f"{name}.json").read_text())
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def setze(name: str, stand: str, meldung: str = "", aus_cache: bool = False, jetzt: float | None = None) -> dict:
    if not re.fullmatch(r"[a-z0-9-]+", name) or stand not in STAENDE:
        raise ValueError(f"ungültig: {name!r} {stand!r}")
    jetzt = int(time.time() if jetzt is None else jetzt)
    alt = lies(name) or {}
    d = {"quelle": name, "stand": stand, "zeit": jetzt,
         "letzter_erfolg": jetzt if stand != "fehler" else alt.get("letzter_erfolg"),
         "meldung": " ".join(str(meldung).split())[:300], "aus_cache": bool(aus_cache)}
    try:
        o = ordner()
        o.mkdir(parents=True, exist_ok=True)
        tmp = o / f".{name}.json.tmp"
        tmp.write_text(json.dumps(d, ensure_ascii=False) + "\n")
        tmp.replace(o / f"{name}.json")
    except OSError:
        pass
    return d


def aus_fehlern(teile: list[tuple[str, str | None]]) -> tuple[str, str]:
    """Stand aus Teil-Ergebnissen [(teil, fehler oder None)]: alle gut → ok, alle kaputt → fehler, sonst teilweise."""
    kaputt = [f"{t}: {f}" for t, f in teile if f]
    if not kaputt:
        return "ok", ""
    stand = "fehler" if len(kaputt) == len(teile) else "teilweise"
    return stand, f"{len(kaputt)} von {len(teile)} gestört – " + "; ".join(kaputt)


def main(argv: list[str]) -> int:
    args = [a for a in argv if a != "--aus-cache"]
    if len(args) < 3 or args[0] != "setze" or args[2] not in STAENDE:
        print("Aufruf: quelle.py setze <name> ok|teilweise|fehler [meldung] [--aus-cache]", file=sys.stderr)
        return 2
    try:
        setze(args[1], args[2], " ".join(args[3:]), "--aus-cache" in argv)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
