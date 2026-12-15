#!/usr/bin/env bash
# Prüfung des ganzen Repos – vor jedem Commit/PR ausführen:  ./check.sh   (Aufrufe: ./check.sh --help)
# Fehlende optionale Werkzeuge (shellcheck, luacheck, pyflakes, stow, python-dateutil) werden übersprungen, nicht als Fehler gewertet.
set -uo pipefail
cd "$(dirname "$(realpath "$0")")"

# Bereiche in Ausgabe-Reihenfolge; die schweren laufen gleichzeitig im Hintergrund, die leichten davor sichtbar
BEREICHE=(shell python lua daten handbuch qml stow system pfade hook unit pruefstand bilder neovim arch)
SCHWER=" unit pruefstand bilder neovim arch "
declare -A INFO=(
    [shell]="Shell-Syntax und shellcheck"
    [python]="Python-Syntax und pyflakes"
    [lua]="luacheck (Hyprland-Lua, Neovim)"
    [daten]="JSON/TOML gültig"
    [handbuch]="docs/WERKZEUGE.md passt zu den --help-Texten"
    [qml]="qmllint mit den echten Quickshell-Typen"
    [stow]="STOW_PKGS passt zu den Paketordnern, stow --simulate"
    [system]="system/MANIFEST und system/UNITS"
    [pfade]="keine festen /home/<user>-Pfade"
    [hook]="Selbsttest des pre-commit-Hooks"
    [unit]="Unit-Tests (tests/lauf.py: parallel, je Modul eigenes \$HOME, ohne Netz)"
    [pruefstand]="QML-Prüfstand: shell.qml mit Attrappen, alle Panels/IPC"
    [bilder]="Bild-Prüfstand: Layout und Kontrast"
    [neovim]="Neovim-Probe mit den Plugins aus lazy-lock.json"
    [arch]="Arch-Probe mit echtem pacman (nur mit --arch, Netz, ~3 min)"
)

usage() {
    cat <<'EOF'
Aufruf:
  ./check.sh                        alle Bereiche außer arch (schwere gleichzeitig)
  ./check.sh --nur unit,qml         nur diese Bereiche (Komma oder mehrfach)
  ./check.sh --ohne bilder,neovim   alle außer diesen
  ./check.sh --arch                 zusätzlich die Arch-Probe (tests/archprobe.py: Paketlisten, befehle.txt,
                                    install.sh --system, frisches $HOME, bootstrap.sh; Netz, ~3 min)
  ./check.sh --schnell              nur die leichten Bereiche (Syntax, Lint, Daten, Manifest, Hook; wenige Sekunden)
  ./check.sh --json                 Ergebnis als JSON (Bereiche mit ok, Dauer, Ausgabe); der letzte Lauf liegt immer in
                                    ~/.cache/dotfiles-check/letzter.json
  ./check.sh --nacheinander         nichts gleichzeitig (zum Vergleich, wenn parallel etwas klemmt)
  ./check.sh --liste                Bereiche mit Beschreibung
Exit-Code: 0 = alles grün, 1 = mindestens ein Bereich rot, 2 = falscher Aufruf
EOF
}

AUFRUF="$*"
nur=() ohne=() ARCH=0 PARALLEL=1 SCHNELL=0 JSON=0
while (( $# )); do
    case $1 in
        -h|--help) usage; exit 0 ;;
        --liste) for b in "${BEREICHE[@]}"; do printf '  %-11s %s\n' "$b" "${INFO[$b]}"; done; exit 0 ;;
        --arch) ARCH=1 ;;
        --nacheinander) PARALLEL=0 ;;
        --schnell) SCHNELL=1 ;;
        --json) JSON=1 ;;
        --nur|--ohne)
            [[ -n ${2:-} ]] || { echo "check.sh: $1 braucht Bereiche (./check.sh --liste)" >&2; exit 2; }
            IFS=, read -ra l <<<"$2"
            for b in "${l[@]}"; do
                [[ -n ${INFO[$b]+x} ]] || { echo "check.sh: unbekannter Bereich: $b (./check.sh --liste)" >&2; exit 2; }
            done
            if [[ $1 == --nur ]]; then nur+=("${l[@]}"); else ohne+=("${l[@]}"); fi
            shift ;;
        *) echo "check.sh: unbekannte Option: $1 (./check.sh --help)" >&2; exit 2 ;;
    esac
    shift
done

