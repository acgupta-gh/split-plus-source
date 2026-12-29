import QtQuick
import QtQuick.Controls

// A box of the new screens: a heading, some words, and up to three buttons at the right. The first
// (main) is the filled one, and Enter presses it; Esc and a press beside the box close it.
Popup {
    id: root
    property string heading: ""
    property string text: ""
    property string main: "Close"
    property string second: ""
    property string third: ""
    property int most: 640
    property real openedAt: 0
    default property alias body: extra.data
    signal mainPressed()
    signal secondPressed()
    signal thirdPressed()

    parent: Overlay.overlay
    x: Math.round((parent.width - width) / 2)
    y: Math.round((parent.height - height) / 2)
    width: Math.min(most, parent ? parent.width - 40 : most)
    padding: 22
    topInset: 0; bottomInset: 0; leftInset: 0; rightInset: 0      // the style draws the frame outside the box
    topPadding: 22; bottomPadding: 22; leftPadding: 22; rightPadding: 22
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    enter: null
    exit: null
    Overlay.modal: Rectangle { color: Qt.rgba(10 / 255, 14 / 255, 16 / 255, 0.5) }
    background: Rectangle { radius: 10; color: Press.raised; border.color: Press.line }
    onOpened: openedAt = Date.now()
    // the press that opened it, still held, is not an answer
    function answer(which) { close(); which() }

    contentItem: FocusScope {
        implicitHeight: all.implicitHeight
        Keys.onPressed: (ev) => {
            if (ev.key !== Qt.Key_Return && ev.key !== Qt.Key_Enter) return
            ev.accepted = true
            if (!ev.isAutoRepeat && Date.now() - root.openedAt > 300) root.answer(root.mainPressed)
        }
        focus: true
        Column {
            id: all
            width: parent.width
            spacing: 14
            Text {
                width: parent.width
                text: root.heading
                wrapMode: Text.WordWrap
                font.family: Press.font
                font.pixelSize: 18
                font.weight: Font.Bold
                color: Press.ink
            }
            Text {
                visible: root.text !== ""
                width: parent.width
                text: root.text
                wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                font.family: Press.font
                font.pixelSize: Press.body
                lineHeight: 1.2
                color: Press.ink2
            }
            Item { id: extra; width: parent.width; height: childrenRect.height; visible: children.length > 0 }
            Row {
                anchors.right: parent.right
                spacing: 8
                WorkButton { objectName: "workAskThird"; visible: root.third !== ""; height: 36; text: root.third; onClicked: root.answer(root.thirdPressed) }
                WorkButton { objectName: "workAskSecond"; visible: root.second !== ""; height: 36; text: root.second; onClicked: root.answer(root.secondPressed) }
                WorkButton { objectName: "workAskMain"; look: "main"; text: root.main; keys: "Enter"; onClicked: root.answer(root.mainPressed) }
            }
        }
    }
}
