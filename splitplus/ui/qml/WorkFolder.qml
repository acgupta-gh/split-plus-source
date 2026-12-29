import QtQuick
import QtQuick.Controls

// The books of a folder he picked, on the first screen (WorkHome): the look through the folder with its
// Stop, then the books with a tick each. Ticks, words and "already split" notes are app.folderScan's own.
// The keys come from WorkHome (handle); Enter and Esc are app.workHome's, so a key and a button are one thing.
Item {
    id: root
    objectName: "workFolder"
    readonly property var scan: app.folderScan
    readonly property bool looking: scan.state === "scanning"
    readonly property bool none: !looking && scan.count === 0
    property int at: 0                       // the row the arrows are on
    // how high the list may be, and is: with more rows than fit the list's own guess of its height is not
    // asked for (it changes while the list scrolls); with fewer, every row is there and the height is true
    readonly property real space: height - head.height - 12 - 14 - 36
    readonly property bool crowded: scan.count * 46 > space
    readonly property real tall: crowded ? space : Math.min(list.contentHeight + 2, space)
    signal menuAsked(int row, var item, real x, real y)

    onLookingChanged: at = 0
    function books(n) { return n === 1 ? "1 book" : n + " books" }
    function tick(row) { scan.toggle(row) }
    function tickAll() { app.workHome.do(scan.chosenCount > 0 ? "folderNone" : "folderAll") }
    function go(row) {
        if (scan.count === 0 || looking) return
        at = Math.max(0, Math.min(scan.count - 1, row))
        list.positionViewAtIndex(at, ListView.Contain)
    }
    function rowItem() { return list.itemAtIndex(at) }
    function handle(k, ctrl, shift, held) {
        if (looking || none) return false
        const page = Math.max(1, Math.floor(list.height / 48) - 1)
        const by = {[Qt.Key_Up]: -1, [Qt.Key_Down]: 1, [Qt.Key_PageUp]: -page, [Qt.Key_PageDown]: page,
                    [Qt.Key_Home]: -scan.count, [Qt.Key_End]: scan.count}[k]
        if (by !== undefined && !ctrl && !shift) { go(at + by); return true }
        if (k === Qt.Key_Space && !ctrl) { if (!held) { go(at); tick(at) } return true }
        if (k === Qt.Key_A && ctrl) { if (!held) tickAll(); return true }
        return false
    }

    component Words: Text {
        font.family: Press.font
        font.pixelSize: Press.body
        color: Press.ink2
    }

    Column {
        id: head
        anchors { left: parent.left; right: parent.right; top: parent.top }
        spacing: 6
        Words {
            objectName: "workFolderHead"
            width: parent.width
            text: root.looking ? "Looking through the folder" : root.none ? "No PDF books in this folder"
                  : root.books(root.scan.count) + " in " + root.scan.folder
            elide: Text.ElideMiddle
            font.pixelSize: Press.title
            font.weight: Font.Bold
            color: Press.ink
            HoverHandler { id: overHead }
            ToolTip.visible: overHead.hovered && truncated
            ToolTip.delay: 600
            ToolTip.text: root.scan.folder
        }
        Words {
            visible: root.looking || root.none
            width: parent.width
            text: root.scan.folder
            elide: Text.ElideMiddle
            HoverHandler { id: overPath }
            ToolTip.visible: overPath.hovered && truncated
            ToolTip.delay: 600
            ToolTip.text: root.scan.folder
        }
        Words { visible: !root.looking && !root.none; text: "Tick the ones to add." }
        Words {
            objectName: "workFolderSummary"
            visible: !root.looking && text !== ""
            width: parent.width
            text: root.scan.summary
            wrapMode: Text.WordWrap
            font.pixelSize: Press.small
            color: Press.ink3
        }
        Item { visible: root.looking; width: 1; height: 6 }
        Rectangle {                          // how far the look has come
            visible: root.looking
            width: parent.width
            height: 8
            radius: 4
            color: Press.sunk
            Rectangle {
                objectName: "workFolderBar"
                width: Math.round(parent.width * Math.max(0, Math.min(1, root.scan.progress)))
                height: parent.height
                radius: 4
                color: Press.accent
            }
        }
        Words {
            objectName: "workFolderText"
            visible: root.looking
            width: parent.width
            text: root.scan.text
            elide: Text.ElideMiddle
        }
    }

    Rectangle {
        id: frame
        visible: !root.looking && !root.none
        anchors { left: parent.left; right: parent.right; top: head.bottom; topMargin: 12 }
        height: root.tall
        radius: Press.radius
        color: Press.raised
        border.color: Press.line
        ListView {
            id: list
            objectName: "workFolderList"
            anchors.fill: parent
            anchors.margins: 1
            clip: true
            cacheBuffer: root.crowded ? 0 : 4000
            model: root.scan.model
            onHeightChanged: Qt.callLater(root.go, root.at)      // a smaller window: his row stays in sight
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {
                width: 11
                padding: 3
                background: null
                policy: list.contentHeight > list.height + 1 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
                contentItem: Rectangle { implicitWidth: 5; radius: 2.5; color: Press.ink3 }
            }
            section.property: "group"
            section.delegate: Words {
                required property string section
                width: list.width
                height: 30
                leftPadding: 14
                verticalAlignment: Text.AlignVCenter
                text: section
                elide: Text.ElideRight
                font.pixelSize: Press.small
                font.weight: Font.DemiBold
                color: Press.ink3
            }
            delegate: Rectangle {
                id: row
                required property int index
                required property string title
                required property string name
                required property string detail
                required property string note
                required property bool warn
                required property var model
                readonly property bool ticked: model.checked
                readonly property bool usable: model.enabled
                objectName: "workFolderRow_" + index
                width: list.width
                height: note !== "" ? 70 : 46
                color: mouse.containsMouse && usable ? Press.hover : "transparent"
                Accessible.role: Accessible.CheckBox
                Accessible.name: title + ", " + detail + (note !== "" ? ", " + note : "")
                Accessible.checked: ticked
                Rectangle { width: parent.width; height: 1; color: Press.line; visible: row.index > 0 || row.y > 0 }
                Rectangle {                  // where the arrows are
                    visible: row.index === root.at
                    width: 3
                    height: parent.height
                    color: Press.accent
                }
                Rectangle {
                    x: 14
                    y: 14
                    width: 18
                    height: 18
                    radius: 4
                    opacity: row.usable ? 1 : 0.4
                    color: row.ticked ? Press.accent : "transparent"
                    border.width: 1.5
                    border.color: row.ticked ? Press.accent : Press.ink3
                    WorkIcon { visible: row.ticked; anchors.centerIn: parent; name: "check"; size: 14; stroke: 2.6; color: Press.accentInk }
                }
                Words {
                    id: names
                    x: 44
                    y: 12
                    width: parent.width - x - details.width - 32
                    text: row.title
                    elide: Text.ElideRight
                    font.weight: Font.DemiBold
                    color: row.usable ? Press.ink : Press.ink3
                }
                Words {
                    id: details
                    anchors { right: parent.right; rightMargin: 16 }
                    y: 12
                    width: Math.min(implicitWidth, parent.width * 0.45)
                    horizontalAlignment: Text.AlignRight
                    text: row.detail
                    elide: Text.ElideMiddle
                }
                Item {
                    visible: row.note !== ""
                    x: 44
                    y: 38
                    width: parent.width - x - 16
                    height: 20
                    WorkIcon { visible: !row.warn; y: 1; size: 16; name: "history"; color: Press.ink2 }
                    WorkSign { visible: row.warn; y: 1; size: 16; st: "check" }
                    Words {
                        id: notes
                        x: 22
                        width: parent.width - x
                        text: row.note
                        elide: Text.ElideRight
                        font.pixelSize: Press.small
                        color: row.warn ? Press.check : Press.ink2
                    }
                }
                MouseArea {
                    id: mouse
                    anchors.fill: parent
                    hoverEnabled: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    cursorShape: row.usable ? Qt.PointingHandCursor : Qt.ArrowCursor
                    onClicked: (m) => {
                        root.at = row.index
                        if (m.button === Qt.RightButton) root.menuAsked(row.index, row, m.x, m.y)
                        else root.tick(row.index)
                    }
                }
                ToolTip.visible: mouse.containsMouse
                ToolTip.delay: 600
                ToolTip.text: row.name + "\n" + row.detail + (row.note !== "" ? "\n" + row.note : "")
            }
        }
    }

    Item {
        id: foot
        width: parent.width
        height: 36
        y: root.looking || root.none ? head.height + 22 : head.height + 12 + root.tall + 14
        WorkButton {
            objectName: "workFolderAll"
            visible: !root.looking && root.scan.count > 1
            anchors.verticalCenter: parent.verticalCenter
            look: "quiet"
            height: 32
            text: root.scan.chosenCount > 0 ? "Untick all" : "Tick all"
            keys: "Ctrl+A"
            onClicked: root.tickAll()
        }
        Row {
            x: root.looking || root.none ? 0 : parent.width - width
            anchors.verticalCenter: parent.verticalCenter
            spacing: 8
            WorkButton {
                objectName: "workFolderPick"
                visible: root.none
                look: "main"
                height: 36
                text: "Pick another folder"
                keys: "Enter"
                onClicked: app.workHome.do("addFolder")
            }
            WorkButton {
                objectName: "workFolderCancel"
                height: 36
                text: root.looking ? "Stop" : "Cancel"
                keys: "Esc"
                onClicked: app.workHome.escape()
            }
            WorkButton {
                objectName: "workFolderAdd"
                visible: !root.looking && !root.none
                enabled: root.scan.chosenCount > 0
                look: "main"
                height: 36
                text: "Add " + root.books(root.scan.chosenCount)
                keys: "Enter"
                onClicked: app.workHome.do("folderAdd")
            }
        }
    }
}
