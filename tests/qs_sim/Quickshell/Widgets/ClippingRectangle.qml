import QtQuick

// Quickshells Original braucht einen internen C++-Typ (Rand-Shader); hier reicht ein Rechteck mit clip
Rectangle {
    id: root
    clip: true
    property bool contentUnderBorder: false
    property bool contentInsideBorder: !contentUnderBorder
    property Item contentItem: Item { id: ci; parent: root; anchors.fill: parent }
    default property alias qsSimContent: ci.data
}
