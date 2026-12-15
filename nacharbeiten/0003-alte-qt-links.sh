#!/usr/bin/env bash
# titel: alte qt5ct/qt6ct-Links ins Repo werden echte Dateien
# pr: 10
# Früher kamen qt5ct/qt6ct als stow-Paket „qt“ (Links ins Repo). qt5ct und fontgen schreiben aber in diese Dateien,
# deshalb liegen sie heute als Vorlage in home-templates/ und gehören dem Rechner. Die Nacharbeit ersetzt alte Links
# (auch auf den ganzen Ordner) durch echte Ordner und Dateien; die Matugen-Farben aus dem alten Ordner ziehen mit um.
#
# noetig:     Exit 0 = auf diesem Rechner nötig (was gefunden wurde → stdout), 1 = nicht nötig. Nur lesen!
# ausfuehren: Exit 0 = erledigt, 3 = nur von Hand möglich (Anleitung → stdout), sonst fehlgeschlagen.
# shellcheck disable=SC2088  # „~/…“ ist hier Anzeige-Text
set -euo pipefail
repo=$(realpath "${DOTFILES_REPO:?}")
stow_pkgs=" $(sed -nE 's/^STOW_PKGS=\((.*)\)/\1/p' "$repo/install.sh") "

# Link ins Repo, der keinem aktuellen stow-Paket gehört (alter Stand)?
alt() {
    [[ -L $1 ]] || return 1
    local ziel pkg
    ziel=$(realpath -m -- "$1")
    [[ $ziel == "$repo"/* ]] || return 1
    pkg=${ziel#"$repo"/}; pkg=${pkg%%/*}
    [[ $stow_pkgs != *" $pkg "* ]]
}

case ${1-} in
    noetig)
        gefunden=1
        for n in qt5ct qt6ct; do
            d=$HOME/.config/$n
            if alt "$d"; then echo "~/.config/$n → $(readlink -- "$d") (Ordner)"; gefunden=0
            elif alt "$d/$n.conf"; then echo "~/.config/$n/$n.conf → $(readlink -- "$d/$n.conf")"; gefunden=0
            fi
        done
        exit $gefunden
        ;;
    ausfuehren)
        for n in qt5ct qt6ct; do
            d=$HOME/.config/$n
            if alt "$d"; then
                alt_ordner=$(realpath -m -- "$d")
                rm -- "$d"
                mkdir -p -- "$d"
                if [[ -d $alt_ordner ]]; then     # Matugen-Farben (colors/) mitnehmen, die alte Config nicht
                    find "$alt_ordner" -mindepth 1 -maxdepth 1 ! -name "$n.conf" -exec mv -t "$d/" -- {} +
                fi
                echo "~/.config/$n ist jetzt ein echter Ordner"
            elif alt "$d/$n.conf"; then
                rm -- "$d/$n.conf"
            else
                continue
            fi
            if [[ ! -e $d/$n.conf ]]; then
                vorlage=$(cat -- "$repo/home-templates/.config/$n/$n.conf"; printf x); vorlage=${vorlage%x}
                printf '%s' "${vorlage//@HOME@/$HOME}" > "$d/$n.conf"
                chmod 644 -- "$d/$n.conf"
                echo "~/.config/$n/$n.conf aus der Vorlage angelegt"
            fi
        done
        ;;
    *) echo "Aufruf: $0 noetig|ausfuehren" >&2; exit 2 ;;
esac
