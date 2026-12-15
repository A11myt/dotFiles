# dotdoctor – Abschnitte, Exit-Codes, JSON-Vertrag

`dotdoctor` prüft das ganze Setup und ist die Quelle für das Gesundheits-Widget (SUPER+B), die Wache
(`dotdoctor-watch.timer`), den Wochenbericht und den Knopf „Beheben“. Aufrufe und Optionen: `dotdoctor --help`
(auch im Handbuch [WERKZEUGE.md](WERKZEUGE.md#dotdoctor)).

## Abschnitte

Alle Abschnitte stehen in `ABSCHNITTE` in `dotdoctor` (Reihenfolge = Reihenfolge der Ausgabe). `dotdoctor --liste`
zeigt sie, `dotdoctor --nur sich,back` prüft nur diese (eindeutiger Anfang reicht).

| Kurzname | Titel in der Ausgabe | Exit 1 mit `--nur` bei | prüft |
|---|---|---|---|
| `neuaufbau` | Neuaufbau | ⚠ oder ✗ | offene Handgriffe nach `bootstrap.sh` (erscheint nur dann) |
| `matugen` | Matugen / Theming | ✗ | Templates, Ausgaben, wallthemes-Cache |
| `hyprland` | Hyprland | ✗ | Config-Fehler, Quickshell, QML-Fehler im Log |
| `toolkits` | GTK / Qt / Icons | ✗ | GTK-/Qt-Theme, Icons, qt5ct/qt6ct |
| `dotfiles` | Dotfiles | ✗ | stow-Konflikte, kaputte Links, Repo-Stand |
| `nacharbeiten` | Nacharbeiten | ✗ | aus `nacharbeit`: einmalige Schritte nach Updates (`nacharbeiten/`) offen (⚠, z. B. mit sudo oder von Hand) oder fehlgeschlagen (✗, auch in der Wache); Beheben: `nacharbeit lauf` |
| `system` | System | ✗ | Kernel/Neustart, ACPI-Sturm, Ladegrenzen, Dienste, .pacnew, Waisen, Logs, (`--updates`) |
| `sysupdate` | Systemupdate | ✗ | Alter des letzten Updates, fehlgeschlagener `sysupdate`-Lauf |
| `backup` | Backup | ✗ | Alter von Backup und Prüfung, Timer |
| `sicherheit` | Sicherheit | ✗ | Firewall, Ports, sshd, Verschlüsselung, Rechte, Schlüssel, Sperre, `arch-audit` |
| `drift` | Abweichungen Rechner ↔ Repo | ✗ | `dotdrift` (Pakete, /etc, Dienste, ~) |
| `programme` | Programme | ⚠ oder ✗ | Programme aus `packages/befehle.txt` |
| `hardware` | Hardware | ⚠ oder ✗ | `hwprofil`: Treiber, Microcode, Umzug |
| `bildschirme` | Bildschirme | ✗ | aus `bildschirm`: Profil-Datei fehlerhaft (✗), Hyprland hat das letzte Profil abgelehnt (✗, aus `~/.local/state/bildschirm/verlauf.log`), mit externem Monitor kein Profil angewendet oder ein anderes als das passende (⚠, Beheben: `bildschirm auto`), Laptop-Bildschirm aus trotz offenem Deckel (⚠, Beheben: `bildschirm deckel auf`) |
| `oberflaeche` | Oberfläche & Dienste | ✗ | Programme der Oberfläche, Quickshell-IPC, Timer, Emoji, Browser |
| `fernmeldung` | Fernmeldung | ✗ | eingerichtet, Warteschlange, abgelehnte Meldungen, Puls |
| `abnahme` | Abnahme | nie | Stand von `abnahme` |
| `zugaenge` | Zugänge | ✗ | aus `zugaenge`: fehlende Schlüsselbund-Einträge, schwache SSH-Schlüssel (DSA/kurzer RSA), GPG läuft ab, gh-Token im Klartext, restic-Passwort/Backup-Ziel nicht als „außerhalb gesichert“ bestätigt, Notfallkarte fehlt/veraltet, vergessene Schlüssel bei GitHub (nur aus dem Cache von `zugaenge github`, kein Netz) |
| `quellen` | Datenquellen | ✗ (meldet nur ⚠) | aus `quellen`: Wetter, Vorhersage, Nachrichten, Mail, Twitch, Kalender oder Wallhaven seit über 1 h ohne erfolgreichen Abruf (Meldung des Skripts, ob alte Daten zu sehen sind); einzelne Aussetzer, teilweise gestörte, offline (Abruf ohne Default-Route) und ruhende Quellen (letzter Abruf > 1 Tag) nur in der Zusammenfassung – kein Netz, liest nur `~/.local/state/quickshell/quellen/` |
| `nvim` | Neovim | ✗ (meldet nur ⚠) | aus `nvimpflege`: Plugins fehlen oder stehen nicht auf dem Commit aus `lazy-lock.json`, Lock im Repo geändert und nicht committet (`:Lazy update`), Mason-Werkzeuge aus `ensure_installed` fehlen, Rechtschreibdatei fehlt – liest nur Dateien, startet nvim nicht; Beheben: `nvimpflege restore` |

Ohne `--nur` gilt: Exit 1, sobald irgendwo ein ✗ steht. `--sicherheit`, `--hardware`, `--programme`, `--abnahme` und
`--neuaufbau` sind Kurzformen von `--nur <abschnitt>`. Falscher Abschnitt bei `--nur`: Exit 2.

## Laufzeit und Robustheit

- **Parallel**: Jeder Abschnitt läuft in einem eigenen Thread mit eigenem Ergebnis-Puffer; die Ausgabe erscheint
  trotzdem in fester Reihenfolge und ist dieselbe wie mit `--seriell` (Tests: `tests/test_dotdoctor.py`,
  Klasse `Abschnitte`). Die Gesamtzeit ist ungefähr die des langsamsten Abschnitts.
- **Zeitlimit**: Jeder Befehl über `sh()` bricht nach 30 s ab (`checkupdates`/`yay`/`flatpak`: 120 s) – samt
  Kindprozessen – und wird zu ⚠ „Befehl hängt“ im laufenden Abschnitt. `health.py` bricht dotdoctor selbst nach 120 s
  ab (✗ „dotdoctor hängt“ im Widget).
- **Absturz**: Wirft eine Prüfung eine Ausnahme, wird daraus ✗ „Prüfung … abgestürzt“ in ihrem Abschnitt; die übrigen
  Abschnitte laufen weiter.
- **Laufzeiten**: `dotdoctor --zeiten` (langsamste zuerst, Summe und echte Gesamtzeit), im JSON `abschnitte` und
  `dauer_ms`, im Widget hinter „geprüft vor …“.

## Dashboard, Wache, Selbstheilung

- **Dashboard** (Widget „Gesundheit“, SUPER+B): Befunde mit hinterlegter Aktion haben einen Knopf „Beheben“
  (󰖷 läuft direkt und prüft danach neu, 󰆍 öffnet ein Terminal) – auch die aus dem Abschnitt „Zugänge“.
- **Wache** (`dotdoctor --notify`, `dotdoctor-watch.timer`): meldet nur **neue** Probleme per Benachrichtigung und
  per `fernmeldung` aufs Handy; Befunde mit Aktion bekommen in der Benachrichtigung einen Knopf „Beheben“ und in der
  Handy-Meldung den Befehl. Abweichungen Rechner ↔ Repo höchstens wöchentlich; aus „Zugänge“ nur GPG-Ablauf und
  vergessene GitHub-Schlüssel (GitHub wird dafür höchstens einmal am Tag gefragt, sonst nur der Cache von
  `zugaenge github`).
- **Selbstheilung**: In `~/.config/dotdoctor/heilen.toml` freigegebene sichere Aktionen
  (`[heilen] aktionen = ["fern-nachsenden", "hwprofil", "dienst-neustart"]`, Vorgabe: keine) führt die Wache selbst
  aus – je Aktion höchstens 1×/Tag, nach einem Fehlschlag 3 Tage Pause, dann wird gemeldet. Von Hand: `dotdoctor --heilen`.
- **Sicherheit** im Detail: Rechte von `~/.ssh`/`~/.gnupg`/Kontodateien (`--rechte` schließt sie), SSH-Schlüssel ohne
  Passphrase, Grafik ohne Kerneltreiber oder mit nouveau (Abschnitt Hardware), `arch-audit`: ✗ bei kritisch/hoch mit
  verfügbarem Update. Anleitung: [SICHERHEIT.md](SICHERHEIT.md).

## Verlauf

Jeder Lauf im Terminal, im Dashboard (`health.py`) und der Wochenbericht schreiben
`~/.local/state/dotdoctor/verlauf.json` fort. Die Wache nicht: Sie prüft nur einen Teil und hat mit `watch.json`
ihr eigenes Gedächtnis („schon gemeldet“).

- Ein Befund ist über Läufe hinweg derselbe, wenn Abschnitt und Meldung ohne Zahlen gleich sind („letztes Backup vor
  4 Tagen“ = „… vor 15 Tagen“, auch wenn aus ⚠ ein ✗ wird). Er behält sein `seit`.
- Fehlt ein Befund, gilt er nur als behoben, wenn sein Abschnitt in diesem Lauf geprüft wurde (`--nur backup` schließt
  keine Sicherheits-Befunde). Behobene bleiben (höchstens 50) mit `seit`/`bis` stehen.
- `dotdoctor --verlauf` zeigt beides; Befunde, die länger als einen Tag offen sind, tragen „seit …“ im Terminal, im
  Widget und im Wochenbericht.

## JSON-Vertrag (format 2)

Alle JSON-Ausgaben tragen `"format": 2` (vorher: kein Feld = Format 1, ohne `abschnitt`, `abschnitte`, `dauer_ms`,
`seit`). Neue Felder dürfen dazukommen, ohne das Format zu erhöhen; umbenannte oder entfernte erhöhen es.
`tests/test_dotdoctor_vertrag.py` lässt dotdoctor in einem Wegwerf-`$HOME` laufen und vergleicht die Struktur jeder
Ausgabe mit den Beispielen unten (gleiche Felder und Typen); außerdem dürfen das Widget (`panels/Sidebar.qml`) und
`health.py` nur Felder lesen, die hier stehen.

### `dotdoctor --json` (auch `--nur …`, `--sicherheit` …)

- `results[]`: ein Eintrag je Prüfung. `state` ist `ok`, `warn` oder `fail`; `detail` höchstens 8 Zeilen.
  `aktion` nur, wenn eine Reparatur hinterlegt ist (`art`: `sicher` = läuft ohne Rückfrage, `terminal` = braucht
  Terminal/sudo). `seit` (Unix-Zeit) nur bei ⚠/✗, die schon beim letzten Lauf offen waren.
- `abschnitte[]`: je gelaufenem Abschnitt Kurzname, Laufzeit, Zahl der ⚠/✗.

```json dotdoctor --json
{"format": 2, "time": 1797201836, "dauer_ms": 1240,
 "results": [
  {"section": "Backup", "abschnitt": "backup", "state": "warn", "msg": "letztes Backup vor 4 Tagen", "detail": [],
   "aktion": {"id": "backup-run", "titel": "Jetzt sichern", "art": "sicher", "text": "backup run"},
   "seit": 1796900000},
  {"section": "System", "abschnitt": "system", "state": "ok", "msg": "Kernel 6.12.2-arch1-1", "detail": []}],
 "abschnitte": [{"id": "backup", "dauer_ms": 3, "befunde": 1}, {"id": "system", "dauer_ms": 1040, "befunde": 0}]}
```

### `dotdoctor --aktionen --json`

Offene Befunde mit Aktion, jede Aktion einmal, ✗ zuerst (Einträge wie in `results`).

```json dotdoctor --aktionen --json
{"format": 2, "time": 1797201836,
 "aktionen": [{"section": "Backup", "abschnitt": "backup", "state": "warn", "msg": "letztes Backup vor 4 Tagen",
               "detail": [], "aktion": {"id": "backup-run", "titel": "Jetzt sichern", "art": "sicher",
                                        "text": "backup run"}, "seit": 1796900000}]}
```

### `dotdoctor --verlauf --json`

`offen`: Schlüssel = Abschnitt + Meldung ohne Zahlen. `behoben`: älteste zuerst, höchstens 50.

```json dotdoctor --verlauf --json
{"format": 2,
 "offen": {"backup|letztes Backup vor # Tagen": {"section": "Backup", "abschnitt": "backup", "state": "warn",
           "msg": "letztes Backup vor 4 Tagen", "seit": 1796900000, "zuletzt": 1797201836}},
 "behoben": [{"section": "Sicherheit", "abschnitt": "sicherheit", "state": "warn", "msg": "keine Firewall aktiv",
              "seit": 1796000000, "zuletzt": 1796100000, "bis": 1796200000}]}
```

### `health.py` → `~/.cache/quickshell/health.json`

`doctor` = `results` von oben, `doctorMs` = `dauer_ms`; dazu Updates aus dem Cache der Leiste und Arch-News seit dem
letzten Update. Beispiel und Vertragstest: `[gesundheit]` in `tests/qs_ausgaben.toml`, `tests/test_qs_ausgaben.py`.
