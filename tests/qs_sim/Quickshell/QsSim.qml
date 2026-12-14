pragma Singleton
import QtQuick

// Gemeinsamer Teil der Attrappen: Protokoll („qssim {json}“ an tests/qs_sim.py) und die
// IpcHandler nach Ziel, damit der Prüfstand sie wie `qs ipc call` aufrufen kann
QtObject {
    property var handlers: ({})
    function log(kind, data) { console.info("qssim " + JSON.stringify({ kind: kind, data: data })) }
    function register(target, handler) { handlers[target] = handler; log("ipc", target) }
    // NotificationServer-Instanzen (für Test-Benachrichtigungen)
    property var servers: []
    // Fenster-Attrappen (PanelWindow, PopupWindow …) für den Bildschirm in tests/qs_bild.py
    property var windows: []
    // Fenster als reine Daten (tests/qs_bild.py layout()) – Python kann die Attrappen-Typen nicht lesen
    function describe() {
        const num = v => Number(v) || 0
        const name = w => w.panel || w.__att_WlrLayershell_namespace || w.ns || String(w).split("(")[0].split("_QML")[0]
        return windows.map(w => {
            const a = w.anchors, m = w.margins
            let popup = null
            if (w.qsSimType === "PopupWindow") {
                const p = (w.anchor && w.anchor.window) || w.parentWindow
                const idx = windows.findIndex(o => o === p || o.contentItem === p)
                const r = w.anchor ? w.anchor.rect : null
                popup = [idx < 0 ? null : idx, num(r && r.x) + num(w.relativeX), num(r && r.y) + num(w.relativeY)]
            }
            const zone = num(w.exclusiveZone)
            const mode = w.exclusionMode
            return { type: w.qsSimType, name: name(w), visible: !!w.visible, color: String(w.color),
                anchors: { top: !!(a && a.top), bottom: !!(a && a.bottom), left: !!(a && a.left), right: !!(a && a.right) },
                margins: { top: num(m && m.top), bottom: num(m && m.bottom), left: num(m && m.left), right: num(m && m.right) },
                w: num(w.width) || num(w.implicitWidth), h: num(w.height) || num(w.implicitHeight), zone: zone,
                mode: (mode === null || mode === undefined) ? (zone > 0 ? 0 : 2) : num(mode),
                layer: (w.__att_WlrLayershell_layer === undefined || w.__att_WlrLayershell_layer === null) ? 2 : num(w.__att_WlrLayershell_layer),
                popup: popup }
        })
    }
    // Attrappen-Objekt anlegen: make("Quickshell.Services.Mpris", "MprisPlayer", { trackTitle: "…" });
    // unbekannte Eigenschaften sind ein Fehler (sonst prüft der Zustand nicht, was er vorgibt)
    // (Qt.createQmlObject mit dem Singleton als Eltern stürzt ab – daher createComponent + Liste gegen GC)
    property var made: []
    // FileViews mit watchChanges: touched(pfad) meldet ihnen fileChanged(), wie Quickshell bei einer Änderung
    property var watchers: []
    function touched(path) { for (const fv of watchers) if (fv.watchChanges && fv.path === path) fv.fileChanged() }
    function make(mod, type, props) {
        const c = Qt.createComponent(mod, type)
        if (c.status !== Component.Ready) throw new Error(mod + "/" + type + ": " + c.errorString())
        const o = c.createObject(null)
        made.push(o)
        for (const k in props) {
            if (!(k in o)) throw new Error(type + " hat keine Eigenschaft " + k)
            o[k] = props[k]
        }
        return o
    }
}
