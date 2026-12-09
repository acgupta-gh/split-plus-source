import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// One line of a right-click menu (2.4): what it does, and on the right the key that does
// the same thing, so the menu also teaches the keys. Every item a menu holds is also on
// the ribbon, a key, or a button where the thing is shown: a menu is never the only way.
// In the app's own colours (AppMenu), greyed when it cannot be done now.
MenuItem {
    id: control
    property string keys: ""

    leftPadding: 14
    rightPadding: 14
    topPadding: 4
    bottomPadding: 4
    leftInset: 4
    rightInset: 4

    contentItem: RowLayout {
        spacing: 28
        Label {
            Layout.fillWidth: true
            text: control.text
            font.pixelSize: 13
            color: control.enabled ? Theme.text : Theme.faint
            opacity: control.enabled ? 1 : 0.75
            elide: Text.ElideRight
        }
        Label {
            visible: control.keys !== ""
            text: control.keys
            font.pixelSize: 12
            color: Theme.faint
            opacity: control.enabled ? 1 : 0.6
        }
    }
    background: Rectangle {
        implicitWidth: 200
        implicitHeight: 28
        radius: 4
        color: control.enabled && (control.highlighted || control.down) ? Theme.hover : "transparent"
    }
}
