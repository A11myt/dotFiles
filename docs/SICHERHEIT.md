# Sicherheit – was das Setup schützt, was es prüft, was bei ⚠ zu tun ist

Ein Laptop, der durch fremde WLANs wandert und dessen Dotfiles öffentlich auf GitHub liegen. Die Maßnahmen hier
sollen ohne Pflegeaufwand dafür sorgen, dass (1) niemand aus dem Netz an Dienste kommt, (2) bekannte Lücken nicht
unbemerkt bleiben, (3) keine Zugangsdaten im öffentlichen Repo landen und (4) ein verlorenes Gerät nicht alle
Konten mitnimmt.

```bash
dotdoctor --sicherheit     # nur dieser Abschnitt (Exit 1 bei ✗)
dotdoctor --rechte         # zu offene Rechte privater Dateien schließen
```

## Was aus dem Repo kommt (`./install.sh --system`)

| Datei | Ziel | Wirkung |
|---|---|---|
| `system/nftables/nftables.conf` | `/etc/nftables.conf` + `nftables.service` | Firewall: eingehend zu, ausgehend offen. Eigene Tabelle `inet dotfiles`, kein `flush ruleset` – Docker und VirtualBox behalten ihre Tabellen. |
| `system/sysctl/99-haertung.conf` | `/etc/sysctl.d/` | Kernel-Härtung: Kernel-Adressen/-Log nur für root, eBPF nur für root, kein kexec, keine ICMP-Umleitungen/Source-Routing. |
| `system/ssh/10-haertung.conf` | `/etc/ssh/sshd_config.d/` | Falls sshd mal läuft: nur Schlüssel, kein Root-Login. |
| `hooks/pre-commit` + `hooks/secrets.conf` | `git config core.hooksPath hooks` | blockiert Commits mit Tokens, privaten Schlüsseln, geheimen Kalender-Adressen, `.env` … |

**Eingehend etwas freigeben** (KDE Connect, LocalSend, SSH, mDNS): die passende Kommentarzeile in
`system/nftables/nftables.conf` einkommentieren, `./install.sh --system` (oder nach `/etc/nftables.conf` kopieren) und
`sudo systemctl reload nftables`. Ansehen: `sudo nft list table inet dotfiles`. Achtung: Docker-Ports mit `-p 8080:80`
umgehen die input-Kette (Docker leitet sie per NAT weiter) – im fremden WLAN `-p 127.0.0.1:8080:80` nutzen.

**Firewall bricht etwas?** Kurz aus: `sudo systemctl stop nftables` (nur unsere Tabelle verschwindet), wieder an:
`sudo systemctl start nftables`.

## Was dotdoctor prüft (Abschnitt „Sicherheit“)

