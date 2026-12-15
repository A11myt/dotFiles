#!/usr/bin/env bash
# titel: absolute Links ins Repo durch relative ersetzen
# pr: 11
# Früher legte install.sh absolute Links ins Repo an. stow kennt nur relative Links und hält absolute für fremde
# Dateien – install.sh meldet sie seit PR #11 als Konflikt. Die Nacharbeit ersetzt jeden absoluten Link in ~, der ins
# Repo zeigt, durch einen relativen Link auf dasselbe Ziel (wie ihn stow anlegt). Ordner ~/Workspace und das Repo
# selbst werden nicht durchsucht.
#
# noetig:     Exit 0 = auf diesem Rechner nötig (was gefunden wurde → stdout), 1 = nicht nötig. Nur lesen!
# ausfuehren: Exit 0 = erledigt, 3 = nur von Hand möglich (Anleitung → stdout), sonst fehlgeschlagen.
set -euo pipefail
repo=$(realpath "${DOTFILES_REPO:?}")

links() {
    find "$HOME" -maxdepth 5 \( -path "$HOME/Workspace" -o -path "$repo" \) -prune -o \
        -type l \( -lname "$repo/*" -o -lname "$repo" \) -print 2>/dev/null | sort
}

case ${1-} in
    noetig)
        found=$(links)
        [[ -n $found ]] || exit 1
        while IFS= read -r l; do echo "${l/#"$HOME"/~} → $(readlink -- "$l")"; done <<<"$found"
        ;;
    ausfuehren)
        while IFS= read -r l; do
            [[ -n $l ]] || continue
            ziel=$(readlink -- "$l")
            rel=$(realpath -m -s --relative-to="$(dirname -- "$l")" -- "$ziel")
            ln -sfn -- "$rel" "$l"
            echo "${l/#"$HOME"/~} → $rel"
        done < <(links)
        ;;
    *) echo "Aufruf: $0 noetig|ausfuehren" >&2; exit 2 ;;
esac
