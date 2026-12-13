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