gewaehlt=()
for b in "${BEREICHE[@]}"; do
    if (( ${#nur[@]} )); then [[ " ${nur[*]} " == *" $b "* ]] || continue
    else [[ $b != arch ]] || (( ARCH )) || continue
    fi
    [[ " ${ohne[*]} " == *" $b "* ]] && continue
    (( SCHNELL )) && [[ $SCHWER == *" $b "* ]] && continue
    gewaehlt+=("$b")
done

fail=0
ok()   { printf '\033[32m✓\033[0m %s\n' "$*"; }
bad()  { printf '\033[31m✗\033[0m %s\n' "$*"; fail=1; }
skip() { printf '\033[33m–\033[0m %s (übersprungen)\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }

# Dateien des Repos: versionierte und neue, noch nicht eingecheckte (ohne .gitignore) – sonst fiele ein Fehler in einer
# neuen Datei erst nach dem Commit auf; gelöschte, noch nicht committete Dateien fallen weg
dateien() { git ls-files -co --exclude-standard "$@" | while IFS= read -r f; do [[ -e $f ]] && printf '%s\n' "$f"; done; }
# Dateien nach Shebang einsammeln
mapfile -t SH < <(dateien | tr '\n' '\0' | xargs -0 grep -lIE '^#!.*(bash|/sh)( |$)' 2>/dev/null | sort)
mapfile -t PY < <({ dateien '*.py'; dateien | tr '\n' '\0' | xargs -0 grep -lIE '^#!.*python' 2>/dev/null; } | sort -u)

# ── Shell ─────────────────────────────────────────────────────────
b_shell() {
    n=0
    for f in "${SH[@]}"; do
        if head -1 "$f" | grep -q 'bash'; then bash -n "$f" || { bad "bash -n: $f"; n=1; }
        else sh -n "$f" || { bad "sh -n: $f"; n=1; }
        fi
    done
    (( n )) || ok "Shell-Syntax (${#SH[@]} Skripte)"

    if have shellcheck; then
        if shellcheck -S warning "${SH[@]}"; then ok "shellcheck (ab Warnung)"; else bad "shellcheck"; fi
    else skip "shellcheck nicht installiert"; fi
}

# ── Python ────────────────────────────────────────────────────────
b_python() {
    if out=$(python3 - "${PY[@]}" 2>&1 <<'PYEOF'
import sys
bad = 0
for f in sys.argv[1:]:
    try:
        compile(open(f, encoding="utf-8").read(), f, "exec")
    except SyntaxError as e:
        print(f"{f}:{e.lineno}: {e.msg}"); bad = 1
sys.exit(bad)
PYEOF
    ); then ok "Python-Syntax (${#PY[@]} Dateien)"; else echo "$out"; bad "Python-Syntax"; fi

    PYFLAKES=$(command -v pyflakes || command -v pyflakes3 || true)
    if [[ -n $PYFLAKES ]]; then
        if "$PYFLAKES" "${PY[@]}"; then ok "pyflakes"; else bad "pyflakes"; fi
    else skip "pyflakes nicht installiert"; fi
}

# ── Lua ───────────────────────────────────────────────────────────
b_lua() {
    if have luacheck; then
        if luacheck -q --no-color .; then ok "luacheck (.luacheckrc)"; else bad "luacheck"; fi
    else skip "luacheck nicht installiert"; fi
}

# ── JSON / TOML (ohne Matugen/fontgen-Templates mit Platzhaltern) ─
b_daten() {
    if out=$(dateien '*.json' '*.toml' | grep -v '/templates/' | python3 -c '
import json, sys, tomllib
bad = 0
for f in sys.stdin.read().split():
    try:
        with open(f, "rb") as fh:
            (tomllib.load if f.endswith(".toml") else json.load)(fh)
    except Exception as e:
        print(f"{f}: {e}"); bad = 1
sys.exit(bad)' 2>&1); then ok "JSON/TOML gültig"; else echo "$out"; bad "JSON/TOML"; fi
}

# ── Unit-Tests (tests/, Python-Skripte der Oberfläche) ───────────
b_unit() {
    if python3 -c 'import dateutil' 2>/dev/null; then
        # tests/lauf.py: Module parallel mit eigenem $HOME und ohne Netz (Loopback geht), fehlgeschlagene mit voller
        # Ausgabe (einzeln: tests/lauf.py <muster>); --streng: Ein Modul, das ins $HOME schreibt, ist rot
        if out=$(python3 tests/lauf.py --streng --ohne-netz 2>&1); then ok "Unit-Tests: ${out##*$'\n'}"
        else echo "$out"; bad "Unit-Tests"; fi
    else skip "Unit-Tests: python-dateutil fehlt"; fi
}

# ── Handbuch: docs/WERKZEUGE.md entsteht aus den --help-Texten von bin/ (werkzeuge handbuch) ──
b_handbuch() {
    if out=$(bin/.local/bin/werkzeuge handbuch --pruefen 2>&1); then ok "docs/WERKZEUGE.md passt zu den --help-Texten"
    else echo "$out"; bad "docs/WERKZEUGE.md veraltet – neu: bin/.local/bin/werkzeuge handbuch"; fi
}

# ── Quickshell-QML (qmllint mit den echten Quickshell-Typen) ─────
b_qml() {
    out=$(python3 tests/qs_lint.py 2>&1); rc=$?
    case $rc in
        0) ok "QML: ${out##*$'\n'}" ;;
        2) skip "QML-Lint: ${out##*$'\n'}" ;;
        *) echo "$out"; bad "QML-Lint (Details: python3 tests/qs_lint.py --alle)" ;;
    esac
}

# ── Quickshell-Prüfstand: shell.qml mit Attrappen starten (PySide6) ─
b_pruefstand() {
    out=$(python3 tests/qs_sim.py --zustand belebt --klicken 2>&1); rc=$?
    case $rc in
        0) ok "QML-Prüfstand: Start, Zustand belebt, alle Panels/IPC-Funktionen ohne Laufzeitfehler" ;;
        2) skip "QML-Prüfstand: ${out##*$'\n'}" ;;
        *) grep '"t": "error"' <<<"$out"; bad "QML-Prüfstand (Details: python3 tests/qs_sim.py)" ;;
    esac
}

