# dotFiles

Arch Linux · Hyprland (Lua-Config) · Quickshell-Oberfläche · Matugen-Farben aus dem Wallpaper · ThinkPad T470

Verwaltet mit **GNU stow**: jedes Verzeichnis hier ist ein Paket, dessen Inhalt nach `$HOME` gespiegelt wird.
`~/.config/hypr` ist z. B. ein Symlink auf `hypr/.config/hypr` in diesem Repo – Änderungen landen direkt hier.
Immer mit Ziel aufrufen: `stow --target="$HOME" <paket>` (ohne Ziel verlinkt stow ins Elternverzeichnis des Repos).

## Pakete

| Paket | Ziel | Inhalt |
|---|---|---|
| `hypr` | `~/.config/hypr` | Hyprland (Lua), hyprlock (Rückfall), hypridle |
| `quickshell` | `~/.config/quickshell` | gesamte Oberfläche (QML), siehe unten – früher AGS: `git checkout ags-final` |
| `matugen` | `~/.config/matugen` | Farb-Templates für alle Apps, `wallthemes.toml`, Timer für Hell/Dunkel und Nachtlicht |
| `fontgen` | `~/.config/fontgen` | Schrift-Profile (wie Matugen, nur für Schriften) |
| `alacritty` | `~/.config/…` | Terminal |
| `nvim` | `~/.config/nvim` | AstroNvim v5 |
| `tmux` | `~/.config/tmux` | tmux-Config + Keybinds (auch im Drop-down-Terminal) |
| `gtk` | `~/.config/…` | GTK-3/4-Einstellungen (Farben/Schrift kommen von Matugen/fontgen) |
| `scripts` | `~/.config/scripts`, systemd | `log.sh` – gemeinsames Logging nach `~/.logs/<tool>/`; `notify-failure@.service` – meldet scheiternde Dienste; `dotdoctor-watch.timer`; `dotdoctor-bericht.timer` – sonntags Wochenbericht per `fernmeldung`; `abnahme-auto.timer` – wöchentlich `abnahme lauf --ja --alle` |
| `pacman` | `~/.config/pacman` | `makepkg.conf`: keine `-debug`-Pakete bei AUR-Builds |
| `zsh`, `git` | `~` | Shell, Git |
| `bin` | `~/.local/bin` | eigene Werkzeuge, siehe unten |
| `backup` | `~/.config/backup`, systemd | restic-Backup von `~` (täglich), Prüfung per Stichproben-Wiederherstellung (monatlich) |
| `session` | `~/.config/session`, systemd | offene Programme merken und nach dem Login wiederherstellen |
| `fernmeldung` | `~/.config/fernmeldung` | Einstellungen der Fernmeldung (Zieltyp, was gemeldet wird, Sperrfrist) – Adressen/Tokens nur im Schlüsselbund |

Nicht gestowt:

| Ordner | Zweck |
|---|---|
| `system/` | Dateien für `/etc` (greetd + ReGreet-Login, PAM-Keyring-Unlock, Akku-Ladegrenzen, Timeshift, Firewall `nftables` – eingehend zu, Docker-Tabellen bleiben unberührt; Kernel-Härtung per `sysctl.d`, sshd nur mit Schlüssel) – `install.sh --system`; Zuordnung Datei → Ziel in `system/MANIFEST` (`wenn=<merkmal>`: nur auf passender Hardware, z. B. Akku-Ladegrenzen nur mit `akku-ladegrenze`), zu aktivierende Dienste/Timer in `system/UNITS` (beides liest auch `dotdrift`) |
| `home-templates/` | Dateien für `~`, deren Format `~` nicht auflöst (qt5ct/qt6ct): `install.sh` legt sie einmalig an und ersetzt `@HOME@` durch das echte `$HOME`; danach schreiben fontgen/qt5ct hinein |
| `packages/` | `pkglist.txt` (Repos), `aur.txt`, `flatpak.txt` – gepflegt mit `dotdrift pakete --write`; `hw/<merkmal>.txt`: Treiber/Microcode je Hardware-Merkmal (`hwprofil`, von Hand gepflegt); `ignore.txt`: bewusst nur lokal installierte Pakete; `befehle.txt`: aufgerufene Programme → Paket |
| `hooks/` | `pre-commit`: Secret-Check (Repo ist öffentlich) – blockiert u. a. Tokens, Schlüssel, private Kalender-Adressen; Muster in `secrets.conf`, die nutzt auch `dotdrift home` (✗ in dotdoctor, wenn ein Programm Zugangsdaten über einen stow-Link ins Repo geschrieben hat) |
| `docs/` | `ABNAHME.md` + `abnahme.toml` – Prüfungen, die nur auf dem echten Rechner gehen (`abnahme`); `WIEDERHERSTELLUNG.md` – Neuaufbau von Null, Daten zurückholen, Rollback, Login-Probleme; `SICHERHEIT.md` – Firewall, Härtung, was `dotdoctor --sicherheit` prüft, Laptop verloren; `DOTDOCTOR.md` – Abschnitte, Laufzeit, Verlauf und JSON-Vertrag von `dotdoctor` (geprüft von `tests/test_dotdoctor_vertrag.py`) |
| `tests/` | Unit-Tests der Python-Skripte (Kalender/iCal, Obsidian-Termine, Tastenkürzel, Nachrichten-Feeds, Systemupdate, Mail-Kopfzeilen) von `backup`/`unit-failed` gegen Attrappen in `tests/fakes/`, `install.sh` in einem Wegwerf-`$HOME` (Probelauf, Konflikte, zweiter Lauf ändert nichts), `log.sh`, `sysupdate` (Vorabprüfung, Lauf mit yay-Attrappe, `.pacnew`-Abgleich, Verlauf/Zurücksetzen aus pacman.log), `wallthemes`/`fontgen` (Config-Bearbeitung, Argumentprüfung, Sonnenstand) ohne matugen/fc-list, statische Prüfung der systemd-Units – laufen in `./check.sh` |

