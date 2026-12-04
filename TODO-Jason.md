# TODO für Jason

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
          sudo apt-get install -y -qq shellcheck lua-check stow pyflakes3 python3-dateutil
      - run: ./check.sh
```

Hinweis: Ubuntu-Runner haben eine ältere shellcheck-Version (0.9) als die lokal getestete (0.11) –
beim ersten Lauf kurz schauen, ob alles grün ist. Der `stow --simulate`-Teil von `check.sh` ist ungetestet
(auf der claude-box ist kein stow installiert) und würde erst dort laufen.
