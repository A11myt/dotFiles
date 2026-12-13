# Pakete nach Hardware

Eine Liste pro Merkmal von `hwprofil` (`hwprofil merkmale` zeigt die zutreffenden): `install.sh --packages`
installiert `pkglist.txt` und dazu die Listen der Merkmale dieses Rechners – in **einem** pacman-Aufruf: `steam` und
`vulkan-tools` brauchen „einen“ Vulkan-Treiber, allein wählte pacman dafür `nvidia-utils` (Arch-Probe). Deshalb
gehören Grafiktreiber nie nach `pkglist.txt`. Nur Pakete aus den offiziellen Repos,
eins pro Zeile, `#` leitet Kommentare ein. `dotdrift pakete` zählt alle Listen hier als „bekannt“, meldet „fehlt“
aber nur für die Merkmale dieses Rechners und schreibt mit `--write` nie hierher (Pflege von Hand).
`tests/archprobe.py pakete` löst `pkglist.txt` zusammen mit jeder Liste auf.
