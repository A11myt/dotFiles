#!/usr/bin/env bash
# Statische Prüfung des ganzen Repos – vor jedem Commit/PR ausführen:  ./check.sh
# Fehlende optionale Werkzeuge (shellcheck, luacheck, pyflakes, stow, python-dateutil) werden übersprungen, nicht als Fehler gewertet.
set -uo pipefail
cd "$(dirname "$(realpath "$0")")"

fail=0
ok()   { printf '\033[32m✓\033[0m %s\n' "$*"; }
bad()  { printf '\033[31m✗\033[0m %s\n' "$*"; fail=1; }
skip() { printf '\033[33m–\033[0m %s (übersprungen)\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }

# Dateien nach Shebang einsammeln (nur versionierte Dateien)
mapfile -t SH < <(git ls-files -z | xargs -0 grep -lIE '^#!.*(bash|/sh)( |$)' 2>/dev/null | sort)
mapfile -t PY < <({ git ls-files '*.py'; git ls-files -z | xargs -0 grep -lIE '^#!.*python' 2>/dev/null; } | sort -u)

# ── Shell ─────────────────────────────────────────────────────────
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

# ── Python ────────────────────────────────────────────────────────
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

# ── Lua ───────────────────────────────────────────────────────────
if have luacheck; then
    if luacheck -q --no-color .; then ok "luacheck (.luacheckrc)"; else bad "luacheck"; fi
else skip "luacheck nicht installiert"; fi

# ── JSON / TOML (ohne Matugen/fontgen-Templates mit Platzhaltern) ─
if out=$(git ls-files '*.json' '*.toml' | grep -v '/templates/' | python3 -c '
import json, sys, tomllib
bad = 0
for f in sys.stdin.read().split():
    try:
        with open(f, "rb") as fh:
            (tomllib.load if f.endswith(".toml") else json.load)(fh)
    except Exception as e:
        print(f"{f}: {e}"); bad = 1
sys.exit(bad)' 2>&1); then ok "JSON/TOML gültig"; else echo "$out"; bad "JSON/TOML"; fi

# ── Unit-Tests (tests/, Python-Skripte der Oberfläche) ───────────
if python3 -c 'import dateutil' 2>/dev/null; then
    if out=$(python3 -m unittest discover -s tests 2>&1); then ok "Unit-Tests ($(grep -oE '^Ran [0-9]+' <<<"$out" | cut -d' ' -f2) Tests)"
    else echo "$out"; bad "Unit-Tests"; fi
else skip "Unit-Tests: python-dateutil fehlt"; fi

# ── install.sh kennt alle stow-Pakete ─────────────────────────────
NOT_STOWED=" system packages hooks docs tests "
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

# ── Keine festen Home-Pfade (Repo soll auch unter anderem Benutzer laufen) ──
# Ausnahmen: Formate ohne ~-Auflösung (qt5ct/qt6ct, Timeshift-JSON) – dotdoctor prüft qt*ct zur Laufzeit –
# und Beispieltext im generierten p10k-Config.
HOME_OK='^(qt/\.config/qt[56]ct/qt[56]ct\.conf|system/timeshift/timeshift\.json|zsh/\.p10k\.zsh)$'
mapfile -t fixed < <(git ls-files -z | xargs -0 grep -lIE '/home/[a-z_][a-z0-9_-]*/' 2>/dev/null \
    | grep -vE "$HOME_OK" | grep -vE '^(tests/|check\.sh$)')
if (( ${#fixed[@]} == 0 )); then ok "keine festen /home/<user>-Pfade"
else bad "feste /home/<user>-Pfade (~ oder \$HOME nutzen): ${fixed[*]}"; fi

# ── pre-commit-Hook: erkennt Secrets, lässt Harmloses durch ───────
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

echo
if (( fail )); then echo "Prüfung fehlgeschlagen."; exit 1; fi
echo "Alles grün."
