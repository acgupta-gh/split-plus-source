import QtQuick
import QtQuick.Controls

// The page beside the table: large, with the line where the marked row begins, and at its right the
// page before, the two after it and the one filled button. The looks are WorkPage's; that one reads
// app.work, this one the table. While he runs down the rows no page is drawn: only where he stops.
Item {
    id: root
    objectName: "workTablePage"
    required property var view               // WorkTableView
    readonly property var table: view.table
    readonly property var mark: view.mark
    readonly property var page: table ? table.page : ({})
    readonly property string key: mark.key || ""
    readonly property var near: page.near || []
    readonly property var maps: ({turns: app.pageTurns, cleans: app.pageCleans, sources: app.pageSources, tilts: app.pageTilts})
    readonly property bool live: visible && width > 0 && height > 0 && !racing

    readonly property int bigH: Math.max(200, Math.round(Math.min(height - 65, (width - 126 - 36) / 0.75)))
    readonly property int bigW: Math.round(bigH * 0.75)
    // the three small pages and the button share the height; 62 = the button with words on two lines
    readonly property int foot: Math.max(32 + bigH, Math.min(height - 12, 32 + 3 * 176 + 70))
    readonly property int nearH: Math.max(60, Math.min(150, Math.floor((foot - 32 - 62 - 8) / 3) - 28))

    // ---- rows passed quickly
    readonly property string placeNow: key + "/" + (page.page || 0)
    property double lastAt: 0
    property bool racing: false
    onPlaceNowChanged: {
        const now = Date.now()
        if (now - lastAt < 150) { racing = true; calm.restart() }
        lastAt = now
    }
    Timer { id: calm; interval: 150; onTriggered: root.racing = false }

    function smallOf(n, turnNow) {           // the same page, already drawn small at the right
        for (let i = 0; i < small.count; ++i) {
            const t = small.itemAt(i)
            if (t && t.pic.ready && t.pic.page === n && t.pic.turnNow === turnNow) return t.pic
        }
        return null
    }

    component Words: Text {
        font.family: Press.font
        font.pixelSize: Press.small
        color: Press.ink2
        elide: Text.ElideRight
        textFormat: Text.PlainText
    }

    Item {
        id: both
        width: root.bigW + 12 + 126
        x: Math.round((root.width - width) / 2)
        height: parent.height

        Words {
            id: head
            y: 8
            width: Math.min(implicitWidth, root.bigW)
            height: 24
            verticalAlignment: Text.AlignVCenter
            text: root.page.caption || ""
            font.weight: Font.Bold
            color: Press.ink
        }
        Words {
            id: note
            x: head.width + 6
            y: 8
            width: Math.max(0, Math.min(implicitWidth, root.bigW - x))
            height: 24
            verticalAlignment: Text.AlignVCenter
            text: root.page.note || ""
        }
        WorkThumb {
            id: large
            objectName: "workTableLarge"
            y: 32
            width: root.bigW
            height: root.bigH
            alongX: 0
            page: root.page.page || 0
            turn: root.page.turn === undefined ? -1 : root.page.turn
            maps: root.maps
            live: root.live
            leftOut: !!root.page.leftOut
            blank: "There is no page to show here."
            readonly property var tiny: root.smallOf(page, turnNow)
            small: tiny ? tiny.address : ""
            smallAsk: tiny ? tiny.ask : 0

            WheelHandler {               // the wheel on the page: it is shown over the whole screen, there
                onWheel: (ev) => { if (ev.angleDelta.y > 0 && large.shown) root.view.enlarge(large.page, point.position.x / parent.width, point.position.y / parent.height) }
            }
            Rectangle {
                objectName: "workTableShade"
                visible: line.visible && height > 0
                width: parent.width
                height: Math.max(0, Math.round(line.at * parent.height))
                color: "#473c4448"
            }
            Rectangle {
                visible: large.leftOut
                anchors.centerIn: parent
                width: outWords.implicitWidth + 24
                height: 28
                radius: 14
                color: Press.raised
                border.color: Press.line
                Words { id: outWords; anchors.centerIn: parent; text: "Left out of its file"; font.weight: Font.DemiBold; color: Press.ink }
            }
            MouseArea {
                id: paperMouse
                objectName: "workTablePaper"
                readonly property bool places: !!root.page.lineMoves && large.shown
                property int downPage: 0
                property string downKey: ""
                property bool goes: false
                anchors.fill: parent
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                cursorShape: places ? Qt.CrossCursor : Qt.ArrowCursor
                onPressed: { goes = root.view.free(); downPage = large.page; downKey = root.key }
                onDoubleClicked: {}
                onClicked: (ev) => {
                    if (!goes || downKey !== root.key || downPage !== large.page) return
                    const y = Math.max(0, Math.min(0.94, ev.y / height))
                    if (ev.button === Qt.RightButton) root.view.menuAsked(root.key, paperMouse, ev.x, ev.y)
                    else if (places) root.table.draftPlace(y < 0.04 ? 0 : y)
                }
            }
            // other parts that begin on this page: a press marks their row
            Repeater {
                model: 12
                Item {
                    id: other
                    required property int index
                    readonly property var one: (root.page.marks || [])[index] || null
                    property string downOn: ""
                    objectName: "workTableMark_" + index
                    visible: one !== null && (!line.visible || Math.abs(one.y - line.at) > 0.03)
                    width: parent.width
                    height: 18
                    y: one ? Math.round(one.y * parent.height) - 9 : 0
                    Row {
                        y: 8
                        spacing: 5
                        Repeater {
                            model: Math.ceil(other.width / 13)
                            Rectangle { required property int index; width: Math.min(8, other.width - index * 13); height: 2; color: "#7b8790" }
                        }
                    }
                    Rectangle {
                        anchors { right: parent.right; rightMargin: 6 }
                        width: Math.min(240, otherWords.implicitWidth + 12)
                        height: 18
                        radius: 3
                        color: "#e3e7e9"
                        Words {
                            id: otherWords
                            x: 6
                            width: parent.width - 12
                            height: 18
                            verticalAlignment: Text.AlignVCenter
                            text: other.one ? other.one.name || "" : ""
                            font.weight: Font.DemiBold
                            color: "#2c363b"
                        }
                    }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onPressed: other.downOn = root.view.free() && other.one ? other.one.key : ""
                        onDoubleClicked: {}
                        onClicked: if (other.downOn !== "") root.table.setMark(other.downOn)
                    }
                }
            }
            // the line where the file begins
            Item {
                id: line
                objectName: "workTableLine"
                property real held: -1       // where he holds it, while he drags
                readonly property real at: held >= 0 ? held : Math.max(0, Math.min(1, root.page.y || 0))
                visible: !!root.page.line
                x: -6
                width: parent.width + 12
                height: 20
                y: Math.round(at * parent.height) - 10
                z: 3
                Rectangle { y: 9; width: parent.width; height: 2; radius: 1; color: Press.cut }
                Rectangle {
                    // at the top of the page it must leave the words above the page alone
                    readonly property int most: line.at * large.paper.height < 14
                                                ? Math.min(300, line.width - note.x - note.width - 14) : 300
                    anchors.right: parent.right
                    visible: lineWords.text !== "" && width > 30
                    width: Math.min(most, lineWords.implicitWidth + 16)
                    height: 20
                    radius: 3
                    color: Press.cut
                    Words {
                        id: lineWords
                        objectName: "workTableLineText"
                        x: 8
                        width: parent.width - 16
                        height: 20
                        verticalAlignment: Text.AlignVCenter
                        text: root.page.lineText || ""
                        font.weight: Font.DemiBold
                        color: Press.cutInk
                    }
                }
                MouseArea {
                    id: grab
                    objectName: "workTableGrab"
                    readonly property bool moves: !!root.page.lineMoves && large.shown
                    property real downY: 0
                    property real offset: 0  // from the line to the pointer
                    property int downPage: 0
                    property string downKey: ""
                    property bool goes: false
                    anchors.fill: parent
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    preventStealing: true
                    cursorShape: moves ? Qt.SizeVerCursor : Qt.ArrowCursor
                    function place(ev) {     // a place on the paper, 0..0.94; near the top is the top
                        const y = (mapToItem(large.paper, 0, ev.y).y - offset) / large.paper.height
                        return y < 0.04 ? 0 : Math.min(0.94, y)
                    }
                    function same() { return goes && downKey === root.key && downPage === large.page }
                    onPressed: (ev) => {
                        goes = root.view.free()
                        downPage = large.page
                        downKey = root.key
                        downY = mapToItem(large.paper, 0, ev.y).y
                        offset = downY - line.at * large.paper.height
                    }
                    onPositionChanged: (ev) => {
                        if (!(pressedButtons & Qt.LeftButton) || !moves || !same()) return
                        if (line.held >= 0 || Math.abs(mapToItem(large.paper, 0, ev.y).y - downY) >= 3) line.held = place(ev)
                    }
                    onReleased: {
                        const to = line.held
                        if (to >= 0 && same()) root.table.draftPlace(to)
                        line.held = -1
                    }
                    onCanceled: line.held = -1
                    onDoubleClicked: {}
                    onClicked: (ev) => { if (ev.button === Qt.RightButton && same()) root.view.menuAsked(root.key, grab, ev.x, ev.y) }
                }
            }
        }
        Words {
            y: 32 + (large.page > 0 ? large.paper.height : root.bigH) + 8      // under a wide page, not far below it
            width: root.bigW
            height: 18
            text: root.page.hint || ""
        }

        // ---- the page before, the two after it, and the answer
        Repeater {
            id: small
            model: 3
            Item {
                id: tile
                required property int index
                readonly property var one: root.near[index] || null
                readonly property alias pic: tilePic
                readonly property bool moves: tilePic.page > 0 && !!one.canPress        // the start goes there
                readonly property bool can: moves || (tilePic.page > 0 && !!one.canShow)  // ... or the page is only shown large
                objectName: "workTableNear_" + index
                x: root.bigW + 12
                y: 32 + index * (root.nearH + 28)
                width: 126
                height: root.nearH + 20
                WorkThumb {
                    id: tilePic
                    width: parent.width
                    height: root.nearH
                    page: tile.one ? tile.one.page || 0 : 0
                    maps: root.maps
                    cleaned: false
                    live: root.live
                    wait: large.busy
                    ring: tileMouse.containsMouse && tile.can ? 2 : 0
                }
                Words {
                    y: tilePic.paper.height + 3
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    textFormat: Text.StyledText
                    visible: tilePic.page > 0
                    text: tile.one ? tile.one.label + " <b>" + tile.one.page + "</b>" : ""
                }
                MouseArea {
                    id: tileMouse
                    property int downPage: 0
                    anchors.fill: parent
                    enabled: tile.can
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onPressed: downPage = tilePic.page           // the page he saw when the button went down
                    onDoubleClicked: {}
                    onClicked: { const n = downPage, move = tile.moves; if (root.view.free()) { if (move) root.table.draftPage(n); else root.table.showPage(n) } }
                }
                Accessible.role: Accessible.Button
                Accessible.name: one && one.page > 0 ? one.label + ", page " + one.page : ""
            }
        }
        AbstractButton {
            id: yes
            objectName: "workTableYes"
            readonly property var main: root.mark.main || ({})
            x: root.bigW + 12
            y: root.foot - height
            width: 126
            height: Math.max(44, yesWords.implicitHeight + yesKeys.implicitHeight + 15)
            visible: text !== ""
            text: main.text || ""
            focusPolicy: Qt.NoFocus
            hoverEnabled: true
            HoverHandler { cursorShape: Qt.PointingHandCursor }
            background: Rectangle { radius: Press.radius; color: yes.hovered ? Qt.lighter(Press.accent, 1.12) : Press.accent }
            contentItem: Item {
                Text {
                    id: yesWords
                    y: Math.round((parent.height - height - 3 - yesKeys.height) / 2)
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text: yes.text
                    font.family: Press.font
                    font.pixelSize: Press.body
                    font.weight: Font.DemiBold
                    color: Press.accentInk
                }
                Text {
                    id: yesKeys
                    y: yesWords.y + yesWords.height + 3
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    text: yes.main.keys || ""
                    font.family: Press.font
                    font.pixelSize: Press.small
                    color: Press.accentInk
                    opacity: 0.72
                }
            }
            padding: 5
            onClicked: root.view.yes(false)
        }
    }
}
