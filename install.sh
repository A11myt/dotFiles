#!/usr/bin/env bash
# Dotfiles von A11myt – Installation auf frischem Arch
#   git clone git@github.com:A11myt/dotFiles.git ~/Workspace/Github/dotfiles
#   cd ~/Workspace/Github/dotfiles && ./install.sh [--packages] [--system] [--dry-run] [--move-conflicts]
#
# Darf beliebig oft laufen: Was schon stimmt (Links, Systemdateien, Hook, Farbschema), bleibt unangetastet.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")"
REPO="$PWD"

STOW_PKGS=(hypr quickshell alacritty nvim tmux matugen scripts pacman zsh git bin gtk fontgen backup session fernmeldung)

# Dateien, die einen absoluten Home-Pfad brauchen (Format ohne ~-Auflösung): liegen als Vorlage mit @HOME@ im Repo
TEMPLATES=home-templates

# Nur für Tests: Wurzel für /etc und /var (Standard: echtes System)
SYSROOT=${INSTALL_SYSROOT:-}

usage() {
    cat <<'EOF'
Aufruf: ./install.sh [Optionen]
  (ohne)            stow-Pakete verlinken, Vorlagen aus home-templates/ nach ~ kopieren (@HOME@ → echtes $HOME),
                    Secret-Hook aktivieren, Start-Farbschema erzeugen
  --packages        Pakete installieren (pacman, AUR über yay, Flatpak)
  --system          Systemdateien nach /etc kopieren, Dienste und Timer aktivieren
  --dry-run, -n     nichts ändern, nur zeigen, was passieren würde (Konflikte, geänderte Systemdateien)
  --move-conflicts  Dateien in ~, die einem Link im Weg stehen, nach ~/.dotfiles-backup/<Zeit>/ verschieben
  -h, --help        diese Hilfe
EOF
}

PACKAGES=0 SYSTEM=0 DRY=0 MOVE=0
for arg in "$@"; do
    case $arg in
        --packages)       PACKAGES=1 ;;
        --system)         SYSTEM=1 ;;
        --dry-run|-n)     DRY=1 ;;
        --move-conflicts) MOVE=1 ;;
        -h|--help)        usage; exit 0 ;;
        *) printf 'Unbekannte Option: %s\n\n' "$arg" >&2; usage >&2; exit 2 ;;
    esac
done

log()  { printf '\033[1;33m==>\033[0m %s\n' "$*"; }
note() { printf '   %s\n' "$*"; }
# Befehl ausführen – im Probelauf nur anzeigen
run() {
    if (( DRY )); then printf '   [probe] %s\n' "$*"; else "$@"; fi
}

