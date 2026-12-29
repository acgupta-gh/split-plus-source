import QtQuick
import QtQuick.Controls

// The lines "Before you export" and "To know about these files": a sign, the words, a small button.
// lines: [{key, sign, strong, text, button, tip}]. sign: "check" (amber diamond), "unread", "new", "page",
// "wait" (still going on), "seen" (a tick: nothing to do, so the words are quiet). Too many: they scroll.
Item {
    id: root
    property var lines: []
    readonly property int count: lines ? lines.length : 0
    readonly property alias flick: flick
    signal pressed(string key)
    signal menuAsked(int row, var item, real x, real y)

    implicitWidth: 432
    implicitHeight: column.implicitHeight

    function one(i) { return lines && lines[i] !== undefined ? lines[i] : ({}) }
    // titles may hold < or &: never read as markup
    function plain(t) { return String(t || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;") }
    function scroll(by) {                    // by: pages of what is seen
        flick.contentY = Math.max(0, Math.min(flick.contentY + by * (flick.height - 40), flick.contentHeight - flick.height))
    }

    Flickable {
        id: flick
        objectName: "workLinesFlick"
        anchors.fill: parent
        clip: contentHeight > height
        contentHeight: column.implicitHeight
        interactive: contentHeight > height
        boundsBehavior: Flickable.StopAtBounds
        onContentHeightChanged: if (contentY > Math.max(0, contentHeight - height)) contentY = Math.max(0, contentHeight - height)
        ScrollBar.vertical: ScrollBar {
            width: 11
            padding: 3
            policy: flick.contentHeight > flick.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
            background: null
            contentItem: Rectangle { implicitWidth: 5; radius: 2.5; color: Press.ink3 }
        }
        Column {
            id: column
            width: flick.width - (flick.contentHeight > flick.height ? 13 : 0)
            Repeater {
                model: root.count
                Item {
                    id: line
                    required property int index
                    readonly property var l: root.one(index)
                    readonly property bool quiet: l.sign === "seen"
                    // (a picture made without the graphics card draws a sign past the edge of what is clipped)
                    readonly property bool inSight: y + height > flick.contentY && y < flick.contentY + flick.height
                    objectName: "workLineRow_" + (l.key || "")
                    width: column.width
                    height: Math.max(words.implicitHeight, button.visible ? button.height : 0, 20) + 19
                    MouseArea {
                        anchors.fill: parent
                        acceptedButtons: Qt.RightButton
                        onClicked: (e) => root.menuAsked(line.index, line, e.x, e.y)
                    }
                    Item {
                        visible: line.inSight
                        width: 18
                        height: 18
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.verticalCenterOffset: -0.5
                        WorkSign {
                            anchors.centerIn: parent
                            visible: ["check", "unread", "new", "seen"].indexOf(line.l.sign) >= 0
                            st: visible ? line.l.sign : ""
                        }
                        WorkIcon {
                            anchors.centerIn: parent
                            size: 16
                            name: line.l.sign === "page" ? "page" : line.l.sign === "wait" ? "history" : ""
                            color: Press.ink3
                        }
                    }
                    Text {
                        id: words
                        objectName: "workLineWords"
                        x: 26
                        width: parent.width - x - (button.visible ? button.width + 10 : 0)
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.verticalCenterOffset: -0.5
                        text: (line.l.strong ? "<b>" + root.plain(line.l.strong) + "</b>" + (line.l.text ? " " : "") : "") + root.plain(line.l.text)
                        textFormat: Text.StyledText
                        wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                        font.family: Press.font
                        font.pixelSize: Press.body
                        lineHeight: 18
                        lineHeightMode: Text.FixedHeight
                        color: line.quiet ? Press.ink2 : Press.ink
                        HoverHandler { id: over; enabled: (line.l.tip || "") !== "" }
                        ToolTip.visible: over.hovered
                        ToolTip.delay: 600
                        ToolTip.text: line.l.tip || ""
                    }
                    WorkButton {
                        id: button
                        objectName: "workLineButton_" + (line.l.key || "")
                        visible: text !== ""
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.verticalCenterOffset: -0.5
                        compact: true
                        text: line.l.button || ""
                        onClicked: root.pressed(line.l.key)
                    }
                    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Press.line }
                }
            }
        }
    }
}
