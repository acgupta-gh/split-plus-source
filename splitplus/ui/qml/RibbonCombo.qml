import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A drop-down on the ribbon (the Output tab's choices), with its key tip.
// Every choice saves at once; values come from and go to `app`.
Item {
    id: root
    property alias model: box.model
    property alias currentIndex: box.currentIndex
    property string keyTip: ""
    property string hint: ""
    property string caption: ""
    property int boxWidth: 180
    // Optional shorter names shown in the closed box (same order as the model).
    // The list that drops down, the tooltip and the saved value keep the full ones.
    property var shortModel: []
    property int popupWidth: 0
    signal activated(int index)

    implicitWidth: boxWidth
    implicitHeight: cap.visible ? 46 : 26

    readonly property string shown: (shortModel.length > box.currentIndex && box.currentIndex >= 0)
                                    ? shortModel[box.currentIndex] : box.displayText

    function activate() { box.popup.open() }

    Label {
        id: cap
        visible: root.caption !== ""
        text: root.caption
        font.pixelSize: 12
        color: Theme.subtext
    }
    ComboBox {
        id: box
        objectName: root.objectName !== "" ? root.objectName + "Box" : ""
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        height: 26
        font.pixelSize: 13
        focusPolicy: Qt.NoFocus
        onActivated: function(i) { root.activated(i) }
        background: Rectangle {
            radius: 4
            color: box.hovered ? Theme.hover : Theme.field
            border.color: box.popup.visible ? Theme.accent : Theme.fieldEdge
        }
        contentItem: Text {
            leftPadding: 8
            rightPadding: 4
            text: root.shown
            font: box.font
            color: Theme.text
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter
        }
        popup.width: Math.max(box.width, root.popupWidth)
        // the whole choice on hover, since a long one is cut short
        ToolTip.visible: hovered
        ToolTip.delay: 500
        ToolTip.text: box.displayText + (root.hint !== "" ? "\n" + root.hint : "")
    }
    KeyTip {
        tip: root.keyTip
        visible: !!keyTips && keyTips.level === 2 && root.keyTip !== "" && root.visible
        x: 4
        y: root.height - height + 6
    }
}
