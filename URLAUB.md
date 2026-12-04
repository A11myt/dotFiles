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
- [ ] 4. Wache: `dotdoctor --notify` + täglicher Timer – benachrichtigt nur bei *neuen* ✗/⚠ zu Backup und Diensten
      (Zustand in `~/.local/state/dotdoctor/`), kein Spam. Tests.
- [ ] 5. `docs/WIEDERHERSTELLUNG.md`: Neuinstallation von Null (Arch, Schlüsselbund, restic-Restore, Timeshift-Rollback,
      greetd-Login-Probleme), verlinkt aus README.
- [ ] 6. `install.sh` idempotent + `--dry-run`, belegt durch einen Test mit Fake-`$HOME` und stow-/sudo-Attrappen;
      Tests für `log.sh`.

## Risiken

- Kein echtes restic auf der claude-box (Download verboten) → `backup verify` nur gegen eine restic-Attrappe getestet.
  Die restic-Befehle (`ls --json`, `restore --include --verify`, `check --read-data-subset`) sind gegen die Doku
  geprüft, aber der echte Lauf auf dem ThinkPad steht aus.
- systemd-User-Units und Benachrichtigungen lassen sich hier nicht laufen lassen (kein systemd-User-Bus, kein
  notify-send) → nur statisch prüfbar.
- `--read-data-subset` lädt Daten vom Backup-Ziel herunter; bei B2 kann das (geringe) Kosten verursachen.

## Fragen an Jason

- **Wie viel Daten soll `backup verify` monatlich nachladen?** Annahme: `VERIFY_DATA_SUBSET=1%` des Repos pro Lauf
  (änderbar in `~/.config/backup/config`). Bei B2 kostet Download Geld (aber erst über dem Freikontingent).
- **Monatlich prüfen** (Annahme) oder öfter?
- Welches Backup-Ziel nutzt du tatsächlich (B2 / Storage Box / Drive)? Für die Wiederherstellungs-Anleitung nehme ich
  alle drei aus `config.example` auf.

## Stand

Lauf 1 (2026-12-04): Plan angelegt.
