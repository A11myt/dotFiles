#!/usr/bin/env bash
# Neuaufbau mit einem Befehl – auf einem frisch installierten Arch (archinstall, Profil „minimal“, Benutzer mit sudo):
#
#   curl -fsSL https://raw.githubusercontent.com/A11myt/dotFiles/main/bootstrap.sh | bash
#   # oder aus einem vorhandenen Klon:  ./bootstrap.sh
#
# Schritte: pruefen → grundpakete → repo → installieren → daten → abschluss. Erledigte Schritte werden gemerkt
# (~/.local/state/bootstrap/erledigt); ein zweiter Aufruf macht beim ersten offenen Schritt weiter.
# „daten“ (Backup anbinden und zurückholen) braucht den Schlüsselbund, den es erst nach dem ersten grafischen Login
# gibt: Der erste Lauf endet deshalb mit „neu starten, anmelden, bootstrap.sh noch einmal“.
set -euo pipefail

SCHRITTE=(pruefen grundpakete repo installieren daten abschluss)
URL=${DOTFILES_URL:-https://github.com/A11myt/dotFiles.git}
STANDARD_DIR="$HOME/Workspace/Github/dotfiles"
STATE="${XDG_STATE_HOME:-$HOME/.local/state}/bootstrap"
TTY=${BOOTSTRAP_TTY:-/dev/tty}   # Rückfragen nie über stdin: bei „curl … | bash“ ist das das Skript selbst

usage() {
    cat <<'EOF'
Aufruf: bootstrap.sh [Optionen] [status|fertig]
  (ohne)          alle offenen Schritte ausführen: pruefen, grundpakete, repo, installieren, daten, abschluss
  status          erledigte Schritte und offene Handgriffe zeigen (Hardware/Treiber, Schlüsselbund, Daten, Konten, Wallpaper, Backup,
                  fehlende Programme aus packages/befehle.txt)
  fertig          Neuaufbau als abgeschlossen merken, auch wenn Handgriffe bewusst offen bleiben
  --probe, -n     nichts ändern: zeigen, was passieren würde (inkl. install.sh --dry-run, falls das Repo da ist)
  --ja, -y        keine Rückfragen (Konflikte in ~ werden dann nach ~/.dotfiles-backup/ verschoben)
  --dir PFAD      Ort des Repos (Standard: der Klon, aus dem bootstrap.sh läuft, sonst ~/Workspace/Github/dotfiles)
  --ab SCHRITT    ab diesem Schritt neu ausführen, auch wenn er schon erledigt ist
  --nur-links     installieren ohne --packages/--system (nur stow, Vorlagen, Hook)
  --ohne-daten    Schritt „daten“ überspringen (später: backup anbinden, backup zurueckholen)
  --ohne-nvim     Neovim-Plugins und Mason-Werkzeuge (bis ~2 GB) nicht holen (später: nvimpflege restore)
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

# Terminal einmal öffnen (Kanal 4): mehrere Fragen lesen nacheinander, auch Passwortabfragen von backup
tty_oeffnen() {
    if { exec 4<"$TTY"; } 2>/dev/null; then TTY_OFFEN=1; else exec 4</dev/null; fi
}

# Ja/Nein-Frage; Standard Ja. Ohne Terminal nur mit --ja.
frage() {
    local a
    if (( JA )); then note "$1 → ja (--ja)"; return 0; fi
    (( TTY_OFFEN )) || die "keine Rückfrage möglich (kein Terminal): mit --ja aufrufen"
    printf '   %s [J/n] ' "$1"
    read -r a <&4 || a=n
    [[ -z $a || $a == [jJyY]* ]]
}

# Texteingabe (leer erlaubt); ohne Terminal leer
eingabe() {
    local a=""
    (( TTY_OFFEN )) || { printf '\n'; return; }
    printf '   %s\n   > ' "$1" >&2
    read -r a <&4 || true
    printf '%s\n' "$a"
}

# grafisch angemeldet? Erst dann gibt es den entsperrten Schlüsselbund „login“ (pam_gnome_keyring über greetd)
in_sitzung() { [[ -n ${WAYLAND_DISPLAY:-} ]]; }

run() {
    if (( PROBE )); then printf '   [probe] %s\n' "$*"; else "$@"; fi
}

# ── Schritte ──────────────────────────────────────────────────────
s_pruefen() {
    # BOOTSTRAP_ALS_ROOT=1 nur für tests/archprobe.py (Container im User-Namespace kennt nur uid 0)
    (( EUID != 0 )) || [[ ${BOOTSTRAP_ALS_ROOT:-} == 1 ]] || die "nicht als root starten – als normaler Benutzer (mit sudo-Recht)"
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

s_daten() {
    local backup=$DIR/bin/.local/bin/backup conf=$HOME/.config/backup/config ziel secrets=()
    if (( OHNE_DATEN )); then
        note "übersprungen (--ohne-daten) – später: backup anbinden, backup zurueckholen"
        (( PROBE )) || { mkdir -p "$STATE"; date -Iseconds > "$STATE/ohne-daten"; }
        return
    fi
    if (( PROBE )); then
        note "[probe] nach dem ersten Login: backup anbinden, backup zurueckholen --probe, backup zurueckholen"; return
    fi
    if ! in_sitzung; then
        note "Das Backup braucht den Schlüsselbund – den gibt es erst nach dem ersten Login."
        note "Jetzt: sudo reboot → am Login-Bildschirm mit dem künftigen Login-Passwort anmelden → Terminal (SUPER+Return):"
        note "    $DIR/bootstrap.sh        (macht mit dem Schritt daten weiter)"
        WARTET=1; return
    fi
    if [[ ! -f $conf ]]; then
        ziel=$(eingabe "restic-Ziel des alten Backups, z. B. sftp:uXXX@uXXX.your-storagebox.de:23/restic-thinkpad,
   b2:BUCKET:thinkpad oder rclone:gdrive:restic-thinkpad (leer = ohne Daten weiter)")
        if [[ -z $ziel ]]; then note "kein Ziel – übersprungen (später: backup anbinden, backup zurueckholen)"; return; fi
        case $ziel in
            b2:*)     secrets=(B2_ACCOUNT_ID B2_ACCOUNT_KEY) ;;
            sftp:*)   compgen -G "$HOME/.ssh/id_*" >/dev/null \
                          || note "⚠ kein SSH-Schlüssel in ~/.ssh – den der Storage Box aus dem Passwortmanager dorthin legen (chmod 600)" ;;
            rclone:*) local remote=${ziel#rclone:}; remote=${remote%%:*}
                      rclone listremotes 2>/dev/null | grep -qx "$remote:" \
                          || die "rclone kennt das Remote $remote nicht: erst rclone config (eigene client_id), dann bootstrap.sh erneut" ;;
        esac
        mkdir -p "$(dirname "$conf")"
        printf '# angelegt von bootstrap.sh – Vorlage mit allen Zielen: config.example\nRESTIC_REPOSITORY="%s"\nSECRET_VARS=(%s)\n' \
            "$ziel" "${secrets[*]}" > "$conf"
        note "$conf angelegt"
    fi
    "$backup" anbinden <&4 || die "Backup anbinden fehlgeschlagen – ~/.config/backup/config prüfen, dann bootstrap.sh erneut"
    "$backup" zurueckholen --probe || die "backup zurueckholen --probe fehlgeschlagen"
    if ! frage "Diese Daten jetzt nach ~ holen (Vorhandenes bleibt)?"; then
        note "übersprungen – später: backup zurueckholen"; return
    fi
    "$backup" zurueckholen || die "backup zurueckholen fehlgeschlagen – erneut: bootstrap.sh (macht hier weiter)"
}

s_abschluss() {
    local doc=$DIR/bin/.local/bin/dotdoctor nvp=$DIR/bin/.local/bin/nvimpflege nach=$DIR/bin/.local/bin/nacharbeit
    if (( PROBE )); then
        if (( ! OHNE_NVIM )) && [[ -x $nvp ]] && command -v nvim >/dev/null; then "$nvp" restore --probe || true; fi
        [[ -x $nach ]] && command -v python3 >/dev/null && { "$nach" lauf --probe </dev/null || true; }
        note "[probe] dotdoctor, danach offene Handgriffe (bootstrap.sh status)"; return
    fi
    # Nacharbeiten (nacharbeiten/): auf einem frischen Rechner meist „nicht nötig“ – wird gemerkt, damit spätere Updates
    # nicht mehr fragen; aus dem Backup zurückgeholte Altlasten (z. B. alte Links) werden hier aufgeräumt
    if [[ -x $nach ]] && command -v python3 >/dev/null; then
        log "Nacharbeiten"
        "$nach" lauf --ja </dev/null || note "⚠ Nacharbeiten offen oder fehlgeschlagen – später: nacharbeit"
    fi
    # Neovim-Plugins genau auf den Stand von lazy-lock.json (statt beim ersten Start „irgendwas aktuelles“),
    # Rechtschreibdatei und Mason-Werkzeuge – ein Fehler hier hält den Neuaufbau nicht auf (dotdoctor meldet es)
    if (( OHNE_NVIM )); then
        note "Neovim übersprungen (--ohne-nvim) – später: nvimpflege restore"
    elif [[ -x $nvp ]] && command -v nvim >/dev/null; then
        log "Neovim: nvimpflege restore"
        "$nvp" restore || note "⚠ nvimpflege restore unvollständig – später erneut (dotdoctor, Abschnitt Neovim)"
    fi
    merken abschluss   # schon jetzt, damit dotdoctor den Schritt nicht als offen zählt
    [[ -x $doc ]] || return 0
    log "dotdoctor"
    "$doc" || note "(dotdoctor meldet noch Punkte – vor dem ersten Login normal)"
    log "Noch von Hand (Liste jederzeit: bootstrap.sh status)"
    if "$doc" --neuaufbau >/dev/null 2>&1; then note "nichts – Neuaufbau abgeschlossen"
    else note 'siehe Abschnitt „Neuaufbau“ oben; bewusst offen lassen: bootstrap.sh fertig'; fi
}

status() {
    local s doc=$DIR/bin/.local/bin/dotdoctor
    printf '\033[1mSchritte\033[0m\n'
    for s in "${SCHRITTE[@]}"; do
        if erledigt "$s"; then printf '  \033[32m✓\033[0m %-12s %s\n' "$s" "$(grep "^$s " "$STATE/erledigt" | cut -d' ' -f2)"
        else printf '  \033[33m·\033[0m %-12s offen\n' "$s"; fi
    done
    if [[ -f $STATE/fertig ]]; then
        printf '\nNeuaufbau abgeschlossen am %s\n' "$(cat "$STATE/fertig")"; return 0
    fi
    [[ -f $STATE/erledigt ]] || return 0
    # offene Handgriffe kennt dotdoctor (Abschnitt „Neuaufbau“); vor dem Klonen gibt es ihn noch nicht
    if [[ -x $doc ]]; then
        "$doc" --neuaufbau || true
        "$doc" --programme || true   # fehlt nach dem Neuaufbau ein Programm, das Config/Skripte aufrufen?
        "$doc" --hardware || true    # Ersatzgerät: Treiber/Microcode aus packages/hw/ da? (hwprofil)
    else
        printf '\n(offene Handgriffe zeigt dotdoctor, sobald das Repo da ist)\n'
    fi
}

fertig() {
    mkdir -p "$STATE"
    date -Iseconds > "$STATE/fertig"
    note 'Neuaufbau als abgeschlossen gemerkt – dotdoctor zeigt den Abschnitt „Neuaufbau“ nicht mehr'
}

main() {
    PROBE=0 JA=0 TTY_OFFEN=0 OHNE_DATEN=0 OHNE_NVIM=0 DIR="" AB="" CMD=run INSTALL_ARGS=(--packages --system)
    while (( $# )); do
        case $1 in
            --probe|-n)  PROBE=1 ;;
            --ja|-y)     JA=1 ;;
            --dir)       DIR=${2:?--dir braucht einen Pfad}; shift ;;
            --ab)        AB=${2:?--ab braucht einen Schritt}; shift
                         [[ " ${SCHRITTE[*]} " == *" $AB "* ]] || die "unbekannter Schritt: $AB (${SCHRITTE[*]})" ;;
            --nur-links) INSTALL_ARGS=() ;;
            --ohne-daten) OHNE_DATEN=1 ;;
            --ohne-nvim) OHNE_NVIM=1 ;;
            status)      CMD=status ;;
            fertig)      CMD=fertig ;;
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
    if [[ $CMD == fertig ]]; then fertig; return; fi
    [[ -z $AB ]] || (( PROBE )) || vergessen "$AB"
    (( PROBE )) && log "Probelauf – nichts wird geändert"
    tty_oeffnen

    local s
    for s in "${SCHRITTE[@]}"; do
        if [[ $s != pruefen ]] && erledigt "$s" && ! (( PROBE )); then
            printf '\n\033[32m✓\033[0m %s – schon erledigt\n' "$s"; continue
        fi
        log "$s"
        WARTET=0
        "s_$s"   # nicht in || oder if: sonst wirkt set -e in den Schritten nicht
        (( WARTET )) && return 0   # Schritt wartet auf Neustart/Login, Hinweis steht schon da
        merken "$s"
    done
    (( PROBE )) && log "Probelauf beendet – nichts geändert." || true
}

main "$@"
