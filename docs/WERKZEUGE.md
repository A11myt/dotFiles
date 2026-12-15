# Eigene Befehle

<!-- Erzeugt mit `werkzeuge handbuch` aus den --help-Texten der Befehle in bin/.local/bin – nicht von Hand
     ändern, sondern die Hilfe im Befehl; ./check.sh meldet, wenn diese Datei veraltet ist. -->

Alle Befehle liegen nach `install.sh` in `~/.local/bin`. Jeder zeigt mit `--help` genau diesen Text, in der zsh
vervollständigt Tab Unterbefehle, Optionen und Werte daraus, `werkzeuge` listet sie im Terminal,
`werkzeuge --json` liefert alles samt Exit-Codes maschinenlesbar (Format im Abschnitt [werkzeuge](#werkzeuge)).

| Befehl | Wofür |
|---|---|
| [`abnahme`](#abnahme) | geführte Abnahme der Dotfiles auf dem echten Rechner. |
| [`akku`](#akku) | Akku-Ladegrenzen (ThinkPad) |
| [`backup`](#backup) | Verschlüsseltes Backup von ~ mit restic (läuft täglich über backup.timer). |
| [`bildschirm`](#bildschirm) | Monitor-Profile: Anordnung je nach angeschlossenen Bildschirmen (Dock zu Hause, Büro, Beamer). |
| [`dotdoctor`](#dotdoctor) | findet stille Brüche im Setup (nach Updates oder Config-Umbauten). |
| [`dotdrift`](#dotdrift) | was weicht zwischen diesem Rechner und dem Dotfiles-Repo ab? |
| [`dotupdate`](#dotupdate) | Dotfiles-Repo sicher auf den Stand von origin bringen und neu verlinken. |
| [`dropdown`](#dropdown) | Drop-down-Terminal (SUPER+\`) ein-/ausblenden |
| [`fernmeldung`](#fernmeldung) | Ausfälle aufs Handy melden (ntfy, Gotify oder Webhook) und Lebenszeichen für einen Totmannschalter. |
| [`fontgen`](#fontgen) | Schriften systemweit aus einer Quelle setzen (analog zu Matugen für Farben). |
| [`godot-nvim`](#godot-nvim) | externer Editor für Godot: Datei in nvim (eigenes Alacritty-Fenster) öffnen |
| [`hwprofil`](#hwprofil) | auf welcher Hardware laufen die Dotfiles? Merkmale für Pakete, /etc und die Oberfläche. |
| [`hypr-session`](#hypr-session) | Hyprland-Sitzung mit Protokoll starten (Session-Befehl für greetd) |
| [`hyprlog-mirror`](#hyprlog-mirror) | Hyprland-Protokoll laufend nach ~/.logs/hyprland/ spiegeln. |
| [`lock`](#lock) | Bildschirm sperren (hypridle lock_cmd, SUPER+L über loginctl lock-session) |
| [`logrun`](#logrun) | Befehl starten, Ausgabe nach ~/.logs/<name>.log anhängen |
| [`nacharbeit`](#nacharbeit) | einmalige Nacharbeiten nach einem Update der Dotfiles (wie Datenbank-Migrationen). |
| [`nightlight`](#nightlight) | Blaulichtfilter (hyprsunset) nach Sonnenstand. |
| [`nvimpflege`](#nvimpflege) | Neovim auf dem Stand des Repos halten: Plugins gegen lazy-lock.json, Mason-Werkzeuge, Rechtschreibung. |
| [`qs-check`](#qs-check) | Quickshell-Config aus dem Dotfiles-Repo prüfen, bevor sie live geht. |
| [`quellen`](#quellen) | Stand der Datenquellen der Oberfläche: Warum ist ein Widget leer, seit wann zeigt es alte Daten? |
| [`session`](#session) | offene Programme merken und nach dem Login wiederherstellen (Hyprland). |
| [`ssh-askpass-keyring.sh`](#ssh-askpass-keyringsh) | $SSH_ASKPASS für ssh-add: Passphrase aus dem GNOME-Keyring, Fallback Zenity-Prompt. |
| [`sysupdate`](#sysupdate) | Arch-Systemupdate mit Vorabprüfung und Nachher-Bericht. |
| [`unit-failed`](#unit-failed) | meldet einen fehlgeschlagenen systemd-User-Dienst per Benachrichtigung (mit den letzten Log-Zeilen). |
| [`wallthemes`](#wallthemes) | Matugen-Theming mit Cache pro Wallpaper und parallelen Hooks. |
| [`werkzeuge`](#werkzeuge) | Übersicht und Hilfe zu den eigenen Befehlen in ~/.local/bin, gelesen aus deren --help. |
| [`zugaenge`](#zugaenge) | welche Zugänge (Schlüssel, Passwörter, Tokens) liegen auf diesem Gerät, und was tun, wenn es weg ist? |

## abnahme

```text
abnahme – geführte Abnahme der Dotfiles auf dem echten Rechner.

Vieles lässt sich nur auf dem echten System prüfen (Hyprland, Firewall, restic, pacman …). Statt einer losen
Todo-Liste stehen diese Prüfungen im Katalog docs/abnahme.toml: Befehl, was in der Ausgabe stehen muss, was nicht,
eine Frage an den Menschen. `abnahme lauf` geht sie der Reihe nach durch und merkt sich das Ergebnis samt Repo-Stand.
Ändern sich danach die Dateien, die eine Prüfung betrifft (oder die Prüfung selbst), ist sie wieder offen.

  abnahme                 Übersicht: was ist offen, fehlgeschlagen, veraltet (Exit 1 bei ✗)
  abnahme liste [--json]  dasselbe (mit --json für dotdoctor und das Dashboard)
  abnahme lauf [auswahl…]  offene, fehlgeschlagene und veraltete Prüfungen durchgehen; auswahl = id oder Bereich
       --alle             auch schon bestandene Prüfungen
       --ja               nicht nachfragen: nur Prüfungen ohne Frage, ohne sudo und ohne Änderung am System
  abnahme zeige <id>      Prüfung mit Befehl, Kriterien und letztem Ergebnis (inkl. Ausgabe)
  abnahme kurz            eine Zeile, falls Prüfungen fehlgeschlagen oder wieder offen sind (zeigt dotupdate nach dem
                          Update), sonst nichts
  abnahme setze <id> ok|fehler|offen [notiz]   Ergebnis von Hand setzen (z. B. nach einer Prüfung ohne Befehl)
  abnahme bericht [--ausgabe]   Markdown-Bericht zum Einfügen in PR/Dashboard (mit TODO-ERLEDIGT-Zeilen);
                          --ausgabe hängt die letzten Ausgabezeilen fehlgeschlagener Prüfungen an (vorher lesen:
                          das Repo ist öffentlich)

Exit-Code: 0 = in Ordnung, 1 = Prüfung fehlgeschlagen (liste/lauf) bzw. Fehler, 2 = Aufruf falsch.

Stand: ~/.local/state/abnahme/stand.json. Prüfungen mit `aendert = true` (verändern das System, z. B. ein Update)
laufen nur nach ausdrücklicher Bestätigung, nie mit --ja. Befehle laufen in bash im Repo-Ordner.
abnahme-auto.timer lässt die unbedenklichen Prüfungen (--ja) wöchentlich neu laufen; neue Fehlschläge meldet die
dotdoctor-Wache. Anleitung: docs/ABNAHME.md
```

## akku

```text
akku – Akku-Ladegrenzen (ThinkPad)

  akku          Stand je Akku: Ladung, Status, Ladegrenzen, Gesundheit, Zyklen
  akku status   dasselbe
  akku voll     einmalig bis 100 % laden (z. B. vor einer Reise) – gilt bis zum nächsten Boot
  akku schonen  zurück auf 75–80 % (wie /etc/tmpfiles.d/battery-thresholds.conf)

Exit-Code: 0 = in Ordnung, 1 = Ladegrenze ließ sich nicht setzen, 2 = Aufruf falsch.
```

## backup

```text
Verschlüsseltes Backup von ~ mit restic (läuft täglich über backup.timer).

  backup init       Ziel einrichten: Passwort erzeugen + im Schlüsselbund ablegen, Repository anlegen
  backup run        jetzt sichern (+ einmal pro Woche alte Stände ausdünnen)
  backup status     letzter Stand, Anzahl, Größe
  backup snapshots  alle Stände auflisten
  backup restore <pfad> [ziel]   Datei/Ordner aus dem letzten Stand zurückholen (Standard-Ziel: ~/restore)
  backup anbinden   neuer Rechner: vorhandenes Repository anbinden (Passwort abfragen statt neu erzeugen, prüfen)
  backup zurueckholen [--probe] [--ueberschreiben] [--snapshot ID] [--host NAME] [pfad …]
                    neuer Rechner: Pfade aus ~/.config/backup/restore.list (oder die angegebenen) nach ~ holen;
                    Vorhandenes bleibt, Links ins Dotfiles-Repo werden nie überschrieben
  backup verify     Backup prüfen: restic check mit Daten-Stichprobe + einzelne Dateien probeweise
                    wiederherstellen und mit dem Original vergleichen (läuft monatlich über backup-verify.timer)

Konfiguration: ~/.config/backup/config   (RESTIC_REPOSITORY=…, SECRET_VARS=(…), optional VERIFY_DATA_SUBSET, VERIFY_SAMPLES)
Ausschlüsse:   ~/.config/backup/excludes
Neuaufbau:     ~/.config/backup/restore.list (was `backup zurueckholen` nach ~ holt)
Geheimnisse:   im GNOME-Schlüsselbund (secret-tool), nie in Dateien

Exit-Code: 0 = in Ordnung (auch „noch nicht eingerichtet“), 1 = Fehler (Meldung auf stderr; unter systemd per
           Benachrichtigung/fernmeldung), 2 = Aufruf falsch.
```

## bildschirm

```text
bildschirm – Monitor-Profile: Anordnung je nach angeschlossenen Bildschirmen (Dock zu Hause, Büro, Beamer).

Die Anschlussnamen externer Monitore wechseln je nach Dock und Port (DP-3, DP-4, HDMI-A-2 …). Profile erkennen
Monitore deshalb an Hersteller und Modell. Beim Einstecken/Abziehen und beim Hyprland-Start wählt `bildschirm auto`
das erste Profil, dessen Monitore genau den angeschlossenen entsprechen; passt keins, gilt „automatisch“
(eingebauter Bildschirm links, externe rechts daneben in bester Auflösung).

  bildschirm                       angeschlossene Monitore, aktives und passende Profile
  bildschirm status [--json]       dasselbe (--json für die Oberfläche)
  bildschirm profile [--json]      alle Profile aus der Profil-Datei, passende markiert (geht auch ohne Hyprland)
  bildschirm auto [--probe]        passendes Profil anwenden (läuft beim Einstecken/Abziehen)
  bildschirm anwenden PROFIL [--probe]   Profil von Hand anwenden (muss zu den Monitoren passen)
  bildschirm merken NAME [--ersetzen]    aktuelle Anordnung als Profil in die Profil-Datei schreiben
  bildschirm modus erweitern|spiegeln|extern|intern [--probe]   Schnellmodus ohne Profil (Beamer, nur Dock …)
  bildschirm modus weiter          nächster Schnellmodus (Taste XF86Display, beim ThinkPad F7)
  bildschirm deckel zu|auf         Deckel-Schalter: zu am Dock → eingebauter aus, auf → wieder passendes Profil

Schnellmodi: erweitern = alle an, eingebauter links (wie „automatisch“); spiegeln = alle zeigen das Bild des
eingebauten (Beamer); extern = nur externe; intern = nur der eingebaute. Ist der Deckel zu und ein externer
Monitor da, bleibt der eingebaute bei `auto` aus.

--probe zeigt nur, was an Hyprland ginge (Lua), und ändert nichts.

Profil-Datei: ~/.config/hypr/bildschirme.toml (im Repo: hypr/.config/hypr/bildschirme.toml, Aufbau dort erklärt).
Anwenden heißt: `hyprctl eval` mit hl.monitor(…) je Monitor, danach verteilt Hyprland die Arbeitsflächen neu
(hypr/monitors.lua). Das Profil merkt sich ~/.local/state/bildschirm/aktiv.lua – hyprland.lua lädt es bei jedem
Neuladen der Config wieder (sonst setzte jeder Farbwechsel die Anordnung zurück).

Exit-Code: 0 = in Ordnung, 1 = Hyprland nicht erreichbar, Profil passt nicht oder Anwenden fehlgeschlagen,
  2 = Aufruf falsch (auch: Profil-Datei fehlerhaft).
```

## dotdoctor

```text
dotdoctor – findet stille Brüche im Setup (nach Updates oder Config-Umbauten).

  dotdoctor            alle Checks
  dotdoctor --json     Ergebnis als JSON (für das Dashboard), ohne Farbausgabe; "abschnitte" = Laufzeit je Abschnitt
  dotdoctor --nur a,b  nur diese Abschnitte (Kurznamen, eindeutiger Anfang reicht: --nur sich,back).
                       --sicherheit, --hardware, --programme, --abnahme, --neuaufbau = --nur <abschnitt>
  dotdoctor --liste    alle Abschnitte mit Kurzname und Exit-Regel (für --nur)
  dotdoctor --zeiten   am Ende die Laufzeit je Abschnitt (langsamste zuerst), Summe und echte Gesamtzeit
  dotdoctor --seriell  Abschnitte nacheinander statt parallel (Fehlersuche; Ausgabe ist in beiden Fällen gleich)
  dotdoctor --verlauf  offene Befunde mit „seit wann“ und die zuletzt behobenen (aus ~/.local/state/dotdoctor/verlauf.json,
                       fortgeschrieben von jedem Lauf außer der Wache; Befunde älter als ein Tag zeigen „seit …“, auch im Dashboard
                       und im Wochenbericht); --json
  dotdoctor --neuaufbau  nur die offenen Handgriffe nach einem Neuaufbau per bootstrap.sh (Exit 1, solange etwas offen)
  dotdoctor --programme  nur prüfen, ob alle Programme aus packages/befehle.txt da sind (Exit 1, wenn nicht; fehlende
                       mit pacman-/yay-Installationsbefehl)
  dotdoctor --sicherheit  nur den Abschnitt Sicherheit (Firewall, offene Ports, sshd, Verschlüsselung, Rechte,
                       SSH-Schlüssel, bekannte Lücken in installierten Paketen per arch-audit)
  dotdoctor --aktionen  offene Befunde mit hinterlegter Aktion (Befehl, der sie behebt); --json fürs Dashboard
  dotdoctor --beheben <aktion>  Aktion ausführen (z. B. backup-run, dotdrift:pakete); Aktionen mit Rückfrage/sudo
                       öffnen ohne Terminal ein eigenes; „sicher“ = alle offenen ohne Rückfrage nacheinander.
                       Katalog: AKTIONEN/REGELN in dotdoctor, Verlauf: ~/.local/state/dotdoctor/aktionen.jsonl
  dotdoctor --katalog  alle Aktionen aus dem Katalog (id, Art, Titel; feste Argumente als id:wert), ohne zu prüfen –
                       daraus vervollständigt zsh „dotdoctor --beheben <Tab>“
  dotdoctor --heilen   freigegebene sichere Aktionen ([heilen] aktionen in ~/.config/dotdoctor/heilen.toml) für offene
                       Befunde selbst ausführen – macht auch die Wache; je Aktion höchstens 1×/Tag, nach Fehlschlag 3 Tage Pause
  dotdoctor --rechte   zu offene Rechte privater Dateien/Ordner schließen (chmod 700/600, siehe --sicherheit)
  dotdoctor --hardware  nur den Abschnitt Hardware (hwprofil: Treiber/Microcode aus packages/hw/ installiert, Grafik
                       ohne Treiber, VA-API-Treiber fehlt, Hardware seit dem letzten Hyprland-Start geändert)
  dotdoctor --abnahme  nur den Abschnitt Abnahme (Prüfungen aus docs/abnahme.toml: offen, fehlgeschlagen, veraltet)
  dotdoctor --bericht  Wochenbericht (dotdoctor-bericht.timer, sonntags): alle Checks still, Ergebnis per fernmeldung aufs Handy
                       („alles grün“ oder die Probleme + Backup/Systemupdate) – Lebenszeichen auch ohne Ausfall
  dotdoctor --updates  zusätzlich Repo-/AUR-/Flatpak-Updates abfragen (braucht Netz, langsamer)
  dotdoctor --notify   Wache (dotdoctor-watch.timer): nur Backup, fehlgeschlagenes Systemupdate, fehlgeschlagene Dienste, fehlende Programme,
                       Hardware (fehlende Treiber, Umzug auf neue Hardware),
                       Firewall aus, Sicherheitslücken mit Update (arch-audit), fehlgeschlagene Abnahme-Prüfungen und Nacharbeiten, (höchstens wöchentlich)
                       Abweichungen Rechner ↔ Repo (dotdrift), hängende Fernmeldung prüfen und NEUE Probleme per
                       Benachrichtigung melden – und per fernmeldung aufs Handy ([melden] wache in
                       ~/.config/fernmeldung/config.toml: nur ✗, auch ⚠ oder aus); ohne Ausgabe, Exit-Code immer 0

Exit-Code: 0 = kein ✗ (Warnungen ⚠ zählen nicht – außer mit --nur für Abschnitte mit Exit-Regel „befund“:
           neuaufbau, programme, hardware), 1 = mindestens ein ✗, 2 = Aufruf falsch (unbekannte Option/Abschnitt);
           --notify immer 0.
Jeder Befehl bricht nach SH_TIMEOUT Sekunden ab (⚠ „Befehl hängt“),
eine abstürzende Prüfung wird zum ✗ ihres Abschnitts, statt die übrigen zu verhindern.
```

## dotdrift

```text
dotdrift – was weicht zwischen diesem Rechner und dem Dotfiles-Repo ab?

Das Repo soll den Rechner vollständig beschreiben (Neuaufbau per install.sh). Alles, was nur auf dem Rechner
existiert, fehlt nach einem Plattentod; alles, was nur im Repo steht, ist veraltet. dotdrift zeigt beides.

  dotdrift                  alle Bereiche prüfen
  dotdrift [pakete|etc|dienste|home] …
                            nur diese Bereiche
  dotdrift <bereich> --write  Stand dieses Rechners ins Repo übernehmen (danach: git diff)
  dotdrift --json           Ergebnis als JSON (für dotdoctor/Dashboard), ohne Farbausgabe

Bereiche:
  pakete   packages/pkglist.txt, aur.txt, flatpak.txt gegen die ausdrücklich installierten Pakete
           (pacman -Qqen / -Qqem, flatpak list). Was bewusst nur auf diesem Rechner sein soll: packages/ignore.txt
  etc      Dateien aus system/MANIFEST gegen /etc (mit Diff, .pacnew-Hinweis). --write kopiert geänderte Dateien
           ins Repo; „einmal“-Dateien (Timeshift) gehören dem Rechner und werden nur auf Fehlen geprüft
  dienste  system/UNITS gegen systemctl is-enabled (aus, maskiert, fehlt) und Repo-Units, die nur auf dem Rechner
           aktiviert wurden. --write trägt diese in system/UNITS ein
  home     stow-Pakete: nicht committete/unversionierte Dateien im Repo (Programme schreiben über gefaltete
           Ordner-Links hinein), nicht verlinkte Dateien, tote Links ins Repo. Ohne --write

Exit-Code: 0 = keine Abweichung, 1 = Abweichungen gefunden, 2 = Aufruf falsch.
```

## dotupdate

```text
dotupdate – Dotfiles-Repo sicher auf den Stand von origin bringen und neu verlinken.

  dotupdate            holen, zeigen, fast-forward, install.sh --dry-run, bei „keine Konflikte“ install.sh
  dotupdate --check    nur holen und zeigen, was neu ist, auch mitkommende Nacharbeiten (ändert nichts;
                       Exit 0 = aktuell, 10 = Update da)
  dotupdate --yes      danach auch install.sh --system / --packages, wenn system/ bzw. packages/ geändert sind

Bricht ab (ohne etwas zu ändern), wenn das Repo lokale Änderungen hat, nicht auf dem Standard-Branch ist,
lokal Commits hat, die origin nicht kennt, oder install.sh im Probelauf Konflikte meldet.
Exit-Code: 0 = aktuell bzw. aktualisiert, 1 = abgebrochen (siehe oben, nichts geändert), 2 = Aufruf falsch,
           10 = mit --check: Update da.
Hinweise danach: geänderte system/ oder packages/ (ohne --yes: welcher install.sh-Aufruf fehlt), geänderte
Hyprland-/Quickshell-Config, neue Neovim-Plugin-Stände (nvimpflege restore); hat sich quickshell/ geändert, läuft qs-check --schnell, und abnahme kurz
zeigt, welche Abnahme-Prüfungen dadurch wieder offen sind. Danach laufen offene Nacharbeiten (nacharbeit lauf --ja:
einmalige Schritte für bestehende Rechner, ohne sudo); was sudo oder Handarbeit braucht, bleibt offen und wird genannt.
```

## dropdown

```text
dropdown – Drop-down-Terminal (SUPER+`) ein-/ausblenden

  dropdown      Scratchpad-Terminal ein- bzw. ausblenden

Beim ersten Aufruf wird es gestartet; darin läuft die tmux-Sitzung "dropdown",
die auch ein versehentlich geschlossenes Fenster überlebt.

Exit-Code: 0 = umgeschaltet, 2 = Aufruf falsch; sonst der von hyprctl.
```

## fernmeldung

```text
fernmeldung – Ausfälle aufs Handy melden (ntfy, Gotify oder Webhook) und Lebenszeichen für einen Totmannschalter.

  fernmeldung senden [--prio dringend|normal|niedrig] [--quelle NAME] [--schluessel K] [--immer] TITEL [TEXT]
                              Meldung schicken; offline → Warteschlange, gleiche Meldung innerhalb der Sperrfrist → still
                              (--immer: trotzdem)
  fernmeldung test            Testmeldung schicken (Fehler werden angezeigt, nichts landet in der Warteschlange)
  fernmeldung nachsenden      offline gebliebene Meldungen nachschicken (passiert auch bei jedem senden)
  fernmeldung puls NAME [start|ok|fehler|EXITCODE] [--systemd] [--log TEXT]
                              Lebenszeichen an einen Totmannschalter (healthchecks.io oder selbst gehostet):
                              bleibt es aus, meldet der Dienst sich selbst – auch wenn der Rechner weg ist
  fernmeldung status [--json] eingerichtet? Warteschlange, letzter Erfolg/Fehler
  fernmeldung einrichten      Ziel-Adresse, Token und Puls-Adresse im Schlüsselbund ablegen, dann Testmeldung

Gleiche Meldung höchstens alle 6 h (sperre_stunden); details = false schickt nur den Titel (fremder Server).
Totmannschalter über Slug-Pings (<puls-url>/<name>, healthchecks.io-Format).
Einstellungen (ohne Geheimnisse): ~/.config/fernmeldung/config.toml
Geheimnisse im Schlüsselbund:     secret-tool lookup service fernmeldung key url|token|puls-url
Zustand:                          ~/.local/state/fernmeldung/ (status.json, warteschlange.json, gesendet.json)

Exit-Code: 0 = gesendet/unterdrückt/ok, 1 = Fehler, 2 = Aufruf falsch, 3 = nicht eingerichtet,
           4 = offline (in der Warteschlange)
```

## fontgen

```text
fontgen – Schriften systemweit aus einer Quelle setzen (analog zu Matugen für Farben).

  fontgen               aktives Profil (neu) anwenden
  fontgen use <profil>  Profil aktivieren und anwenden
  fontgen list          Profile anzeigen, prüfen ob die Schriften installiert sind
  fontgen size <ui> <mono>  Schriftgrößen (pt) des aktiven Profils ändern und anwenden
  fontgen define <name> <ui> <mono> <accent> <ui_size> <mono_size>
                        Profil anlegen/ersetzen, aktivieren und anwenden (z. B. aus Theme Studio)
  fontgen state         Profile, aktives Profil und Größen als JSON (für die Einstellungen)

Konfiguration: ~/.config/fontgen/config.toml
  profile = "<aktives Profil>"
  [profiles.<name>]   ui, mono, accent (Familiennamen), ui_size, mono_size (pt)
  [templates.<name>]  input_path, output_path, post_hook – wie bei Matugen
  [ini.<name>]        path, section, key, value – einzelnen Eintrag in einer INI setzen
  [hooks]             commands = [...] – laufen nach allem anderen

Platzhalter in Templates, INI-Werten und Hooks: {{fonts.ui}}, {{fonts.mono}}, {{fonts.accent}},
{{fonts.ui_size}}, {{fonts.mono_size}}, {{fonts.ui_px}}, {{fonts.mono_px}}

Exit-Code: 0 = in Ordnung, 1 = Fehler (Profil/Schrift fehlt, Datei nicht schreibbar), 2 = Aufruf falsch.
```

## godot-nvim

```text
godot-nvim – externer Editor für Godot: Datei in nvim (eigenes Alacritty-Fenster) öffnen

  godot-nvim <datei> [zeile]   in Godot unter Editor → Externer Editor eintragen: {file} {line}

Exit-Code: der von alacritty; 2 = keine Datei angegeben.
```

## hwprofil

```text
hwprofil – auf welcher Hardware laufen die Dotfiles? Merkmale für Pakete, /etc und die Oberfläche.

Die Dotfiles stammen vom ThinkPad T470 (Intel-CPU/-Grafik, zwei Akkus mit Ladegrenze). Auf einem Ersatzgerät
(AMD, NVIDIA, Desktop ohne Akku) sollen install.sh, Hyprland und Quickshell nicht still das Falsche tun.
hwprofil liest dafür nur /sys und /proc (keine Root-Rechte, keine Zusatzprogramme).

  hwprofil                 erkannte Hardware und Merkmale anzeigen
  hwprofil --json          dasselbe als JSON
  hwprofil merkmale        nur die Merkmale, eins pro Zeile (für install.sh)
  hwprofil hat <merkmal>   Exit 0, wenn das Merkmal zutrifft, sonst 1
  hwprofil pakete          Pakete aus packages/hw/<merkmal>.txt für die zutreffenden Merkmale
  hwprofil speichern       Profil nach ~/.local/state/hwprofil/ schreiben: profil.json (Quickshell, dotdoctor),
                           profil.lua (Hyprland, hypr/hw.lua). Läuft bei jedem Hyprland-Start

Merkmale:
  cpu-intel, cpu-amd                 Prozessor (→ Microcode)
  gpu-intel, gpu-amd, gpu-nvidia     Grafik (→ Treiber, Video-Beschleunigung, Hyprland-Umgebung)
  akku                               mindestens ein Akku (Laptop)
  akku-ladegrenze                    Akku mit einstellbarer Ladegrenze (ThinkPad u. a. → system/tmpfiles)
  bildschirm-intern                  eingebauter Bildschirm (eDP/LVDS/DSI)
  helligkeit                         regelbare Hintergrundbeleuchtung (/sys/class/backlight)
  thinkpad                           Lenovo ThinkPad

Wer nutzt das Profil: install.sh --packages installiert packages/hw/<merkmal>.txt (Microcode, Grafiktreiber);
Hyprland (hypr/hw.lua: VA-API-/NVIDIA-Umgebung, eingebauter Bildschirm, Helligkeitstasten), Quickshell
(services/Hardware.qml: Helligkeitsregler, Akku-Namen) und dotdoctor --hardware lesen das gespeicherte Profil.

Von Hand ändern (z. B. Grafikkarte, die hwprofil nicht erkennt): ~/.config/hwprofil/merkmale,
eine Zeile pro Merkmal, „+merkmal“ setzt, „-merkmal“ entfernt, # leitet Kommentare ein.

Exit-Code: 0 = in Ordnung, 1 = „hat“ trifft nicht zu, 2 = Aufruf falsch.
```

## hypr-session

```text
hypr-session – Hyprland-Sitzung mit Protokoll starten (Session-Befehl für greetd)

  hypr-session   Hyprland starten, Log nach ~/.logs/hypr-session/

Exit-Code: der von start-hyprland (steht auch im Log); 2 = Aufruf falsch.

Startet Hyprland über start-hyprland und schreibt alles mit, was sonst verloren geht
(Konsolenausgabe von Hyprland, Meldungen des Watchdogs, Exit-Code).
Wird von greetd als Session-Befehl aufgerufen: agreety --cmd ~/.local/bin/hypr-session (absolut eintragen)
```

## hyprlog-mirror

```text
hyprlog-mirror – Hyprland-Protokoll laufend nach ~/.logs/hyprland/ spiegeln.

  hyprlog-mirror   läuft dauerhaft (hyprlog-mirror.service)

Hyprland schreibt nach /run/user/…/hypr/<instanz>/hyprland.log – das ist nach einem Neustart weg.
Hier landet jede Hyprland-Sitzung in einer eigenen Datei (die letzten 5 bleiben), current.log zeigt auf die laufende.
Läuft als systemd-Benutzerdienst (hyprlog-mirror.service) – unabhängig von Hyprland, übersteht also dessen Absturz.

Exit-Code: läuft dauerhaft; 2 = Aufruf falsch.
```

## lock

```text
lock – Bildschirm sperren (hypridle lock_cmd, SUPER+L über loginctl lock-session)

  lock          sperren

Quickshell-Sperrbildschirm, wenn er bereitsteht – sonst hyprlock.
Wichtig: `qs ipc call` meldet auch bei unbekanntem Ziel Erfolg, daher vorher prüfen.

Exit-Code: 0 = gesperrt (Quickshell) bzw. der von hyprlock; 2 = Aufruf falsch.
```

## logrun

```text
logrun – Befehl starten, Ausgabe nach ~/.logs/<name>.log anhängen

  logrun <name> <befehl …>

Ist das Log größer als 1 MB, wird es vorher zu <name>.log.1 (eine alte Kopie bleibt, mehr nicht).
Jeder Start beginnt mit einer Zeile „── <datum> logrun: <befehl> ──“.

Exit-Code: der des Befehls (exec); 2 = Aufruf falsch.
```

## nacharbeit

```text
nacharbeit – einmalige Nacharbeiten nach einem Update der Dotfiles (wie Datenbank-Migrationen).

Manches lässt sich nicht durch neue Links erledigen: alte Links müssen weg, Dateien umziehen, ein Dienst muss einmal
neu starten. Statt „Nach Merge von PR #X auf dem ThinkPad … ausführen“ liegt so ein Schritt als Skript in
nacharbeiten/NNNN-name.sh im Repo. Jedes prüft selbst, ob es auf diesem Rechner nötig ist (`noetig`), und erledigt
es (`ausfuehren`). Was erledigt ist, merkt sich der Rechner und fragt nie wieder; auf einem frischen Rechner ist
meist nichts nötig.

  nacharbeit                  Übersicht: was ist offen, erledigt, nicht nötig, fehlgeschlagen
  nacharbeit liste [--json]   dasselbe (mit --json für dotdoctor und das Dashboard)
  nacharbeit lauf [auswahl…]  offene Nacharbeiten prüfen und nach Rückfrage ausführen; auswahl = Nummer oder id
       --ja                   nicht nachfragen (ohne sudo und ohne „von Hand“-Schritte); so ruft dotupdate auf
       --probe                nur zeigen, was nötig wäre (ändert nichts, merkt sich nichts)
  nacharbeit zeige <id>       Beschreibung, was auf diesem Rechner gefunden wurde, letztes Ergebnis
  nacharbeit setze <id> erledigt|offen   von Hand als erledigt markieren oder wieder öffnen
  nacharbeit kurz             eine Zeile, falls Nacharbeiten offen oder fehlgeschlagen sind, sonst nichts
  nacharbeit neu <name>       neue Nacharbeit mit der nächsten Nummer aus der Vorlage anlegen (im Repo)

Exit-Code: 0 = nichts offen, 1 = fehlgeschlagen bzw. Fehler, 2 = Aufruf falsch, 10 = Nacharbeiten offen.

Format eines Skripts (Vorlage: nacharbeit neu <name>): Kopfzeilen `# titel:`, optional `# pr:` und `# sudo: ja`,
danach die Beschreibung als Kommentar. Aufruf mit `noetig` (Exit 0 = nötig, 1 = nicht nötig; was es gefunden hat,
steht auf stdout) und `ausfuehren` (Exit 0 = erledigt, 3 = nur von Hand möglich – Anleitung auf stdout, sonst
fehlgeschlagen). Umgebung: DOTFILES_REPO = Repo-Ordner. Stand: ~/.local/state/nacharbeit/stand.json.
```

## nightlight

```text
nightlight – Blaulichtfilter (hyprsunset) nach Sonnenstand.

  nightlight              Stand anwenden (läuft alle 5 min über nightlight.timer)
  nightlight on|off       von Hand an/aus – gilt bis zum nächsten Sonnenauf-/-untergang
  nightlight toggle       an ↔ aus (von Hand)
  nightlight auto         wieder automatisch
  nightlight temp <K>     Farbtemperatur für die Nacht (2500–6000), wird gespeichert
  nightlight state        Zustand als JSON (für Quickshell)

Automatisch: ab 30 min vor Sonnenuntergang über 90 min wärmer, morgens ab 60 min vor
Sonnenaufgang zurück. Sonnenzeiten und Standort wie bei `wallthemes` ([auto] in
~/.config/matugen/wallthemes.toml), Einstellungen in [nightlight] derselben Datei.

Exit-Code: 0 = in Ordnung, 2 = Aufruf falsch; sonst der von hyprctl hyprsunset.
```

## nvimpflege

```text
nvimpflege – Neovim auf dem Stand des Repos halten: Plugins gegen lazy-lock.json, Mason-Werkzeuge, Rechtschreibung.

Liest nur Dateien (kein Netz, startet nvim nicht): Plugin-Ordner in ~/.local/share/nvim/lazy gegen
~/.config/nvim/lazy-lock.json (stow-Link ins Repo), Mason-Pakete gegen ensure_installed in lua/plugins/mason.lua,
Rechtschreibdateien gegen spelllang in ftplugin/*.lua. Die Probe der ganzen Config (Startfehler) macht
tests/nvim_probe.py im Repo.

  nvimpflege                     Stand: Plugins auf dem Lock-Stand? Lock im Repo geändert? Mason, Rechtschreibung
  nvimpflege --json              dasselbe als JSON (für dotdoctor und das Dashboard)
  nvimpflege restore             Plugins auf den Stand von lazy-lock.json bringen (Lazy! restore), fehlende
                                 Rechtschreibdateien von ftp.nluug.nl holen, Mason-Werkzeuge installieren
  nvimpflege restore --probe     nur zeigen, was restore tun würde
  nvimpflege restore --ohne-mason  Mason auslassen (lädt sonst bis zu ~2 GB; nvim holt sie auch beim nächsten Start)
  nvimpflege update              Plugins in einer Kopie aktualisieren (:Lazy update), dort die Neovim-Probe starten
                                 (tests/nvim_probe.py) und lazy-lock.json erst danach übernehmen; der alte Lock kommt
                                 nach ~/.local/state/nvimpflege/locks/, danach restore. Committen bleibt Handarbeit.
  nvimpflege update --probe      nur aktualisieren und prüfen, lazy-lock.json bleibt wie es ist
  nvimpflege zurueck             zuletzt gesicherten Lock zurückholen und die Plugins darauf zurücksetzen
  nvimpflege zurueck --probe     nur zeigen, welche Plugins zurückgingen

Befunde: Plugins fehlen, Plugins stehen auf einem anderen Commit als im Lock, Plugins noch gar nicht installiert.
Hinweise: lazy-lock.json im Repo geändert und nicht committet (`:Lazy update` auf diesem Rechner), Mason-Werkzeuge
fehlen, Programme fehlen, ohne die Mason sie nicht installieren kann (npm, go, java, dotnet) oder Treesitter keine
Parser baut (tree-sitter, cc), Rechtschreibdatei fehlt (nvim fragt sonst beim ersten Markdown-Öffnen).

Ein Update, dessen Probe scheitert, wird nicht übernommen (der verworfene Lock liegt zum Nachsehen unter
~/.local/state/nvimpflege/abgelehnt-<zeit>.json).

Exit-Code: 0 = Plugins auf dem Lock-Stand bzw. Befehl erfolgreich, 1 = Befund bzw. Befehl gescheitert, 2 = Aufruf falsch.
```

## qs-check

```text
qs-check – Quickshell-Config aus dem Dotfiles-Repo prüfen, bevor sie live geht.

  qs-check             qmllint mit den installierten Quickshell-Typen (+ JS, das Qt nicht kennt) und
                       Prüfstand (Start, alle Panels/IPC-Funktionen im Zustand „belebt“ mit Beispieldaten
                       aus tests/qs_ausgaben.toml und mit falschen Antworten) – braucht pyside6
  qs-check --schnell   nur qmllint (ein paar Sekunden; so rufen qs-restart und – wenn sich quickshell/ geändert
                       hat – dotupdate es auf)
  qs-check --alle      zusätzlich alle qmllint-Hinweise (Stil) zeigen
  qs-check --bilder [ordner]  Bild-Prüfstand: jede Ansicht auf 1366×768/1920×1080/2560×1440, in allen
                       Farbschemata aus tests/paletten.json und mit 13-pt-Schrift fotografieren, Layout (abgeschnittene/herausragende
                       Texte) und Kontrast prüfen; Übersicht <ordner>/index.html (Standard ~/.cache/qs-bilder,
                       einige Minuten)
  qs-check --bilder [ordner] --vergleich <git-ref>  Vorher/Nachher: Oberfläche aus <git-ref> (z. B. main, HEAD~1)
                       und den Arbeitsstand fotografieren, nur geänderte Ansichten zeigen (alt | neu | Differenz):
                       <ordner>/vergleich.html; Exit 1 nur bei neuen Prüfbefunden

Exit-Code: 0 = keine Fehler, 1 = Fehler gefunden, 2 = nicht prüfbar (qmllint fehlt) oder Aufruf falsch.
Details zu den Prüfungen: tests/qs_lint.py und tests/qs_sim.py im Repo.
```

## quellen

```text
quellen – Stand der Datenquellen der Oberfläche: Warum ist ein Widget leer, seit wann zeigt es alte Daten?

Wetter, Vorhersage, Nachrichten, Mail, Twitch, Kalender und die Wallhaven-Suche holen ihre Daten aus dem Netz.
Nach jedem echten Abruf melden die Skripte in quickshell/scripts ihren Stand (scripts/quelle.py) nach
~/.local/state/quickshell/quellen/<name>.json; quellen liest nur diese Dateien (kein Netz, kein Abruf) –
außer `pruefe`, das das Skript der Quelle startet.

  quellen                  Stand aller Quellen: ok, teilweise gestört, gestört (seit wann, Meldung), offline, ruht
  quellen --json           dasselbe als JSON (für dotdoctor und das Dashboard)
  quellen zeige <quelle>   Einzelheiten einer Quelle: Skript, Widget, letzter Abruf, letzter Erfolg, Meldung
  quellen pruefe <quelle>  Quelle jetzt abrufen (ohne Cache, wie das Widget mit ~/.config/quickshell/config.json),
                           Dauer messen und die Ursache einer Störung samt Abhilfe nennen (kein Netz, DNS,
                           Zeitüberschreitung, Passwort fehlt im Schlüsselbund, Anmeldung abgelehnt …)

Bewertung: „gestört“ und „teilweise“ zählen nur, solange die Quelle noch abgerufen wird. Liegt der letzte Abruf
länger als einen Tag zurück (Widget aus, Rechner aus), gilt sie als „ruht“ und wird nicht angemahnt. Scheiterte der
letzte Abruf ohne Netz (keine Default-Route), heißt sie „offline“ – ebenfalls keine Störung.

Exit-Code: 0 = alle Quellen in Ordnung oder ruhend, 1 = mindestens eine gestört oder teilweise gestört, 2 = Aufruf falsch.
```

## session

```text
session – offene Programme merken und nach dem Login wiederherstellen (Hyprland).

  session save      aktuellen Stand merken (läuft alle 2 min über session-save.timer)
  session restore   gemerkten Stand wiederherstellen (einmal pro Login, aus autostart.lua)
  session show      gemerkten Stand anzeigen
  session clear     gemerkten Stand löschen

Pro Fenster: Programm, Arbeitsfläche, bei schwebenden Fenstern Position/Größe.
Terminals (Alacritty) starten im zuletzt genutzten Ordner, Nautilus mit seinen Ordnern.
Andere Programme starten über ihren .desktop-Eintrag (nicht mit der alten Befehlszeile –
Firefox würde sonst z. B. die URL wieder öffnen, mit der es gestartet wurde) und stellen
ihre Fenster/Tabs selbst wieder her; session schiebt sie danach auf ihre Arbeitsflächen.

Ignorieren: Fensterklassen zeilenweise in ~/.config/session/ignore

Exit-Code: 0 = in Ordnung, 1 = Fehler beim Speichern/Wiederherstellen, 2 = Aufruf falsch.
```

## ssh-askpass-keyring.sh

```text
ssh-askpass-keyring.sh – $SSH_ASKPASS für ssh-add: Passphrase aus dem GNOME-Keyring, Fallback Zenity-Prompt.

  ssh-askpass-keyring.sh "<Frage von ssh>"   Passphrase ausgeben (ruft ssh-add/ssh über $SSH_ASKPASS auf)

Einmalig hinterlegen:  secret-tool store --label="SSH id_ed25519" ssh-key ~/.ssh/id_ed25519
ssh-add übergibt als $1 z.B. "Enter passphrase for ~/.ssh/id_ed25519: " (mit absolutem Pfad),
ssh selbst "Enter passphrase for key '/home/…/id_ed25519': " (zugaenge erneuern ssh testet so)

Schutz gegen Endlosschleife: ssh-add fragt bei falscher Passphrase immer wieder.
Zweiter Aufruf für denselben Key innerhalb von 30 s → Keyring-Wert war falsch → Zenity.
Leere Eingabe/Abbruch in Zenity beendet ssh-add.

Exit-Code: immer 0 (leere Ausgabe = Abbruch, dann gibt ssh-add auf).
```

## sysupdate

```text
sysupdate – Arch-Systemupdate mit Vorabprüfung und Nachher-Bericht.

  sysupdate            Vorabprüfung → bestätigen → yay -Syu (sonst sudo pacman -Syu) → flatpak update → Bericht
  sysupdate --check    nur die Vorabprüfung (ändert nichts; Exit 1, wenn etwas das Update blockiert)
  sysupdate --json     mit --check: Ergebnis als JSON
  sysupdate --ja       nicht nachfragen (pacman/yay fragen trotzdem selbst)
  sysupdate --gelesen  angezeigte Arch-News mit „manual intervention“ als gelesen merken
  sysupdate --trotzdem trotz Blocker (✗) aktualisieren
  sysupdate pacnew     .pacnew/.pacsave unter /etc einzeln abgleichen (Diff, übernehmen, behalten, mit nvim -d
                       zusammenführen); Dateien aus system/MANIFEST gegen die Repo-Version (Repo bleibt oder
                       Paketversion ins Repo holen), damit das Repo die Quelle bleibt
  sysupdate pacnew --liste  nur auflisten (Exit 1, wenn welche offen sind)
  sysupdate verlauf [n] [--json]   die letzten n (5) pacman-Transaktionen: wann, Befehl, was von → nach
  sysupdate zurueck <paket …>      Pakete auf die Version vor ihrem letzten Upgrade zurücksetzen (aus dem Paket-Cache)
  sysupdate zurueck                alle Upgrades der letzten Transaktion zurücksetzen (fragt vorher)

Vorabprüfung: pacman-Sperre, Netzteil/Akku, freier Platz auf / und /boot, Arch-News seit dem letzten Update (✗ bei
„manual intervention“, bis als gelesen gemerkt), Timeshift-Snapshot vor dem Update (timeshift-autosnap), noch offener
Neustart. Danach: neue .pacnew/.pacsave-Dateien, Neustart nötig, fehlgeschlagene Dienste.
Ergebnis des letzten Laufs: ~/.local/state/sysupdate/last.json. dotdoctor zeigt im Abschnitt „Systemupdate“ das
Alter des letzten Updates (⚠ ab 30 Tagen) und einen fehlgeschlagenen Lauf (✗, bis ein späteres Update durchläuft);
die Wache meldet ihn. Klick auf die Update-Anzeige in der Leiste startet sysupdate im Terminal.

Exit-Code: 0 = in Ordnung, 1 = Update blockiert (--check) oder gescheitert, pacnew --liste: Dateien offen,
           2 = Aufruf falsch.
```

## unit-failed

```text
unit-failed – meldet einen fehlgeschlagenen systemd-User-Dienst per Benachrichtigung (mit den letzten Log-Zeilen).
Wird über OnFailure=notify-failure@%n.service von allen eigenen Diensten aufgerufen:
  unit-failed <unit>      z. B. unit-failed backup.service

Exit-Code: 0 (Benachrichtigung und Fernmeldung sind best effort); 1 = keine Unit angegeben.
```

## wallthemes

```text
wallthemes – Matugen-Theming mit Cache pro Wallpaper und parallelen Hooks.

  wallthemes <bild>            Theme anwenden (aus dem Cache, sonst einmal rendern)
  wallthemes <bild> --refresh  Cache für dieses Bild neu rendern
  wallthemes [<bild>] --color <#hex> [--scheme S] [--mode dark|light] [--contrast C]
                    [--override rolle=#hex …]
                               Theme mit fester Ausgangsfarbe (z. B. aus Theme Studio) anwenden;
                               Überschreibungen einzelner Farben gelten für dieses Bild
                               (ohne Bild: aktuelles Wallpaper)
  wallthemes build             Cache für alle Bilder in ~/Pictures/wallpapers vorrendern
  wallthemes clean             Caches entfernen, deren Bild nicht mehr existiert
  wallthemes list              Gecachte Wallpaper anzeigen
  wallthemes state             Einstellungen, aktuelles Bild und seine 4 Ausgangsfarben als JSON
  wallthemes set <key> <wert>  [matugen]-Einstellung ändern (scheme, mode, source, contrast)
                               und das aktuelle Wallpaper neu einfärben
  wallthemes pick <0-3|auto>   Ausgangsfarbe für das aktuelle Wallpaper festlegen
  wallthemes auto [on|off]     Hell/Dunkel nach Sonnenauf-/-untergang ([auto] in wallthemes.toml);
                               ohne Argument: prüfen und bei einem Übergang umschalten (Timer)

Cache: ~/.local/share/wallthemes/<bildname>/
  files/<absoluter Zielpfad>   alle gerenderten Configs (wie matugen --prefix sie ablegt)
  colors.json                  Farbpalette
  stamp                        Hash aus Bild, config.toml, Templates und matugen-Version

Matugen selbst würde die Hooks nacheinander ausführen (~25 s, davon 0,6 s Farbberechnung).
Hier rendert Matugen ohne Hooks, die Dateien werden kopiert und die post_hooks aus
config.toml laufen parallel. config.toml bleibt die einzige Quelle für Templates und Hooks.

Hooks für Apps, die gerade nicht laufen, werden still im Hintergrund nachgeholt
(Regeln in ~/.config/matugen/wallthemes.toml).

Exit-Code: 0 = in Ordnung, 1 = Fehler (Bild fehlt, Matugen/Hook gescheitert), 2 = Aufruf oder Wert falsch.
```

## werkzeuge

```text
werkzeuge – Übersicht und Hilfe zu den eigenen Befehlen in ~/.local/bin, gelesen aus deren --help.

Jeder eigene Befehl beschreibt sich in seiner Hilfe mit Aufrufzeilen („  befehl unterbefehl [--option]  was er tut“).
Daraus entstehen hier die Übersicht, die zsh-Vervollständigung und das Handbuch – es gibt nur eine Quelle.

  werkzeuge                  alle Befehle mit Kurzbeschreibung
  werkzeuge zeige <befehl>   Hilfe eines Befehls (wie <befehl> --help)
  werkzeuge woerter <befehl> [wort …]
                             mögliche nächste Wörter (Unterbefehle, Optionen, Werte) als „wort:beschreibung“;
                             so fragt die zsh-Vervollständigung (zsh/.config/zsh/completions/_werkzeuge)
  werkzeuge --json           alle Befehle als JSON: {"format": 1, "befehle": [{"name", "kurz", "aufrufe": [{"syntax",
                             "text", "pfad", "optionen", "werte", "optionstexte"}], "exit": {"0": "…"}, "exit_text"}]}
  werkzeuge handbuch [--pruefen]
                             docs/WERKZEUGE.md im Repo aus den Hilfetexten neu schreiben; --pruefen ändert nichts
                             und meldet nur, ob es veraltet ist (Exit 1, so prüft es ./check.sh)

Hilfetexte werden in ~/.cache/werkzeuge/ zwischengespeichert, bis sich der Befehl ändert.
Exit-Code: 0 = in Ordnung, 1 = Handbuch veraltet (--pruefen), 2 = Aufruf falsch.
```

## zugaenge

```text
zugaenge – welche Zugänge (Schlüssel, Passwörter, Tokens) liegen auf diesem Gerät, und was tun, wenn es weg ist?

Die Dotfiles sind öffentlich, die Geheimnisse liegen verstreut: im GNOME-Schlüsselbund, in ~/.ssh, ~/.gnupg,
bei gh und in privaten Dateien. zugaenge listet sie aus dem Katalog docs/zugaenge.toml auf – nur ob sie da sind
und Eckdaten (Fingerabdruck, Alter, Ablauf, Passphrase), NIE die Werte: Schlüsselbund-Einträge (restic, Backup-Ziel,
Postfächer aus mail.json, Twitch, Fernmeldung), SSH-Schlüssel (Typ, Fingerabdruck, Passphrase, Alter), GPG-Schlüssel
(Ablauf ⚠ ab 30 Tagen), gh-Anmeldung (Token im Klartext?), Kalender-Adressen, Klartext-Dateien (~/.git-credentials,
~/.netrc).

  zugaenge                 Inventar: was ist da, was fehlt, was ist schwach (Exit 1 bei ✗)
  zugaenge liste [--json]  dasselbe (mit --json für dotdoctor und das Dashboard)
  zugaenge zeige <id>      ein Zugang mit „wofür“, „widerrufen“ und „erneuern“
  zugaenge github [--frisch] [--json]
                           SSH-/GPG-Schlüssel dieses Geräts gegen die bei GitHub hinterlegten: wo ist welcher
                           hinterlegt, welche Schlüssel bei GitHub gehören zu keinem Schlüssel hier (⚠, wenn seit
                           einem Jahr unbenutzt). GitHub wird höchstens einmal am Tag gefragt (--frisch: jetzt)
  zugaenge notfall [--diff]
                           Notfallkarte „Gerät verloren“: was in welcher Reihenfolge sperren (mit Links, Konten,
                           Fingerabdrücken, GitHub-Schlüssel-ids), was zum Wiederherstellen nötig ist. Keine
                           Passwörter. Gespeichert in ~/.local/state/zugaenge/notfallkarte.md; --diff: was hat sich
                           seit der letzten Karte geändert
  zugaenge erneuern ssh [name] [--probe] [--ja]
                           SSH-Schlüssel austauschen (Vorgabe id_ed25519): neuer ed25519-Schlüssel mit zufälliger
                           Passphrase (nur im Schlüsselbund), bei GitHub hinterlegen, Anmeldung testen – erst dann
                           tauschen; alter Schlüssel → ~/.ssh/archiv/, bei GitHub nach Rückfrage entfernen.
                           Scheitert etwas vor dem Tausch, bleibt alles beim Alten. --probe zeigt nur die Schritte
  zugaenge bestaetigt <id|notfallkarte> [notiz]
                           vermerken, dass ein Zugang mit „aussen“ (restic-Passwort, Backup-Ziel) auch außerhalb des
                           Geräts liegt bzw. dass die aktuelle Notfallkarte abgelegt ist. Ohne Bestätigung, nach
                           einem Jahr oder wenn sich die Karte ändert: ⚠

github zeigt je Schlüssel, wann er zuletzt benutzt wurde; ⚠ auch, wenn ein Schlüssel seit 90 Tagen nie benutzt
wurde. Entfernen (auch auf der Notfallkarte): gh ssh-key delete <id>.

Exit-Code: 0 = in Ordnung (auch mit ⚠), 1 = mindestens ein ✗, 2 = Aufruf oder Katalog falsch.
```
