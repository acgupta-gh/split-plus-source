import QtQuick
import QtQuick.Controls

// The table of "Only what I pick" (31 Dec 2026, his pick "One table of ticks"): chapters down the side, kinds
// across the top, a tick where they meet. It decides nothing: app.exportCheck has the ticks (ui/pickparts.py).
// Arrows walk the marked square, Space ticks it: the screen's keys call step() and toggle().
Item {
    id: root
    objectName: "workPickParts"
    property var check: null
    readonly property var cols: (check && check.pickCols) || []
    readonly property var rows: (check && check.pickRows) || []
    property int markR: 0                    // -1 = the kinds' names
    property int markC: 0                    // -1 = the chapters' names, 0 = the whole chapter
    property bool marked: false              // drawn once he uses the keys
    property int overR: -2
    property int overC: -2
    signal menuAsked(int row, var item, real x, real y)

    readonly property int nameW: Math.min(210, Math.round(width * 0.36))
    readonly property int headH: 92
    readonly property int lean: 66           // what the last leaning name needs at the right
    readonly property real room: width - nameW - lean
    readonly property int colW: Math.max(28, Math.min(44, Math.floor(room / Math.max(1, cols.length))))
    readonly property real most: Math.max(0, colW * cols.length - room)
    property real shift: 0                   // more kinds than fit: moved sideways
    onMostChanged: shift = Math.min(shift, most)

    function step(dr, dc) {
        if (!rows.length) return
        if (marked) {
            markR = Math.max(-1, Math.min(rows.length - 1, markR + dr))
            markC = Math.max(-1, Math.min(cols.length - 1, markC + dc))
            if (markR === -1 && markC === -1) { if (dr) markR = 0; else markC = 0 }
        }
        marked = true
        if (markR >= 0) list.positionViewAtIndex(markR, ListView.Contain)
        if (markC >= 0) shift = Math.max(Math.min(shift, markC * colW), (markC + 1) * colW - room, 0)
    }
    function press(r, c) { markR = r; markC = c; check.pickPress(r, c) }
    function toggle() { if (rows.length) { marked = true; press(Math.min(markR, rows.length - 1), Math.min(markC, cols.length - 1)) } }
    function reset() { marked = false; markR = 0; markC = 0; shift = 0; list.positionViewAtBeginning() }

    component Spot: MouseArea {
        property int r: 0
        property int c: 0
        property bool can: true
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        cursorShape: can ? Qt.PointingHandCursor : Qt.ArrowCursor
        onContainsMouseChanged: if (containsMouse) { root.overR = r; root.overC = c } else if (root.overR === r && root.overC === c) root.overR = -2
        onClicked: (ev) => {
            if (!can) return
            if (ev.button === Qt.RightButton) { root.markR = r; root.markC = c; root.menuAsked((r + 1) * 1000 + c + 1, parent, ev.x, ev.y) }
            else root.press(r, c)
        }
    }
    component Box: Rectangle {
        property int n: 0                    // how many parts stand here ...
        property int on: 0                   // ... and how many of them are ticked
        width: 18; height: 18; radius: 4
        color: on > 0 ? Press.accent : Press.raised
        border.color: on > 0 ? Press.accent : Press.ink3
        WorkIcon { anchors.centerIn: parent; visible: parent.on > 0 && parent.on === parent.n; name: "check"; size: 13; stroke: 3; color: Press.accentInk }
        Rectangle { anchors.centerIn: parent; visible: parent.on > 0 && parent.on < parent.n; width: 8; height: 2; color: Press.accentInk }
    }

    // ---- the kinds' names
    Item {
        id: head
        width: parent.width
        height: root.headH
        WorkButton {
            objectName: "workPickAll"
            readonly property bool some: root.check !== null && root.check.pickCount > 0
            anchors { left: parent.left; bottom: parent.bottom; bottomMargin: 2 }
            compact: true
            look: "quiet"
            text: some ? "Untick all" : "Tick every part"
            onClicked: root.check.pickAll()
        }
        Item {
            x: root.nameW
            width: parent.width - x
            height: parent.height
            clip: true
            Repeater {
                model: root.cols.length      // a count: a press never throws away the square under it
                Item {
                    id: top
                    required property int index
                    readonly property var one: root.cols[index] || ({})
                    objectName: "workPickCol_" + index
                    x: index * root.colW - root.shift
                    width: root.colW
                    height: head.height
                    Rectangle {
                        anchors { fill: parent; topMargin: parent.height - 24; margins: 1 }
                        radius: 4
                        color: root.overR === -1 && root.overC === top.index ? Press.hover : "transparent"
                        border.width: root.marked && root.markR === -1 && root.markC === top.index ? 2 : 0
                        border.color: Press.accent
                    }
                    Text {
                        id: words
                        x: parent.width / 2 - 3
                        y: parent.height - 8 - height
                        width: Math.min(implicitWidth, 106)
                        transformOrigin: Item.BottomLeft
                        rotation: -48
                        text: top.one.text || ""
                        elide: Text.ElideRight
                        textFormat: Text.PlainText
                        font.family: Press.font
                        font.pixelSize: Press.small
                        font.weight: top.one.on > 0 ? Font.Bold : Font.DemiBold
                        color: top.one.on > 0 ? Press.accent : Press.ink
                        Spot { r: -1; c: top.index; Accessible.role: Accessible.Button; Accessible.name: words.text + ", in every chapter"
                            Accessible.onPressAction: root.press(-1, top.index) }
                    }
                    Item { anchors { fill: parent; topMargin: parent.height - 24 }
                        Spot { r: -1; c: top.index } }
                }
            }
        }
    }

    // ---- the chapters
    ListView {
        id: list
        objectName: "workPickList"
        anchors { left: parent.left; right: parent.right; top: head.bottom; bottom: said.top; bottomMargin: 6 }
        clip: true
        model: root.rows.length
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: list.contentHeight > list.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
        delegate: Item {
            id: line
            required property int index
            readonly property var one: root.rows[index] || ({})
            readonly property bool begins: one.after === true && index > 0 && !(root.rows[index - 1] || ({})).after
            objectName: "workPickRow_" + index
            width: list.width
            height: 32 + (begins ? 26 : 0)
            Text {
                visible: line.begins
                height: 26
                leftPadding: 5
                verticalAlignment: Text.AlignVCenter
                text: "After the chapters"
                font.family: Press.font; font.pixelSize: Press.small; font.weight: Font.Bold
                color: Press.ink2
            }
            Item {
                id: body
                y: line.height - 32
                width: root.nameW + Math.min(root.room, root.colW * root.cols.length) + 4
                height: 32
                Rectangle { width: parent.width; height: 1; color: Press.line }
                Rectangle {
                    objectName: "workPickName_" + line.index
                    y: 3
                    width: root.nameW - 6
                    height: 26
                    radius: 4
                    color: root.overR === line.index && root.overC === -1 && line.one.n > 0 ? Press.hover : "transparent"
                    border.width: root.marked && root.markR === line.index && root.markC === -1 ? 2 : 0
                    border.color: Press.accent
                    Text {
                        anchors { fill: parent; leftMargin: 5; rightMargin: 4 }
                        verticalAlignment: Text.AlignVCenter
                        text: line.one.text || ""
                        elide: Text.ElideRight
                        textFormat: Text.PlainText
                        font.family: Press.font
                        font.pixelSize: Press.small
                        font.weight: root.check !== null && line.one.cells && line.one.cells.some((x) => x.on > 0) ? Font.Bold : Font.Normal
                        color: Press.ink
                    }
                    Spot { r: line.index; c: -1; can: line.one.n > 0; Accessible.role: Accessible.Button
                        Accessible.name: (line.one.text || "") + ", every part"; Accessible.onPressAction: root.press(line.index, -1) }
                }
                Item {
                    x: root.nameW
                    width: parent.width - x
                    height: parent.height
                    clip: true
                    Repeater {
                        model: root.cols.length
                        Item {
                            id: cell
                            required property int index
                            readonly property var it: (line.one.cells || [])[index] || ({n: 0, on: 0})
                            objectName: "workPickCell_" + line.index + "_" + index
                            x: index * root.colW - root.shift
                            width: root.colW
                            height: 32
                            Rectangle {
                                anchors { fill: parent; margins: 3 }
                                radius: 4
                                color: root.overR === line.index && root.overC === cell.index && cell.it.n > 0 ? Press.hover : "transparent"
                                border.width: root.marked && root.markR === line.index && root.markC === cell.index ? 2 : 0
                                border.color: Press.accent
                            }
                            Box { anchors.centerIn: parent; visible: cell.it.n > 0; n: cell.it.n; on: cell.it.on }
                            Spot { r: line.index; c: cell.index; can: cell.it.n > 0
                                Accessible.role: Accessible.CheckBox; Accessible.ignored: cell.it.n === 0; Accessible.checked: cell.it.on > 0
                                Accessible.name: ((root.cols[cell.index] || ({})).text || "") + ", " + (line.one.text || "")
                                Accessible.onPressAction: root.press(line.index, cell.index) }
                        }
                    }
                }
            }
        }
    }
    ScrollBar {
        objectName: "workPickSideways"
        visible: root.most > 0
        orientation: Qt.Horizontal
        x: root.nameW
        width: root.room
        anchors.bottom: said.top
        policy: ScrollBar.AlwaysOn
        size: root.room / (root.room + root.most)
        position: root.shift / (root.room + root.most)
        onPositionChanged: if (pressed) root.shift = position * (root.room + root.most)
    }
    Text {                                   // what a press here means, with its pages
        id: said
        objectName: "workPickSaid"
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 5 }
        height: 20
        elide: Text.ElideRight
        textFormat: Text.PlainText
        text: root.check === null || !root.rows.length ? "" : root.overR > -2 ? root.check.pickSaid(root.overR, root.overC)
            : root.marked ? root.check.pickSaid(root.markR, root.markC) : "Press a kind's name for every chapter, a chapter's name for all its parts."
        font.family: Press.font
        font.pixelSize: Press.small
        color: Press.ink2
    }
}