# ── Bild-Prüfstand: Oberfläche fotografieren, Layout und Kontrast prüfen (1920×1080, monochrome-dunkel) ─
b_bilder() {
    bilder=$(mktemp -d)
    out=$(python3 tests/qs_bilder.py "$bilder" --schnell 2>&1); rc=$?
    case $rc in
        0) ok "Bild-Prüfstand: $(grep -m1 -oE '[0-9]+ Bilder, 0 Fehler.*' <<<"$out") (alle Größen/Farbschemata: qs-check --bilder)" ;;
        2) skip "Bild-Prüfstand: $(grep -m1 -E 'nicht|fehlt' <<<"$out")" ;;
        *) grep -E '^(✗|    )' <<<"$out"; bad "Bild-Prüfstand (Bilder: python3 tests/qs_bilder.py /tmp/qs-bilder --schnell)" ;;
    esac
    rm -rf "$bilder"
}

# ── Neovim-Probe: Config wie auf einem frischen Rechner starten (Plugins aus lazy-lock.json, Netz beim 1. Lauf) ──
b_neovim() {
    out=$(python3 tests/nvim_probe.py 2>&1); rc=$?
    case $rc in
        0) ok "Neovim: ${out##*$'\n'}"; grep '⚠' <<<"$out" ;;
        2) skip "Neovim-Probe: ${out##*$'\n'}" ;;
        *) grep -E '✗|⚠' <<<"$out"; bad "Neovim-Probe (Details: python3 tests/nvim_probe.py)" ;;
    esac
}

# ── install.sh kennt alle stow-Pakete ─────────────────────────────
b_stow() {
    NOT_STOWED=" system packages hooks docs tests home-templates nacharbeiten "
    mapfile -t dirs < <(git ls-files | cut -d/ -f1 | sort -u | while read -r d; do
        [[ -d $d && $d != .* && $NOT_STOWED != *" $d "* ]] && echo "$d"; done)
    listed=$(sed -nE 's/^STOW_PKGS=\((.*)\)/\1/p' install.sh | tr ' ' '\n' | sort)
    missing=$(comm -23 <(printf '%s\n' "${dirs[@]}") <(echo "$listed"))
    extra=$(comm -13 <(printf '%s\n' "${dirs[@]}") <(echo "$listed"))
    if [[ -z $missing && -z $extra ]]; then ok "install.sh: STOW_PKGS passt zu den Paketordnern"
    else bad "install.sh: STOW_PKGS fehlt [${missing//$'\n'/ }] / unbekannt [${extra//$'\n'/ }]"; fi

    if have stow; then
        tmp_home=$(mktemp -d)
        # shellcheck disable=SC2086
        if stow --simulate --target="$tmp_home" $listed 2>/dev/null; then ok "stow --simulate in leeres \$HOME"
        else bad "stow --simulate"; fi
        rm -rf "$tmp_home"
    else skip "stow nicht installiert"; fi
}

