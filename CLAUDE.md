# dotFiles – Hinweise für Claude

Arch-Linux-Dotfiles (Hyprland mit Lua-Config, Quickshell/QML, Matugen, fontgen), verwaltet mit GNU stow.
Jeder Top-Level-Ordner außer `system/`, `packages/`, `hooks/`, `docs/` ist ein stow-Paket und muss in
`STOW_PKGS` in `install.sh` stehen (prüft `./check.sh`). Details: `README.md`.

- Repo ist **öffentlich**: keine Kalender-Adressen, Mail-Daten, Tokens. `hooks/pre-commit` blockiert Typisches.
- Von Matugen/fontgen generierte Dateien sind in `.gitignore` – nicht committen.
- `matugen/.config/matugen/templates/` enthält `{{platzhalter}}` und ist erst nach dem Rendern gültig.
- Hyprland-Lua nutzt die globale `hl`-API (siehe `.luacheckrc`).

## Verify

```bash
./check.sh
```

Muss mit „Alles grün.“ enden. Auf der claude-box fehlen `shellcheck` und `pyflakes` systemweit; nachrüsten mit
`python3 -m venv /tmp/sc && /tmp/sc/bin/pip install shellcheck-py pyflakes && PATH=/tmp/sc/bin:$PATH ./check.sh`.

Nicht automatisch prüfbar (braucht das echte System): Quickshell-QML, Hyprland-Laufzeit, systemd-Units,
`install.sh --system`. Solche Änderungen im PR als „nicht getestet“ markieren.
