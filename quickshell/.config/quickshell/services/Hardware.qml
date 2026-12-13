pragma Singleton
import QtQuick
import Quickshell
import Quickshell.Io

// Hardware dieses Rechners aus `hwprofil speichern` (~/.local/state/hwprofil/profil.json; schreibt Hyprland beim
// Start). Statt fester T470-Werte: Helligkeitsregler (intel_backlight, amdgpu_bl1 …; leer = Desktop ohne
// regelbare Beleuchtung), Merkmale (akku, thinkpad …, siehe hwprofil --help).
Singleton {
    id: root
    property var profile: ({})
    readonly property string backlight: profile.helligkeit ?? ""
    readonly property string backlightDir: backlight ? "/sys/class/backlight/" + backlight : ""
    readonly property var merkmale: profile.merkmale ?? []

    function has(m) { return merkmale.indexOf(m) >= 0 }

    // Anzeigename eines Akkus: beim ThinkPad mit zwei Akkus intern/Wechselakku, sonst schlicht „Akku“
    function batteryLabel(name, count) {
        if (count < 2) return "Akku"
        if (has("thinkpad")) return name === "BAT0" ? "Intern" : "Wechselakku"
        return "Akku " + name.replace(/^BAT/, "")
    }

    FileView {
        path: (Quickshell.env("XDG_STATE_HOME") || Quickshell.env("HOME") + "/.local/state") + "/hwprofil/profil.json"
        printErrors: false
        watchChanges: true
        onFileChanged: reload()
        onLoaded: { try { root.profile = JSON.parse(text()) } catch (e) {} }
    }
}
