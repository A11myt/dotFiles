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

## Laptop verloren oder gestohlen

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
   aus dem Backup weiter zu nutzen.

Ist die Platte mit LUKS verschlüsselt und der Laptop war gesperrt oder aus, sind die Daten selbst sicher; die
Schritte oben sind dann Vorsicht, nicht Pflicht. Ohne LUKS ist alles in `~` lesbar – inklusive Schlüsselbund-Datei
(mit dem Login-Passwort verschlüsselt, also so stark wie das Passwort).