# ── system/MANIFEST: jede Datei unter system/ genau einmal, Quellen vorhanden, Ziele absolut; system/UNITS lesbar ──
b_system() {
    if out=$(python3 - <<'PYEOF' 2>&1
import collections, re, subprocess, sys
files = set(subprocess.run(["git", "ls-files", "system"], capture_output=True, text=True).stdout.split()) - {"system/MANIFEST", "system/UNITS"}
bad, seen, dsts = 0, collections.Counter(), collections.Counter()
# wenn=<merkmal>: nur Merkmale, die hwprofil kennt
src = open("bin/.local/bin/hwprofil", encoding="utf-8").read()
WENN = {f"wenn={m}" for m in re.search(r"^MERKMALE = \(([^)]*)\)", src, re.M).group(1).replace('"', "").replace(",", " ").split()}
for n, line in enumerate(open("system/MANIFEST", encoding="utf-8"), 1):
    f = line.split()
    if not f or f[0].startswith("#"):
        continue
    if len(f) < 3 or not f[1].startswith("/") or not set(f[2].split(",")) <= {"-", "einmal", "vorlage"} | WENN:
        print(f"system/MANIFEST:{n}: erwartet 'Quelle /ziel optionen [hinweis]'"); bad = 1; continue
    seen["system/" + f[0]] += 1; dsts[f[1]] += 1
for f in sorted(files - set(seen)): print(f"nicht im Manifest: {f}"); bad = 1
for f in sorted(set(seen) - files): print(f"Manifest nennt fehlende Datei: {f}"); bad = 1
for f, c in sorted((seen + dsts).items()):
    if c > 1: print(f"doppelt im Manifest: {f}"); bad = 1
units = collections.Counter()
for n, line in enumerate(open("system/UNITS", encoding="utf-8"), 1):
    f = line.split("#", 1)[0].split()
    if not f:
        continue
    if len(f) not in (2, 3) or f[0] not in ("system", "user") or "." not in f[1] or f[2:] not in ([], ["now"]):
        print(f"system/UNITS:{n}: erwartet 'system|user unit [now]'"); bad = 1; continue
    units[tuple(f[:2])] += 1
for u, c in sorted(units.items()):
    if c > 1: print(f"doppelt in system/UNITS: {' '.join(u)}"); bad = 1
sys.exit(bad)
PYEOF
    ); then ok "system/MANIFEST passt zu system/, system/UNITS gültig"; else echo "$out"; bad "system/MANIFEST/UNITS"; fi
}

# ── Keine festen Home-Pfade (Repo soll auch unter anderem Benutzer laufen) ──
b_pfade() {
    # Formate ohne ~-Auflösung (qt5ct/qt6ct, Timeshift-JSON) nutzen @HOME@, das install.sh ersetzt.
    # Ausnahme: Beispieltext im generierten p10k-Config.
    HOME_OK='^zsh/\.p10k\.zsh$'
    mapfile -t fixed < <(dateien | tr '\n' '\0' | xargs -0 grep -lIE '/home/[a-z_][a-z0-9_-]*/' 2>/dev/null \
        | grep -vE "$HOME_OK" | grep -vE '^(tests/|check\.sh$)')
    if (( ${#fixed[@]} == 0 )); then ok "keine festen /home/<user>-Pfade"
    else bad "feste /home/<user>-Pfade (~ oder \$HOME nutzen): ${fixed[*]}"; fi
}

# ── pre-commit-Hook: erkennt Secrets, lässt Harmloses durch ───────
b_hook() {
    tmp=$(mktemp -d)
    (
        set -e
        cd "$tmp"; git init -q; git config user.email t@t; git config user.name t
        hook="$OLDPWD/hooks/pre-commit"
        echo 'harmlos' > ok.txt; git add ok.txt
        "$hook" >/dev/null || { echo "Hook blockiert harmlose Datei"; exit 1; }
        # Test-Token zur Laufzeit zusammensetzen, damit check.sh selbst den Hook nicht auslöst
        printf 'token=%s%s\n' "ghp_" "$(printf 'A%.0s' {1..36})" > leak.txt; git add leak.txt
        if "$hook" >/dev/null; then echo "Hook übersieht GitHub-Token"; exit 1; fi
        git rm -q --cached leak.txt
        touch .env; git add -f .env
        if "$hook" >/dev/null; then echo "Hook übersieht .env"; exit 1; fi
    ) && ok "pre-commit-Hook (Selbsttest)" || bad "pre-commit-Hook"
    rm -rf "$tmp"
}

# ── Arch-Probe (nur mit --arch: lädt ein Arch-Rootfs, braucht Netz und User-Namespaces) ──
b_arch() {
    for t in pakete befehle system home bootstrap; do
        out=$(python3 tests/archprobe.py "$t" 2>&1); rc=$?
        case $rc in
            0) ok "Arch-Probe $t: $(grep -m1 '✓' <<<"$out" | cut -d' ' -f2-)"; grep '⚠' <<<"$out" ;;
            2) skip "Arch-Probe $t: ${out##*$'\n'}" ;;
            *) echo "$out"; bad "Arch-Probe $t (python3 tests/archprobe.py $t)" ;;
        esac
    done
}

