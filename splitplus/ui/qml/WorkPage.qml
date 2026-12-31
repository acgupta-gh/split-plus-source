import QtQuick
import QtQuick.Controls
import QtQuick.Window

// The middle of the working screen: the page in front, large, with the line where its file begins; to
// the left the page before it and the pages around it. A press on the large page, or the line drawn
// along, moves the start there; app.work decides what that means. Every picture is one fixed item, so
// a refresh while the button is down never takes the thing he is pressing away.
Item {
    id: root
    readonly property var taker: app.takeName || ({on: false, reading: false})     // (takename.py)
    objectName: "workPage"
    signal enlarge(int page, real fx, real fy)
    signal menuAsked(string key, int page, real y, var item, real x, real py)

    readonly property var work: app.work
    readonly property var front: work ? work.front : ({})
    readonly property string key: front.key || ""
    readonly property var maps: ({turns: app.pageTurns, cleans: app.pageCleans, sources: app.pageSources, tilts: app.pageTilts})
    readonly property bool live: visible && width > 0 && height > 0 && front.kind !== "look"

    // The large page takes the height there is; the left column takes what is left beside it.
    readonly property int gap: 15
    readonly property real room: width - 32
    readonly property int smallest: 127
    readonly property int bigH: Math.max(200, Math.round(Math.min(height - 65, (room - gap - smallest) / 0.75)))
    readonly property int bigW: Math.round(bigH * 0.75)
    readonly property int leftW: Math.round(Math.max(smallest, Math.min(room - gap - bigW, bigH * 256 / 580)))
    readonly property int beforeH: Math.round((leftW - 4) / 0.75)
    readonly property int nearTop: 24 + beforeH + 10 + 18 + 3
    readonly property int numberH: 16
    // four small pages to a row, or fewer where the column is narrow and there is height for more rows
    readonly property var grid: {
        let best = null
        for (let c = 4; c >= 2; --c) {
            const rows = Math.ceil(8 / c), h = (24 + bigH - nearTop + numberH) / rows - numberH - 4
            const w = Math.floor(Math.min((leftW - 1) / c - 1.3, h * 0.75, 63 * bigH / 580))
            if (!best || w > best.w)
                best = {cols: c, w: w}
        }
        return best
    }
    readonly property bool drawn: large.seen
    // A press here ends the typing in a box beside it: what is typed is kept first.
    function settle() {
        const at = root.Window.activeFocusItem
        if (at && at.isTextBox === true)
            root.forceActiveFocus()
    }
    function smallOf(page, turnNow) {        // the same page, already drawn small beside it
        for (let i = 0; i < near.count; ++i) {
            const t = near.itemAt(i)
            if (t && t.pic.ready && t.pic.page === page && t.pic.turnNow === turnNow)
                return t.pic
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
    component Caption: Row {
        property string page: ""
        property string note: ""
        property int most: 200
        height: 24
        spacing: 6
        Words {
            id: first
            visible: text !== ""
            text: parent.page
            width: Math.min(implicitWidth, parent.most)
            color: Press.ink
            font.weight: Font.Bold
            anchors.verticalCenter: parent.verticalCenter
        }
        Words {
            id: second
            text: parent.note
            width: Math.max(0, Math.min(implicitWidth, parent.most - (first.visible ? first.width + 6 : 0)))
            anchors.verticalCenter: parent.verticalCenter
            HoverHandler { id: over }
            ToolTip.text: text
            ToolTip.visible: over.hovered && truncated
            ToolTip.delay: 600
        }
    }
    // A picture he can press: the page it showed when the button went down is the one that is meant.
    component Picks: MouseArea {
        id: picks
        property int page: 0
        property int downPage: 0
        property string downKey: ""
        anchors.fill: parent
        enabled: page > 0
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        cursorShape: Qt.PointingHandCursor
        onPressed: { root.settle(); downPage = page; downKey = root.key }
        onDoubleClicked: {}
        onClicked: function(ev) {
            if (downKey !== root.key)
                return
            if (ev.button === Qt.RightButton)
                root.menuAsked("page", downPage, 0, picks, ev.x, ev.y)
            else
                root.work.goPage(downPage)
        }
    }

    Row {
        x: Math.round((root.width - width) / 2)
        y: 8
        spacing: root.gap

        // ---- the page before, the pages around it
        Item {
            width: root.leftW
            height: 24 + root.bigH
            readonly property var before: root.front.before || ({page: 0, text: "", note: ""})
            id: left
            Caption { page: left.before.text || ""; note: left.before.note || ""; most: root.leftW }
            WorkThumb {
                id: beforePic
                objectName: "workBefore"
                x: 2
                y: 24
                width: root.leftW - 4
                height: root.beforeH
                alongX: 0
                page: left.before.page || 0
                maps: root.maps
                live: root.live
                wait: large.busy
                readonly property var tiny: root.smallOf(page, turnNow)
                small: tiny ? tiny.address : ""
                smallAsk: tiny ? tiny.ask : 0
                ring: beforeMouse.containsMouse ? 2 : 0
                Picks { id: beforeMouse; page: beforePic.page }
                Accessible.role: Accessible.Button
                Accessible.name: left.before.text || ""
            }
            Words {
                y: 24 + root.beforeH + 10
                height: 18
                text: "Pages around it"
                visible: !!(root.front.near || []).length
            }
            Repeater {
                id: near
                model: 8
                Item {
                    id: tile
                    required property int index
                    readonly property alias pic: tilePic
                    readonly property var one: (root.front.near || [])[index] || null
                    readonly property int h: Math.round(root.grid.w / 0.75)
                    objectName: "workNear_" + index
                    visible: one !== null
                    width: root.grid.w
                    height: h + root.numberH
                    x: Math.round((index % root.grid.cols) * (root.leftW - width) / (root.grid.cols - 1))
                    y: root.nearTop + Math.floor(index / root.grid.cols) * (h + root.numberH + 4)
                    z: tilePic.ring
                    Accessible.role: Accessible.Button
                    Accessible.name: one ? "Page " + one.page + (one.label ? ", " + one.label : "") : ""
                    WorkThumb {
                        id: tilePic
                        width: parent.width
                        height: tile.h
                        page: tile.one ? tile.one.page : 0
                        maps: root.maps
                        cleaned: false
                        live: root.live
                        wait: large.busy || beforePic.busy
                        ring: tile.one && tile.one.cur ? 3 : tileMouse.containsMouse ? 2 : 0
                    }
                    Row {
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: tile.h
                        height: root.numberH
                        spacing: 4
                        Words {
                            text: tile.one ? tile.one.page : ""
                            font.weight: tile.one && tile.one.cur ? Font.Bold : Font.Normal
                            color: tile.one && tile.one.cur ? Press.ink : Press.ink2
                        }
                        Words {
                            visible: text !== ""
                            text: tile.one ? tile.one.label || "" : ""
                            font.weight: tile.one && tile.one.cur ? Font.Bold : Font.DemiBold
                            color: Press.ink
                        }
                    }
                    Picks { id: tileMouse; page: tilePic.page }
                }
            }
        }

        // ---- the page in front
        Item {
            // the page of the next question, drawn ahead once everything here is there, so Enter need not wait
            WorkThumb {
                visible: false
                width: root.bigW
                height: root.bigH
                readonly property var one: root.front.next || null
                page: one ? one.page : 0
                turn: one && one.turn > 0 ? one.turn : -1
                maps: root.maps
                live: root.live
                wait: large.busy || beforePic.busy
            }
            width: root.bigW
            height: 24 + root.bigH + 33
            Caption { id: head; page: root.front.pageText || ""; note: root.front.pageNote || ""; most: root.bigW }
            WorkThumb {
                id: large
                objectName: "workLarge"
                y: 24
                width: root.bigW
                height: root.bigH
                alongX: 0
                page: root.front.page || 0
                turn: root.front.turn === undefined ? -1 : root.front.turn
                maps: root.maps
                live: root.live
                leftOut: !!root.front.leftOut
                blank: "There is no page to show here."
                readonly property var tiny: root.smallOf(page, turnNow)
                small: tiny ? tiny.address : ""
                smallAsk: tiny ? tiny.ask : 0

                WheelHandler {               // the wheel on the page: it is shown over the whole screen, there
                    onWheel: (ev) => { if (ev.angleDelta.y > 0 && large.shown) root.enlarge(large.page, point.position.x / parent.width, point.position.y / parent.height) }
                }
                Rectangle {
                    objectName: "workShade"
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
                    objectName: "workPaper"
                    readonly property bool places: !!root.front.lineMoves && large.shown
                    property int downPage: 0
                    property string downKey: ""
                    anchors.fill: parent
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    cursorShape: root.taker.on ? Qt.IBeamCursor : places ? Qt.CrossCursor : Qt.ArrowCursor
                    onPressed: { root.settle(); downPage = large.page; downKey = root.key }
                    onDoubleClicked: {}
                    onClicked: function(ev) {
                        if (downKey !== root.key)
                            return
                        const y = Math.max(0, Math.min(1, ev.y / height))
                        if (ev.button === Qt.RightButton)
                            root.menuAsked("page", downPage, y, paperMouse, ev.x, ev.y)
                        else if (root.taker.on)
                            app.takeName.take(large.address, y)
                        else if (places)
                            root.work.goPlace(downPage, y < 0.06 ? 0 : y)
                    }
                }
                // other parts that begin on this page: a press opens them
                Repeater {
                    model: 12
                    Item {
                        id: mark
                        required property int index
                        readonly property var one: (root.front.marks || [])[index] || null
                        property string downOn: ""
                        objectName: "workMark_" + index
                        enabled: !root.taker.on
                        visible: one !== null && (!line.visible || Math.abs(one.y - line.at) > 0.03)
                        width: parent.width
                        height: 18
                        y: one ? Math.round(one.y * parent.height) - 9 : 0
                        Row {
                            y: 8
                            spacing: 5
                            Repeater {
                                model: Math.ceil(mark.width / 13)
                                Rectangle { required property int index; width: Math.min(8, mark.width - index * 13); height: 2; color: "#7b8790" }
                            }
                        }
                        Rectangle {
                            anchors.right: parent.right
                            anchors.rightMargin: 6
                            width: Math.min(240, markWords.implicitWidth + 12)
                            height: 18
                            radius: 3
                            color: "#e3e7e9"
                            Words {
                                id: markWords
                                x: 6
                                width: parent.width - 12
                                height: 18
                                verticalAlignment: Text.AlignVCenter
                                text: mark.one ? mark.one.name || "" : ""
                                font.weight: Font.DemiBold
                                color: "#2c363b"
                            }
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onPressed: { root.settle(); mark.downOn = mark.one ? mark.one.key : "" }
                            onDoubleClicked: {}
                            onClicked: if (mark.downOn !== "") root.work.open(mark.downOn)
                        }
                    }
                }
                // the line where the file begins
                Item {
                    id: line
                    objectName: "workLine"
                    property real held: -1           // where he holds it, while he drags
                    readonly property real at: held >= 0 ? held : Math.max(0, Math.min(1, root.front.y || 0))
                    readonly property bool dragging: held >= 0
                    visible: !!root.front.line
                    x: -6
                    width: parent.width + 12
                    height: 20
                    y: Math.round(at * parent.height) - 10
                    z: 3
                    Rectangle { y: 9; width: parent.width; height: 3; radius: 2; color: Press.cut }
                    Rectangle {
                        // at the top of the page it must leave the words above the page alone
                        readonly property int most: line.at * large.paper.height < 14
                                                    ? Math.min(300, line.width - head.width - 14) : 300
                        anchors.right: parent.right
                        visible: lineWords.text !== "" && width > 30
                        width: Math.min(most, lineWords.implicitWidth + 16)
                        height: 20
                        radius: 3
                        color: Press.cut
                        Words {
                            id: lineWords
                            objectName: "workLineText"
                            x: 8
                            width: parent.width - 16
                            height: 20
                            verticalAlignment: Text.AlignVCenter
                            text: root.front.lineText || ""
                            font.weight: Font.DemiBold
                            color: Press.cutInk
                        }
                    }
                    MouseArea {
                        id: grab
                        enabled: !root.taker.on
                        objectName: "workGrab"
                        readonly property bool moves: !!root.front.lineMoves && large.shown
                        property real downY: 0
                        property real offset: 0      // from the line to the pointer
                        property int downPage: 0
                        property string downKey: ""
                        anchors.fill: parent
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        preventStealing: true
                        cursorShape: moves ? Qt.SizeVerCursor : Qt.ArrowCursor
                        function place(ev) {         // a place on the paper, 0..0.94; near the top is the top
                            const y = (mapToItem(large.paper, 0, ev.y).y - offset) / large.paper.height
                            return y < 0.04 ? 0 : Math.min(0.94, y)
                        }
                        onPressed: function(ev) {
                            root.settle()
                            downPage = large.page
                            downKey = root.key
                            downY = mapToItem(large.paper, 0, ev.y).y
                            offset = downY - line.at * large.paper.height
                        }
                        onPositionChanged: function(ev) {
                            if (!(pressedButtons & Qt.LeftButton) || !moves || downKey !== root.key || downPage !== large.page)
                                return
                            if (line.dragging || Math.abs(mapToItem(large.paper, 0, ev.y).y - downY) >= 3)
                                line.held = place(ev)
                        }
                        onReleased: function(ev) {
                            const to = line.held
                            const same = downKey === root.key && downPage === large.page
                            if (to >= 0 && same)
                                root.work.goPlace(downPage, to)
                            line.held = -1
                        }
                        onCanceled: line.held = -1
                        onDoubleClicked: {}
                        onClicked: function(ev) {
                            if (ev.button === Qt.RightButton && downKey === root.key)
                                root.menuAsked("page", downPage, line.at, grab, ev.x, ev.y)
                        }
                    }
                }
            }
            Words {
                y: 24 + (large.page > 0 ? large.paper.height : root.bigH) + 8      // under a wide page, not far below it
                width: parent.width - larger.width - 8
                height: 18
                text: root.taker.reading ? "Reading the words…" : root.taker.on ? "Press the heading on the page: its words go into the name box. Esc: no." : root.front.hint || ""
            }
            WorkButton {
                id: larger
                objectName: "workEnlarge"
                anchors.right: parent.right
                y: 24 + (large.page > 0 ? large.paper.height : root.bigH) + 4
                visible: large.page > 0
                compact: true
                look: "quiet"
                iconName: "search"
                text: "Enlarge"
                keys: "Z"
                tip: "Show this page over the whole screen (Z, or the wheel on the page)"
                onClicked: root.enlarge(large.page, -1, -1)
            }
        }
    }

    // While he is moving a start page by page, the next page either way is made ready.
    Repeater {
        model: [-1, 1]
        Image {
            required property int modelData
            readonly property int page: (root.front.page || 0) + modelData
            visible: false
            asynchronous: true
            sourceSize.height: large.ask
            source: root.live && root.front.draft && !large.busy && !beforePic.busy
                    && (root.front.near || []).some(n => n.page === page) ? large.addressOf(page) : ""
        }
    }
}