| Befund | ⚠/✗ heißt | Was tun |
|---|---|---|
| Firewall aktiv | keine von nftables/ufw/firewalld läuft | `./install.sh --system` oder `sudo systemctl enable --now nftables` |
| Ports im Netz | ohne Firewall lauscht etwas auf allen Schnittstellen (Loopback und DHCP zählen nicht) | Dienst auf `127.0.0.1` binden oder abschalten; mit Firewall nur Info |
| SSH-Server | sshd läuft und erlaubt Passwort- oder Root-Login | `system/ssh/10-haertung.conf` installieren, `sudo systemctl reload sshd` |
| Verschlüsselung | `/` (bzw. `/home`) liegt nicht auf LUKS | nur per Neuinstallation (archinstall: *Disk encryption*), siehe unten |
| Rechte | `~`, `~/.ssh`, `~/.gnupg`, private Schlüssel, `calendars.json`, `mail.json`, `.netrc` für andere zugänglich (✗, wenn lesbar für Geheimnisse) | `dotdoctor --rechte` |
| `~/.git-credentials` | Git-Token im Klartext | Datei löschen; `gh auth git-credential` (siehe `git/.gitconfig`) nutzt den Schlüsselbund |
| SSH-Schlüssel ohne Passphrase | wer die Datei hat, hat den Zugang | `ssh-keygen -p -f ~/.ssh/<schlüssel>`; die Passphrase holt `ssh-askpass-keyring.sh` aus dem Schlüsselbund |
| Bildschirmsperre | hypridle läuft nicht → keine Sperre bei Inaktivität | `hypridle &`, startet sonst mit Hyprland (`autostart.lua`) |
| Kernel-Härtung | Werte aus `99-haertung.conf` nicht wirksam | `sudo sysctl --system` |
| Secret-Check | Hook nicht aktiv | `git -C <repo> config core.hooksPath hooks` (macht `install.sh`) |
| Sicherheitslücken | `arch-audit`: Paket mit bekannter Lücke, für die es ein Update gibt (✗ bei kritisch/hoch) | `sudo pacman -Syu`. Lücken ohne Update stehen nur zur Info da. Ergebnis wird 6 h zwischengespeichert und nach jedem pacman-Lauf neu geholt. |
| Abweichungen → Zugangsdaten im Arbeitsbaum | eine nicht committete Datei in einem stow-Paket sieht nach Token/Schlüssel aus (ein Programm hat über einen gefalteten Ordner-Link ins Repo geschrieben) | **nicht committen**: in `.gitignore` des Pakets eintragen oder das Programm woanders speichern lassen |

Die **Wache** (`dotdoctor-watch.timer`, alle 12 h) meldet per Benachrichtigung, wenn die Firewall aus ist oder eine
neue Lücke mit Update auftaucht – jedes Problem einmal, nicht bei jedem Lauf.

Nicht geprüft: Secure Boot, BIOS-Passwort, Firmware-Updates (`fwupdmgr get-updates`), Browser-Erweiterungen,
Flatpak-Rechte. Das ist bewusst Handarbeit.

## Zugänge im Blick (`zugaenge`)

Welche Schlüssel, Passwörter und Tokens liegen auf diesem Gerät? `zugaenge` listet sie aus dem Katalog
[zugaenge.toml](zugaenge.toml) auf – nur *ob* sie da sind und Eckdaten, nie Werte:

```bash
zugaenge                     # Inventar: Schlüsselbund, SSH, GPG, gh, Kalender, Klartext-Dateien
zugaenge zeige restic        # wofür, wie widerrufen, wie erneuern
zugaenge github              # welche SSH-/GPG-Schlüssel bei GitHub hinterlegt sind – und welche zu keinem Gerät hier gehören
zugaenge notfall             # persönliche Notfallkarte (s. u.) → ausdrucken / in den Passwortmanager
zugaenge bestaetigt restic   # „das restic-Passwort liegt auch im Passwortmanager“ (jährlich erneuern)
zugaenge erneuern ssh        # SSH-Schlüssel austauschen: neu erzeugen, bei GitHub hinterlegen, testen, erst dann tauschen
```

**Warum „außerhalb bestätigen“?** restic-Passwort und Zugang zum Backup-Ziel liegen im Schlüsselbund – also auf dem
Laptop. Ist der weg und das Passwort nirgends sonst, ist auch das Backup verloren. dotdoctor (Abschnitt „Zugänge“)
warnt, bis `zugaenge bestaetigt restic` bzw. `backup-ziel` gelaufen ist, und erinnert nach einem Jahr wieder.
Genauso die Notfallkarte: Nach `zugaenge bestaetigt notfallkarte` merkt sich `zugaenge` ihren Inhalt; kommt ein
Schlüssel oder Konto dazu, meldet dotdoctor „Notfallkarte veraltet“ (`zugaenge notfall --diff` zeigt, was neu ist).

Die **Wache** meldet aus diesem Bereich nur, was sich unbemerkt ändert: ein GPG-Schlüssel läuft in 30 Tagen ab, oder
bei GitHub hängt ein Anmelde-Schlüssel, der seit einem Jahr (bzw. seit 90 Tagen nach dem Anlegen) nie benutzt wurde –
meist ein vergessenes altes Gerät (`gh ssh-key delete <id>`). GitHub wird dafür höchstens einmal am Tag gefragt.