# ── Ablauf ─────────────────────────────────────────────────────────
tmp_lauf=$(mktemp -d)
trap 'rm -rf "$tmp_lauf"' EXIT
start=$EPOCHREALTIME

# Bereich in einer Subshell: Ausgabe nach $tmp_lauf/<name>.out, Exit 1 wenn ein bad() kam, Dauer in .t
run_one() {
    local t0=$EPOCHREALTIME
    ( fail=0; "b_$1"; exit "$fail" ) >"$tmp_lauf/$1.out" 2>&1
    echo $? >"$tmp_lauf/$1.rc"
    echo "$t0 $EPOCHREALTIME" >"$tmp_lauf/$1.t"
}
show() {
    (( JSON )) || cat "$tmp_lauf/$1.out"
    [[ $(cat "$tmp_lauf/$1.rc" 2>/dev/null) == 0 ]] || fail=1
}

declare -A pid=()
if (( PARALLEL )); then
    for b in "${gewaehlt[@]}"; do
        [[ $SCHWER == *" $b "* ]] || continue
        run_one "$b" & pid[$b]=$!
    done
fi
for b in "${gewaehlt[@]}"; do
    [[ -n ${pid[$b]:-} ]] && continue
    run_one "$b"; show "$b"
done
for b in "${gewaehlt[@]}"; do
    [[ -n ${pid[$b]:-} ]] || continue
    wait "${pid[$b]}"; show "$b"
done

# Bericht: ~/.cache/dotfiles-check/letzter.json (Bereiche mit ok, Dauer, Ausgabe ohne Farben), mit --json auch hier
ende=$EPOCHREALTIME
bericht=${XDG_CACHE_HOME:-$HOME/.cache}/dotfiles-check/letzter.json
json=$(python3 - "$tmp_lauf" "$start" "$ende" "$(git rev-parse --short HEAD 2>/dev/null)" "$AUFRUF" "${gewaehlt[@]}" <<'PYEOF'
import json, re, sys, time
from pathlib import Path
tmp, start, ende, commit, aufruf, *namen = sys.argv[1:]
bereiche = {}
for n in namen:
    a, e = (Path(tmp) / f"{n}.t").read_text().split()
    out = re.sub(r"\x1b\[[0-9;]*m", "", (Path(tmp) / f"{n}.out").read_text(errors="replace"))
    bereiche[n] = {"ok": (Path(tmp) / f"{n}.rc").read_text().strip() == "0", "s": round(float(e) - float(a), 1),
                   "uebersprungen": [z[2:].removesuffix(" (übersprungen)") for z in out.splitlines() if z.startswith("– ")],
                   "ausgabe": out.rstrip()}
print(json.dumps({"format": 1, "zeit": int(time.time()), "commit": commit, "aufruf": aufruf,
                  "ok": all(b["ok"] for b in bereiche.values()), "s": round(float(ende) - float(start), 1),
                  "bereiche": bereiche}, ensure_ascii=False, indent=1))
PYEOF
)
mkdir -p "${bericht%/*}" && printf '%s\n' "$json" >"$bericht.tmp" && mv "$bericht.tmp" "$bericht"
if (( JSON )); then
    printf '%s\n' "$json"
    exit "$fail"
fi

# Dauer: gesamt und die langsamsten Bereiche (gleichzeitige überlappen, Summe > Gesamtzeit)
zeiten=$(for b in "${gewaehlt[@]}"; do
    read -r a e <"$tmp_lauf/$b.t" && awk -v b="$b" -v a="$a" -v e="$e" 'BEGIN { printf "%.0f %s\n", e - a, b }'
done | sort -rn | awk '$1 >= 5 { printf "%s%s %ss", (n++ ? ", " : ""), $2, $1 }')
gesamt=$(awk -v a="$start" -v e="$ende" 'BEGIN { s = e - a; if (s >= 60) printf "%dm%02ds", s / 60, s % 60; else printf "%ds", s }')
echo
echo "${#gewaehlt[@]} Bereiche in $gesamt${zeiten:+ (langsam: $zeiten)}"
if (( fail )); then echo "Prüfung fehlgeschlagen."; exit 1; fi
echo "Alles grün."
