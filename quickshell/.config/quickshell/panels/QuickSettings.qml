import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import Quickshell.Networking
import Quickshell.Bluetooth
import Quickshell.Services.Pipewire
import Quickshell.Services.UPower
import Quickshell.Services.Mpris
import qs
import qs.components
import qs.services
import qs.panels.quick

// Quick Settings (SUPER+S, ⚙): WLAN, Bluetooth, Nicht stören, Energie; Lautstärke, Helligkeit; Medien.
// Pfeil an den Kacheln → Unterseiten WLAN/Bluetooth/Audio/Bildschirme (Panels.page)
DropPanel {
    id: root
    panel: "quick"
    ns: "qs-quick-settings"

    readonly property var wifiDev: Networking.devices.values.find(d => d.type === DeviceType.Wifi) ?? null
    readonly property var wifiNet: wifiDev?.networks?.values.find(n => n.connected) ?? null
    readonly property var bt: Bluetooth.defaultAdapter
    readonly property var btConnected: bt?.devices?.values.find(d => d.connected) ?? null
    readonly property var sink: Pipewire.defaultAudioSink
    readonly property var profiles: [PowerProfile.PowerSaver, PowerProfile.Balanced, PowerProfile.Performance]
    readonly property int profileIdx: Math.max(0, profiles.indexOf(PowerProfiles.profile))
    readonly property var player: Mpris.players.values.find(p => p.isPlaying) ?? Mpris.players.values[0] ?? null

    PwObjectTracker { objects: [root.sink] }

    // Helligkeit: lesen über sysfs, setzen über brightnessctl – Gerät aus hwprofil (kein Regler: Zeile weg)
    property real brightness: 0
    FileView { id: bri; path: Hardware.backlightDir ? Hardware.backlightDir + "/brightness" : ""; blockLoading: true; printErrors: false }
    FileView { id: briMax; path: Hardware.backlightDir ? Hardware.backlightDir + "/max_brightness" : ""; blockLoading: true; printErrors: false }
    function readBrightness() {
        if (!Hardware.backlight) return
        bri.reload(); brightness = Number(bri.text()) / Math.max(1, Number(briMax.text()))
    }
    Process { id: setBri }
    // Nachtlicht und Hell/Dunkel: Zustand über die Werkzeuge
    property var night: ({})
    property var theme: ({})
    onShownChanged: if (shown) { readBrightness(); nightState.running = true; themeState.running = true; displayState.running = true }
    // Bildschirme: aktives Profil/Schnellmodus über `bildschirm status --json`
    property var display: ({})
    readonly property bool displayExtern: (display.monitore ?? []).some(m => !m.intern)
    readonly property var displayLabels: ({ erweitern: "Erweitert", spiegeln: "Gespiegelt", extern: "Nur extern", intern: "Nur Laptop", automatisch: "Automatisch" })
    Process { id: displayState; command: [Quickshell.env("HOME") + "/.local/bin/bildschirm", "status", "--json"]; stdout: StdioCollector { onStreamFinished: { try { root.display = JSON.parse(text) } catch (e) { root.display = {} } } } }
    Process { id: displayCmd; command: [Quickshell.env("HOME") + "/.local/bin/bildschirm", "modus", "weiter"]; onExited: displayState.running = true }
    Process { id: nightState; command: [Quickshell.env("HOME") + "/.local/bin/nightlight", "state"]; stdout: StdioCollector { onStreamFinished: { try { root.night = JSON.parse(text) } catch (e) {} } } }
    Process { id: themeState; command: [Quickshell.env("HOME") + "/.local/bin/wallthemes", "state"]; stdout: StdioCollector { onStreamFinished: { try { root.theme = JSON.parse(text) } catch (e) {} } } }
    Process { id: nightCmd; onExited: nightState.running = true }
    Process { id: themeCmd; onExited: themeState.running = true }
    function nightlight(arg) { nightCmd.command = [Quickshell.env("HOME") + "/.local/bin/nightlight", arg]; nightCmd.running = true }

    function setBrightness(v) {
        brightness = v
        setBri.command = ["brightnessctl", "-q", "-d", Hardware.backlight, "set", Math.round(v * 100) + "%"]
        setBri.running = true
    }

    WifiPage { visible: Panels.page === "wifi"; active: root.shown && visible; Layout.fillWidth: true }
    BluetoothPage { visible: Panels.page === "bluetooth"; active: root.shown && visible; Layout.fillWidth: true }
    AudioPage { visible: Panels.page === "audio"; active: root.shown && visible; Layout.fillWidth: true }
    DisplayPage { visible: Panels.page === "bildschirme"; active: root.shown && visible; Layout.fillWidth: true }

    ColumnLayout {
    id: mainPage
    visible: Panels.page === "main"
    Layout.fillWidth: true
    spacing: 12

    GridLayout {
        Layout.fillWidth: true
        columns: 2
        rowSpacing: 8
        columnSpacing: 8
        Tile {
            icon: !Networking.wifiEnabled ? "󰤮" : (root.wifiNet?.signalStrength ?? 0) > 0.66 ? "󰤨" : (root.wifiNet?.signalStrength ?? 0) > 0.33 ? "󰤥" : "󰤟"
            title: "WLAN"
            sub: root.wifiNet?.name ?? (Networking.wifiEnabled ? "Nicht verbunden" : "Aus")
            on: Networking.wifiEnabled
            detail: true
            onClicked: Networking.wifiEnabled = !Networking.wifiEnabled
            onDetailClicked: Panels.page = "wifi"
        }
        Tile {
            icon: "󰂯"
            title: "Bluetooth"
            sub: root.btConnected?.name ?? (root.bt?.enabled ? "An" : "Aus")
            on: root.bt?.enabled ?? false
            detail: true
            onClicked: if (root.bt) root.bt.enabled = !root.bt.enabled
            onDetailClicked: Panels.page = "bluetooth"
        }
        Tile {
            icon: Notifs.dnd ? "󰂛" : "󰂚"
            title: "Nicht stören"
            sub: Notifs.dnd ? "An" : "Aus"
            on: Notifs.dnd
            onClicked: Notifs.dnd = !Notifs.dnd
        }
        Tile {
            icon: ["󰌪", "󰗑", ""][root.profileIdx]
            title: "Energie"
            sub: ["Sparsam", "Ausgewogen", "Leistung"][root.profileIdx]
            on: root.profileIdx !== 1
            onClicked: PowerProfiles.profile = root.profiles[(root.profileIdx + 1) % 3]
        }
        Tile {
            icon: root.night.active ? "󰖔" : "󰌶"
            title: "Nachtlicht"
            sub: !root.night.installed ? "hyprsunset fehlt"
               : root.night.mode === "on" ? `An · ${root.night.temp} K`
               : root.night.mode === "off" ? "Aus (bis Sonnenwechsel)"
               : root.night.active ? `Automatisch · ${root.night.temp} K` : `Automatisch ab ${root.night.from ?? ""}`
            on: (root.night.installed ?? false) && (root.night.active ?? false)
            onClicked: { root.night = Object.assign({}, root.night, { active: !root.night.active }); root.nightlight("toggle") }
            onRightClicked: root.nightlight("auto")
        }
        Tile {
            icon: "󰔎"
            title: root.theme.mode === "light" ? "Hell" : "Dunkel"
            sub: root.theme.auto ? "Automatisch nach Sonne" : "Von Hand"
            on: root.theme.mode === "light"
            onClicked: {
                const m = root.theme.mode === "light" ? "dark" : "light"
                root.theme = Object.assign({}, root.theme, { mode: m })
                themeCmd.command = [Quickshell.env("HOME") + "/.local/bin/wallthemes", "set", "mode", m]
                themeCmd.running = true
            }
            onRightClicked: { Panels.close(); Quickshell.execDetached(["qs", "ipc", "call", "settings", "open", "colors"]) }
        }
        Tile {
            Layout.columnSpan: 2
            icon: root.displayExtern ? "󰍺" : "󰌢"
            title: "Bildschirme"
            sub: !root.displayExtern ? "Nur Laptop"
               : (root.displayLabels[root.display.aktiv] ?? root.display.aktiv ?? "") || "Profil wählen"
            on: root.displayExtern
            detail: true
            onClicked: root.displayExtern ? (displayCmd.running = true) : (Panels.page = "bildschirme")
            onDetailClicked: Panels.page = "bildschirme"
        }
    }

    // Regler
    RowLayout {
        Layout.fillWidth: true
        spacing: 10
        Text {
            readonly property real v: root.sink?.audio?.volume ?? 0
            text: (root.sink?.audio?.muted || v === 0) ? "󰝟" : v > 0.5 ? "󰕾" : "󰖀"
            color: Theme.primary; font.pixelSize: 18; font.family: Theme.fontUi
            Layout.preferredWidth: 26
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: if (root.sink?.audio) root.sink.audio.muted = !root.sink.audio.muted }
        }
        ThemeSlider {
            Layout.fillWidth: true
            value: root.sink?.audio?.volume ?? 0
            onMoved: v => { if (root.sink?.audio) root.sink.audio.volume = v }
        }
    }
    RowLayout {
        visible: Hardware.backlight !== ""
        Layout.fillWidth: true
        spacing: 10
        Text { text: "󰃟"; color: Theme.primary; font.pixelSize: 18; font.family: Theme.fontUi; Layout.preferredWidth: 26 }
        ThemeSlider {
            Layout.fillWidth: true
            minimum: 0.05
            value: root.brightness
            onMoved: v => root.setBrightness(v)
        }
    }

    // Medien
    Rectangle {
        visible: root.player !== null
        Layout.fillWidth: true
        implicitHeight: 84
        radius: 14
        color: Theme.surfaceContainerHigh
        RowLayout {
            anchors { fill: parent; margins: 10 }
            spacing: 12
            Rectangle {
                Layout.preferredWidth: 64; Layout.preferredHeight: 64
                radius: 10
                color: Theme.surfaceContainerHighest
                clip: true
                Image { anchors.fill: parent; source: root.player?.trackArtUrl ?? ""; fillMode: Image.PreserveAspectCrop; visible: status === Image.Ready }
                Text { anchors.centerIn: parent; text: "󰝚"; color: Theme.fgMuted; font.pixelSize: 24; visible: !(root.player?.trackArtUrl) }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Text { text: root.player?.trackTitle || "Unbekannt"; color: Theme.fg; font.bold: true; font.family: Theme.fontUi; font.pixelSize: Theme.fontPx; elide: Text.ElideRight; Layout.fillWidth: true }
                Text { text: root.player?.trackArtist || root.player?.identity || ""; color: Theme.fgMuted; font.family: Theme.fontUi; font.pixelSize: 12; elide: Text.ElideRight; Layout.fillWidth: true }
                RowLayout {
                    spacing: 6
                    Repeater {
                        model: [
                            { icon: "󰒮", act: () => root.player.previous() },
                            { icon: root.player?.isPlaying ? "󰏤" : "󰐊", act: () => root.player.togglePlaying() },
                            { icon: "󰒭", act: () => root.player.next() }
                        ]
                        delegate: Rectangle {
                            required property var modelData
                            implicitWidth: 34; implicitHeight: 26; radius: 8
                            color: mBtn.containsMouse ? Theme.primary : "transparent"
                            Text { anchors.centerIn: parent; text: modelData.icon; font.pixelSize: 16; font.family: Theme.fontUi; color: mBtn.containsMouse ? Theme.fgOnPrimary : Theme.fg }
                            MouseArea { id: mBtn; anchors.fill: parent; hoverEnabled: true; onClicked: modelData.act() }
                        }
                    }
                }
            }
        }
    }

    // Knöpfe unten
    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        Repeater {
            model: [
                { label: "󰓃  Audio", wide: true, act: () => Panels.page = "audio" },
                { label: "󰌾", wide: false, act: () => { Panels.close(); Quickshell.execDetached(["loginctl", "lock-session"]) } },
                { label: "󰐥", wide: false, act: () => { Panels.close(); Power.toggle() } }
            ]
            delegate: Rectangle {
                required property var modelData
                Layout.fillWidth: modelData.wide
                implicitWidth: 44; implicitHeight: 36; radius: 12
                color: bBtn.containsMouse ? Theme.primary : Theme.surfaceContainerHigh
                Behavior on color { ColorAnimation { duration: 150 } }
                Text { anchors.centerIn: parent; text: modelData.label; font.family: Theme.fontUi; font.pixelSize: Theme.fontPx; color: bBtn.containsMouse ? Theme.fgOnPrimary : Theme.fg }
                MouseArea { id: bBtn; anchors.fill: parent; hoverEnabled: true; onClicked: modelData.act() }
            }
        }
    }
    }
}
