# Wiederherstellung – vom leeren Rechner zum fertigen Setup

> Stand: aus dem Repo abgeleitet, **noch nicht auf echter Hardware durchgespielt**. Wer es durchspielt: Abweichungen
> hier korrigieren.

Drei Fälle, vom harmlosesten zum schlimmsten:

| Was ist passiert? | Abschnitt |
|---|---|
| Login-Bildschirm kommt nicht / Schlüsselbund bleibt gesperrt / Leiste fehlt | [4. Login-Probleme](#4-login-probleme-greetd-schlüsselbund-hyprland) |
| System nach einem Update kaputt, `~` aber in Ordnung | [3. Timeshift-Rollback](#3-system-zurückrollen-timeshift) |
| Platte tot / Laptop neu | [1. Neuinstallation](#1-neuinstallation-von-null) + [2. Daten zurück](#2-daten-zurückholen-restic) |

**Vorsorge, solange der alte Rechner noch läuft:** `dotdrift` zeigt, was nur auf dem Rechner existiert und nach
einem Neuaufbau fehlen würde (nachinstallierte Pakete, in `/etc` geänderte Dateien, von Hand aktivierte Timer,
Dateien, die Programme ins Repo geschrieben haben). Mit `dotdrift <bereich> --write` ins Repo übernehmen und
committen. Die dotdoctor-Wache meldet neue Abweichungen von selbst (höchstens einmal pro Woche).

**Vorher griffbereit haben** (nicht im Repo, nicht nur auf dem Laptop!):

- das **restic-Passwort** (hat `backup init` einmal angezeigt – Passwortmanager/Papier)
- Zugang zum Backup-Ziel: B2-Schlüssel, SSH-Key für die Storage Box oder rclone-Zugang zu Google Drive
  (siehe `backup/.config/backup/config.example`)
- Login-Passwort, das du wieder verwenden willst (es entsperrt später den Schlüsselbund)

---

## 1. Neuinstallation von Null

1. **Arch installieren**, z. B. mit `archinstall`: Benutzer anlegen (sudo), NetworkManager, Profil *minimal* –
   Desktop und Login-Manager kommen aus dem Repo. Neu starten, auf der Konsole einloggen.
2. **Repo holen** (öffentlich, HTTPS reicht – SSH-Keys kommen erst mit dem Backup zurück):
   ```bash
   sudo pacman -S --needed git base-devel
   git clone https://github.com/A11myt/dotFiles.git ~/Workspace/Github/dotfiles
   cd ~/Workspace/Github/dotfiles
   ```
   Der Pfad ist nur eine Empfehlung: `dotdoctor` findet das Repo über seinen eigenen stow-Link, die Configs nutzen
   `~` statt fester Pfade (`./check.sh` passt darauf auf). Formate, die `~` nicht auflösen (qt5ct/qt6ct, Timeshift),
   liegen mit `@HOME@` im Repo; `install.sh` setzt das echte `$HOME` ein – ein anderer Benutzername als `jason`
   geht also ohne Handarbeit. Kommt `~/.config/qt5ct/qt5ct.conf` aus einem Backup eines anderen Benutzers,
   meldet `dotdoctor` das; Datei löschen und `./install.sh` erneut ausführen.
3. **Alles installieren**:
   ```bash
   ./install.sh --packages --system
   ```
   Das installiert Pakete (Repos, AUR über `yay`, Flatpak), verlinkt alle stow-Pakete, aktiviert den Secret-Hook,
   kopiert die Systemdateien nach `/etc` (greetd/ReGreet, PAM, Timeshift, pacman, reflector, Akku-Ladegrenzen) und
   aktiviert die Timer (Sitzung, Hell/Dunkel, Nachtlicht, Backup, Backup-Prüfung, dotdoctor-Wache).
   Vorher zeigt `./install.sh --dry-run --packages --system`, was passieren würde. Liegen in `~` schon Dateien, wo
   Links hin sollen (z. B. eine Standard-`.zshrc`), bricht `install.sh` ab und listet sie;
   `./install.sh --move-conflicts …` verschiebt sie nach `~/.dotfiles-backup/<Zeit>/`. Das Skript darf beliebig oft
   laufen: Was schon stimmt, bleibt; geänderte Dateien in `/etc` werden als `<datei>.vor-install` gesichert,
   `/etc/timeshift/timeshift.json` wird nur beim ersten Mal kopiert.
4. **Neu starten.** greetd zeigt den ReGreet-Login; mit dem Login-Passwort anmelden. Beim ersten Login legt
   `pam_gnome_keyring` den Schlüsselbund „login“ mit genau diesem Passwort an.
5. **Timeshift**: `timeshift.json` enthält die UUID der *alten* Root-Partition. Einmal `sudo timeshift-gtk`
   (oder `sudo timeshift --list-devices`) öffnen und die neue Partition wählen.
6. Weiter mit Abschnitt 2, danach `dotdoctor`.

## 2. Daten zurückholen (restic)

1. **Zugangsdaten in den Schlüsselbund** (genau die Namen, die `backup` nachschlägt):
   ```bash
   secret-tool store --label="restic Backup-Passwort" backup restic-password   # restic-Passwort eingeben
   # nur bei B2 zusätzlich (Namen wie SECRET_VARS in der config):
   secret-tool store --label=B2_ACCOUNT_ID  backup B2_ACCOUNT_ID
   secret-tool store --label=B2_ACCOUNT_KEY backup B2_ACCOUNT_KEY
   ```
   Storage Box: vorher den SSH-Key aus dem Passwortmanager nach `~/.ssh/` legen (`chmod 600`).
   Google Drive: vorher `rclone config` (Remote `gdrive`, eigene client_id).
2. **Ziel eintragen**: `cp ~/.config/backup/config.example ~/.config/backup/config`, das richtige Ziel einkommentieren.
   **Nicht** `backup init` aufrufen – das Repository gibt es schon (es würde nur ein neues Passwort erzeugen, wenn
   keins im Schlüsselbund liegt).
3. **Verbindung prüfen**: `backup snapshots` – zeigt die Stände des alten Rechners.
4. **Zurückholen** – erst in einen Zwischenordner, dann gezielt übernehmen (überschreibt nichts aus Versehen):
   ```bash
   backup restore ~ /tmp/r            # ganzer letzter Stand von ~  → /tmp/r/home/<du>/…
   # Wichtiges zuerst und gezielt, z. B.:
   rsync -a /tmp/r$HOME/.ssh/                    ~/.ssh/
   rsync -a /tmp/r$HOME/.local/share/quickshell/ ~/.local/share/quickshell/   # Kalender, Postfächer
   rsync -a /tmp/r$HOME/Dokumente/               ~/Dokumente/
   chmod 600 ~/.ssh/id_* ~/.local/share/quickshell/{calendars,mail}.json
   ```
   Einzelne Dateien: `backup restore ~/pfad/zur/datei` (landet in `~/restore`).
   Ein älterer Stand: `backup snapshots`, dann `restic restore <id> --target /tmp/r --include ~/pfad` (vorher
   `RESTIC_REPOSITORY`/`RESTIC_PASSWORD` setzen, z. B. `export RESTIC_PASSWORD=$(secret-tool lookup backup restic-password)`).
   Symlinks aus dem alten `~` (Dotfiles) nicht drüberkopieren – die hat `install.sh` schon richtig gesetzt.
5. **Passwörter der Oberfläche** (Postfächer, Twitch, SSH-Passphrase) liegen im Schlüsselbund. Zwei Wege:
   - alten Schlüsselbund übernehmen (ist im Backup): abmelden, auf der Konsole (Strg+Alt+F2)
     `rsync -a /tmp/r$HOME/.local/share/keyrings/ ~/.local/share/keyrings/`, wieder anmelden. Er entsperrt sich nur
     automatisch, wenn das Login-Passwort dasselbe ist wie früher – sonst siehe Abschnitt 4. Das restic-Passwort aus
     Schritt 1 ist dann doppelt drin, das stört nicht.
   - oder neu eintragen: SUPER+I → Konten (Dienste `qs-mail`, `qs-twitch`).
6. **Prüfen**: `backup run` (erster Stand vom neuen Rechner), dann `backup verify` und `dotdoctor` – im Abschnitt
   „Backup“ sollte alles grün sein.

## 3. System zurückrollen (Timeshift)

Timeshift sichert nur das System (rsync-Modus, `~` ist ausgenommen); `timeshift-autosnap` legt vor jedem
pacman-Update einen Stand an.

- **System startet noch** (Konsole reicht, Strg+Alt+F2):
  ```bash
  sudo timeshift --list
  sudo timeshift --restore --snapshot '<Name aus der Liste>'
  ```
- **System startet nicht mehr**: Arch-Live-USB booten, Netz verbinden, `pacman -Sy timeshift` (im Live-System, liegt
  im RAM), dann `timeshift --restore` und beim Fragen nach dem Ziel die Root-Partition wählen. Alternativ:
  vom Live-USB `arch-chroot` und das kaputte Paket mit `pacman -U /var/cache/pacman/pkg/<alte-version>` zurücksetzen.
- Danach: `dotdoctor` (Kernel ≙ installiertes Paket? .pacnew-Dateien?).

## 4. Login-Probleme (greetd, Schlüsselbund, Hyprland)

| Symptom | Ursache / Lösung |
|---|---|
| Schwarzer Bildschirm statt Login | Strg+Alt+F2, einloggen: `journalctl -b -u greetd`. Notlösung: `sudo systemctl disable greetd`, neu starten, auf tty1 einloggen – `.zprofile` startet Hyprland dann direkt. |
| Login-Bildschirm ohne Farben/Wallpaper | `/var/lib/greeter-theme` fehlt oder gehört nicht dir: `sudo install -d -o $USER -g greeter -m 755 /var/lib/greeter-theme`, dann Wallpaper neu wählen (SUPER+W). |
| Schlüsselbund fragt nach Passwort / Mail und Backup gehen nicht | Schlüsselbund-Passwort ≠ Login-Passwort (z. B. nach `passwd`). In Seahorse („Passwörter und Verschlüsselung“) den Bund „Anmeldung“ auf das Login-Passwort ändern. Prüfen, dass `/etc/pam.d/greetd` die zwei `pam_gnome_keyring`-Zeilen enthält (`install.sh --system`). |
| Leiste, Wallpaper, Autostart fehlen | Hyprland ist abgestürzt und im Safe Mode neu gestartet. `dotdoctor` zeigt es an; Logs: `~/.logs/hyprland/`, `~/.logs/hypr-session/`. Config-Fehler beheben, abmelden, neu anmelden. |
| Leiste fehlt, sonst alles normal | `qs-restart`; Fehler stehen in `~/.logs/quickshell.log`. |
| Eigene Tools per Tastenkürzel gehen nicht | Hyprland-PATH ohne `~/.local/bin` – `dotdoctor` prüft das; neu anmelden. |

## Danach immer

```bash
dotdoctor            # alles grün?
dotdrift             # Rechner wie im Repo? (Pakete, /etc, Timer aus system/UNITS, Links)
systemctl --user list-timers   # backup, backup-verify, dotdoctor-watch, session-save, wallthemes-auto, nightlight
```
