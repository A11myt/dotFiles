#!/usr/bin/env bash
# titel: ~/.local darf kein Link ins Repo sein
# pr: 23
# Ein früher Stand von stow hat ~/.local als Ganzes ins Repo gefaltet (bin/.local). Dann landet alles, was Programme
# unter ~/.local ablegen (Schlüsselbund, Verlauf, Daten), im öffentlichen Repo-Ordner. Das Auflösen braucht einen
# Blick auf diese Dateien, deshalb nur mit Anleitung.
#
# noetig:     Exit 0 = auf diesem Rechner nötig (was gefunden wurde → stdout), 1 = nicht nötig. Nur lesen!
# ausfuehren: Exit 0 = erledigt, 3 = nur von Hand möglich (Anleitung → stdout), sonst fehlgeschlagen.
set -euo pipefail
repo=$(realpath "${DOTFILES_REPO:?}")

case ${1-} in
    noetig)
        [[ -L $HOME/.local && $(realpath -m -- "$HOME/.local") == "$repo"/* ]] || exit 1
        echo "\$HOME/.local → $(readlink -- "$HOME/.local")"
        fremd=$(git -C "$repo" ls-files --others -- bin/.local | head -20)
        [[ -z $fremd ]] || { echo "nicht versionierte Dateien darunter (privat?):"; sed 's/^/  /' <<<"$fremd"; }
        ;;
    ausfuehren)
        cat <<ANLEITUNG
So auflösen (Programme vorher schließen, am besten in einer Konsole ohne Hyprland):
  1. mv ~/.local ~/.local.link && mkdir ~/.local
  2. Private Dateien zurückholen: git -C "$repo" ls-files --others -- bin/.local
     → jeweils nach ~/.local/… verschieben (z. B. share/, state/), nicht ins Repo committen
  3. rm ~/.local.link && "$repo/install.sh"   (legt ~/.local/bin als Links neu an)
  4. nacharbeit setze 0002 erledigt
ANLEITUNG
        exit 3
        ;;
    *) echo "Aufruf: $0 noetig|ausfuehren" >&2; exit 2 ;;
esac
