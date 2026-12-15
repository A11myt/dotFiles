import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import qs
import qs.components
import qs.services

// Bildschirme-Unterseite: angeschlossene Monitore, Schnellmodi (Beamer, nur Dock …) und Profile.
// Alles über ~/.local/bin/bildschirm (Profile: ~/.config/hypr/bildschirme.toml)
ColumnLayout {
    id: page
    property bool active: false
    spacing: 8

    readonly property string tool: Quickshell.env("HOME") + "/.local/bin/bildschirm"
    property var st: ({})
    property string fehler: ""
    property bool busy: statusProc.running || cmdProc.running
    readonly property var mons: st.monitore ?? []
    readonly property bool externe: mons.some(m => !m.intern)
    readonly property var modi: [
        { id: "erweitern", label: "Erweitern", icon: "󰍺" },
        { id: "spiegeln", label: "Spiegeln", icon: "󰍹" },
        { id: "extern", label: "Nur extern", icon: "󰶐" },
        { id: "intern", label: "Nur Laptop", icon: "󰌢" }
    ]

    function refresh() { statusProc.running = true }
    function run(args) {
        fehler = ""
        cmdProc.command = [tool].concat(args)
        cmdProc.running = true
    }
    onActiveChanged: if (active) refresh()
    // Monitor ein-/ausgesteckt, während die Seite offen ist
    readonly property int screenCount: Quickshell.screens.length
    onScreenCountChanged: if (active) refreshTimer.restart()
    Timer { id: refreshTimer; interval: 1500; onTriggered: page.refresh() }

    Process {
        id: statusProc
        command: [page.tool, "status", "--json"]
        stdout: StdioCollector {
            onStreamFinished: { try { page.st = JSON.parse(text) } catch (e) { page.st = {} } }
        }
        stderr: StdioCollector { onStreamFinished: if (text.trim() !== "") page.fehler = text.trim() }
    }
    Process {
        id: cmdProc
        stderr: StdioCollector { onStreamFinished: if (text.trim() !== "") page.fehler = text.trim() }
        onExited: page.refresh()
    }

    function monSub(m) {
        if (m.aus) return "aus"
        if (m.spiegelt) return "spiegelt " + m.spiegelt
        return `${m.breite}×${m.hoehe} · ${m.hz} Hz` + (m.skalierung !== 1 ? ` · ${m.skalierung}×` : "")
    }

    PageHeader { title: "Bildschirme"; hasToggle: false; busy: page.busy }

    Text {
        visible: page.fehler !== ""
        text: page.fehler
        color: Theme.error; font.family: Theme.fontUi; font.pixelSize: 11
        wrapMode: Text.Wrap; Layout.fillWidth: true
    }

    // ── angeschlossen ──
    Repeater {
        model: page.mons
        delegate: ListRow {
            required property var modelData
            icon: modelData.intern ? "󰌢" : "󰍹"
            title: modelData.intern ? "Eingebauter Bildschirm" : (modelData.modell || modelData.beschreibung || modelData.name)
            sub: page.monSub(modelData)
            trailing: modelData.name
            active: !modelData.aus
        }
    }

    // ── Schnellmodi (nur mit externem Monitor) ──
    Text {
        visible: page.externe
        text: "Schnellmodus"
        color: Theme.fgMuted; font.family: Theme.fontUi; font.pixelSize: 11; font.bold: true
        Layout.topMargin: 4
    }
    GridLayout {
        visible: page.externe
        Layout.fillWidth: true
        columns: 2
        rowSpacing: 6
        columnSpacing: 6
        Repeater {
            model: page.modi
            delegate: ActionButton {
                required property var modelData
                text: modelData.icon + "  " + modelData.label
                primary: page.st.aktiv === modelData.id
                enabled: !page.busy
                onClicked: page.run(["modus", modelData.id])
            }
        }
    }

    // ── Profile ──
    Text {
        text: "Profile"
        color: Theme.fgMuted; font.family: Theme.fontUi; font.pixelSize: 11; font.bold: true
        Layout.topMargin: 4
    }
    Repeater {
        model: page.st.profile ?? []
        delegate: ListRow {
            required property var modelData
            icon: modelData.passt ? "󰄬" : "󰅖"
            title: modelData.name
            sub: modelData.passt ? (modelData.beschreibung || modelData.monitore.join(" + ")) : "passt nicht zu den angeschlossenen Monitoren"
            active: page.st.aktiv === modelData.name
            trailing: page.st.auto === modelData.name ? "auto" : ""
            onClicked: if (modelData.passt && !page.busy) page.run(["anwenden", modelData.name])
        }
    }
    ListRow {
        icon: "󰁨"
        title: "Automatisch"
        sub: "eingebauter links, externe rechts daneben"
        active: page.st.aktiv === "automatisch"
        trailing: page.st.auto === "automatisch" ? "auto" : ""
        onClicked: if (!page.busy) page.run(["anwenden", "automatisch"])
    }
    Text {
        text: "Neue Anordnung merken: bildschirm merken <name>"
        color: Theme.fgMuted; font.family: Theme.fontUi; font.pixelSize: 11
        wrapMode: Text.Wrap; Layout.fillWidth: true
    }
}
