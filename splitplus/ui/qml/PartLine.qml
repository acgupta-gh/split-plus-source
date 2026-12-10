import QtQuick
import QtQuick.Controls

// One line across a page in the parts editor: where a part begins. Solid = it
// cuts the chapter into files; dashed (amber) = the app's guess, kept only if he
// presses Enter. A click picks it; a drag moves it (`dropped` gives where its
// middle was let go, in the parent's coordinates). `fixed` = the chapter's own
// top, which cannot move.
Item {
    id: root
    property string label: ""
    property bool guess: false
    property bool fixed: false
    property bool picked: false
    property real maxY: 0
    signal pick()
    signal dropped(real centerY)
    signal menu(real x, real y)       // right-click (2.5): the editor opens the line's menu
    height: 22
    z: picked ? 3 : 2
    readonly property color ink: guess ? Theme.check : (fixed ? Theme.sure : Theme.accent)

    // the line itself: solid, or dashes for a guess
    Rectangle {
        visible: !root.guess
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width
        height: root.picked ? 3 : 2
        color: root.ink
    }
    Row {
        visible: root.guess
        anchors.verticalCenter: parent.verticalCenter
        spacing: 5
        Repeater {
            model: Math.ceil(root.width / 13)
            Rectangle { width: 8; height: root.picked ? 3 : 2; color: root.ink }
        }
    }
    Rectangle {
        id: chip
        x: 6
        anchors.verticalCenter: parent.verticalCenter
        width: chipText.implicitWidth + 14
        height: 20
        radius: 10
        color: root.picked ? root.ink : Theme.card
        border.color: root.ink
        border.width: 1
        Label {
            id: chipText
            anchors.centerIn: parent
            text: root.label
            font.pixelSize: 12
            font.weight: Font.DemiBold
            color: root.picked ? Theme.accentInk : root.ink
        }
    }
    MouseArea {
        anchors.fill: parent
        cursorShape: root.fixed ? Qt.PointingHandCursor : Qt.SizeVerCursor
        drag.target: root.fixed ? null : root
        drag.axis: Drag.YAxis
        drag.minimumY: -root.height / 2
        drag.maximumY: root.maxY
        drag.threshold: 4
        property bool moved: false
        onPressed: moved = false
        onPositionChanged: if (drag.active) moved = true
        onReleased: {
            if (moved) root.dropped(root.y + root.height / 2)
            else root.pick()
        }
    }
    // right button only: a left press falls through to the drag above
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.RightButton
        enabled: !root.fixed
        onClicked: function(ev) { root.menu(ev.x, ev.y) }
    }
}
