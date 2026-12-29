import QtQuick
import QtQuick.Controls

// A choice of many in the new screens: a button with what is chosen now; a press, Enter or Space opens the
// list (WorkMenu). It never changes by itself: picked(i) asks, and `index` follows what the app then holds.
AbstractButton {
    id: root
    property bool isSetting: true            // the settings page walks these with Tab
    property var options: []                 // plain words
    property int index: -1
    property string name: ""                 // what is chosen here, for a screen reader
    property alias menuOpen: list.visible
    signal picked(int i)

    text: options && options[index] !== undefined ? options[index] : ""
    focusPolicy: Qt.ClickFocus
    hoverEnabled: true
    topPadding: 0
    bottomPadding: 0
    leftPadding: 10
    rightPadding: 32
    implicitHeight: 32
    implicitWidth: Math.max(220, words.implicitWidth + leftPadding + rightPadding)
    opacity: enabled ? 1 : 0.45
    onClicked: open()
    Keys.onReturnPressed: (ev) => { if (!ev.isAutoRepeat) open() }
    Keys.onEnterPressed: (ev) => { if (!ev.isAutoRepeat) open() }
    function offers() {
        return Array.from(options || []).map((t, i) => ({text: t, keys: i === index ? "✓" : "", act: () => root.pick(i)}))
    }
    function pick(i) { if (i !== index) picked(i) }
    function open() {
        list.show(offers().map((o, i) => ({id: String(i), text: o.text, keys: o.keys, on: true})), root, 0, height + 4)
        list.currentIndex = index
    }
    Accessible.role: Accessible.ComboBox
    Accessible.name: name !== "" ? name + ": " + text : text
    HoverHandler { cursorShape: root.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }

    background: Rectangle {
        radius: Press.radius
        color: root.hovered && root.enabled ? Press.hover : Press.raised
        border.color: root.visualFocus || list.visible ? Press.accent : Press.line
        border.width: root.visualFocus ? 2 : 1
        WorkIcon { anchors { right: parent.right; rightMargin: 9; verticalCenter: parent.verticalCenter } name: "down"; size: 16 }
    }
    contentItem: Text {
        id: words
        verticalAlignment: Text.AlignVCenter
        text: root.text
        elide: Text.ElideRight
        font.family: Press.font
        font.pixelSize: Press.body
        color: Press.ink
        ToolTip.visible: truncated && root.hovered && !list.visible
        ToolTip.delay: 600
        ToolTip.text: text
    }
    WorkMenu {
        id: list
        objectName: root.objectName + "_list"
        onPicked: (id) => root.pick(parseInt(id))
    }
}
