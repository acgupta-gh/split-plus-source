import QtQuick
import QtQuick.Controls

// The files of an export, one to a row: the names that will be written, or those that were.
// rows: a list model with the roles name, folder, inset, now (being written at this moment), path.
ListView {
    id: root
    objectName: "workFiles"
    property var rows: null
    property int last: -1                    // the row it followed to
    signal menuAsked(int row, var item, real x, real y)

    model: rows
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    interactive: contentHeight > height
    pixelAligned: true
    reuseItems: true
    cacheBuffer: 0
    Accessible.role: Accessible.List
    onModelChanged: last = -1
    onCountChanged: last = -1                // another export's names: follow from its first one
    ScrollBar.vertical: ScrollBar {
        width: 11
        padding: 3
        background: null
        policy: root.contentHeight > root.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
        contentItem: Rectangle { implicitWidth: 5; radius: 2.5; color: Press.ink3 }
    }

    readonly property int rowHigh: 26
    function inSight(row) { const y = row * rowHigh + originY; return y + rowHigh > contentY && y < contentY + height }

    // Keeps the file being written in sight. Once he has scrolled away to read other names it leaves
    // him there, and goes on when that row is in sight again.
    function follow(row) {
        if (row < 0 || row >= count) return
        const away = last >= 0 && row > last && !inSight(last)
        last = row
        if (!away && !moving) positionViewAtIndex(row, ListView.Contain)
    }
    function scroll(how) {
        const by = {up: -rowHigh, down: rowHigh, pageUp: rowHigh - height, pageDown: height - rowHigh}[how]
        const most = originY + Math.max(0, contentHeight - height)
        contentY = how === "home" ? originY : how === "end" ? most
                   : Math.max(originY, Math.min(most, contentY + (by || 0)))
    }

    delegate: Item {
        id: line
        required property int index
        required property string name
        required property bool folder
        required property bool inset
        required property bool now
        objectName: "workFile_" + index
        width: ListView.view.width
        height: root.rowHigh
        Accessible.role: Accessible.ListItem
        Accessible.name: name
        Rectangle { anchors.fill: parent; anchors.rightMargin: 14; radius: 4; color: Press.hover; visible: over.hovered }
        WorkIcon {
            id: sign
            x: line.inset ? 25 : 1
            anchors.verticalCenter: parent.verticalCenter
            name: line.folder ? "folder" : "page"
            size: 16
            color: line.now ? Press.accent : Press.ink3
        }
        Text {
            id: words
            anchors { left: sign.right; leftMargin: 9; right: parent.right; rightMargin: 18; verticalCenter: parent.verticalCenter }
            text: line.name
            textFormat: Text.PlainText
            elide: Text.ElideMiddle
            font.family: Press.font
            font.pixelSize: Press.body
            font.weight: line.now ? Font.Bold : Font.Normal
            color: Press.ink
        }
        HoverHandler { id: over }
        TapHandler {
            acceptedButtons: Qt.RightButton
            onTapped: (at) => root.menuAsked(line.index, line, at.position.x, at.position.y)
        }
        ToolTip.visible: over.hovered && words.truncated
        ToolTip.delay: 600
        ToolTip.text: name
    }
}
