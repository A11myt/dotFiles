# Urlaubs-Vorhaben: Ausfallsicherheit – Backup prüfen, Ausfälle melden, Neuaufbau dokumentieren

## Ziel

Das Setup soll Ausfälle **selbst melden** und sich nach einem Plattendefekt **nachweislich** wiederherstellen lassen:

- Das restic-Backup wird regelmäßig *geprüft* (Repository-Check + echte Stichproben-Wiederherstellung), nicht nur geschrieben.
- Jeder eigene systemd-Dienst, der scheitert, meldet sich per Benachrichtigung – nicht erst, wenn man zufällig `dotdoctor` aufruft.
- `dotdoctor` zeigt Backup-Alter, Prüf-Ergebnis und Timer-Zustand; eine tägliche Wache meldet *neue* Probleme.
- Eine Schritt-für-Schritt-Anleitung beschreibt den Neuaufbau von Null.

## Warum

Ausrichtung im Dashboard: Betrieb 3→4, Sicherheit 3→4, Doku 3→4, Qualität 2→4. Offene Todos a785c8 (Restore-Test),
c2a44e (Timer-Fehler melden), a04fa3 (WIEDERHERSTELLUNG.md) und Teile von 3ed241/31a96c (Tests für Shell-Werkzeuge,
idempotentes install.sh) gehören zusammen: Ein Backup, das nie probeweise zurückgespielt wurde, ist nur eine Hoffnung,
und ein Timer, der still scheitert, fällt erst auf, wenn es zu spät ist.

## Meilensteine

- [x] 1. `backup verify`: `restic check` mit Daten-Stichprobe + Stichproben-Wiederherstellung einzelner Dateien
      (Vergleich mit dem Original, wenn unverändert), Ergebnis als JSON in `~/.local/state/backup/last-verify`.
      Tests mit restic-/secret-tool-Attrappen (`tests/test_backup.py`).
- [x] 2. Ausfälle melden: `notify-failure@.service` + `unit-failed` (Benachrichtigung mit letzten Log-Zeilen),
      `OnFailure=` an allen eigenen User-Diensten, `backup-verify.timer` (monatlich). Statischer Test der Units
      (`tests/test_units.py`: OnFailure gesetzt, Timer↔Service, ExecStart-Ziele existieren).
- [x] 3. `dotdoctor`: Abschnitt „Backup“ (Alter, Prüf-Ergebnis + Alter, Timer aktiv, fehlgeschlagene Units) als
      testbare Funktionen + Unit-Tests; erscheint auch in `--json`.
- [x] 4. Wache: `dotdoctor --notify` + täglicher Timer – benachrichtigt nur bei *neuen* ✗/⚠ zu Backup und Diensten
      (Zustand in `~/.local/state/dotdoctor/`), kein Spam. Tests.
- [x] 5. `docs/WIEDERHERSTELLUNG.md`: Neuinstallation von Null (Arch, Schlüsselbund, restic-Restore, Timeshift-Rollback,
      greetd-Login-Probleme), verlinkt aus README.
- [x] 6. `install.sh` idempotent + `--dry-run`, belegt durch einen Test mit Fake-`$HOME` und stow-/sudo-Attrappen;
      Tests für `log.sh`.

## Risiken

- Kein echtes restic auf der claude-box (Download verboten) → `backup verify` nur gegen eine restic-Attrappe getestet.
  Die restic-Befehle (`ls --json`, `restore --include --verify`, `check --read-data-subset`) sind gegen die Doku
  geprüft, aber der echte Lauf auf dem ThinkPad steht aus.
- systemd-User-Units und Benachrichtigungen lassen sich hier nicht laufen lassen (kein systemd-User-Bus, kein
  notify-send) → nur statisch prüfbar.
- `--read-data-subset` lädt Daten vom Backup-Ziel herunter; bei B2 kann das (geringe) Kosten verursachen.

## Fragen an Jason

- **install.sh überschreibt geänderte Dateien in `/etc`** (z. B. `pacman.conf`) mit der Repo-Fassung und legt die alte
  als `<datei>.vor-install` daneben (Annahme: das Repo ist die Wahrheit). Nur `timeshift.json` wird nie überschrieben.
  Lieber bei Abweichung nachfragen/abbrechen?
- **Wie viel Daten soll `backup verify` monatlich nachladen?** Annahme: `VERIFY_DATA_SUBSET=1%` des Repos pro Lauf
  (änderbar in `~/.config/backup/config`). Bei B2 kostet Download Geld (aber erst über dem Freikontingent).
- **Monatlich prüfen** (Annahme) oder öfter?
- **dotdoctor: Backup älter als 14 Tage ist jetzt ✗** (Exit-Code 1), vorher nur ⚠. Annahme: zwei Wochen ohne
  Backup ist ein echter Fehler. Schwelle: `BACKUP_FAIL_DAYS` in `bin/.local/bin/dotdoctor`.
- **Wache alle 12 h** (`dotdoctor-watch.timer`, 10 min nach dem Start) – passt der Rhythmus?
- Welches Backup-Ziel nutzt du tatsächlich (B2 / Storage Box / Drive)? Für die Wiederherstellungs-Anleitung nehme ich
  alle drei aus `config.example` auf.

