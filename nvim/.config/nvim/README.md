# Neovim-Config (AstroNvim v6)

Liegt im stow-Paket `nvim` und wird nach `~/.config/nvim` verlinkt. Basis ist
[AstroNvim](https://github.com/AstroNvim/AstroNvim) v6 (`lua/lazy_setup.lua`, `version = "^6"`), Plugins verwaltet
lazy.nvim. Die Plugin-Stände stehen fest in `lazy-lock.json` – so bekommt ein frischer Rechner genau dieselben
Plugins wie der ThinkPad.

## Aufbau

| Datei | Inhalt |
|---|---|
| `init.lua` | holt lazy.nvim, lädt `lazy_setup` und `polish` |
| `lua/lazy_setup.lua` | AstroNvim, `community` und `plugins` importieren, lazy-Optionen |
| `lua/community.lua` | AstroCommunity-Packs (Lua, Java, Harpoon, Hop, neotest …) und das Farbschema |
| `lua/plugins/*.lua` | eigene Anpassungen: LSP (`astrolsp`), Mason (`mason`), Treesitter, none-ls, Claude Code … |
| `lua/polish.lua` | läuft zuletzt: Matugen-Farben anwenden (siehe unten), Kleinkram |
| `ftplugin/*.lua` | Einstellungen und Tasten je Dateityp (Markdown mit Rechtschreibprüfung `de,en`, Go, Java …) |
| `lazy-lock.json` | Plugin-Commits – nur über `nvimpflege update` ändern (siehe unten) |

## Farben

- **Farbschema:** `darknord.nvim` (eigener Fork von `shaunsingh/nord.nvim`). Das Repo ist nicht öffentlich: Ist es
  nicht installiert und nicht per `git ls-remote` erreichbar (kein `gh auth login`), nimmt `lua/community.lua`
  das Original `shaunsingh/nord.nvim` mit denselben Optionen. Erzwingen: `NVIM_NORD=darknord` bzw. `NVIM_NORD=original`.
  Beide stehen in `lazy-lock.json`.
- **Matugen:** Das Template `matugen/.config/matugen/templates/nvim.lua` schreibt beim Wallpaper-Wechsel
  `lua/config/matugen_colors.lua` (in `.gitignore`), `polish.lua` legt die Farben nach jedem `ColorScheme` und bei
  `FocusGained` über die Highlight-Gruppen. Fehlt die Datei (frischer Rechner vor dem ersten Wallpaper), bleibt es
  beim reinen Farbschema.

## Prüfen

```bash
python3 tests/nvim_probe.py          # im Repo: Config in einem Wegwerf-XDG wie auf einem frischen Rechner starten
nvimpflege                           # Stand auf diesem Rechner: Plugins = Lock? Mason? Rechtschreibung?
dotdoctor --nur nvim                 # dasselbe als Abschnitt „Neovim“ (auch im Gesundheits-Widget)
```

Die Probe (`./check.sh` führt sie aus) holt die Plugins mit `Lazy! restore` genau auf den Lock-Stand, öffnet
Beispieldateien und meldet Lua-Fehler, Plugins ohne Lock-Eintrag, fehlendes Farbschema und veraltete APIs. Mason
und Treesitter installieren in der Probe nichts (`NVIM_PROBE=1`, siehe `lua/plugins/mason.lua` und `treesitter.lua`).

## Pflege

| Aufgabe | Befehl |
|---|---|
| Neuer Rechner / Plugins weichen ab | `nvimpflege restore` – Plugins auf den Lock-Stand, `de.utf-8.spl` holen, Mason-Werkzeuge installieren (läuft auch in `bootstrap.sh`) |
| Plugins aktualisieren | `nvimpflege update` – in einer Kopie aktualisieren, Probe starten, Lock nur bei Erfolg übernehmen; danach `lazy-lock.json` committen |
| Nur schauen, ob ein Update ginge | `nvimpflege update --probe` |
| Update zurücknehmen | `nvimpflege zurueck` – letzten gesicherten Lock (`~/.local/state/nvimpflege/locks/`) zurück |
| Nach `dotupdate` mit neuem Lock | `nvimpflege restore` (dotupdate weist darauf hin) |

`:Lazy update` direkt in nvim geht weiterhin, ändert aber `lazy-lock.json` im Repo ohne Probe – `nvimpflege` und
dotdoctor melden dann „lazy-lock.json im Repo geändert, nicht committet“.

## Abhängigkeiten

Programme stehen in `packages/befehle.txt` (Abschnitt „Neovim“) und den Paketlisten; `dotdoctor --programme` meldet
fehlende. Mason braucht `npm` (die meisten Sprachserver und `prettier`), `go` (`gopls`), `java` (`jdtls`,
Java-Debugger/-Tests, `google-java-format`) und `dotnet` (`omnisharp`); Treesitter (Zweig `main`) baut Parser mit
`tree-sitter` (Paket `tree-sitter-cli`) und `cc`. Telescope sucht mit `rg` und `fd`. Fehlt etwas, nennt
`nvimpflege` das Programm und welche Werkzeuge daran hängen.
