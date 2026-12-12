import QtQuick

// Eine Instanz des Delegaten je Modell-Eintrag (modelData), wie Quickshell
QtObject {
    readonly property string qsSimType: "Variants"
    default property list<QtObject> qsSimChildren
    property Component delegate: null
    property var model: []
    property var instances: []
    property string reloadableId: ""
    function qsSimBuild() {
        for (const i of instances) i.destroy()
        const out = []
        for (const m of (model ?? [])) {
            const o = delegate ? delegate.createObject(this, { modelData: m }) : null
            if (o) out.push(o)
        }
        instances = out
    }
    onModelChanged: qsSimBuild()
    onDelegateChanged: qsSimBuild()
}
