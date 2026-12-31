import QtQuick
import QtQuick.Controls

// The one switch of "After the chapters", with its state in words: in the left list and in All parts.
// (The table draws the same shape in its own rows, which are presses of the whole table.)
Item {
    id: root
    property string saves: ""                // "all" | "some" | "none"
    property bool worded: true
    property bool can: true
    signal pressed()
    readonly property string said: saves === "all" ? "Saved" : saves === "some" ? "Some saved" : "Not saved"
    implicitWidth: 28 + (worded ? 6 + word.implicitWidth : 0)
    implicitHeight: 24
    opacity: can ? 1 : 0.5
    Accessible.role: Accessible.CheckBox
    Accessible.name: "Save what comes after the chapters"
    Accessible.checked: saves === "all"
    Accessible.onPressAction: if (can) root.pressed()
    Rectangle {
        id: pill
        anchors.verticalCenter: parent.verticalCenter
        width: 28
        height: 16
        radius: 8
        color: root.saves === "all" ? Press.accent : "transparent"
        border.width: root.saves === "all" ? 0 : 1
        border.color: Press.ink3
        Rectangle {
            x: root.saves === "all" ? parent.width - 14 : root.saves === "some" ? 8 : 2
            y: 2
            width: 12
            height: 12
            radius: 6
            color: root.saves === "all" ? Press.accentInk : Press.ink3
        }
    }
    Text {
        id: word
        visible: root.worded
        anchors.verticalCenter: parent.verticalCenter
        x: 34
        text: root.said
        font.family: Press.font
        font.pixelSize: Press.small
        color: Press.ink2
    }
    MouseArea {
        id: mouse
        anchors.fill: parent
        enabled: root.can
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: root.pressed()
        ToolTip.visible: containsMouse
        ToolTip.delay: 600
        ToolTip.text: (root.saves === "all" ? "Leave out" : "Save") + " everything after the chapters"
    }
}
