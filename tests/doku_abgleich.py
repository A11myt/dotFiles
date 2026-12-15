#!/usr/bin/env python3
"""Doku-Abgleich: Stimmen die Aufrufe eigener Befehle überall im Repo mit deren --help überein?

Gesucht wird, wo Menschen und Programme Befehle aus bin/.local/bin aufrufen oder beschreiben:
  Markdown (README, docs/, URLAUB.md, TODO-Jason.md): `Code` und ```Blöcke```
  docs/abnahme.toml: befehl = …
  systemd-Units: Exec…=
  Hyprland-Lua, Quickshell-QML/-Skripte, eigene Python-/Bash-Skripte: Zeichenketten bzw. Befehlslisten ["befehl", "--option"]
Geprüft wird jede --lange-Option (muss in der Hilfe des Befehls vorkommen) und – wo sicher ein Aufruf gemeint ist
(Code in Markdown, befehl =, Exec=, Befehlslisten, Befehle in Bash) – das erste Wort danach: Es muss ein Unterbefehl
oder fester Wert aus der Hilfe sein, sofern der Befehl dort keine freien Argumente nimmt; ebenso das zweite Wort
hinter Unterbefehlen mit fester Auswahl (zugaenge erneuern ssh). In Meldungstexten
(„fernmeldung antwortet nicht“) zählen nur die Optionen.
docs/WERKZEUGE.md ist aus den Hilfetexten erzeugt und wird nicht geprüft.

Außerdem: relative Links in allen Markdown-Dateien (Datei und ggf. Überschrift müssen existieren).

  python3 tests/doku_abgleich.py      Abweichungen als datei:zeile: … (Exit 1, wenn es welche gibt)
"""
import importlib.machinery
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "bin/.local/bin"


