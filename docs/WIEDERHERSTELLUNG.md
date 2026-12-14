# Wiederherstellung – vom leeren Rechner zum fertigen Setup

> Stand: aus dem Repo abgeleitet und zweifach durchgespielt: `tests/test_generalprobe.py` (frisches `$HOME` →
> `bootstrap.sh` → `install.sh` → Backup anbinden und zurückholen, mit Attrappen für pacman, restic und den
> Schlüsselbund) und die **Arch-Probe** `tests/archprobe.py bootstrap [--voll]` (echtes Arch-Grundsystem im Container:
> `bootstrap.sh` per Pipe wie bei `curl | bash`, echtes pacman für git/base-devel und – mit `--voll` – die ganze
> `pkglist.txt`, echtes stow, `/etc` mit echtem nft/sshd/PAM/systemd geprüft; nur AUR/Flatpak, Neustart, grafischer
> Login und restic bleiben außen vor). **Noch nicht auf echter Hardware durchgespielt.** Wer es durchspielt:
> Abweichungen hier korrigieren.

Drei Fälle, vom harmlosesten zum schlimmsten:

| Was ist passiert? | Abschnitt |
|---|---|
| Login-Bildschirm kommt nicht / Schlüsselbund bleibt gesperrt / Leiste fehlt | [4. Login-Probleme](#4-login-probleme-greetd-schlüsselbund-hyprland) |
| System nach einem Update kaputt, `~` aber in Ordnung | [3. Timeshift-Rollback](#3-system-zurückrollen-timeshift) (ein einzelnes Paket: `sysupdate zurueck`) |
| Platte tot / Laptop neu | [1. Neuinstallation](#1-neuinstallation-von-null) (`bootstrap.sh`, holt auch die Daten zurück) |

**Vorsorge bei jedem Update:** `sysupdate` statt `yay -Syu` (Klick auf die Update-Anzeige der Leiste) – stoppt bei
Arch-News mit „manual intervention“, Akku unter 30 % ohne Netzteil, vollem `/` oder `/boot` und laufendem pacman,
und zeigt danach liegen gebliebene `.pacnew` (`sysupdate pacnew`) und einen nötigen Neustart.

**Vorsorge, solange der alte Rechner noch läuft:** `dotdrift` zeigt, was nur auf dem Rechner existiert und nach
einem Neuaufbau fehlen würde (nachinstallierte Pakete, in `/etc` geänderte Dateien, von Hand aktivierte Timer,
Dateien, die Programme ins Repo geschrieben haben). Mit `dotdrift <bereich> --write` ins Repo übernehmen und
committen. Die dotdoctor-Wache meldet neue Abweichungen von selbst (höchstens einmal pro Woche).

**Vorher griffbereit haben** (nicht im Repo, nicht nur auf dem Laptop!):

- das **restic-Passwort** (hat `backup init` einmal angezeigt – Passwortmanager/Papier)
- Zugang zum Backup-Ziel: B2-Schlüssel, SSH-Key für die Storage Box oder rclone-Zugang zu Google Drive
  (siehe `backup/.config/backup/config.example`)
- Login-Passwort, das du wieder verwenden willst (es entsperrt später den Schlüsselbund)

Die persönliche Liste dazu – was sperren, was mitbringen – erzeugt `zugaenge notfall` auf dem alten Gerät
(siehe [SICHERHEIT.md](SICHERHEIT.md#zugänge-im-blick-zugaenge)); `zugaenge bestaetigt restic` vermerkt, dass das
restic-Passwort wirklich außerhalb liegt.

---

## 1. Neuinstallation von Null

Der Weg ist ein Befehl, zweimal aufgerufen: `bootstrap.sh` (im Repo-Wurzelordner). Es merkt sich erledigte Schritte
(`~/.local/state/bootstrap/erledigt`), ein erneuter Aufruf macht beim ersten offenen Schritt weiter; `--probe`
zeigt nur, was passieren würde.

1. **Arch installieren**, z. B. mit `archinstall`: Benutzer anlegen (sudo), NetworkManager, Profil *minimal*
   (das Zusatz-Repo *multilib* muss nicht an sein: `install.sh --packages` übernimmt vorher die `pacman.conf` aus dem
   Repo, wenn ihr Repos fehlen – `steam`/`lib32-*` brauchen es),
   *Disk encryption* (LUKS – nachträglich nicht mehr möglich, dotdoctor warnt sonst; siehe [SICHERHEIT.md](SICHERHEIT.md)) –
   Desktop und Login-Manager kommen aus dem Repo. Neu starten, auf der Konsole einloggen. Das Login-Passwort ist das,
   das später den Schlüsselbund entsperrt (gleiches wie früher → der alte Schlüsselbund passt, Abschnitt 2, Punkt 5).
2. **Erster Aufruf auf der Konsole:**
   ```bash
   curl -fsSL https://raw.githubusercontent.com/A11myt/dotFiles/main/bootstrap.sh | bash
   ```
   Schritte `pruefen` (Arch, sudo) → `grundpakete` (git, base-devel) → `repo` (klont nach
   `~/Workspace/Github/dotfiles`, HTTPS – SSH-Keys kommen erst mit dem Backup) → `installieren`: zeigt den Probelauf
   von `install.sh --dry-run --packages --system`, fragt bei Dateien in `~`, die Links im Weg stehen (z. B. eine
   Standard-`.zshrc`), ob sie nach `~/.dotfiles-backup/<Zeit>/` dürfen, und installiert dann. Endet mit
   „neu starten, anmelden, bootstrap.sh noch einmal“ – der Schlüsselbund entsteht erst beim grafischen Login.
3. **Neu starten**, am ReGreet-Login anmelden (legt den Schlüsselbund „login“ an), Terminal (SUPER+Return):
   ```bash
   ~/Workspace/Github/dotfiles/bootstrap.sh
   ```
   Schritt `daten`: fragt das restic-Ziel (Beispiele im Prompt, legt `~/.config/backup/config` an) und das
   restic-Passwort ab, bindet das alte Backup an, zeigt den Probelauf und holt nach Rückfrage die Daten zurück
   (Einzelheiten und Handweg: Abschnitt 2). Storage Box: vorher den SSH-Key nach `~/.ssh/` legen (`chmod 600`);
   Google Drive: vorher `rclone config`. Schritt `abschluss`: `nvimpflege restore` (Neovim-Plugins genau auf den
   Stand von `lazy-lock.json`, Rechtschreibdatei, Mason-Werkzeuge – bis ~2 GB; auslassen mit `--ohne-nvim`), dann
   `dotdoctor`.
4. **Offene Handgriffe abarbeiten:** `bootstrap.sh status` (oder `dotdoctor`, Abschnitt „Neuaufbau“) listet, was noch
   fehlt, jeweils mit dem Befehl dazu:
   | Punkt | erledigt, wenn … |
   |---|---|
   | Schlüsselbund | `~/.local/share/keyrings/login.keyring` existiert (einmal grafisch angemeldet) |
   | Daten | `backup zurueckholen` lief (`~/.local/state/backup/last-restore`), oder `--ohne-daten` |
   | Konten | Kalender/Postfächer da (kommen mit den Daten oder SUPER+I); jedes Postfach hat ein Passwort im Schlüsselbund |
   | Wallpaper | einmal gewählt (SUPER+W, setzt auch die Matugen-Farben) |
   | eigenes Backup | `backup run` und `backup verify` liefen auf *diesem* Rechner (zurückgeholte Stände zählen nicht) |

   Ist alles grün, meldet `dotdoctor` einmal „Neuaufbau abgeschlossen“, danach verschwindet der Abschnitt. Bleibt
   etwas bewusst offen (z. B. kein Mail-Konto mehr): `bootstrap.sh fertig`.

Nützlich: `bootstrap.sh --ab installieren` wiederholt ab einem Schritt, `--nur-links` installiert ohne Pakete und
`/etc`, `--ohne-daten` lässt das Backup aus, `--dir PFAD` nimmt einen anderen Ort fürs Repo.

**Timeshift**: `install.sh --system` setzt beim ersten Kopieren die UUID der *neuen* Root-Partition
(`findmnt -no UUID /`) als Ziel ein. Nur wenn die Snapshots auf eine andere Platte sollen: `sudo timeshift-gtk`.
Kontrolle: `sudo timeshift --list` zeigt das Gerät ohne Fehlermeldung.

### Anderer Rechner als das ThinkPad (Ersatzgerät)

Die Dotfiles richten sich nach der Hardware, die `hwprofil` erkennt (nur `/sys` und `/proc`, keine Root-Rechte):

| Merkmal | erkannt an | wirkt auf |
|---|---|---|
| `cpu-intel` / `cpu-amd` | `/proc/cpuinfo` | Microcode (`packages/hw/cpu-*.txt`) |
| `gpu-intel` / `gpu-amd` / `gpu-nvidia` | PCI-Klasse 0x03 (Haupt-GPU = die das Bild ausgibt) | Treiber (`packages/hw/gpu-*.txt`), VA-API/NVIDIA-Variablen in `hypr/envvars.lua` |
| `akku`, `akku-ladegrenze` | `/sys/class/power_supply` (Maus-/Kopfhörer-Akkus zählen nicht) | Ladegrenzen in `/etc/tmpfiles.d` nur mit `akku-ladegrenze` (`system/MANIFEST`: `wenn=`) |
| `bildschirm-intern` | `/sys/class/drm/card*-eDP-*` (auch LVDS/DSI) | Arbeitsfläche 1 und Monitorregel in Hyprland; Desktop: der linke Monitor |
| `helligkeit` | `/sys/class/backlight` (Treiber vor `acpi_video`) | Helligkeitstasten (`brightnessctl -d`), OSD, Regler in SUPER+S |
| `thinkpad` | DMI | feste T470-Panelauflösung, „Intern“/„Wechselakku“ |

Ablauf wie oben; `install.sh --packages` installiert `pkglist.txt` und die passenden `packages/hw/`-Listen in
**einem** pacman-Aufruf (allein würde pacman für `steam`/`vulkan-tools` `nvidia-utils` als Vulkan-Treiber wählen).
Vorher ansehen: `hwprofil` zeigt die erkannte Hardware, `hwprofil pakete` die zusätzlichen Pakete. Falsch erkannt
(z. B. eGPU, ältere NVIDIA-Karte mit Legacy-Treiber aus dem AUR): `~/.config/hwprofil/merkmale` mit `+merkmal` /
`-merkmal`, dann `./install.sh --packages --system`.

Nach dem ersten Login: `dotdoctor --hardware` (steht auch in `bootstrap.sh status`) meldet fehlende Treiber/Microcode
(mit `pacman`-Befehl), Grafik ohne Kerneltreiber oder mit nouveau, fehlenden VA-API-Treiber. Microcode nachinstalliert:
`sudo grub-mkconfig -o /boot/grub/grub.cfg`. Wird die Platte in einen anderen Rechner umgesetzt, meldet `dotdoctor`
(auch die Wache) „Hardware hat sich seit dem letzten Hyprland-Start geändert“ → `./install.sh --packages --system`,
neu anmelden.

Nicht automatisch angepasst: Auflösung/Skalierung eines HiDPI-Panels (`hyprland.lua`, Monitorregel für
`hw.bildschirm_intern`), Firmware-Eigenheiten anderer Laptops (z. B. der ACPI-Check in `dotdoctor` ist T470-typisch,
schadet aber nicht).

### Von Hand (falls bootstrap.sh nicht geht)

```bash
sudo pacman -S --needed git base-devel
git clone https://github.com/A11myt/dotFiles.git ~/Workspace/Github/dotfiles
cd ~/Workspace/Github/dotfiles
./install.sh --dry-run --packages --system   # Probelauf: Konflikte in ~, geänderte Systemdateien
./install.sh --packages --system             # bei Konflikten: zusätzlich --move-conflicts
```

`install.sh` installiert Pakete (Repos, AUR über `yay`, Flatpak), verlinkt alle stow-Pakete, aktiviert den
Secret-Hook, kopiert die Systemdateien nach `/etc` (greetd/ReGreet, PAM, Timeshift, pacman, reflector,
Akku-Ladegrenzen nur bei passender Hardware) und aktiviert die Timer (Sitzung, Hell/Dunkel, Nachtlicht, Backup, Backup-Prüfung,
dotdoctor-Wache). Es darf beliebig oft laufen: Was schon stimmt, bleibt; geänderte Dateien in `/etc` werden als
`<datei>.vor-install` gesichert, `/etc/timeshift/timeshift.json` wird nur beim ersten Mal kopiert. Dann neu
starten, anmelden, weiter mit Abschnitt 2.

Der Repo-Pfad ist nur eine Empfehlung: `dotdoctor` findet das Repo über seinen eigenen stow-Link, die Configs nutzen
`~` statt fester Pfade (`./check.sh` passt darauf auf). Formate, die `~` nicht auflösen (qt5ct/qt6ct, Timeshift),
liegen mit `@HOME@` im Repo; `install.sh` setzt das echte `$HOME` ein – ein anderer Benutzername als `jason` geht
also ohne Handarbeit. Kommt `~/.config/qt5ct/qt5ct.conf` aus einem Backup eines anderen Benutzers, meldet
`dotdoctor` das; Datei löschen und `./install.sh` erneut ausführen.

## 2. Daten zurückholen (restic)

`bootstrap.sh` erledigt die Schritte 1–3 im Schritt `daten`; von Hand (oder um später mehr zu holen) so:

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
   - oder neu eintragen: SUPER+I → Konten (Dienste `qs-mail`, `qs-twitch`; Fernmeldung: `fernmeldung einrichten`,
     Adresse/Token stehen auch im ntfy-/Gotify-/healthchecks-Konto).
6. **Prüfen**: `backup run` (erster Stand vom neuen Rechner), dann `backup verify` und `dotdoctor` – in den
   Abschnitten „Backup“ und „Neuaufbau“ sollte alles grün sein.

## 3. System zurückrollen (Timeshift)

Timeshift sichert nur das System (rsync-Modus, `~` ist ausgenommen); `timeshift-autosnap` legt vor jedem
pacman-Update einen Stand an.

- **Nur ein Paket ist schuld** (System startet, Programm X kaputt seit dem Update) – kleiner als ein Rollback:
  ```bash
  sysupdate verlauf              # letzte Transaktionen: wann, welcher Befehl, welches Paket von → nach
  sysupdate zurueck mesa         # Version vor dem letzten Upgrade aus /var/cache/pacman/pkg installieren
  sysupdate zurueck              # alle Upgrades der letzten Transaktion zurücksetzen (fragt vorher)
  ```
  Fehlt die alte Version im Cache, nennt `sysupdate zurueck` die Adresse im Arch Linux Archive. Danach das Paket in
  `/etc/pacman.conf` unter `IgnorePkg` eintragen, bis der Fehler behoben ist (sonst hebt es das nächste Update wieder).
- **System startet noch** (Konsole reicht, Strg+Alt+F2):
  ```bash
  sudo timeshift --list
  sudo timeshift --restore --snapshot '<Name aus der Liste>'
  ```
- **System startet nicht mehr**: Arch-Live-USB booten, Netz verbinden, `pacman -Sy timeshift` (im Live-System, liegt
  im RAM), dann `timeshift --restore` und beim Fragen nach dem Ziel die Root-Partition wählen. Alternativ:
  vom Live-USB `arch-chroot` und das kaputte Paket mit `pacman -U /var/cache/pacman/pkg/<alte-version>` zurücksetzen.
- Danach: `dotdoctor` (Kernel ≙ installiertes Paket? .pacnew-Dateien? → `sysupdate pacnew`).

## 4. Login-Probleme (greetd, Schlüsselbund, Hyprland)

| Symptom | Ursache / Lösung |
|---|---|
| Schwarzer Bildschirm statt Login | Strg+Alt+F2, einloggen: `journalctl -b -u greetd`. Notlösung: `sudo systemctl disable greetd`, neu starten, auf tty1 einloggen – `.zprofile` startet Hyprland dann direkt. |
| Login-Bildschirm ohne Farben/Wallpaper | `/var/lib/greeter-theme` fehlt oder gehört nicht dir: `sudo install -d -o $USER -g greeter -m 755 /var/lib/greeter-theme`, dann Wallpaper neu wählen (SUPER+W). |
| Schlüsselbund fragt nach Passwort / Mail und Backup gehen nicht | Schlüsselbund-Passwort ≠ Login-Passwort (z. B. nach `passwd`). In Seahorse („Passwörter und Verschlüsselung“) den Bund „Anmeldung“ auf das Login-Passwort ändern. Prüfen, dass `/etc/pam.d/greetd` die zwei `pam_gnome_keyring`-Zeilen enthält (`install.sh --system`). |
| Leiste, Wallpaper, Autostart fehlen | Hyprland ist abgestürzt und im Safe Mode neu gestartet. `dotdoctor` zeigt es an; Logs: `~/.logs/hyprland/`, `~/.logs/hypr-session/`. Config-Fehler beheben, abmelden, neu anmelden. |
| Leiste fehlt, sonst alles normal | `qs-restart`; Fehler stehen in `~/.logs/quickshell.log` (`dotdoctor` zeigt die seit dem letzten Start). `qs-check` sagt, ob das QML im Repo selbst kaputt ist (Datei:Zeile); dann den letzten Stand zurückholen (`git log quickshell/`, `git checkout <commit> -- quickshell/`). |
| Eigene Tools per Tastenkürzel gehen nicht | Hyprland-PATH ohne `~/.local/bin` – `dotdoctor` prüft das; neu anmelden. |
| Taste, Leiste oder Hook tut still nichts | Ein Programm fehlt: `dotdoctor --programme` zeigt fehlende Befehle aus `packages/befehle.txt` mit `pacman`-/`yay`-Befehl. |

## Was vorab automatisch geprüft ist – und was nicht

`./check.sh` (bzw. die Unit-Tests) prüft ohne echtes System, dass nach einem Neuaufbau nichts still bricht:

- **Hyprland-Config** läuft mit einer Attrappe der `hl`-API fehlerfrei durch (0/1/2 externe Monitore, mit und ohne
  Matugen-Farben, Greeter-Config), keine doppelten Tasten, aufgerufene Skripte liegen im Repo.
- **Quickshell-IPC**: jedes `qs ipc call` (Tasten, Skripte, QML) trifft einen `IpcHandler`.
- **Matugen-Templates** rendern zu gültigen Dateien, die Abnehmer (`Theme.qml`, `layout.lua`, `hyprlock.conf`, VS Code,
  Godot) finden ihre Farben.
- **Andere Hardware**: `hwprofil` gegen nachgebaute `/sys`-Bäume (T470, AMD-Laptop, AMD/NVIDIA-Desktop, Hybrid),
  die Hyprland-Config mit diesen Profilen (GPU-Variablen, Desktop ohne eingebauten Bildschirm, Profil fehlt beim ersten
  Start), `install.sh` installiert die `hw/`-Listen in derselben Transaktion und lässt Akku-Dateien auf einem Desktop
  aus; die Arch-Probe löst `pkglist.txt` mit jeder `hw/`-Liste mit echtem pacman auf.
- **Programme**: jedes aufgerufene Programm (Configs, QML, Python- und Shell-Skripte, systemd-Units) steht in
  `packages/befehle.txt`, und dessen Paket wird von `install.sh --packages` installiert. Auf dem Rechner prüft
  `dotdoctor` dieselbe Liste gegen den echten `PATH`.
- **Neovim**: `tests/nvim_probe.py` startet die Config in einem leeren `$HOME` mit den Plugins aus `lazy-lock.json`
  (Lua-Fehler, fehlende Lock-Einträge, Farbschema ohne Zugang zum privaten darknord.nvim). Auf dem Rechner prüft
  `nvimpflege` (bzw. `dotdoctor`, Abschnitt „Neovim“), ob die Plugins dem Lock folgen.

Nicht abgedeckt (nur auf echter Hardware zu sehen): ob Hyprland die Config wirklich so versteht wie die Attrappe,
QML-Layout und -Laufzeitfehler, systemd-Units zur Laufzeit, `install.sh --system`, Treiber/Firmware, greetd/PAM und
das echte restic-Backup.

## Danach immer

```bash
dotdoctor            # alles grün? (auch: fehlen Programme?)
dotdrift             # Rechner wie im Repo? (Pakete, /etc, Timer aus system/UNITS, Links)
systemctl --user list-timers   # backup, backup-verify, dotdoctor-watch, dotdoctor-bericht, session-save, wallthemes-auto, nightlight
fernmeldung test     # kommt die Meldung auf dem Handy an? (wenn eingerichtet)
```

Mit Totmannschalter (healthchecks) meldet der neue Rechner sich unter denselben Check-Namen; der alte Laptop fällt
dort als „down“ auf, sobald er nicht mehr pulst – nach einem Umzug also einmal im healthchecks-Konto bestätigen.