| Befund (dotdoctor „Zugänge“) | Was tun |
|---|---|
| Schlüsselbund nicht erreichbar | anmelden (der Bund wird mit dem Login entsperrt); `secret-tool` kommt aus `libsecret` |
| … fehlt im Schlüsselbund | Befehl aus der Detailzeile (`secret-tool store …`) |
| außerhalb des Geräts gesichert? | in den Passwortmanager/auf Papier, dann `zugaenge bestaetigt <id>` (Knopf „Beheben“) |
| Notfallkarte noch nie abgelegt / veraltet | `zugaenge notfall`, ablegen, `zugaenge bestaetigt notfallkarte` (Knopf „Beheben“) |
| gh: Token im Klartext | `gh auth logout && gh auth login --secure-storage` (Knopf „Beheben“) |
| GPG läuft in N Tagen ab | `gpg --quick-set-expire <fingerabdruck> 1y`, öffentlichen Schlüssel neu verteilen |
| SSH: DSA / RSA unter 3072 Bit | `zugaenge erneuern ssh <name>` |
| GitHub: Anmelde-Schlüssel „…“ lange unbenutzt | gehört er zu keinem Gerät mehr: `gh ssh-key delete <id>` |

## Laptop verloren oder gestohlen

**Am besten vorher:** `zugaenge notfall` erzeugt diese Liste persönlich – mit den Konten, Fingerabdrücken und
GitHub-Schlüssel-ids genau dieses Geräts, in der Reihenfolge unten – und sagt, was zum Wiederherstellen nötig ist.
Ausdrucken oder in den Passwortmanager legen (die Karte enthält keine Passwörter).

Reihenfolge nach Schaden, den ein Finder anrichten kann:

1. **GitHub**: Settings → SSH keys (Schlüssel des Laptops löschen), Sessions, Personal access tokens; `gh`-Token unter
   Applications → Authorized OAuth Apps → GitHub CLI widerrufen.
2. **Mail-Konten**: App-Passwörter widerrufen (stehen im Schlüsselbund, Dienst `qs-mail`).
3. **Kalender**: geheime iCal-Adressen neu erzeugen (Google: „Geheime Adresse zurücksetzen“) und unter SUPER+I neu eintragen.
4. **Backup-Ziel**: Storage-Box-SSH-Key bzw. B2-Application-Key widerrufen; restic-Passwort ändern
   (`restic key add` + `restic key remove <alter>` vom neuen Rechner aus).
5. **Twitch-API** (`qs-twitch`): Client-Secret neu erzeugen.
6. **Fernmeldung**: ntfy-Thema/-Token bzw. Gotify-App-Token und den healthchecks-Ping-Key neu erzeugen (stehen im
   Schlüsselbund, Dienst `fernmeldung`) – sonst kann der Finder Meldungen mitlesen oder falsche Lebenszeichen schicken.
   Vorher lohnt ein Blick ins healthchecks-Konto: Der letzte Puls von `dotdoctor-watch`/`backup` zeigt, wann der
   Laptop zuletzt lief (und mit Netz war).
7. **Neuer Rechner**: [WIEDERHERSTELLUNG.md](WIEDERHERSTELLUNG.md) – dabei neue SSH-Schlüssel erzeugen statt die
   aus dem Backup weiter zu nutzen (`zugaenge erneuern ssh`), danach `zugaenge`: alles ✓? Neue Notfallkarte ablegen.

Ist die Platte mit LUKS verschlüsselt und der Laptop war gesperrt oder aus, sind die Daten selbst sicher; die
Schritte oben sind dann Vorsicht, nicht Pflicht. Ohne LUKS ist alles in `~` lesbar – inklusive Schlüsselbund-Datei
(mit dem Login-Passwort verschlüsselt, also so stark wie das Passwort).