## Stand

Lauf 1 (2026-12-04): Plan angelegt, Meilensteine 1–5 erledigt.

- `backup verify` (M1): `restic check --read-data-subset` + zufällige Dateien (≤ 20 MB) mit `--verify` zurückholen
  und, wenn das Original seit dem Backup unverändert ist (gleiche mtime), Byte für Byte vergleichen. Ergebnis als
  JSON in `~/.local/state/backup/last-verify`. 14 Tests gegen Attrappen in `tests/fakes/` (restic, secret-tool,
  notify-send, journalctl, systemctl).
- Ausfälle melden (M2): `unit-failed` + `notify-failure@.service` (Paket `scripts`), `OnFailure=` an allen eigenen
  Diensten, `backup-verify.timer` monatlich. `backup` meldet unter systemd nicht mehr selbst (sonst doppelt).
  `tests/test_units.py` prüft die Units statisch und mit `systemd-analyze verify` (zählt auch Warnungen).
- dotdoctor (M3): neuer Abschnitt „Backup“ (`backup_findings()`, testbar), ersetzt die alte Backup-Zeile in „System“.
- Wache (M4): `dotdoctor --notify` + `dotdoctor-watch.timer`, meldet nur neue ⚠/✗ (Zahlen im Text zählen nicht).
- Doku (M5): `docs/WIEDERHERSTELLUNG.md`, aus README verlinkt. Nicht auf echter Hardware durchgespielt.

Lauf 2 (2026-12-04): Meilenstein 6 erledigt – Vorhaben komplett.

- `install.sh` (M6): saubere Optionen (`--dry-run`/`-n`, `--move-conflicts`, `--help`, unbekannte Option → Exit 2).
  Eigene Konfliktsuche wie stow (mit Ordner-Falten), läuft auch ohne installiertes stow und *vor* jeder Änderung:
  Konflikte werden gelistet (Abbruch) oder mit `--move-conflicts` nach `~/.dotfiles-backup/<Zeit>/` verschoben.
  Wiederholbar: Systemdateien nur bei Unterschied kopieren (alte Fassung als `.vor-install`), `timeshift.json` nur
  beim ersten Mal (sonst überschreibt jeder Lauf die auf dem Rechner gewählte Partition), Hook nur setzen, wenn er
  fehlt, Farbschema nur erzeugen, wenn `~/.config/quickshell/colors.json` fehlt (vorher setzte jeder Lauf das
  Wallpaper-Schema auf Orange zurück). `--noconfirm` bei pacman/yay, Temp-Ordner von yay wird aufgeräumt.
- `tests/test_install.py` (14 Tests): Repo-Kopie + Wegwerf-`$HOME` + `/etc` unter `INSTALL_SYSROOT`, eigener PATH
  nur aus Attrappen (`tests/fakes/install/`: stow mit Ordner-Falten/Entfalten, sudo, git, matugen, yay, flatpak) und
  Grundwerkzeugen. Belegt u. a.: zweiter Lauf ändert nichts, Probelauf schreibt nichts, Konflikte (Datei, fremder
  Ordner-Link, Datei statt Ordner), Sichern mit `--move-conflicts`.
- `tests/test_log_sh.py` (6 Tests): Werkzeugname, Format, Anhängen, `set -u`, Sonderzeichen.

**Nächstes (nur auf echter Hardware):** `./install.sh --dry-run --packages --system` auf dem ThinkPad – sollte
„keine Konflikte“ und lauter „unverändert“ zeigen (außer timeshift.json: „vorhanden, bleibt“). Weicht `/etc` ab,
zeigt der Probelauf genau welche Datei. Danach `backup verify` einmal echt laufen lassen.

**Stolpersteine:**
- Die stow-Attrappe faltet Ordner wie das echte stow → Attrappen, die nach `~/.config/...` schreiben (matugen),
  landen im Repo. Darum laufen die install-Tests auf einer Kopie des Repos.
- Echtes stow fehlt auf der claude-box: Die eigene Konfliktsuche ist nur gegen die Attrappe geprüft. Auf dem echten
  System läuft danach zusätzlich `stow --simulate` als Gegenprobe (bricht bei Abweichung weiterhin ab).
- restic darf auf der claude-box nicht heruntergeladen werden → alles nur gegen die Attrappe getestet. Annahmen
  über restic: `ls latest --json` liefert pro Zeile einen Knoten mit `type`, `path`, `size`, `mtime` (RFC 3339 mit
  Nanosekunden); `restore --include <abs. pfad> --verify` legt die Datei unter `<target>/<abs. pfad>` ab;
  `check --retry-lock` gibt es ab restic 0.16.
- Nach dem Merge auf dem ThinkPad: `stow` neu laufen lassen (neue Dateien in `scripts/`, `backup/`, `bin/`), dann
  `systemctl --user daemon-reload && systemctl --user enable --now backup-verify.timer dotdoctor-watch.timer`
  und einmal `backup verify` von Hand.