def _werkzeuge():
    sys.dont_write_bytecode = True   # kein __pycache__ in bin/.local/bin (würde nach ~/.local/bin verlinkt)
    loader = importlib.machinery.SourceFileLoader("werkzeuge", str(BIN / "werkzeuge"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("werkzeuge", loader))
    loader.exec_module(mod)
    return mod


W = _werkzeuge()

WORT = r"(?:--?[A-Za-z][\w-]*(?:=\S+)?|[a-z0-9][a-z0-9_,:.-]*|<[^>\n]*>|\[[^\]\n]*\])"


class Vertrag:
    """Was ein Befehl laut Hilfe annimmt."""

    def __init__(self, name: str, text: str):
        self.name = name
        a = W.aufrufe(name, text)
        self.optionen = {o for x in a for o in x["optionen"]} | {"--help"}
        self.erste = {x["pfad"][0] for x in a if x["pfad"]}
        frei = False
        for x in a:
            if not x["pfad"]:
                for w in x["werte"][:1]:
                    if W.auswahl(w):
                        self.erste |= set(W.auswahl(w))
                    else:
                        frei = True
        # nimmt der Befehl ganz vorne freie Argumente (Bild, Datei, Befehl …), ist das erste Wort beliebig
        self.frei = frei or not self.erste
        # Werte nach Optionen (--nur sicherheit) nicht als Unterbefehl lesen
        self.mit_wert = {o for x in a for o, v in x["optionen"].items() if v}
        # zweite Ebene (zugaenge erneuern ssh, sysupdate pacnew --liste): nur Unterbefehle mit fester Auswahl dahinter;
        # nimmt ein Unterbefehl dort freie Werte (backup restore <pfad>), ist das zweite Wort beliebig
        zweite: dict[str, set[str]] = {}
        frei2: set[str] = set()
        for x in a:
            p = x["pfad"]
            if len(p) > 1:
                zweite.setdefault(p[0], set()).add(p[1])
            elif len(p) == 1:
                for w in x["werte"][:1]:
                    # <id|notfallkarte>: Platzhalter mit Beispielwort → frei; ok|fehler|offen: feste Auswahl
                    if W.auswahl(w) and not w.startswith("<"):
                        zweite.setdefault(p[0], set()).update(W.auswahl(w))
                    else:
                        frei2.add(p[0])
        self.zweite = {k: v for k, v in zweite.items() if k not in frei2}

    def pruefe(self, woerter: list[str], erstes_wort: bool = True) -> list[str]:
        fehler = []
        erstes = zweites = None
        ueberspringen = False
        for w in woerter:
            if ueberspringen:
                ueberspringen = False
                continue
            if w.startswith("--"):
                opt = w.split("=", 1)[0]
                if opt not in self.optionen:
                    fehler.append(f"{self.name} kennt {opt} nicht")
                ueberspringen = opt in self.mit_wert and "=" not in w
                continue
            if w.startswith("-") or w.startswith(("<", "[")):
                continue
            if erstes is None:
                erstes = w
                if erstes_wort and not self.frei and w not in self.erste:
                    fehler.append(f"{self.name} hat keinen Unterbefehl „{w}“")
            elif zweites is None:
                zweites = w
                if erstes_wort and erstes in self.zweite and w not in self.zweite[erstes]:
                    fehler.append(f"{self.name} {erstes} kennt „{w}“ nicht")
        return fehler


def vertraege() -> dict[str, Vertrag]:
    return {n: Vertrag(n, W.hilfe(n, None)) for n in W.befehle()}


def muster(namen) -> re.Pattern:
    alt = "|".join(re.escape(n) for n in sorted(namen, key=len, reverse=True))
    # kein Teil eines Pfads, Unit-Namens oder Worts (backup.timer, ~/.config/backup/, notify-failure@)
    return re.compile(rf"(?<![\w/.@$-])({alt})(?![\w.@/-])((?:[ \t]+{WORT})*)")


# Modus je Fundstelle: "voll" = Optionen + erstes Wort, "optionen" = nur Optionen (Meldungstexte),
# "anfang" = wie voll, aber nur ein Befehl ganz am Anfang des Stücks (Befehlsposition in Bash)

PFAD = re.compile(r"[%~$\w{}/.-]*/\.local/bin/")   # ~/.local/bin/dotdoctor, %h/.local/bin/backup → dotdoctor, backup


def stellen_markdown(text: str):
    """Inline-Code und Codeblöcke."""
    im_block = False
    for nr, zeile in enumerate(text.splitlines(), 1):
        if zeile.lstrip().startswith("```"):
            im_block = not im_block
            continue
        if im_block:
            yield nr, zeile.split(" #", 1)[0], "voll"
        else:
            for m in re.finditer(r"`([^`]+)`", zeile):
                yield nr, m.group(1), "voll"


def stellen_zeichenketten(text: str):
    for nr, zeile in enumerate(text.splitlines(), 1):
        for m in re.finditer(r'"([^"\n]*)"|\'([^\'\n]*)\'', zeile):
            yield nr, m.group(1) if m.group(1) is not None else m.group(2), "optionen"
        # Befehlslisten ["befehl", "--option", …] → als ein Aufruf
        for m in re.finditer(r'\[\s*"([a-z][\w.-]*)"((?:\s*,\s*"[^"\n]*")+)', zeile):
            yield nr, " ".join([m.group(1), *re.findall(r'"([^"\n]*)"', m.group(2))]), "anfang"


def stellen_units(text: str):
    for nr, zeile in enumerate(text.splitlines(), 1):
        if re.match(r"\s*Exec\w*=", zeile):
            yield nr, zeile.split("=", 1)[1].lstrip("-@+!:"), "anfang"


def stellen_toml(text: str):
    for nr, zeile in enumerate(text.splitlines(), 1):
        m = re.match(r"\s*befehl\s*=\s*['\"]*(.*)$", zeile)
        if m:
            for teil in re.split(r"[;&|]+|\$\(", m.group(1)):
                yield nr, teil.strip(), "anfang"


SH_SCHLUESSEL = re.compile(r"^(?:(?:then|do|else|exec|sudo|command|time|!|if|while|until|[A-Za-z_]\w*=\S*)\s+)*")


def stellen_bash(text: str):
    """Nur Befehle an Befehlsposition (Zeilenanfang, nach ; | && ( $( ), keine Kommentare."""
    for nr, zeile in enumerate(text.splitlines(), 1):
        if zeile.lstrip().startswith("#"):
            continue
        code = re.split(r"\s#", zeile, maxsplit=1)[0]
        for teil in re.split(r"[;&|(]+|\$\(", code):
            yield nr, SH_SCHLUESSEL.sub("", teil.strip().strip("\"'")), "anfang"


def dateien() -> list[tuple[Path, object]]:
    git = subprocess.run(["git", "-C", str(ROOT), "ls-files"], capture_output=True, text=True, check=True)
    out = []
    for rel in git.stdout.split():
        p = ROOT / rel
        if rel == "docs/WERKZEUGE.md" or rel.startswith(("tests/", "matugen/.config/matugen/templates/")):
            continue
        if rel.endswith(".md"):
            out.append((p, stellen_markdown))
        elif rel == "docs/abnahme.toml":
            out.append((p, stellen_toml))
        elif rel.endswith((".service", ".timer")):
            out.append((p, stellen_units))
        elif rel.endswith((".lua", ".qml", ".py")) and not rel.startswith("nvim/"):
            out.append((p, stellen_zeichenketten))
        elif rel.startswith("bin/.local/bin/") or rel.endswith(".sh") or rel in ("install.sh", "bootstrap.sh"):
            try:
                erste = p.read_text(encoding="utf-8").split("\n", 1)[0]
            except (UnicodeDecodeError, OSError):
                continue
            if "python" in erste:
                out.append((p, stellen_zeichenketten))
            elif "sh" in erste:
                out.append((p, stellen_bash))
    return out


def abweichungen(vertr: dict[str, Vertrag] | None = None) -> list[str]:
    vertr = vertr or vertraege()
    m = muster(vertr)
    gefunden = []
    for pfad, stellen in dateien():
        try:
            text = pfad.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for nr, stueck, modus in stellen(text):
            stueck = PFAD.sub("", stueck)
            treffer_liste = [m.match(stueck)] if modus == "anfang" else m.finditer(stueck)
            for treffer in filter(None, treffer_liste):
                woerter = []
                for w in treffer.group(2).split():
                    # Satzzeichen beendet den Aufruf („backup anbinden, dann …“)
                    woerter.append(w.rstrip(",:;.)"))
                    if w != woerter[-1]:
                        break
                for f in vertr[treffer.group(1)].pruefe(woerter, modus != "optionen"):
                    gefunden.append(f"{pfad.relative_to(ROOT)}:{nr}: {f}  ({treffer.group(0).strip()})")
    return sorted(set(gefunden))


def anker_von(md: Path) -> set[str]:
    """GitHub-Anker der Überschriften einer Markdown-Datei."""
    out = set()
    for z in md.read_text(encoding="utf-8").splitlines():
        if z.startswith("#"):
            t = z.lstrip("#").strip().lower()
            out.add(re.sub(r"[^\w\- ]", "", t).replace(" ", "-"))
    return out


def kaputte_links() -> list[str]:
    """Relative Links in Markdown-Dateien: Ziel muss existieren, bei .md#anker auch die Überschrift."""
    git = subprocess.run(["git", "-C", str(ROOT), "ls-files", "*.md"], capture_output=True, text=True, check=True)
    fehler = []
    for rel in git.stdout.split():
        md = ROOT / rel
        for nr, zeile in enumerate(md.read_text(encoding="utf-8").splitlines(), 1):
            for ziel in re.findall(r"\]\(([^)\s]+)\)", zeile):
                if re.match(r"[a-z]+:", ziel):
                    continue
                pfad, _, anker = ziel.partition("#")
                datei = (md.parent / pfad).resolve() if pfad else md
                if not datei.exists():
                    fehler.append(f"{rel}:{nr}: Link-Ziel fehlt: {ziel}")
                elif anker and datei.suffix == ".md" and anker not in anker_von(datei):
                    fehler.append(f"{rel}:{nr}: Überschrift fehlt: {ziel}")
    return fehler


def main(argv: list[str]) -> int:
    if argv[:1] in (["-h"], ["--help"]):
        print(__doc__.strip())
        return 0
    liste = abweichungen() + kaputte_links()
    for z in liste:
        print(z)
    print(f"{len(liste)} Abweichung(en) zwischen Doku/Aufrufen und --help" if liste else
          "Alle Aufrufe eigener Befehle passen zu deren --help")
    return 1 if liste else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
