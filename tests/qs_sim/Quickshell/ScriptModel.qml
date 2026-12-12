import QtQuick

// Modell aus einem JS-Array: Delegaten bekommen modelData = values[i] wie bei Quickshell
ListModel {
    dynamicRoles: true
    property var values: []
    property string objectProp: ""
    function indexOf(o) { return (values ?? []).indexOf(o) }
    onValuesChanged: { clear(); for (const v of (values ?? [])) append({ modelData: v }) }
}
