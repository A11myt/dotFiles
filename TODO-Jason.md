# TODO für Jason

## Fernmeldung: Ziel wählen und einrichten (PR „Fernmeldung“)

Kein Konto wurde angelegt. Entscheiden und einmal auf dem ThinkPad `fernmeldung einrichten`:

- **Meldungen:** ntfy (selbst gehostet im Homelab oder ntfy.sh mit langem, zufälligem Thema – wer das Thema kennt,
  liest mit), alternativ Gotify oder ein eigener Webhook. App aufs Handy, Thema abonnieren.
- **Totmannschalter (optional):** Konto bei healthchecks.io (kostenloser Plan reicht für 3 Checks) oder selbst
  gehostetes healthchecks; „Ping key“ in den Projekteinstellungen erzeugen → Puls-Adresse `https://hc-ping.com/<ping-key>`.
  Periode/Gnadenfrist je Check: README, Abschnitt „Fernmeldung“.
- Danach `abnahme lauf Fernmeldung`.

## CI für `./check.sh` aktivieren (optional)

Der claude-box-Token darf keine GitHub-Actions-Workflows pushen (fehlender `workflow`-Scope).
Wenn gewünscht, diese Datei selbst als `.github/workflows/check.yml` anlegen:

```yaml
name: check
on:
  push:
  pull_request:
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Werkzeuge
        run: |
          sudo apt-get update -qq
          sudo apt-get install -y -qq shellcheck lua-check lua5.1 stow pyflakes3 python3-dateutil zstd libegl1 libgl1 libxkbcommon0 libfontconfig1
      - name: PySide6 für QML-Lint und Quickshell-Prüfstand
        run: python3 -m pip install --user --break-system-packages PySide6-Essentials && echo "$HOME/.local/bin" >> "$GITHUB_PATH"
      - run: ./check.sh
  # Arch-Probe (tests/archprobe.py): Paketlisten, befehle.txt, /etc und bootstrap.sh gegen ein echtes Arch – wöchentlich,
  # weil sich die Arch-Repos/das AUR ändern, ohne dass sich hier etwas ändert. Dafür oben unter `on:` ergänzen:
  #   schedule: [{cron: "17 5 * * 1"}]
  arch:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: User-Namespaces erlauben (Ubuntu 24.04 sperrt sie per AppArmor)
        run: sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0 || true
      - uses: actions/cache@v4
        with: {path: ~/.cache/dotfiles-archprobe/pkg, key: archprobe-pkg}
      - run: |
          for t in pakete befehle system home bootstrap; do python3 tests/archprobe.py "$t" || exit 1; done
```

Hinweis: Ubuntu-Runner haben eine ältere shellcheck-Version (0.9) als die lokal getestete (0.11) –
beim ersten Lauf kurz schauen, ob alles grün ist. Der `stow`-Teil von `check.sh` (inkl. `tests/test_install_stow.py`)
ist auf der claude-box mit GNU stow 2.4.1 grün gelaufen (Ubuntu-Runner haben evtl. eine ältere Version).
`lua5.1` braucht der Prüfstand (`tests/hl_sim.lua`): ohne Lua-Interpreter werden die Hyprland-Config-Tests und
der Abgleich der aufgerufenen Programme mit `packages/befehle.txt` übersprungen.
