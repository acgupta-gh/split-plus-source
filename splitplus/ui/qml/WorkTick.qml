import QtQuick
import QtQuick.Controls

// One yes-or-no setting of the new screens: an 18 px box, its name, and under it what it does. The whole
// row is pressed. It never changes by itself: picked(on) asks, and `on` follows what the app then holds.
AbstractButton {
    id: root
    property bool isSetting: true            // the settings page walks these with Tab
    property bool on: false
    property string about: ""
    signal picked(bool on)

    focusPolicy: Qt.ClickFocus               // so a press here keeps what is still being typed elsewhere
    hoverEnabled: true
    padding: 0
    topPadding: 0
    bottomPadding: 0
    leftPadding: 0
    rightPadding: 0
    implicitHeight: words.implicitHeight
    opacity: enabled ? 1 : 0.45
    onClicked: picked(!on)
    function offers() { return [{text: on ? "Turn it off" : "Turn it on", keys: "Space", act: () => root.picked(!root.on)}] }
    Accessible.role: Accessible.CheckBox
    Accessible.name: text
    Accessible.description: about
    Accessible.checkable: true
    Accessible.checked: on
    HoverHandler { cursorShape: root.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }

    background: Rectangle {
        anchors.fill: parent
        anchors.margins: -8
        radius: Press.radius
        color: root.hovered && root.enabled ? Press.hover : "transparent"
        border.width: root.visualFocus ? 2 : 0
        border.color: Press.accent
    }
    contentItem: Item {
        implicitHeight: words.implicitHeight
        Rectangle {
            id: box
            y: 1
            width: 18
            height: 18
            radius: 4
            color: root.on ? Press.accent : Press.raised
            border.color: root.on ? Press.accent : Press.ink3
            WorkIcon { anchors.centerIn: parent; visible: root.on; name: "check"; size: 14; stroke: 3; color: Press.accentInk }
        }
        Column {
            id: words
            x: 28
            width: parent.width - x
            spacing: 2
            Text {
                width: parent.width
                text: root.text
                wrapMode: Text.WordWrap
                font.family: Press.font
                font.pixelSize: Press.body
                font.weight: Font.DemiBold
                color: Press.ink
            }
            Text {
                visible: root.about !== ""
                width: parent.width
                text: root.about
                wrapMode: Text.WordWrap
                font.family: Press.font
                font.pixelSize: Press.small
                color: Press.ink2
            }
        }
    }
}
