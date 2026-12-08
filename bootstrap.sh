#!/usr/bin/env bash
# Neuaufbau mit einem Befehl – auf einem frisch installierten Arch (archinstall, Profil „minimal“, Benutzer mit sudo):
#
#   curl -fsSL https://raw.githubusercontent.com/A11myt/dotFiles/main/bootstrap.sh | bash
#   # oder aus einem vorhandenen Klon:  ./bootstrap.sh
#
# Schritte: pruefen → grundpakete → repo → installieren → abschluss. Erledigte Schritte werden gemerkt
# (~/.local/state/bootstrap/erledigt); ein zweiter Aufruf macht beim ersten offenen Schritt weiter.
set -euo pipefail

SCHRITTE=(pruefen grundpakete repo installieren abschluss)
URL=${DOTFILES_URL:-https://github.com/A11myt/dotFiles.git}
STANDARD_DIR="$HOME/Workspace/Github/dotfiles"
STATE="${XDG_STATE_HOME:-$HOME/.local/state}/bootstrap"
TTY=${BOOTSTRAP_TTY:-/dev/tty}   # Rückfragen nie über stdin: bei „curl … | bash“ ist das das Skript selbst

usage() {
    cat <<'EOF'
Aufruf: bootstrap.sh [Optionen] [status]
  (ohne)          alle offenen Schritte ausführen: pruefen, grundpakete, repo, installieren, abschluss
  status          zeigen, welche Schritte erledigt sind
  --probe, -n     nichts ändern: zeigen, was passieren würde (inkl. install.sh --dry-run, falls das Repo da ist)
  --ja, -y        keine Rückfragen (Konflikte in ~ werden dann nach ~/.dotfiles-backup/ verschoben)
  --dir PFAD      Ort des Repos (Standard: der Klon, aus dem bootstrap.sh läuft, sonst ~/Workspace/Github/dotfiles)
  --ab SCHRITT    ab diesem Schritt neu ausführen, auch wenn er schon erledigt ist
  --nur-links     installieren ohne --packages/--system (nur stow, Vorlagen, Hook)
  -h, --help      diese Hilfe
Umgebung: DOTFILES_URL (Standard: das öffentliche GitHub-Repo)
EOF
}

log()  { printf '\n\033[1;34m━━ %s\033[0m\n' "$*"; }
note() { printf '   %s\n' "$*"; }
die()  { printf '\033[31mbootstrap: %s\033[0m\n' "$*" >&2; exit 1; }

erledigt() { [[ -f $STATE/erledigt ]] && grep -qx "$1 .*" "$STATE/erledigt"; }
merken() {
    (( PROBE )) && return
    mkdir -p "$STATE"
    { grep -v "^$1 " "$STATE/erledigt" 2>/dev/null || true; printf '%s %s\n' "$1" "$(date -Iseconds)"; } > "$STATE/erledigt.neu"
    mv "$STATE/erledigt.neu" "$STATE/erledigt"
}
# ab Schritt $1 (einschließlich) alles wieder als offen markieren
vergessen() {
    local s weg=0
    [[ -f $STATE/erledigt ]] || return 0
    for s in "${SCHRITTE[@]}"; do
        [[ $s == "$1" ]] && weg=1
        (( weg )) && { grep -v "^$s " "$STATE/erledigt" > "$STATE/erledigt.neu" || true; mv "$STATE/erledigt.neu" "$STATE/erledigt"; }
    done
}

# Ja/Nein-Frage; Standard Ja. Ohne Terminal nur mit --ja.
frage() {
    local a
    if (( JA )); then note "$1 → ja (--ja)"; return 0; fi
    if ! (( TTY_OFFEN )); then   # einmal öffnen: mehrere Fragen lesen nacheinander
        { exec 4<"$TTY"; } 2>/dev/null || die "keine Rückfrage möglich (kein Terminal): mit --ja aufrufen"
        TTY_OFFEN=1
    fi
    printf '   %s [J/n] ' "$1"
    read -r a <&4 || a=n
    [[ -z $a || $a == [jJyY]* ]]
}

run() {
    if (( PROBE )); then printf '   [probe] %s\n' "$*"; else "$@"; fi
}

# ── Schritte ──────────────────────────────────────────────────────
s_pruefen() {
    (( EUID != 0 )) || die "nicht als root starten – als normaler Benutzer (mit sudo-Recht)"
    command -v pacman >/dev/null || die "kein pacman gefunden – das ist kein Arch Linux"
    command -v sudo >/dev/null || die "sudo fehlt: als root 'pacman -S sudo' und den Benutzer in die Gruppe wheel"
    note "Arch, Benutzer $USER, Repo: $DIR"
    if (( PROBE )); then note "[probe] sudo -v (Passwort einmal am Anfang)"
    else sudo -v || die "sudo geht nicht – ist $USER in der Gruppe wheel?"; fi
}

s_grundpakete() {
    local fehlt=() p
    for p in git base-devel; do pacman -Q "$p" >/dev/null 2>&1 || fehlt+=("$p"); done
    if (( ${#fehlt[@]} == 0 )); then note "git und base-devel sind da"; return; fi
    note "fehlt: ${fehlt[*]}"
    run sudo pacman -S --needed --noconfirm "${fehlt[@]}"
}

s_repo() {
    if [[ -e $DIR/.git ]]; then
        if [[ -n $(git -C "$DIR" status --porcelain 2>/dev/null) ]]; then
            note "$DIR hat lokale Änderungen – nicht aktualisiert"
        elif (( PROBE )); then note "[probe] git -C $DIR pull --ff-only"
        else
            git -C "$DIR" pull --ff-only --quiet || note "⚠ git pull ging nicht (offline? anderer Stand?) – mache mit dem vorhandenen Stand weiter"
        fi
    elif [[ -e $DIR ]] && [[ -n $(ls -A "$DIR") ]]; then
        die "$DIR existiert, ist aber kein Git-Klon – woanders hin: --dir PFAD"
    else
        run mkdir -p "$(dirname "$DIR")"
        run git clone --quiet "$URL" "$DIR"
    fi
    (( PROBE )) && [[ ! -e $DIR/.git ]] && return
    [[ -x $DIR/install.sh ]] || die "$DIR/install.sh fehlt – richtiges Repo? ($URL)"
}

s_installieren() {
    local out move=()
    if [[ ! -x $DIR/install.sh ]]; then note "[probe] install.sh erst nach dem Klonen"; return; fi
    log "Probelauf: install.sh --dry-run ${INSTALL_ARGS[*]}"
    out=$("$DIR/install.sh" --dry-run "${INSTALL_ARGS[@]}" 2>&1) || { printf '%s\n' "$out"; die "Probelauf von install.sh fehlgeschlagen"; }
    printf '%s\n' "$out"
    (( PROBE )) && return
    if grep -q 'stehen den Links im Weg' <<<"$out"; then
        frage "Diese Dateien nach ~/.dotfiles-backup/<Zeit>/ verschieben?" \
            || die "abgebrochen – Dateien selbst wegräumen, dann bootstrap.sh erneut aufrufen"
        move=(--move-conflicts)
    fi
    frage "Jetzt installieren (install.sh ${INSTALL_ARGS[*]} ${move[*]})?" || die "abgebrochen – erneuter Aufruf macht hier weiter"
    log "install.sh ${INSTALL_ARGS[*]} ${move[*]}"
    "$DIR/install.sh" "${INSTALL_ARGS[@]}" "${move[@]}" || die "install.sh fehlgeschlagen – Fehler beheben, dann bootstrap.sh erneut (macht hier weiter)"
}

s_abschluss() {
    if (( PROBE )); then note "[probe] dotdoctor"; return; fi
    local doc=$DIR/bin/.local/bin/dotdoctor
    if [[ -x $doc ]]; then
        log "dotdoctor"
        "$doc" || note "(dotdoctor meldet noch Punkte – vor dem ersten Login normal)"
    fi
    log "Fertig – noch von Hand"
    note "1. Neu starten (sudo reboot) und am ReGreet-Login mit dem künftigen Login-Passwort anmelden"
    note "2. Daten zurück: docs/WIEDERHERSTELLUNG.md, Abschnitt 2 (backup anbinden, backup zurueckholen)"
    note "3. Timeshift: sudo timeshift-gtk → neue Root-Partition wählen"
    note "4. Wallpaper: SUPER+W · Kalender, Postfächer, Twitch: SUPER+I"
}

status() {
    local s
    for s in "${SCHRITTE[@]}"; do
        if erledigt "$s"; then printf '  \033[32m✓\033[0m %-12s %s\n' "$s" "$(grep "^$s " "$STATE/erledigt" | cut -d' ' -f2)"
        else printf '  \033[33m·\033[0m %-12s offen\n' "$s"; fi
    done
}

main() {
    PROBE=0 JA=0 TTY_OFFEN=0 DIR="" AB="" CMD=run INSTALL_ARGS=(--packages --system)
    while (( $# )); do
        case $1 in
            --probe|-n)  PROBE=1 ;;
            --ja|-y)     JA=1 ;;
            --dir)       DIR=${2:?--dir braucht einen Pfad}; shift ;;
            --ab)        AB=${2:?--ab braucht einen Schritt}; shift
                         [[ " ${SCHRITTE[*]} " == *" $AB "* ]] || die "unbekannter Schritt: $AB (${SCHRITTE[*]})" ;;
            --nur-links) INSTALL_ARGS=() ;;
            status)      CMD=status ;;
            -h|--help)   usage; exit 0 ;;
            *) printf 'Unbekannte Option: %s\n\n' "$1" >&2; usage >&2; exit 2 ;;
        esac
        shift
    done
    if [[ -z $DIR ]]; then
        # Läuft das Skript aus einem Klon (nicht per curl | bash)? Dann diesen Klon nehmen.
        local self=${BASH_SOURCE[0]:-}
        if [[ -f $self && -x $(dirname "$self")/install.sh && -e $(dirname "$self")/.git ]]; then
            DIR=$(cd "$(dirname "$self")" && pwd -P)
        else
            DIR=$STANDARD_DIR
        fi
    fi
    DIR=$(realpath -m -- "$DIR")

    if [[ $CMD == status ]]; then status; return; fi
    [[ -z $AB ]] || (( PROBE )) || vergessen "$AB"
    (( PROBE )) && log "Probelauf – nichts wird geändert"

    local s
    for s in "${SCHRITTE[@]}"; do
        if [[ $s != pruefen ]] && erledigt "$s" && [[ $s != "$AB" ]] && ! (( PROBE )); then
            printf '\n\033[32m✓\033[0m %s – schon erledigt\n' "$s"; continue
        fi
        log "$s"
        "s_$s"
        merken "$s"
    done
    (( PROBE )) && log "Probelauf beendet – nichts geändert." || true
}

main "$@"