## Oberfläche (Quickshell)

Alle Tastenkürzel zeigt **SUPER+/** (wird aus `hypr/.config/hypr/keybinds.lua` gelesen). Die wichtigsten:

| Taste | Funktion |
|---|---|
| SUPER+R / SUPER+W | Launcher (Apps, `12*3`, `:emoji`, `>befehl`, `g suche`, Aktionen) / Wallpaper wählen |
| SUPER+S | Quick Settings – Unterseiten WLAN, Bluetooth, Audio, Kacheln Nachtlicht und Hell/Dunkel |
| SUPER+B | Dashboard rechts – Widgets frei wählbar (Wetter, Nachrichten nach Themen, Termine, E-Mail, Twitch, System, Gesundheit, Akkus …) |
| SUPER+I | Einstellungen – Farben, Schrift, Dashboard, Nachrichten, Leiste, Fokus, Kalender, Konten |
| SUPER+K / SUPER+Shift+K | Kalender / große Monatsansicht mit „+ Termin“ |
| SUPER+Tab | Fensterübersicht mit Live-Vorschau |
| SUPER+A | Benachrichtigungszentrale |
| SUPER+Shift+V | Zwischenablage-Verlauf |
| SUPER+` | Drop-down-Terminal (tmux) |
| SUPER+Shift+P | Fokus-Timer (Pomodoro, „Nicht stören“ während Fokus) |
| Druck / Shift+Druck / Strg+Druck | Screenshot Bereich / Fenster / Bildschirm (`satty` zum Markieren) |
| Alt+Druck | Bildschirmaufnahme starten/stoppen (`wf-recorder`) |
| SUPER+L | Sperren (Quickshell, Rückfall hyprlock) |

Einstellungen der Oberfläche stehen in `quickshell/.config/quickshell/config.json` (versioniert).
**Private Daten liegen bewusst nicht im Repo:**

| Was | Wo |
|---|---|
| Kalender-Adressen (iCal, geheim) | `~/.local/share/quickshell/calendars.json` (Rechte 600) |
| Postfächer | `~/.local/share/quickshell/mail.json` (Rechte 600) |
| Mail-Passwörter, Twitch-API, restic | Schlüsselbund (`secret-tool`, Dienste `qs-mail`, `qs-twitch`, `restic`) |
| eigene Termine | Obsidian-Vault, Ordner `Termine/` (Notizen, Format wie Plugin „Full Calendar“) |

## Eigene Werkzeuge (`bin`)

| Befehl | Zweck |
|---|---|
| `wallthemes` | Matugen mit Cache pro Wallpaper; `state`/`set`/`pick`, `auto on\|off` (Hell/Dunkel nach Sonnenstand) |
| `fontgen` | Schrift-Profile systemweit setzen (`use`, `size`, `state`) |
| `nightlight` | Blaulichtfilter (hyprsunset) nach Sonnenstand, sanfter Übergang |
| `dotdoctor` | Gesundheits-Check des ganzen Setups (Abschnitte, Exit-Codes, JSON-Vertrag: [docs/DOTDOCTOR.md](docs/DOTDOCTOR.md)) inkl. Backup-Alter und -Prüfung und Abweichungen Rechner ↔ Repo (aus `dotdrift`) und fehlende Programme aus `packages/befehle.txt` (mit Installationsbefehl, `--programme`: nur dieser Teil); Abnahme-Stand aus `abnahme` (offen, ✗, ↻ wieder offen; `--abnahme`: nur dieser Teil); Hardware aus `hwprofil` (`--hardware`: Treiber/Microcode aus `packages/hw/` installiert, Grafik ohne Kerneltreiber oder mit nouveau, VA-API-Treiber fehlt, Hardware seit dem letzten Hyprland-Start geändert = Umzug auf ein Ersatzgerät; die Wache meldet das); Sicherheit (`--sicherheit`: Firewall, offene Ports, sshd, Plattenverschlüsselung, Rechte von `~/.ssh`/`~/.gnupg`/Kontodateien, SSH-Schlüssel ohne Passphrase, automatische Sperre, bekannte Lücken in installierten Paketen per `arch-audit` – ✗ bei kritisch/hoch mit verfügbarem Update; `--rechte` schließt zu offene Rechte); `--json` fürs Dashboard (Befunde mit hinterlegter Reparatur tragen `aktion`, Laufzeit je Abschnitt unter `abschnitte`), `--updates`; die Abschnitte laufen parallel (Ausgabe in fester Reihenfolge, `--seriell` zur Fehlersuche), `--nur sich,back` prüft nur einzelne (`--liste`), `--zeiten` zeigt die langsamsten; `--verlauf` zeigt, seit wann Befunde offen sind und was zuletzt behoben wurde (`~/.local/state/dotdoctor/verlauf.json`, fortgeschrieben von jedem Lauf im Terminal, im Dashboard und vom Wochenbericht – nicht von der Wache, die nur einen Teil prüft; „seit …“ auch im Dashboard und im Wochenbericht); hängende Befehle brechen nach 30 s ab (⚠), eine abstürzende Prüfung wird zum ✗ statt dotdoctor abzubrechen; `--aktionen` zeigt zu jedem offenen Befund den Befehl, der ihn behebt (Katalog `AKTIONEN`/`REGELN` in `dotdoctor`), `--beheben <aktion>` führt ihn aus (Rückfragen/sudo im eigenen Terminal, Verlauf in `~/.local/state/dotdoctor/aktionen.jsonl`), `--beheben sicher` alle ohne Rückfrage; im Dashboard-Widget „Gesundheit“ (SUPER+B) hat jeder solche Befund einen Knopf „Beheben“ (󰖷 läuft direkt und prüft danach neu, 󰆍 öffnet ein Terminal); `--notify` = Wache (`dotdoctor-watch.timer`, meldet nur neue Probleme inkl. abgeschalteter Firewall, neuer Sicherheitslücken und fehlgeschlagener Abnahme-Prüfungen, Abweichungen höchstens wöchentlich, zusätzlich per `fernmeldung` aufs Handy; Befunde mit Aktion bekommen in der Benachrichtigung einen Knopf „Beheben“ und in der Handy-Meldung den Befehl; Selbstheilung: in `~/.config/dotdoctor/heilen.toml` freigegebene sichere Aktionen (`[heilen] aktionen = ["fern-nachsenden", "hwprofil", "dienst-neustart"]`, Vorgabe: keine) führt die Wache selbst aus – je Aktion höchstens 1×/Tag, nach Fehlschlag 3 Tage Pause, dann wird gemeldet; von Hand: `--heilen`); Abschnitt „Fernmeldung“ (eingerichtet, Warteschlange hängt, Meldung abgelehnt, Totmannschalter); Abschnitt „Zugänge“ (`--nur zugaenge`, aus `zugaenge`: fehlende Schlüsselbund-Einträge, GPG läuft ab, gh-Token im Klartext, restic-Passwort nicht als außerhalb gesichert bestätigt, Notfallkarte veraltet, vergessene Schlüssel bei GitHub – mit Beheben-Knöpfen; die Wache meldet davon nur GPG-Ablauf und vergessene GitHub-Schlüssel und fragt GitHub höchstens einmal am Tag); `--bericht` = Wochenbericht aufs Handy (`dotdoctor-bericht.timer`, sonntags: „alles grün“ oder die offenen Probleme + Backup/Systemupdate) |
| `dotdrift` | Was weicht zwischen Rechner und Repo ab? `pakete`: installierte Pakete gegen `packages/*.txt` (`packages/ignore.txt` für Rechner-Eigenes); `etc`: `/etc` gegen `system/` mit Diff und `.pacnew`-Hinweis; `dienste`: Timer/Dienste aus `system/UNITS` aktiv?; `home`: nicht committete Dateien in den stow-Paketen, nicht verlinkte Dateien, tote Links; `<bereich> --write` übernimmt den Stand des Rechners ins Repo; `--json` |
| `dotupdate` | Repo sicher auf den Stand von `origin` bringen: holt, zeigt neue Commits, nur fast-forward (bricht bei lokalen Änderungen oder ungepushten Commits ab), dann `install.sh --dry-run` und nur bei „keine Konflikte“ `install.sh`; `--check` zeigt nur, ob es etwas Neues gibt (Exit 10); geänderte `system/`, `packages/` → Hinweis, `--yes` führt `install.sh --system`/`--packages` gleich mit aus; Hinweise bei geänderter Hyprland-/Quickshell-Config |
| `sysupdate` | Arch-Systemupdate mit Vorabprüfung: pacman-Sperre, Netzteil/Akku, freier Platz auf `/` und `/boot`, Arch-News seit dem letzten Update (✗ bei „manual intervention“, bis `--gelesen`), Timeshift-Snapshot, offener Neustart; dann `yay -Syu` + `flatpak update`, danach neue `.pacnew`/`.pacsave`, Neustart nötig, fehlgeschlagene Dienste. `--check` (`--json`) prüft nur. `sysupdate pacnew` gleicht `.pacnew`/`.pacsave` einzeln ab (Diff; übernehmen, behalten, mit `nvim -d` zusammenführen); bei Dateien aus `system/MANIFEST` gegen die Repo-Version (Repo bleibt oder Paketversion ins Repo holen). `sysupdate verlauf` zeigt die letzten pacman-Transaktionen (von → nach), `sysupdate zurueck [paket …]` setzt Pakete (ohne Angabe: die ganze letzte Transaktion) aus dem Paket-Cache auf die Version davor zurück. `dotdoctor` zeigt im Abschnitt „Systemupdate“ das Alter des letzten Updates (⚠ ab 30 Tagen) und einen fehlgeschlagenen `sysupdate`-Lauf (✗, bis ein späteres Update durchläuft); die Wache meldet ihn. Klick auf die Update-Anzeige in der Leiste startet es; letzter Lauf in `~/.local/state/sysupdate/last.json` |
| `qs-check` | Quickshell-QML aus dem Repo prüfen, bevor es live geht: qmllint mit den installierten Quickshell-Typen (+ JS, das Qt nicht kennt) und (mit `pyside6`) der Prüfstand – Start, Zustand „belebt“ mit Beispieldaten und mit falschen Antworten der Skripte, alle Panels/IPC-Funktionen (`tests/qs_lint.py`, `tests/qs_sim.py`); `--schnell` nur Lint. Läuft automatisch in `qs-restart` und in `dotupdate`, wenn sich `quickshell/` geändert hat |
| `abnahme` | Abnahme auf dem echten Rechner: Prüfungen aus `docs/abnahme.toml` (Befehl + erwartete Ausgabe + ggf. Frage) der Reihe nach durchgehen, Ergebnis mit Repo-Stand merken; ändert ein späterer Commit die geprüften Dateien, ist die Prüfung wieder offen (↻). `lauf [bereich\|id]`, `--ja` nur Unbedenkliches, `zeige`, `setze`, `bericht` (Markdown mit `TODO-ERLEDIGT`), `kurz` (eine Zeile, zeigt `dotupdate` nach dem Update). `abnahme-auto.timer` lässt die unbedenklichen Prüfungen wöchentlich neu laufen, neue Fehlschläge meldet die dotdoctor-Wache. Anleitung: [docs/ABNAHME.md](docs/ABNAHME.md) |
| `hwprofil` | Auf welcher Hardware laufe ich? Liest nur `/sys`/`/proc`: Prozessor, Grafik (Intel/AMD/NVIDIA), Akkus mit Ladegrenze, eingebauter Bildschirm, Helligkeitsregler, ThinkPad → Merkmale (`hwprofil merkmale`, `hat <merkmal>`, `--json`). `install.sh --packages` installiert dazu `packages/hw/<merkmal>.txt` (Microcode, Grafiktreiber); `hwprofil speichern` (bei jedem Hyprland-Start) legt das Profil nach `~/.local/state/hwprofil/` – daraus nehmen Hyprland (`hw.lua`: VA-API-/NVIDIA-Umgebung, eingebauter Bildschirm, Helligkeitstasten) und Quickshell (`services/Hardware.qml`: Helligkeitsregler, Akku-Namen) ihre Werte; falsch erkannt → `~/.config/hwprofil/merkmale` (`+merkmal`/`-merkmal`) |
| `fernmeldung` | Ausfälle aufs Handy: `senden` an ntfy, Gotify oder einen Webhook (Adresse/Token im Schlüsselbund, `einrichten`); offline → Warteschlange, die beim nächsten Senden bzw. `nachsenden` nachgeschickt wird; gleiche Meldung höchstens alle 6 h; `details = false` schickt nur Titel. `puls <name> [start\|ok\|fehler\|code]` = Lebenszeichen an einen Totmannschalter (healthchecks.io/selbst gehostet, Slug-Pings): bleibt es aus, meldet sich der Dienst – auch wenn der Laptop weg ist. `test`, `status [--json]` |
| `zugaenge` | Welche Zugänge liegen auf diesem Gerät? Inventar aus [docs/zugaenge.toml](docs/zugaenge.toml) – nur ob da und Eckdaten, nie Werte: Schlüsselbund-Einträge (restic, Backup-Ziel, Postfächer aus `mail.json`, Twitch, Fernmeldung), SSH-Schlüssel (Typ, Fingerabdruck, Passphrase, Alter), GPG-Schlüssel (Ablauf ⚠ ab 30 Tagen), gh-Anmeldung (Token im Klartext?), Kalender-Adressen, Klartext-Dateien (`~/.git-credentials`, `~/.netrc`). `zeige <id>`: wofür, wie widerrufen, wie erneuern; `github`: SSH-/GPG-Schlüssel dieses Geräts gegen die bei GitHub hinterlegten (wo hinterlegt, zuletzt benutzt; Schlüssel bei GitHub ohne Gegenstück hier, ⚠ wenn seit einem Jahr unbenutzt oder seit 90 Tagen nie benutzt – mit `gh ssh-key delete <id>`), höchstens einmal am Tag gefragt (`--frisch`); `notfall`: Notfallkarte „Gerät verloren“ – was in welcher Reihenfolge sperren (Links, Konten, Fingerabdrücke, `gh ssh-key delete <id>`) und was zum Wiederherstellen nötig ist, ohne Passwörter, nach `~/.local/state/zugaenge/notfallkarte.md` (`--diff`: was hat sich geändert); `bestaetigt <id>` vermerkt, dass restic-Passwort/Backup-Ziel-Zugang auch außerhalb liegen (⚠ ohne Bestätigung oder nach einem Jahr), `bestaetigt notfallkarte`, dass die aktuelle Karte abgelegt ist (⚠, sobald sie veraltet); `erneuern ssh [name] [--probe]`: SSH-Schlüssel austauschen – neuer ed25519-Schlüssel mit zufälliger Passphrase nur im Schlüsselbund, bei GitHub hinterlegen, Anmeldung testen, erst dann tauschen (alter → `~/.ssh/archiv/`, bei GitHub nach Rückfrage entfernt; scheitert etwas vorher, bleibt alles beim Alten); `--json` |
| `session` | offene Programme merken/wiederherstellen |
| `backup` | restic-Backup von `~`; `backup verify` stellt Stichproben probeweise wieder her (monatlich); neuer Rechner: `backup anbinden` (vorhandenes Backup, Passwort wird geprüft), `backup zurueckholen [--probe]` holt die Pfade aus `~/.config/backup/restore.list` nach `~` (Vorhandenes und Dotfiles-Links bleiben) |
| `unit-failed` | Benachrichtigung mit Log-Zeilen, wenn ein eigener Dienst scheitert (`OnFailure=notify-failure@%n.service`) |
| `akku` | Akku-Ladegrenzen (`schonen` 75–80 %, `voll`) |
| `lock` | Sperren: Quickshell, wenn bereit – sonst hyprlock |
| `dropdown` | Drop-down-Terminal ein-/ausblenden |

Windows-PC: eigenes Repo [dotfiles-windows](https://github.com/A11myt/dotfiles-windows) – dort `wintheme` (Matugen für Windows, gleiche Farben).

## Installation

Frisches Arch (archinstall, Profil *minimal*, Benutzer mit sudo) – ein Befehl, unterbrechbar, ein zweiter Aufruf macht
beim ersten offenen Schritt weiter (`bootstrap.sh status`, `--probe`, `--ab <schritt>`, `--ja`):

```bash
curl -fsSL https://raw.githubusercontent.com/A11myt/dotFiles/main/bootstrap.sh | bash
```

`bootstrap.sh` prüft die Voraussetzungen, installiert git/base-devel, klont nach `~/Workspace/Github/dotfiles`
(`--dir` für woanders), zeigt den Probelauf von `install.sh`, fragt bei Konflikten in `~` nach und installiert dann
mit `--packages --system`. Danach neu starten, anmelden und `bootstrap.sh` noch einmal aufrufen: Der Schritt „daten“
fragt das restic-Ziel und -Passwort ab und holt die Daten zurück (`backup anbinden`, `backup zurueckholen`,
`--ohne-daten` lässt ihn aus), am Ende läuft `dotdoctor`. Was danach noch von Hand offen ist (Schlüsselbund,
zurückgeholte Daten, Konten, Wallpaper, erster eigener `backup run`/`backup verify`), zeigen `bootstrap.sh status`
und `dotdoctor` im Abschnitt „Neuaufbau“ (`dotdoctor --neuaufbau`: nur dieser, Exit 1 solange offen). Sobald alles
erledigt ist, verschwindet der Abschnitt; bewusst Offenes abhaken: `bootstrap.sh fertig`. Fehlt ein Programm, das
Config oder Skripte aufrufen (`packages/befehle.txt`), meldet das `bootstrap.sh status` bzw. `dotdoctor --programme`
samt `pacman`/`yay`-Befehl. Von Hand geht es so:

```bash
git clone git@github.com:A11myt/dotFiles.git ~/Workspace/Github/dotfiles
cd ~/Workspace/Github/dotfiles
./install.sh --dry-run --packages --system   # Probelauf: zeigt Konflikte und geänderte Systemdateien
./install.sh --packages --system     # ohne Flags: nur stow + Hook + Farbschema; darf beliebig oft laufen
dotdoctor                            # danach: ist alles grün?
dotdrift                             # stimmt der Rechner mit dem Repo überein?
```

Laptop weg, Firewall-Ausnahme, ⚠ unter „Sicherheit“: **[docs/SICHERHEIT.md](docs/SICHERHEIT.md)**.
Platte tot, Update kaputt, Login hängt: **[docs/WIEDERHERSTELLUNG.md](docs/WIEDERHERSTELLUNG.md)** (Neuinstallation,
restic-Restore, Timeshift-Rollback, greetd/Schlüsselbund).

Matugen-Farbdateien sind nicht versioniert (ändern sich mit jedem Wallpaper); `install.sh` erzeugt ein Startschema (nur, wenn noch keins da ist),
danach Wallpaper mit `SUPER+W` wählen. Kalender, Postfächer und Twitch einmal unter SUPER+I einrichten.

## Alltag

```bash
stow --target="$HOME" -n -v <paket>  # Probelauf
stow --target="$HOME" <paket>        # verlinken  ·  stow --target="$HOME" -D <paket>  entlinken
dotdrift                             # was fehlt im Repo / ist veraltet? (Pakete, /etc …)
dotdrift pakete --write              # Paketlisten auf den Stand des Rechners bringen, dann git diff packages/
dotdrift etc --write                 # in /etc geänderte Systemdateien ins Repo holen, dann git diff system/
dotdrift dienste --write             # von Hand aktivierte Repo-Timer in system/UNITS eintragen
qs-restart                           # Oberfläche neu starten, vorher qs-check --schnell (Log: ~/.logs/quickshell.log)
qs-check                             # QML prüfen: Lint + Prüfstand (Fehler mit Datei:Zeile und auslösendem Schritt)
sysupdate                            # Systemupdate mit Vorabprüfung (Arch-News, Akku, Platz, Snapshot) und Bericht
sysupdate --check                    # nur prüfen, ob etwas gegen ein Update spricht
sysupdate pacnew                     # .pacnew/.pacsave abgleichen (Repo-Dateien aus system/ gegen das Repo)
sysupdate verlauf                    # was haben die letzten Updates geändert?
sysupdate zurueck <paket>            # Paket auf die Version vor dem letzten Upgrade (aus dem Paket-Cache)
abnahme                              # was ist auf diesem Rechner noch nicht abgenommen? abnahme lauf geht es durch
```

## Fernmeldung (Ausfälle aufs Handy)

Was die Wache (`dotdoctor --notify`), `unit-failed` (fehlgeschlagene Dienste) und `backup` melden, geht zusätzlich
zur Desktop-Benachrichtigung per `fernmeldung` aufs Handy – nur, wenn eingerichtet:

```bash
fernmeldung einrichten     # Adresse (z. B. https://ntfy.example.org/<geheimes-thema>), Token, Puls-Adresse → Schlüsselbund
fernmeldung test           # kommt es an?
fernmeldung status         # Warteschlange, letzter Erfolg/Fehler, letzte Pulse
```

- **Ziel** (`[ziel] art` in `fernmeldung/.config/fernmeldung/config.toml`): `ntfy` (Thema in der Adresse, optional
  Token), `gotify` (Server-Adresse + App-Token), `webhook` (POST mit JSON) oder `aus`. Adressen/Tokens stehen nie im
  Repo. `details = false` schickt nur Titel (für fremde Server).
- **Was** (`[melden]`): `wache = "fail"` (nur neue ✗, Vorgabe) / `"warn"` / `"aus"`; `dienste = true`;
  `bericht = true` (sonntags ein Wochenbericht – auch ein Lebenszeichen, wenn alles grün ist). Die Wache schickt eine
  Sammelmeldung je Lauf, gleiche Meldungen höchstens alle `sperre_stunden`. In der Oberfläche: SUPER+I → Konten →
  „Fernmeldung“ (Status, Testmeldung, Einrichten).
- **Offline**: Meldungen landen in `~/.local/state/fernmeldung/warteschlange.json` und gehen beim nächsten
  Senden/Wachlauf raus (`warteschlange_tage`); hängen sie länger als einen Tag, zeigt das `dotdoctor` (Abschnitt
  „Fernmeldung“, auch abgelehnte Meldungen = falsches Token).
- **Totmannschalter**: `backup`, `backup-verify` und `dotdoctor-watch` schicken bei Start und Ende einen Puls
  (`fernmeldung puls <dienst> start|--systemd`, Log-Zeilen des Laufs bei Fehlschlag) an healthchecks (healthchecks.io
  oder selbst gehostet). Puls-Adresse = `https://hc-ping.com/<ping-key>`; die Checks legen sich beim ersten Puls selbst
  an. Danach im healthchecks-Konto einstellen – so meldet healthchecks auch, wenn der Laptop gar nichts mehr sagt:

  | Check | Periode | Gnadenfrist | bedeutet bei Alarm |
  |---|---|---|---|
  | `dotdoctor-watch` | 12 Stunden | 3 Tage | Laptop seit Tagen aus/ohne Netz – oder die Wache ist tot |
  | `backup` | 1 Tag | 3 Tage | kein Backup (auch: lange nur auf Akku, `ConditionACPower`) |
  | `backup-verify` | 30 Tage | 10 Tage | Backup-Prüfung läuft nicht mehr |

## Prüfen

```bash
./check.sh   # Shell-/Python-/Lua-Syntax, shellcheck, luacheck, JSON/TOML, QML (qmllint + Prüfstand), STOW_PKGS, system/MANIFEST + UNITS, Selbsttest des Secret-Hooks
```

Fehlt ein optionales Werkzeug (`shellcheck`, `luacheck`, `pyflakes`, `qmllint`, `stow`), wird der Teil übersprungen.

**Arch-Probe** (`./check.sh --arch`, braucht Netz): `tests/archprobe.py` holt das offizielle Arch-Bootstrap-Archiv
(sha256 gegen die Prüfsummen des Spiegels) nach `~/.cache/dotfiles-archprobe` und betritt es per `unshare` – ohne
root, VM oder Docker, also auch auf der claude-box oder einem anderen Linux. Dort läuft echtes pacman mit Arch-Schlüsselbund und
der `pacman.conf` aus `system/`:

- `archprobe.py pakete` löst `packages/pkglist.txt` vollständig auf (fehlende/umbenannte Namen, Konflikte zwischen
  den Paketen samt Abhängigkeiten, auch über `provides` und mit Versionsgrenzen) und prüft `packages/aur.txt` gegen das
  AUR (fehlt, inzwischen in den offiziellen Repos, verwaist, als veraltet markiert) und `packages/flatpak.txt` gegen
  Flathub (fehlt; ⚠ eingestellt). So fiel auf, dass `steam` und
  `lib32-*` multilib brauchen, das ein frisches archinstall oft aus hat – `install.sh --packages` kopiert deshalb die
  `pacman.conf` aus dem Repo zuerst, wenn ihr Repos fehlen.
- Dabei löst `archprobe.py pakete` auch `pkglist.txt` zusammen mit jeder Liste aus `packages/hw/` auf (und mit allen
  zusammen, wie ein Hybrid-Laptop). So fiel auf, dass `pkglist.txt` allein `nvidia-utils` als Vulkan-Treiber zieht –
  `install.sh` installiert die Hardware-Pakete deshalb in derselben Transaktion.
- `archprobe.py befehle` prüft `packages/befehle.txt` gegen die Dateilisten der Repos (`pacman -F`, kein
  Installieren nötig): liefert das genannte Paket den Befehl wirklich, und ist es nach dem Neuaufbau da (Grundsystem +
  `pkglist.txt` samt Abhängigkeiten)? AUR-Pakete, deren Befehl es inzwischen auch in den Repos gibt, sind ein ⚠
  (z. B. `matugen`). So fiel auf, dass `gtk-update-icon-cache` ein eigenes Paket geworden ist.
- `archprobe.py system` installiert in einer Wegwerf-Kopie des Rootfs die nötigen Pakete (Paket-Cache in
  `~/.cache/dotfiles-archprobe/pkg`), lässt `install.sh --system` zweimal laufen (der zweite Lauf darf nichts mehr
  ändern) und prüft `/etc` mit den echten Programmen: `nft -c -f /etc/nftables.conf`, `sshd -t` mit der Härtung,
  PAM-Module und eingebundene Dateien von `/etc/pam.d/greetd`, sysctl-Schlüssel, Dienste aus `system/UNITS`
  aktiviert, `systemd-analyze verify`. `sudo` ist dort eine Attrappe (man ist schon root); Besitzer (`install -o/-g`)
  lassen sich im User-Namespace nicht setzen und werden nur gemeldet.
- `archprobe.py home` lässt `install.sh` als Benutzer in einem leeren `$HOME` laufen (echtes stow von Arch; der
  zweite Lauf darf nichts ändern), prüft, dass `~/.config`, `~/.local`, `~/.local/share` und `~/.local/state` echte
  Ordner bleiben, die eigenen User-Units mit `systemd-analyze verify` und dass `dotdoctor` (auch `--json`), `dotdrift
  --json`, `abnahme kurz`, `wallthemes`/`fontgen`/`nightlight state` und `sysupdate --check --json`, `hwprofil` (auch `speichern`) auf dem frischen
  System nicht abstürzen (Befunde sind dort normal). So fiel auf, dass stow in einem frischen `$HOME` `~/.local` als
  Ganzes ins Repo verlinkt hätte (Kalender-Adressen, Schlüsselbund und Backup-Stand wären im Arbeitsbaum gelandet) –
  `install.sh` legt diese Ordner jetzt vorher an und warnt bei einem gefalteten Link. Außerdem zeigte `dotdoctor` ohne
  `xdg-utils` „✓ Links öffnen mit … command not found“ und ohne erreichbares systemd dessen Fehlermeldungen als
  „fehlgeschlagene Dienste“.
- `archprobe.py bootstrap [--voll]` spielt den Neuaufbau als frischer Benutzer durch: `bootstrap.sh` per Pipe wie
  bei `curl | bash`, Klon von einer `file://`-URL mit dem Arbeitsstand, `git`/`base-devel` mit echtem pacman; der
  erste Aufruf muss auf Neustart/Login warten, der zweite (`--ohne-daten`) abschließen, `bootstrap.sh status` alles
  erledigt zeigen. Ohne `--voll` mit `--nur-links` (läuft in `./check.sh --arch`); `--voll` installiert die ganze
  `pkglist.txt` mit echtem pacman (~3 GB, Paket-Cache bleibt; findet Datei-Konflikte und scheiternde Hooks), AUR und
  Flatpak nur als Attrappe (makepkg läuft nicht als root, Flatpaks wären mehrere GB).
- `archprobe.py shell [befehl]` – Shell im Container (zum Nachsehen: `pacman -Si …`).

**Prüfstand für die Desktop-Config** (läuft in den Unit-Tests, ohne Hyprland/Quickshell):

- `tests/hl_sim.lua` – Attrappe der Hyprland-`hl`-API. `tests/test_hypr_config.py` lädt damit `hyprland.lua` und die
  Greeter-Config (mit 0/1/2 externen Monitoren, mit und ohne Matugen-Farben), löst `hyprland.start`/Monitor-Ereignisse
  und Gesten aus und meldet Laufzeitfehler, Tippfehler in `hl.*`/`hl.dsp.*`, falsche Argumente, doppelt belegte Tasten,
  aufgerufene `~/.local/bin/…`-Dateien, die es nicht gibt, und unbekannte `hl.dsp`-Aktionen in Skripten/QML.
  Von Hand: `lua5.1 tests/hl_sim.lua hypr/.config/hypr hyprland.lua` (eine JSON-Zeile je Taste/Befehl/Fehler).
  Neue Hyprland-Funktionen in `hl_sim.lua` eintragen.
- `tests/qs_lint.py` – qmllint über das ganze Quickshell-QML **mit den echten Quickshell-Typen**: vom Rechner
  (`/usr/lib/qt6/qml/Quickshell`) oder aus dem gepinnten Arch-Paket (einmaliger Download nach
  `~/.cache/dotfiles-qmllint`, sha256 geprüft). Baut die `qs.*`-Module nach (je Ordner eins, `pragma Singleton`) und
  flickt Typdateien, an denen qmllint sonst scheitert. Fehler (Test rot): Syntax, kaputte Importe, unbekannte
  Eigenschaften/Funktionen eigener Singletons und von Quickshell-Typen, unbekannte Namen (ReferenceError), falsche
  Typen. Stil (unqualifizierter Zugriff, ungenutzte Importe …) nur mit `--alle`; bekannte Fehlalarme mit Begründung in
  `KNOWN_FALSE`. Außerdem Fehler: JavaScript, das Qts Engine nicht kennt (`UNSUPPORTED_JS`: `flatMap`, `flat`, `at`,
  `replaceAll`, `findLast`, `toSorted`, `Object.fromEntries`, benannte RegExp-Gruppen …) – qmllint schweigt dazu,
  zur Laufzeit gibt es einen TypeError (Zeile mit `qs-js-ok` ausnehmen). `tests/test_qml_lint.py` prüft per
  Gegenprobe, dass eingebaute Tippfehler auffallen, und gleicht die Liste mit der Engine von PySide6 ab.
  Braucht `qmllint` (`qt6-declarative`, sonst `pip install PySide6-Essentials`) und `zstd`; fehlt beides, übersprungen.
- `tests/qs_sim.py` – startet die ganze Oberfläche (`shell.qml`) in einer echten QML-Engine (PySide6, ohne Bildschirm)
  mit **Attrappen aller Quickshell-Typen**: `tests/qs_stubgen.py` erzeugt sie aus denselben Typdateien wie der Lint
  (Eigenschaften, Signale, Methoden, Enums ohne Funktion), Typen mit Verhalten stehen in `tests/qs_sim/` (`Process`
  startet nichts und meldet nur den Befehl, `FileView` liest echt, `Variants`/`ScriptModel` erzeugen Delegaten,
  `*.mixin` ergänzt erzeugte Typen). Gemeldet werden Laufzeitfehler beim Start (TypeError, ReferenceError, falsche
  Werte), fehlende Komponenten und eigene Funktionen/Eigenschaften, die ein finales Qt-Mitglied verdecken und deshalb
  still ignoriert werden. `--klicken` ruft danach jede `IpcHandler`-Funktion auf wie `qs ipc call` (alle Panels und
  Seiten auf und zu, Launcher-Suche, Kalender-Monat, Sperre …), `--zustand leer|belebt` setzt vorher einen Zustand
  (`STATES`: fast leerer Akku, Musik, Bluetooth-Kopfhörer, Lautsprecher/Mikrofon, Fenster/Arbeitsflächen, Apps,
  Tray, WLAN, eine Benachrichtigung – mit Gegenprobe, ob er ankommt). Jede gestartete `Process`/`execDetached`-Zeile
  wird geprüft: Repo-Skripte müssen existieren, Programme in `packages/befehle.txt` stehen (auch zur Laufzeit
  zusammengesetzte Befehle). Nebenwirkungsfreie Repo-Skripte (`RUN_SCRIPTS`: `keybinds.py`, `sysstat.sh`,
  `slowstat.sh`) laufen wirklich, ihre Ausgabe geht an das QML (Exit ≠ 0 ist ein Fehler); alle anderen Befehle
  startet die Attrappe nicht. Im Zustand „belebt“ bekommen Befehle mit **Beispielausgabe** (`tests/qs_ausgaben.toml`:
  Wetter, Vorhersage, Updates, Wallpaper, wallhaven, Zwischenablage, Soundkarten, Nachrichten, Termine, Mail, Twitch,
  Gesundheit, `wallthemes`/`fontgen`/`nightlight state`; der Schritt „Konten“ richtet dafür ein Postfach und
  Twitch-Kanäle ein) diese als stdout bzw. als Datei (`datei`, z. B. `health.json` – beobachtende FileViews merken es); danach wird geprüft, ob sie im QML angekommen ist
  (`pruefe`-Ausdruck oder: eine Eigenschaft hat genau den JSON-Wert) – die Auswertungen schlucken Fehler sonst per
  `try/catch`. `--zustand kaputt --ausgaben leer|unsinn|fehler` lässt dieselben Befehle falsch antworten: keine
  Laufzeitfehler, und wo das Beispiel `kaputt` angibt, muss das Widget den Fehler zeigen. `tests/test_qs_ausgaben.py`
  hält die Beispiele ehrlich: `news.py`, `ical_events.py`, `mail.py`, `wallhaven.py` und `wallthemes`/`fontgen`/
  `nightlight state` laufen ohne Netz (Feeds/Kalender als Dateien, wallhaven-Attrappe), ihre Ausgabe muss dieselben
  Felder und Typen haben wie das Beispiel. Abdeckung: startet im Zustand „belebt“ ein Befehl, dessen Ausgabe das QML
  auswertet, ohne Beispiel, ist das ein Fehler (Ausnahmen mit Grund in `qs_sim.UNFED_OK`). `qs-check` lässt den
  Prüfstand mit Beispieldaten und mit falschen Antworten laufen. So fiel z. B. auf, dass Qts JS-Engine kein `flatMap` kennt. `colors.json`/`fonts.json` kommen aus den Matugen-/fontgen-Vorlagen.
  `tests/test_qs_sim.py` prüft beide Zustände, dass alle `IpcHandler` entstanden sind, und macht Gegenproben.
  Von Hand: `python3 tests/qs_sim.py --zustand belebt --klicken` (eine JSON-Zeile je Meldung/Befehl, mit Schritt).
- `tests/test_qs_ipc.py` – jedes `qs ipc call <ziel> <funktion> …` (Tasten, Skripte, QML) muss zu einem `IpcHandler`
  passen (Ziel, Funktion, Anzahl Argumente, bekannte Panel-/Seitennamen). `qs ipc` selbst meldet solche Fehler nicht.
- `tests/test_matugen_templates.py` – rendert alle Matugen-Templates mit einer festen Palette (`tests/matugen_render.py`,
  kennt nur die hier genutzte Syntax: Farbfelder, `<* for name, value in colors *>`; Filter/`if` und unbekannte
  Farbnamen sind Fehler) und prüft: `config.toml` ↔ `templates/` ↔ `wallthemes.toml [defer]`, erzeugte Repo-Dateien in
  `.gitignore`, Ausgabe gültiges JSON/TOML/Lua/CSS, `Theme.qml`, `layout.lua` und `hyprlock.conf` finden ihre Farben,
  `vscode-theme.py`/`godot-theme.py` laufen mit der Ausgabe in einem Wegwerf-`$HOME`.
- `tests/test_befehle.py` – sammelt die aufgerufenen Programme (`python3 tests/befehle.py` zeigt sie mit Fundstelle:
  Hyprland-Config, hypridle, Matugen-Hooks, QML, Python- und Shell-Skripte, systemd-User-Units) und verlangt für jedes einen Eintrag in
  `packages/befehle.txt` (`befehl paket [über]`), dessen Paket in `packages/*.txt` steht oder zu `base` gehört –
  damit nach einem Neuaufbau kein Programm still fehlt. Auf dem Rechner selbst prüft dieselbe Liste
  `dotdoctor` (Abschnitt „Programme“). Nicht erfasst: `install.sh`/`bootstrap.sh` (bringen ihre Werkzeuge selbst mit),
  zsh-Config und Befehle, die erst zur Laufzeit zusammengesetzt werden (`"$CMD" …`).
Ist `stow` da, laufen zusätzlich `tests/test_install_stow.py`: `install.sh` mit echtem stow (zweiter Lauf ändert nichts)
und die eigene Konfliktsuche von `install.sh` gegen `stow --simulate` in einem Dutzend Fällen (fremde Datei, absoluter Link,
Link in ein anderes Paket, toter Link, gefalteter Ordner …). Anderes stow: `STOW=/pfad/zu/stow`.
