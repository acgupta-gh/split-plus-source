import QtQuick
import QtQuick.Controls

// The one filled button style: Export, Add books, a dialog's main answer.
Button {
    id: root
    property string glyph: ""
    implicitHeight: 34
    implicitWidth: row.implicitWidth + leftPadding + rightPadding
    font.pixelSize: 14
    font.weight: Font.DemiBold
    leftPadding: 16
    rightPadding: 16
    hoverEnabled: true
    background: Rectangle {
        radius: 6
        color: !root.enabled ? Theme.press : root.down ? Theme.accentPress
               : root.hovered ? Theme.accentHover : Theme.accent
    }
    contentItem: Item {
        implicitWidth: row.implicitWidth
        implicitHeight: row.implicitHeight
        Row {
            id: row
            anchors.centerIn: parent
            spacing: 8
            Icon {
                visible: root.glyph !== ""
                glyph: root.glyph
                size: 14
                anchors.verticalCenter: parent.verticalCenter
                color: lbl.color
            }
            Text {
                id: lbl
                text: root.text
                font: root.font
                anchors.verticalCenter: parent.verticalCenter
                color: root.enabled ? Theme.accentInk : Theme.faint
            }
        }
    }
}
