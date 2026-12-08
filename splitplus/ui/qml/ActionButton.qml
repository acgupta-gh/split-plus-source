import QtQuick
import QtQuick.Controls

// A quiet secondary button with a visible outline; `flat` is a text-only link button.
Button {
    id: root
    property string glyph: ""
    implicitHeight: 32
    implicitWidth: Math.max(48, row.implicitWidth + leftPadding + rightPadding)
    font.pixelSize: 13
    leftPadding: glyph !== "" ? 10 : 12
    rightPadding: 12
    hoverEnabled: true
    background: Rectangle {
        radius: 6
        color: !root.enabled ? "transparent" : root.down ? Theme.press : root.hovered ? Theme.hover
               : (root.flat ? "transparent" : Theme.card)
        border.color: root.flat ? "transparent" : (root.enabled ? Theme.fieldEdge : Theme.line)
        border.width: 1
    }
    contentItem: Item {
        implicitWidth: row.implicitWidth
        implicitHeight: row.implicitHeight
        Row {
            id: row
            anchors.centerIn: parent
            spacing: 6
            Icon {
                visible: root.glyph !== ""
                glyph: root.glyph
                size: 13
                anchors.verticalCenter: parent.verticalCenter
                color: label.color
            }
            Text {
                id: label
                text: root.text
                font: root.font
                anchors.verticalCenter: parent.verticalCenter
                color: root.enabled ? (root.flat ? Theme.accent : Theme.text) : Theme.faint
            }
        }
    }
}
