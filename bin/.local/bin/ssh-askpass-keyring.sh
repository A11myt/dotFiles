#!/usr/bin/env bash
# ssh-askpass-keyring.sh – $SSH_ASKPASS für ssh-add: Passphrase aus dem GNOME-Keyring, Fallback Zenity-Prompt.
#
#   ssh-askpass-keyring.sh "<Frage von ssh>"   Passphrase ausgeben (ruft ssh-add/ssh über $SSH_ASKPASS auf)
#
# Einmalig hinterlegen:  secret-tool store --label="SSH id_ed25519" ssh-key ~/.ssh/id_ed25519
# ssh-add übergibt als $1 z.B. "Enter passphrase for ~/.ssh/id_ed25519: " (mit absolutem Pfad),
# ssh selbst "Enter passphrase for key '/home/…/id_ed25519': " (zugaenge erneuern ssh testet so)
#
# Schutz gegen Endlosschleife: ssh-add fragt bei falscher Passphrase immer wieder.
# Zweiter Aufruf für denselben Key innerhalb von 30 s → Keyring-Wert war falsch → Zenity.
# Leere Eingabe/Abbruch in Zenity beendet ssh-add.
#
# Exit-Code: immer 0 (leere Ausgabe = Abbruch, dann gibt ssh-add auf).
case ${1:-} in
    -h|--help) sed -n '2,/^[^#]/{/^#/s/^# \{0,1\}//p}' "$0"; exit 0 ;;
esac
LOG_TOOL=ssh-askpass source "$HOME/.config/scripts/log.sh"

key="$(sed -n "s/^Enter passphrase for \(key '\)\{0,1\}\([^']*\)'\{0,1\}: *\$/\2/p" <<<"$1")"
key="${key:-$HOME/.ssh/id_ed25519}"
marker="${XDG_RUNTIME_DIR:-/tmp}/ssh-askpass-$(printf '%s' "$key" | md5sum | cut -c1-8)"

if [[ -f "$marker" ]] && (( $(date +%s) - $(stat -c %Y "$marker") < 30 )); then
    rm -f "$marker"
    log_warn "keyring passphrase for $key rejected by ssh-add – asking via zenity"
    zenity --password --title="SSH-Key Passphrase (Keyring-Eintrag falsch)" || true
    exit 0
fi

if secret-tool lookup ssh-key "$key" 2>/dev/null; then
    touch "$marker"
    exit 0
fi

zenity --password --title="SSH-Key Passphrase" || true
