# Nacharbeiten nach Updates

Manche Änderungen am Repo brauchen auf einem **bestehenden** Rechner einen einmaligen Schritt, den neue Links allein
nicht erledigen: alte Links ins Repo aufräumen, Dateien umziehen, Reste eines früheren Aufbaus entfernen. Früher stand
so etwas als Todo „Nach Merge von PR #X auf dem ThinkPad … ausführen“ – und musste auf jedem weiteren Rechner wieder
jemandem einfallen. Heute liegt es als Skript in `nacharbeiten/` und läuft von selbst.

## Ablauf

| Wann | Was passiert |
|---|---|
| `dotupdate --check` | zeigt, welche Nacharbeiten das Update mitbringt (Titel, ob sudo nötig ist) |
| `dotupdate` | nach `install.sh`: `nacharbeit lauf --ja` – unbedenkliche Nacharbeiten laufen ohne Rückfrage, solche mit sudo oder „von Hand“ bleiben offen und werden genannt |
| `bootstrap.sh` (Schritt `abschluss`) | dasselbe; auf einem frischen Rechner ist meist alles „nicht nötig“ und wird so gemerkt – aus dem Backup zurückgeholte Altlasten werden hier aufgeräumt |
| `./install.sh` von Hand | nennt offene Nacharbeiten nur (`nacharbeit kurz`) |
| `dotdoctor` | Abschnitt „Nacharbeiten“: offen → ⚠, fehlgeschlagen → ✗ (auch die Wache); Beheben-Knopf → `nacharbeit lauf` |

Von Hand: `nacharbeit` (Übersicht), `nacharbeit lauf [--probe]`, `nacharbeit zeige <nr>`,
`nacharbeit setze <nr> erledigt|offen`. Alle Aufrufe: [WERKZEUGE.md](WERKZEUGE.md#nacharbeit).

## Zustände

| Zustand | Bedeutung | wird wieder geprüft? |
|---|---|---|
| ○ offen | `noetig` hat auf diesem Rechner etwas gefunden | ja |
| ✓ erledigt | `ausfuehren` lief, die Gegenprobe (`noetig` danach) fand nichts mehr | nie |
| – nicht nötig | `noetig` fand beim Lauf nichts (z. B. frischer Rechner) | nie |
| ✋ von Hand | `ausfuehren` gab nur eine Anleitung aus (Exit 3); nach getaner Arbeit `nacharbeit setze <nr> erledigt` | ja |
| ✗ fehlgeschlagen | `noetig`/`ausfuehren` mit Fehler, oder nach dem Ausführen weiter „nötig“ | ja |

`nacharbeit liste` prüft nur und merkt sich nichts; erst `nacharbeit lauf` schreibt den Stand
(`~/.local/state/nacharbeit/stand.json`). Erledigtes wird nie erneut geprüft – eine Nacharbeit ist ein einmaliger Umzug,
keine Dauerprüfung (dafür gibt es `dotdoctor`).

## Eine neue Nacharbeit schreiben

```bash
bin/.local/bin/nacharbeit neu alte-mako-config  # legt nacharbeiten/NNNN-alte-mako-config.sh aus der Vorlage an
```

- **Kopf:** `# titel:` (Pflicht), `# pr:` (Nummer, optional), `# sudo: ja` (dann nie ohne Rückfrage), danach die
  Beschreibung als Kommentar bis zur ersten leeren `#`-Zeile.
- **`noetig`:** Exit 0 = nötig, 1 = nicht nötig. Nur lesen! Was gefunden wurde, auf stdout (erscheint in der Übersicht).
  Muss schnell sein (läuft in `dotdoctor`), Zeitlimit 120 s.
- **`ausfuehren`:** Exit 0 = erledigt, 3 = nur von Hand möglich (Anleitung auf stdout), alles andere = fehlgeschlagen.
  Muss gefahrlos wiederholbar sein und darf nichts löschen, was nicht eindeutig zum alten Stand gehört.
- **Umgebung:** `DOTFILES_REPO` = Repo-Ordner, Arbeitsordner ist das Repo, `$HOME` wie beim Aufruf.
- **Nummern** nie wiederverwenden oder umbenennen – die Id (`0003-name`) ist der Schlüssel im Stand jedes Rechners.
  Eine überholte Nacharbeit bleibt liegen (auf frischen Rechnern ist sie „nicht nötig“).
- **Test:** in `tests/test_nacharbeit.py`, Klasse `EchteNacharbeitenTest`: Altlast in einem Wegwerf-`$HOME` nachstellen,
  `noetig` → 0, `ausfuehren`, danach `noetig` → 1. Dass jede Nacharbeit in einem frischen `$HOME` „nicht nötig“ ist
  und das Format stimmt, prüft der Test für alle automatisch.

**Nacharbeit oder nicht?** Gehört der Schritt zu jedem Lauf (Links setzen, Vorlagen anlegen) → `install.sh`.
Muss jemand etwas ansehen oder bestätigen (Ausdruck, Passwortmanager, echtes Gerät) → `docs/abnahme.toml`.
Einmaliger Umzug eines alten Stands auf bestehenden Rechnern → Nacharbeit.
