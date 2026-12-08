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
   **Kurzweg für die Schritte 2 und 3:** `curl -fsSL https://raw.githubusercontent.com/A11myt/dotFiles/main/bootstrap.sh | bash`
   – erledigt beides mit Probelauf und Rückfragen; bricht etwas ab, macht ein erneuter Aufruf dort weiter
   (`bash ~/Workspace/Github/dotfiles/bootstrap.sh status` zeigt den Stand). Dann neu starten, anmelden und im
   Terminal `~/Workspace/Github/dotfiles/bootstrap.sh` noch einmal: Der Schritt „daten“ fragt nach dem restic-Ziel
   und dem Passwort und erledigt Abschnitt 2 (anbinden, Probelauf, zurückholen); danach läuft `dotdoctor`.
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
5. **Timeshift**: `install.sh --system` setzt beim ersten Kopieren die UUID der *neuen* Root-Partition
   (`findmnt -no UUID /`) als Ziel ein. Nur wenn die Snapshots auf eine andere Platte sollen: `sudo timeshift-gtk`.
   Kontrolle: `sudo timeshift --list` zeigt das Gerät ohne Fehlermeldung.
6. Weiter mit Abschnitt 2, danach `dotdoctor`.

## 2. Daten zurückholen (restic)

1. **Ziel eintragen**: `cp ~/.config/backup/config.example ~/.config/backup/config`, das richtige Ziel einkommentieren.
   Storage Box: vorher den SSH-Key aus dem Passwortmanager nach `~/.ssh/` legen (`chmod 600`).
   Google Drive: vorher `rclone config` (Remote `gdrive`, eigene client_id).
2. **Anbinden**: `backup anbinden` fragt das restic-Passwort (und bei B2 die Zugangsdaten aus `SECRET_VARS`) ab,
   legt es im Schlüsselbund ab und prüft es sofort gegen das Repository. Falsches Passwort → wird wieder entfernt,
   einfach erneut aufrufen. **Nicht** `backup init` – das verweigert ein vorhandenes Repository und verweist hierher.
   Zeigt am Ende die letzten Stände des alten Rechners.
3. **Zurückholen** – was nach `~` kommt, steht in `~/.config/backup/restore.list` (im Repo: SSH, GnuPG, rclone,
   Kalender/Postfächer der Oberfläche, Dokumente, Bilder, Workspace, Obsidian, Firefox, Shell-Verlauf):
   ```bash
   backup zurueckholen --probe        # zeigt je Pfad: neu / schon da / gehört den Dotfiles; dazu, was nicht im Backup ist
   backup zurueckholen                # holt alles aus der Liste
   backup zurueckholen ~/Videos       # oder einzelne Pfade
   ```
   Was schon in `~` liegt, bleibt (ersetzen: `--ueberschreiben`); Links, die `install.sh` gesetzt hat, und alles
   unter einem Link ins Dotfiles-Repo werden nie angefasst. Hieß der Benutzer früher anders, findet es die Dateien
   trotzdem (nimmt den gesicherten Pfad des Stands). Ein älterer Stand: `backup snapshots`, dann
   `--snapshot <id>`; nur Stände eines Rechners: `--host <name>`. `privat` in der Liste setzt danach `chmod go-rwx`.
   Ergebnis steht in `~/.local/state/backup/last-restore`.
4. **Einzelne Dateien** außerhalb der Liste: `backup restore ~/pfad/zur/datei` (landet in `~/restore`), oder
   `backup zurueckholen ~/pfad`.
5. **Passwörter der Oberfläche** (Postfächer, Twitch, SSH-Passphrase) liegen im Schlüsselbund. Zwei Wege:
   - alten Schlüsselbund übernehmen (ist im Backup): angemeldet `backup restore ~/.local/share/keyrings` (landet in
     `~/restore/home/<alter Name>/…`), dann abmelden, auf der Konsole (Strg+Alt+F2)
     `cp -a ~/restore/home/*/.local/share/keyrings/. ~/.local/share/keyrings/`, wieder anmelden. (Nicht über
     `backup zurueckholen`: das braucht den laufenden Schlüsselbund, der dabei ersetzt würde.) Er entsperrt sich nur
     automatisch, wenn das Login-Passwort dasselbe ist wie früher – sonst siehe Abschnitt 4. Das restic-Passwort aus
     Schritt 2 ist dann doppelt drin, das stört nicht.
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
