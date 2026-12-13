import QtQuick
import Quickshell

// Liest Dateien wirklich (über XMLHttpRequest, QML_XHR_ALLOW_FILE_READ=1), schreibt nichts
QtObject {
    id: fv
    readonly property string qsSimType: "FileView"
    default property list<QtObject> qsSimChildren
    property string path: ""
    property bool preload: true
    property bool blockLoading: false
    property bool blockAllReads: false
    property bool blockWrites: false
    property bool printErrors: true
    property bool watchChanges: false
    property bool atomicWrites: true
    property bool qsSimDone: false
    signal loaded()
    property var adapter: null
    property string qsSimText: ""
    signal fileChanged()
    signal loadFailed(var error)
    signal saved()
    signal saveFailed(var error)
    signal adapterUpdated()

    function qsSimRead() {
        qsSimDone = false
        if (!path) return
        const x = new XMLHttpRequest()
        x.open("GET", "file://" + path, false)
        try { x.send() } catch (e) { qsSimText = ""; loadFailed(1); return }
        if (x.status !== 0 && x.status !== 200 || x.responseText === null) { qsSimText = ""; loadFailed(1); return }
        qsSimText = x.responseText
        if (adapter && adapter.qsSimApply) adapter.qsSimApply(qsSimText)
        qsSimDone = true
        loaded()
    }
    onPathChanged: Qt.callLater(qsSimRead)
    onAdapterChanged: if (adapter) adapter.qsSimFile = fv
    Component.onCompleted: {
        for (const c of qsSimChildren) if (c && c.qsSimType === "JsonAdapter") adapter = c
        QsSim.watchers.push(fv)
    }
    function text() { if (!qsSimDone) qsSimRead(); return qsSimText }
    function data() { return text() }
    function setText(t) { qsSimText = t; QsSim.log("write", path) }
    function setData(d) { QsSim.log("write", path) }
    function reload() { qsSimRead() }
    function waitForJob() { return true }
    function writeAdapter() { QsSim.log("write", path) }
}