# ── stow-Konflikte selbst finden (geht auch ohne installiertes stow) ──
# Gibt je Zeile einen Pfad relativ zu $HOME aus, der einem Link im Weg steht. Logik wie stow (mit Ordner-Falten):
#   - Pfad fehlt                        → stow legt den Link an (ggf. für den ganzen Ordner), kein Konflikt
#   - Link, der ins Repo zeigt          → schon verlinkt, kein Konflikt
#   - echter Ordner (nicht am Ende)     → stow steigt hinein
#   - Datei, fremder Link, Ordner statt Datei → Konflikt
stow_ignored() {   # Standard-Ignorierliste von stow (gekürzt auf das, was hier vorkommen kann)
    local rel=$1 base=${1##*/}
    [[ $rel =~ ^(README|LICENSE|COPYING)(\..*)?$ ]] && return 0
    [[ $base == .git || $base == .gitignore || $base == .gitmodules || $base == *~ || $base == \#*\# || $base == .\#* ]]
}
owned() { [[ $(realpath -m -- "$1") == "$REPO"/* ]]; }
# Steht der Link $1 dem Link auf $2 (Repo-Pfad) nicht im Weg? Wie stow:
#   - absoluter Link                         → gehört nicht stow (stow kennt nur relative Links) → Konflikt
#   - relativ ins Repo, Ziel fehlt           → stow ersetzt den toten Link
#   - zeigt schon auf $2                     → schon verlinkt
#   - beide Ordner                           → stow faltet den Ordner-Link auf
#   - sonst (fremdes Ziel, anderes Paket)    → Konflikt
stow_link_ok() {
    local cur
    [[ $(readlink -- "$1") != /* ]] && owned "$1" || return 1
    [[ -e $1 ]] || return 0
    cur=$(realpath -- "$1")
    [[ $cur == "$(realpath -m -- "$2")" ]] || [[ -d $cur && -d $2 ]]
}

find_conflicts() {
    local pkg f rel prefix t
    for pkg in "${STOW_PKGS[@]}"; do
        while IFS= read -r -d '' f; do
            rel=${f#"$pkg"/}
            stow_ignored "$rel" && continue
            prefix=""
            while :; do
                prefix=${prefix:+$prefix/}${rel%%/*}
                t="$HOME/$prefix"
                if [[ -L $t ]]; then
                    stow_link_ok "$t" "$REPO/$pkg/$prefix" || echo "$prefix"
                    break
                elif [[ ! -e $t ]]; then
                    break
                elif [[ $prefix == "${f#"$pkg"/}" ]]; then   # Ziel selbst: liegt schon da, ist kein Link
                    echo "$prefix"; break
                elif [[ ! -d $t ]]; then                    # Datei, wo ein Ordner hin müsste
                    echo "$prefix"; break
                fi
                rel=${rel#*/}
            done
        done < <(find "$pkg" -mindepth 1 \( -type f -o -type l \) -print0)
    done | sort -u
}

# UUID der Root-Partition dieses Rechners (für timeshift.json); leer, wenn nicht ermittelbar → Timeshift fragt selbst
root_uuid() {
    if [[ -n ${INSTALL_ROOT_UUID+x} ]]; then printf '%s' "$INSTALL_ROOT_UUID"   # nur für Tests
    elif command -v findmnt >/dev/null; then findmnt -no UUID / 2>/dev/null || true
    fi
}

# Vorlage ausgeben, @HOME@ durch das echte $HOME und @ROOT_UUID@ durch die UUID von / ersetzt
# (Inhalt sonst byte-genau, auch Zeilenenden)
render() {
    local s
    s=$(cat -- "$1"; printf x); s=${s%x}
    s=${s//@HOME@/$HOME}
    [[ $s == *@ROOT_UUID@* ]] && s=${s//@ROOT_UUID@/$(root_uuid)}
    printf '%s' "$s"
}

# Kopiert nur, was sich unterscheidet; die vorige Fassung bleibt als <datei>.vor-install liegen.
put() {
    local src=$1 dst=$SYSROOT$2
    if [[ -f $dst ]] && cmp -s "$src" "$dst"; then note "unverändert: $2"; return; fi
    [[ -e $dst ]] && note "aktualisiert: $2 (alte Fassung: $2.vor-install)" || note "neu: $2"
    run sudo install -Dm644 -b -S .vor-install "$src" "$dst"
}

# Merkmale dieses Rechners (hwprofil, einmal ermittelt); ohne python3 (frisches Arch, Probelauf) unbekannt
HW_MERKMALE=""
hw_init() {
    [[ -n $HW_MERKMALE ]] || HW_MERKMALE=" $(python3 bin/.local/bin/hwprofil merkmale 2>/dev/null | tr '\n' ' ' || true)"
}
# Trifft das Merkmal zu? Ohne python3 lässt sich das nicht sagen → ja (lieber eine Datei zu viel als eine zu wenig)
hw_has() {
    command -v python3 >/dev/null || return 0
    hw_init
    [[ $HW_MERKMALE == *" $1 "* ]]
}

# Aktive Repos einer pacman.conf ([options] zählt nicht)
repos() { [[ -f $1 ]] && sed -n 's/^\[\([^]]*\)\][[:space:]]*$/\1/p' "$1" | grep -vx options; }

# ── Pakete ────────────────────────────────────────────────────────
if (( PACKAGES )); then
    # pkglist.txt braucht die Repos aus system/pacman/pacman.conf (multilib für steam/lib32-*). Ein frisches
    # archinstall hat multilib oft aus – dann bräche pacman ab, bevor --system die pacman.conf kopiert.
    mapfile -t missing < <(comm -23 <(repos system/pacman/pacman.conf | sort) <(repos "$SYSROOT/etc/pacman.conf" | sort))
    if (( ${#missing[@]} )); then
        log "pacman.conf aus dem Repo zuerst (fehlende Repos: ${missing[*]})"
        put system/pacman/pacman.conf /etc/pacman.conf
        run sudo pacman -Sy
    fi
    # Treiber/Microcode passend zur Hardware (packages/hw/<merkmal>.txt, Merkmale von hwprofil) – in DERSELBEN
    # Transaktion wie pkglist.txt: steam/vulkan-tools brauchen „einen“ Vulkan-Treiber, allein wählte pacman dafür
    # nvidia-utils (gefunden: archprobe.py pakete). hwprofil braucht python, das ein frisches Arch noch nicht hat.
    if ! command -v python3 >/dev/null; then
        log "python für hwprofil (Hardware-Erkennung)"
        run sudo pacman -S --needed --noconfirm python
    fi
    hwpkgs=() merkmale=()
    if command -v python3 >/dev/null; then
        hw_init
        read -ra merkmale <<<"$HW_MERKMALE"
        mapfile -t hwpkgs < <(python3 bin/.local/bin/hwprofil pakete || true)
    else
        note "[probe] Hardware erst nach python bekannt – dann kommen die Pakete aus hwprofil pakete dazu"
    fi
    log "Pakete aus offiziellen Repos ($(grep -cv '^\s*\(#\|$\)' packages/pkglist.txt) Einträge + ${#hwpkgs[@]} für diese Hardware: ${merkmale[*]:-keine Merkmale erkannt}; nur fehlende)"
    (( ${#hwpkgs[@]} )) && note "Hardware: ${hwpkgs[*]}"
    run sudo pacman -S --needed --noconfirm - < <(cat packages/pkglist.txt; (( ${#hwpkgs[@]} )) && printf '%s\n' "${hwpkgs[@]}")
    if ! command -v yay >/dev/null; then
        log "yay bootstrappen"
        if (( DRY )); then note "[probe] yay-bin aus dem AUR bauen (makepkg -si)"
        else
            tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
            git clone https://aur.archlinux.org/yay-bin.git "$tmp/yay-bin"
            (cd "$tmp/yay-bin" && makepkg -si --noconfirm)
        fi
    fi
    log "AUR-Pakete"
    run yay -S --needed --noconfirm - < packages/aur.txt
    log "Flatpaks"
    if (( DRY )); then note "[probe] flatpak install -y flathub $(xargs < packages/flatpak.txt)"
    else xargs -r flatpak install -y flathub < packages/flatpak.txt; fi
fi

# ── Dotfiles verlinken ────────────────────────────────────────────
log "Dotfiles verlinken (stow)"
mapfile -t conflicts < <(find_conflicts)
if (( ${#conflicts[@]} )); then
    if (( MOVE )); then
        dest="$HOME/.dotfiles-backup/$(date +%Y%m%d-%H%M%S)"
        note "${#conflicts[@]} Datei(en) stehen im Weg → $dest"
        for c in "${conflicts[@]}"; do
            note "  ~/$c"
            run mkdir -p "$(dirname "$dest/$c")"
            run mv -- "$HOME/$c" "$dest/$c"
        done
    else
        note "Diese Dateien in ~ stehen den Links im Weg:"
        printf '     ~/%s\n' "${conflicts[@]}"
        if (( DRY )); then note "[probe] mit --move-conflicts würden sie nach ~/.dotfiles-backup/ verschoben"
        else
            note "Wegverschieben oder ./install.sh --move-conflicts (sichert nach ~/.dotfiles-backup/<Zeit>/)."
            exit 1
        fi
    fi
else
    note "keine Konflikte"
fi

# Sammelordner, in die auch Programme schreiben, dürfen kein Link ins Repo werden: In einem frischen $HOME würde stow
# ~/.local als Ganzes verlinken (Paket bin hat nur .local/bin) – dann landeten ~/.local/share und ~/.local/state
# (Schlüsselbund, Kalender-Adressen, Backup-Stand) im Arbeitsbaum des öffentlichen Repos. (gefunden: archprobe.py home)
for d in .config .local .local/share .local/state; do
    if [[ -L $HOME/$d ]] && owned "$HOME/$d"; then
        note "⚠ ~/$d ist ein Link ins Repo ($(readlink -- "$HOME/$d")) – Programme schreiben dort ins Repo."
        note "  Auflösen: Link löschen, ~/$d als Ordner anlegen, Inhalt aus dem Repo-Ordner zurückverschieben, ./install.sh"
    elif [[ ! -e $HOME/$d ]]; then
        run mkdir -p -- "$HOME/$d"
    fi
done

if ! command -v stow >/dev/null; then
    run sudo pacman -S --needed --noconfirm stow
fi
if command -v stow >/dev/null && ! (( DRY && ${#conflicts[@]} )); then
    stow --simulate --target="$HOME" "${STOW_PKGS[@]}"   # Gegenprobe von stow selbst, bricht bei Konflikten ab
fi
run stow --target="$HOME" "${STOW_PKGS[@]}"   # schon gesetzte Links bleiben, wie sie sind

# ── Vorlagen nach ~ (nur anlegen, was fehlt) ─────────────────────
# Danach gehören die Dateien dem Rechner: fontgen und qt5ct/qt6ct schreiben hinein, ein zweiter Lauf lässt sie stehen.
# Früher waren sie stow-Links ins Repo (Paket „qt“): solche Links (auch gefaltete Ordner) werden durch echte Dateien ersetzt.
log "Vorlagen nach ~ (@HOME@ → $HOME)"
while IFS= read -r -d '' f; do
    rel=${f#"$TEMPLATES"/}
    dst=$HOME/$rel
    prefix=""
    IFS=/ read -ra parts <<<"$rel"
    for part in "${parts[@]}"; do   # alter stow-Link auf einem Ordner davor? → echter Ordner, Inhalt (Matugen-Farben) mitnehmen
        prefix=${prefix:+$prefix/}$part
        [[ $prefix == "$rel" ]] && break
        t=$HOME/$prefix
        if [[ -L $t ]] && owned "$t"; then
            old=$(realpath -m -- "$t")
            pkg=${old#"$REPO"/}; pkg=${pkg%%/*}
            if [[ " ${STOW_PKGS[*]} " == *" $pkg "* ]]; then   # gehört einem aktuellen Paket: nichts verschieben
                note "⚠ ~/$prefix ist ein stow-Ordnerlink (Paket $pkg) – ~/$rel übersprungen"
                continue 2
            fi
            note "alter Link ins Repo wird echter Ordner: ~/$prefix"
            run rm -- "$t"
            run mkdir -p -- "$t"
            if [[ -d $old ]]; then
                while IFS= read -r -d '' e; do
                    [[ ${e##*/} == "${rel##*/}" ]] || run mv -- "$e" "$t/"
                done < <(find "$old" -mindepth 1 -maxdepth 1 -print0)
            fi
        fi
    done
    if [[ -L $dst ]] && owned "$dst"; then
        note "alter Link ins Repo wird Datei: ~/$rel"
        run rm -- "$dst"
    elif [[ -e $dst || -L $dst ]]; then
        note "vorhanden, bleibt: ~/$rel"
        continue
    else
        note "neu: ~/$rel"
    fi
    tmpl=$(mktemp)
    render "$f" > "$tmpl"
    run install -Dm644 -- "$tmpl" "$dst"
    rm -f -- "$tmpl"
done < <(find "$TEMPLATES" -type f -print0 | sort -z)

log "Secret-Check-Hook aktivieren"
if [[ $(git -C "$REPO" config --get core.hooksPath || true) == hooks ]]; then note "schon aktiv"
else run git -C "$REPO" config core.hooksPath hooks; fi

# ── Systemdateien ─────────────────────────────────────────────────
if (( SYSTEM )); then
    log "Systemdateien nach /etc (system/MANIFEST: greetd/ReGreet, PAM, pacman, Timeshift, Firewall, Härtung …)"
    command -v python3 >/dev/null || note "python3 fehlt – Hardware unbekannt, alle Dateien (auch wenn=…) werden kopiert"
    # Quelle Ziel Optionen [Hinweis] – Optionen: einmal (Ziel gehört danach dem Rechner), vorlage (@HOME@ ersetzen),
    # wenn=<merkmal> (nur auf passender Hardware, hwprofil)
    while read -r -u 3 src dst opts hint; do   # eigener Kanal: sudo im Schleifenrumpf darf stdin nicht leeren
        [[ -z $src || $src == \#* ]] && continue
        if [[ ,$opts, =~ ,wenn=([a-z-]+), ]] && ! hw_has "${BASH_REMATCH[1]}"; then
            note "übersprungen: $dst (nur mit Merkmal ${BASH_REMATCH[1]}, siehe hwprofil)"; continue
        fi
        if [[ ,$opts, == *,einmal,* && -e $SYSROOT$dst ]]; then
            note "vorhanden, bleibt: $dst (wird auf diesem Rechner gepflegt)"; continue
        fi
        if [[ ,$opts, == *,vorlage,* ]]; then
            tmpl=$(mktemp)
            render "system/$src" > "$tmpl"
            put "$tmpl" "$dst"
            rm -f -- "$tmpl"
        else
            put "system/$src" "$dst"
        fi
        [[ -z $hint ]] || note "$hint"
    done 3< system/MANIFEST
    if hw_has akku-ladegrenze; then
        run sudo systemd-tmpfiles --create /etc/tmpfiles.d/battery-thresholds.conf   # Akku: 75–80 %
    fi
    run sudo sysctl --quiet --system || note "sysctl: nicht alle Werte gesetzt (dotdoctor zeigt welche)"   # Kernel-Härtung
    run sudo install -d -o "$USER" -g greeter -m 755 "$SYSROOT/var/lib/greeter-theme"
    log "Dienste und Timer aktivieren (system/UNITS)"
    while read -r -u 3 level unit opt _; do
        [[ -z $level || $level == \#* ]] && continue
        now=(); [[ $opt == now ]] && now=(--now)
        if [[ $level == system ]]; then run sudo systemctl enable "${now[@]}" "$unit"
        else run systemctl --user enable "${now[@]}" "$unit"; fi
    done 3< system/UNITS
fi

# ── Farbschema ────────────────────────────────────────────────────
log "Start-Farbschema (bis ein Wallpaper gewählt wird)"
if [[ -e $HOME/.config/quickshell/colors.json ]]; then
    note "schon vorhanden – bleibt (neues Wallpaper: SUPER+W)"
elif ! command -v matugen >/dev/null; then
    note "matugen noch nicht installiert – später: matugen color hex '#ff6a00'"
elif (( DRY )); then
    note "[probe] matugen color hex '#ff6a00'"
else
    matugen color hex "#ff6a00" >/dev/null 2>&1 || note "matugen fehlgeschlagen – später: matugen color hex '#ff6a00'"
fi

# ── Nacharbeiten (nacharbeiten/) ─────────────────────────────────
# Einmalige Schritte für bestehende Rechner nennt install.sh nur; ausführen: nacharbeit lauf (dotupdate/bootstrap tun das selbst)
if [[ -z ${NACHARBEIT_SPAETER-} ]] && command -v python3 >/dev/null; then
    offen=$(python3 bin/.local/bin/nacharbeit kurz 2>/dev/null || true)
    [[ -z $offen ]] || { log "Nacharbeiten"; note "$offen"; }
fi

if (( DRY )); then log "Probelauf beendet – nichts geändert."
else log "Fertig. Neu einloggen. Wallpaper: SUPER+W"; fi
