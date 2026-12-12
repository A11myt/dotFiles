# Abnahme auf dem echten Rechner

`./check.sh` prüft das Repo ohne das echte System (Attrappen, Prüfstände). Was nur auf dem ThinkPad geht –
Firewall laden, echtes restic, pacman, Hyprland/Quickshell sehen – steht als Katalog in
[`abnahme.toml`](abnahme.toml) und wird mit `abnahme` durchgegangen.

## Eine Sitzung

```bash
abnahme                  # Übersicht: ○ offen · ✓ bestanden · ✗ fehlgeschlagen · ↻ veraltet · – übersprungen
abnahme lauf             # alles Offene/Fehlgeschlagene/Veraltete der Reihe nach
abnahme lauf backup      # nur einen Bereich (oder eine id)
abnahme bericht          # Markdown für PR/Dashboard, mit TODO-ERLEDIGT-Zeilen
```

Je Prüfung zeigt `abnahme lauf` Name, Hinweis und Befehl und fragt:

- **Enter / a** ausführen – die Ausgabe läuft live mit, danach werden die Kriterien bewertet
  (Exit-Code, „erwartet“, „verboten“, Höchstdauer). Bei ✗ kann man eine Notiz anhängen.
- **ü** überspringen (z. B. „Neustart nötig“ nur direkt nach einem Kernel-Update sinnvoll).
- **b** beenden – was fertig ist, bleibt gespeichert; der nächste `abnahme lauf` macht dort weiter.

Hat die Prüfung eine Frage („Wechseln Klick und Mausrad die Arbeitsfläche?“), kommt sie nach dem Befehl:
**j** bestanden, **n** fehlgeschlagen (mit Notiz), **ü** offen lassen.

Prüfungen, die das System **verändern** (`install.sh`, `dotupdate`, `sysupdate`, Firewall anwenden,
`backup anbinden`), fragen ein zweites Mal und laufen nie mit `--ja`. Prüfungen mit **sudo** fragen sudo selbst
nach dem Passwort. **Interaktive** Befehle (sysupdate, backup anbinden) bekommen das Terminal; dort zählt nur der
Exit-Code.

`abnahme lauf --ja` läuft ohne Nachfragen und nimmt nur Prüfungen ohne Frage, ohne sudo und ohne Änderung.

## Wann ist eine Prüfung wieder offen?

Das Ergebnis wird mit dem Repo-Stand (`git rev-parse HEAD`) gespeichert. `↻ veraltet` wird sie, wenn

- sich seitdem eine der unter `dateien` genannten Repo-Dateien geändert hat (Commits oder Uncommittetes), oder
- die Prüfung selbst im Katalog geändert wurde (Befehl, Kriterien, Frage).

Ein Stand, den git nicht kennt (anderer Klon), gilt nicht als veraltet.

## Automatisch

- `abnahme-auto.timer` (User-Timer, aktiviert `install.sh --system` über `system/UNITS`) lässt einmal pro Woche
  `abnahme lauf --ja --alle` laufen: alle Prüfungen ohne Frage, sudo und Änderung, auch bestandene – so fällt auf,
  wenn sich der Rechner seit der Abnahme verändert hat (Paket entfernt, Link kaputt …).
- `dotdoctor` zeigt im Abschnitt „Abnahme“ Fehlschläge, wieder offene und noch offene Prüfungen (`--abnahme`: nur
  dieser Abschnitt); die Wache (`dotdoctor --notify`) meldet **neue Fehlschläge** per Benachrichtigung.
- `dotupdate` sagt nach dem Update in einer Zeile, welche Prüfungen durch die neuen Commits wieder offen sind
  (`abnahme kurz`).

## Fehlschlag – und jetzt?

`abnahme zeige <id>` zeigt Befehl, Kriterien, Notiz und die letzten 40 Ausgabezeilen. Zwei Möglichkeiten:

1. Das Setup ist kaputt → reparieren (README, `docs/WIEDERHERSTELLUNG.md`), dann `abnahme lauf <id>`.
2. Die Erwartung im Katalog ist falsch (die Regexe sind gegen den Quelltext geschrieben, nicht gegen echte
   Ausgaben) → `docs/abnahme.toml` korrigieren und committen.

Von Hand setzen geht auch: `abnahme setze <id> ok|fehler|offen [notiz]`.

## Katalog erweitern

Felder stehen oben in `abnahme.toml`. Faustregeln:

- **id** sprechend (`firewall-syntax`), **todo** = Dashboard-Todo-Id, wenn es eins gibt. Der Bericht schreibt
  `TODO-ERLEDIGT: <todo>` erst, wenn alle Prüfungen mit dieser todo-Id bestanden sind.
- Lieber prüfbare Kriterien (`erwartet`, `verboten`, `exit`) als eine Frage; eine Frage nur für das, was man
  sehen muss.
- `dateien` so eng wie möglich, sonst ist nach jedem PR alles wieder offen.
- Befehle laufen in bash im Repo-Ordner; zsh-Funktionen wie `qs-restart` mit `zsh -ic qs-restart`.

`tests/test_abnahme.py` prüft den Katalog (Pflichtfelder, Typen, Regexe, doppelte ids, ob `dateien` existieren),
`tests/test_befehle.py` die aufgerufenen Programme: Jedes muss ein eigenes Werkzeug aus `bin/` sein oder in
`packages/befehle.txt` stehen (Tippfehler und fehlende Pakete fallen so schon vor der Abnahme auf) – beides läuft in
`./check.sh`.

Stand: `~/.local/state/abnahme/stand.json`. Der Bericht landet bewusst nicht automatisch im Repo (öffentlich;
`--ausgabe` hängt Befehlsausgaben an – vorher lesen).
