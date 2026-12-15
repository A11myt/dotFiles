# dotFiles – Hinweise für Claude

Arch-Linux-Dotfiles (Hyprland mit Lua-Config, Quickshell/QML, Matugen, fontgen), verwaltet mit GNU stow.
Jeder Top-Level-Ordner außer `system/`, `packages/`, `hooks/`, `docs/`, `tests/`, `home-templates/`, `nacharbeiten/` ist ein stow-Paket und muss in
`STOW_PKGS` in `install.sh` stehen (prüft `./check.sh`). Details: `README.md`.

- Repo ist **öffentlich**: keine Kalender-Adressen, Mail-Daten, Tokens. `hooks/pre-commit` blockiert Typisches.
- Von Matugen/fontgen generierte Dateien sind in `.gitignore` – nicht committen.
- `matugen/.config/matugen/templates/` enthält `{{platzhalter}}` und ist erst nach dem Rendern gültig.
- Formate ohne `~`-Auflösung (qt5ct/qt6ct, Timeshift) nutzen `@HOME@`; `install.sh` ersetzt es (`home-templates/` wird
  nur angelegt, wenn die Datei fehlt – fontgen und qt5ct schreiben danach hinein).
- Einmalige Schritte, die ein Update auf bestehenden Rechnern braucht (alte Links/Dateien aufräumen, umziehen), nicht
  als „Nach Merge auf dem ThinkPad …“-Todo, sondern als Nacharbeit: `bin/.local/bin/nacharbeit neu <name>` legt
  `nacharbeiten/NNNN-name.sh` an (`noetig` nur lesend, `ausfuehren` wiederholbar; Test in `tests/test_nacharbeit.py`, Regeln: `docs/NACHARBEITEN.md`).
- Hyprland-Lua nutzt die globale `hl`-API (siehe `.luacheckrc`).
- Eigene Befehle in `bin/.local/bin`: Die `--help` ist die einzige Quelle für Doku, zsh-Vervollständigung und
  Launcher. Aufrufzeilen in der Form `  befehl unterbefehl [--option]  Beschreibung`, eine Zeile `Exit-Code: 0 = …`,
  `-h`/`--help` ohne Nebenwirkungen, unbekannte Optionen → Exit 2 (`tests/test_werkzeuge_cli.py`).
  `docs/WERKZEUGE.md` ist erzeugt: nach Änderungen an einer Hilfe `bin/.local/bin/werkzeuge handbuch`.
  `tests/doku_abgleich.py` prüft Aufrufe in Doku/Units/Skripten gegen die Hilfen.

## Verify

```bash
./check.sh
```

Muss mit „Alles grün.“ enden (~1–2 min; `./check.sh --schnell` in Sekunden für Zwischenstände, `--nur unit,qml` gezielt,
`--liste` zeigt die Bereiche). Auf der claude-box fehlen `shellcheck`, `pyflakes` und `python-dateutil` (für die
Unit-Tests in `tests/`) systemweit; nachrüsten mit
`python3 -m venv /tmp/sc && /tmp/sc/bin/pip install shellcheck-py pyflakes python-dateutil PySide6-Essentials && PATH=/tmp/sc/bin:$PATH ./check.sh`
(PySide6 bringt `pyside6-qmllint` für den QML-Teil mit; die Quickshell-Typen lädt `tests/qs_lint.py` beim ersten Lauf aus dem Arch-Archiv).
Der QML-Prüfstand (`tests/qs_sim.py`) braucht `libEGL.so.1`, das auf der Box fehlt; ohne sudo nachrüsten:
`mkdir -p /tmp/egl/deb && cd /tmp/egl/deb && apt-get download libegl1 libglvnd0 libgl1 libglx0 libopengl0 libxkbcommon0 libfontconfig1 && for f in *.deb; do dpkg -x $f /tmp/egl/root; done`,
dann `LD_LIBRARY_PATH=/tmp/egl/root/usr/lib/x86_64-linux-gnu` setzen (sonst wird der Prüfstand übersprungen).
Echtes GNU stow fehlt ebenfalls; ohne Build nachrüsten: Quelltext von ftp.gnu.org/gnu/stow entpacken, in `bin/stow.in`,
`lib/Stow.pm.in`, `lib/Stow/Util.pm.in` `@PERL@`→`/usr/bin/perl`, `@VERSION@`→Version, `@USE_LIB_PMDIR@`→`use lib "<ziel>/lib";`
ersetzen und als `<ziel>/bin/stow`, `<ziel>/lib/…` ablegen; dann `STOW=<ziel>/bin/stow` oder auf den PATH (sonst werden
`tests/test_install_stow.py` und der stow-Teil von `check.sh` übersprungen).
zsh fehlt ebenfalls (sonst wird der zsh-Teil von `tests/test_werkzeuge.py` übersprungen):
`mkdir -p /tmp/zshdl/deb && cd /tmp/zshdl/deb && apt-get download zsh zsh-common && for f in *.deb; do dpkg -x $f /tmp/zshdl/root; done`,
dann `ZSH_BIN=/tmp/zshdl/root/usr/bin/zsh ZSH_MODULE_PATH=/tmp/zshdl/root/usr/lib/x86_64-linux-gnu/zsh/5.9` setzen.
Einzelne Tests: `tests/lauf.py [muster]` (parallel je Modul, `--langsam 10` zeigt Bremsen) oder `python3 -m unittest discover -s tests -p 'test_x.py' -v`. Die Tests laufen fest in `Europe/Berlin` (Sommerzeit-Fälle).

Aussehen der Quickshell-Oberfläche: `python3 tests/qs_sim.py --zustand belebt --klicken --bilder /tmp/qs-bilder`
fotografiert jede Ansicht (Bilder mit dem Read-Tool ansehen) und prüft Layout/Kontrast; alle Größen und Farbschemata:
`python3 tests/qs_bilder.py /tmp/qs-bilder` (einige Minuten, nur bei größeren QML-Änderungen).
Nicht automatisch prüfbar (braucht das echte System): echtes Verhalten und Feinheiten des Aussehens der
Quickshell-Oberfläche (echte Schriften/Symbole, Unschärfe, Animationen), Hyprland-Laufzeit, systemd-Units,
`install.sh --system`. Solche Änderungen im PR als „nicht getestet“ markieren.
