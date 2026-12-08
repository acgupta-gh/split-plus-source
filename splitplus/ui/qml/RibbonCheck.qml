import QtQuick
import QtQuick.Controls

// A small switch-like tick box on the ribbon (Output tab), with its key tip.
CheckBox {
    id: root
    property string keyTip: ""
    property string hint: ""
    signal changedByHim(bool on)

    function activate() { if (enabled) { checked = !checked; changedByHim(checked) } }

    implicitHeight: 20
    font.pixelSize: 13
    focusPolicy: Qt.NoFocus
    padding: 0
    spacing: 6
    onToggled: changedByHim(checked)
    opacity: enabled ? 1 : 0.5

    // drawn here, so it reads the same in both looks and when unavailable
    indicator: Rectangle {
        x: root.leftPadding
        anchors.verticalCenter: parent.verticalCenter
        implicitWidth: 16
        implicitHeight: 16
        radius: 3
        color: root.checked ? Theme.accent : Theme.field
        border.color: root.checked ? Theme.accent : Theme.fieldEdge
        Icon {
            anchors.centerIn: parent
            visible: root.checked
            glyph: ""
            size: 11
            color: Theme.accentInk
        }
    }
    contentItem: Text {
        leftPadding: root.indicator.width + root.spacing
        text: root.text
        font: root.font
        color: Theme.text
        verticalAlignment: Text.AlignVCenter
    }
    ToolTip.visible: hovered && hint !== ""
    ToolTip.delay: 500
    ToolTip.text: hint

    KeyTip {
        tip: root.keyTip
        visible: !!keyTips && keyTips.level === 2 && root.keyTip !== "" && root.visible
        x: 2
        y: root.height - height + 6
    }
}
