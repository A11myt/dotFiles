import QtQuick
import QtQuick.Layouts
import qs
import qs.services

// Stand der Datenquelle (services/Quellen.qml) – nur sichtbar, wenn sie gestört oder offline ist
Text {
    property string quelle
    text: Quellen.hinweis(quelle)
    visible: text !== ""
    color: Theme.error
    font.family: Theme.fontUi
    font.pixelSize: 11
    wrapMode: Text.WordWrap
    maximumLineCount: 3
    elide: Text.ElideRight
    Layout.fillWidth: true
}
