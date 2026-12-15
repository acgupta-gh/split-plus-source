import QtQuick
import QtQuick.Controls

// The one text box of the app: a white (or dark) field with a visible outline, blue while typing.
// A plain TextField has no outline on a white page (audit 2.9, T1): use this one everywhere.
TextField {
    id: box
    property bool isTextBox: true
    color: Theme.text
    placeholderTextColor: Theme.faint
    selectByMouse: true
    implicitHeight: 32
    leftPadding: 8; rightPadding: 8
    background: Rectangle {
        radius: 5
        color: Theme.field
        border.width: 1
        border.color: box.activeFocus ? Theme.accent : Theme.fieldEdge
        opacity: box.enabled ? 1.0 : 0.6
    }
}
