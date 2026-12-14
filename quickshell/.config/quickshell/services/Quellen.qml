pragma Singleton
import QtQuick
import Quickshell
import Quickshell.Io

// Stand der Datenquellen (scripts/quelle.py schreibt ~/.local/state/quickshell/quellen/<name>.json, `quellen` zeigt
// ihn im Terminal). Widgets zeigen damit, warum sie leer sind oder seit wann sie alte Daten zeigen –
// hinweis(name) ist leer, solange alles in Ordnung ist (oder die Quelle nie lief bzw. seit über einem Tag ruht).
Singleton {
    id: root
    readonly property string dir: (Quickshell.env("XDG_STATE_HOME") || Quickshell.env("HOME") + "/.local/state") + "/quickshell/quellen"
    property var stand: ({})
    // für die relative Zeit („seit 2 h“); minütlich reicht
    property real jetzt: Date.now()
    Timer { interval: 60000; repeat: true; running: true; onTriggered: root.jetzt = Date.now() }

    function dauer(s) {
        s = Math.max(0, Math.round(s))
        if (s < 90) return s + " s"
        if (s < 5400) return Math.round(s / 60) + " min"
        if (s < 36 * 3600) return Math.round(s / 3600) + " h"
        const t = Math.round(s / 86400)
        return t === 1 ? "einem Tag" : t + " Tagen"
    }

    // Gleiche Bewertung wie bin/quellen (bewerte): ruht nach einem Tag ohne Abruf, ok ohne Hinweis
    function hinweis(name) {
        const d = stand[name]
        if (!d || !d.stand || d.stand === "ok") return ""
        const now = jetzt / 1000
        if (now - (d.zeit || 0) > 86400) return ""
        const alt = d.aus_cache ? " · zeigt alte Daten" : ""
        if (d.stand === "offline")
            return "󰖪  offline" + (d.letzter_erfolg ? " · Stand von vor " + dauer(now - d.letzter_erfolg) : "") + alt
        if (d.stand === "teilweise") return "󰀦  " + (d.meldung || "teilweise gestört")
        return "󰀦  gestört" + (d.letzter_erfolg ? " seit " + dauer(now - d.letzter_erfolg) : "") + alt
            + (d.meldung ? " · " + d.meldung : "") + " (quellen pruefe " + name + ")"
    }

    function setze(name, text) {
        try { const s = Object.assign({}, stand); s[name] = JSON.parse(text); stand = s } catch (e) {}
    }

    component Datei: FileView {
        required property string name
        path: root.dir + "/" + name + ".json"
        printErrors: false
        watchChanges: true
        onFileChanged: reload()
        onLoaded: root.setze(name, text())
    }
    Datei { name: "wetter" }
    Datei { name: "vorhersage" }
    Datei { name: "nachrichten" }
    Datei { name: "mail" }
    Datei { name: "twitch" }
    Datei { name: "kalender" }
    Datei { name: "wallhaven" }
}
