import QtQuick
import QtQuick.Controls

// Every part of the book in one table (W): chapters down the side, kinds of part across the top, the page each
// part begins on where they meet; yellow = asked. At the right, what the marked square, chapter or kind is and
// what can be done with it. A square of a missing part opens the pages it can begin on: a press on its heading,
// Enter, and the next one comes. It decides nothing: app.partsTable does (ui/partstable.py). One name box, and
// the squares are counted, never rebuilt, so a press never loses the thing under it.
FocusScope {
    id: root
    objectName: "workPartsTable"
    property var table: app.partsTable
    property bool keysOn: false
    readonly property bool typing: box.activeFocus
    readonly property var cols: (table && table.cols) || []
    readonly property var rows: (table && table.rows) || []
    readonly property int markR: table ? table.markR : -1
    readonly property int markC: table ? table.markC : -1
    readonly property var one: (table && table.side) || ({})
    readonly property var gap: (table && table.gapView) || ({})
    readonly property var kindRow: one.row || ({})
    readonly property bool finding: gap.on === true
    readonly property int pageInFront: finding ? ((gap.pages || [])[0] || {}).page || 0 : one.page || 0      // Z shows it large
    readonly property var maps: ({turns: app.pageTurns, cleans: app.pageCleans, sources: app.pageSources, tilts: app.pageTilts})
    signal menuAsked(int row, int col, var item, real x, real y)
    signal enlarge(int page, real fx, real fy)
    signal back()
    signal ask(string what)

    // ---- the widths
    readonly property bool narrow: width < 1200
    readonly property int sideW: narrow ? 310 : 330
    readonly property int nameW: narrow ? 184 : 212
    readonly property int tickW: narrow ? 50 : 58
    readonly property int rowH: 35
    readonly property real room: width - sideW - 16 - nameW - tickW - 14
    readonly property real colW: Math.max(narrow ? 64 : 78, Math.min(118, Math.floor(room / Math.max(1, cols.length))))
    readonly property real seenW: Math.min(room, colW * cols.length)
    readonly property real most: Math.max(0, colW * cols.length - room)
    property real shift: 0                   // more kinds than fit: moved sideways
    onMostChanged: shift = Math.min(shift, most)
    property int overR: -2
    property int overC: -2

    Connections {
        target: root.table
        function onEditName() { root.edit() }
        function onScrollTo(r, c) { root.show(r, c) }
        function onTold() { box.follow() }
    }
    function show(r, c) {
        if (r >= 0) list.positionViewAtIndex(r, ListView.Contain)
        if (c >= 0) shift = Math.max(Math.min(shift, c * colW), (c + 1) * colW - room, 0)
    }
    function edit() { if (box.visible) box.edit() }
    function settle() { if (box.activeFocus) keys.forceActiveFocus() }
    function cellAt(r, c) {
        if (r < 0) return c < 0 ? null : heads.itemAt(c)
        const line = list.itemAtIndex(r)
        return line === null ? null : c < 0 ? line.nameItem : line.cellItem(c)
    }

    // ---- the keys, called by WorkView before its own
    property double answeredAt: 0
    onFindingChanged: answeredAt = Date.now()
    // An answer: never from a key held down, nor from a double press, nor for a page not on the screen yet.
    function enter(held) {
        if (held || Date.now() - answeredAt < 300 || (!finding && one.st === "check" && !strip.seen)) return
        answeredAt = Date.now()
        table.go()
    }
    function handle(ev, ctrl, shift, alt) {
        const k = ev.key, held = ev.isAutoRepeat
        if (!keysOn || !table || typing || alt) return false       // (the box has taken its own keys before)
        if (ctrl) {
            if (k !== Qt.Key_Z && k !== Qt.Key_Y) return false
            if (!held) { if (k === Qt.Key_Y || shift) table.redo(); else table.undo() }
            return true
        }
        if (k === Qt.Key_Return || k === Qt.Key_Enter) { enter(held); return true }
        if (k === Qt.Key_Delete || k === Qt.Key_N) { if (!held && Date.now() - answeredAt >= 300) { answeredAt = Date.now(); table.no() } return true }
        const arrow = {[Qt.Key_Up]: [-1, 0], [Qt.Key_Down]: [1, 0], [Qt.Key_Left]: [0, -1], [Qt.Key_Right]: [0, 1]}[k]
        if (finding) {
            if (arrow) { if (arrow[0]) table.gapStep(arrow[0]); else if (!held) table.gapPage(arrow[1]); return true }
            if (k === Qt.Key_PageUp || k === Qt.Key_PageDown) { if (!held) table.gapPage(k === Qt.Key_PageUp ? -1 : 1); return true }
            if (k === Qt.Key_Escape || k === Qt.Key_W) { if (!held) table.gapBack(); return true }
            if (k === Qt.Key_F2) return true
        } else {
            if (arrow) { table.step(arrow[0], arrow[1]); return true }
            if (k === Qt.Key_Home || k === Qt.Key_End) { table.step(k === Qt.Key_Home ? 1 - rows.length : rows.length, 0); return true }
            const does = {[Qt.Key_F2]: edit, [Qt.Key_L]: () => table.leaveOut(), [Qt.Key_M]: () => table.move(), [Qt.Key_P]: () => table.newPart(),
                          [Qt.Key_Space]: () => table.openIt(), [Qt.Key_Escape]: back, [Qt.Key_W]: back}[k]
            if (does) { if (!held) does(); return true }
            if (k === Qt.Key_Menu || (k === Qt.Key_F10 && shift)) {
                const it = cellAt(markR, markC)
                if (!held && it !== null) menuAsked(markR, markC, it, 20, it.height - 4)
                return true
            }
        }
        const other = {[Qt.Key_Tab]: "table", [Qt.Key_G]: "allPages", [Qt.Key_B]: "badPages", [Qt.Key_Question]: "keys"}[k]
        if (other === undefined) return false
        if (!held) ask(other)
        return true
    }

    Item { id: keys; focus: true }           // where they are when he types nowhere
    Rectangle { anchors.fill: parent; color: Press.bg }
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onPressed: root.settle(); onWheel: (w) => w.accepted = true }

    component Words: Text {
        font.family: Press.font
        font.pixelSize: Press.small
        color: Press.ink2
        elide: Text.ElideRight
        textFormat: Text.PlainText
    }
    component Lane: ScrollBar {
        width: 11
        padding: 3
        background: null
        contentItem: Rectangle { implicitWidth: 5; implicitHeight: 5; radius: 2.5; color: Press.ink3 }
    }
    component Spot: MouseArea {              // a square, a chapter's name, a kind's name
        property int r: 0
        property int c: 0
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        cursorShape: Qt.PointingHandCursor
        Accessible.role: Accessible.Button
        Accessible.onPressAction: root.table.press(r, c)
        onContainsMouseChanged: if (containsMouse) { root.overR = r; root.overC = c } else if (root.overR === r && root.overC === c) root.overR = -2
        onClicked: (ev) => {
            root.settle()
            root.answeredAt = Date.now()
            if (ev.button === Qt.RightButton) root.menuAsked(r, c, parent, ev.x, ev.y)
            else root.table.press(r, c)
        }
        onDoubleClicked: (ev) => { if (ev.button === Qt.LeftButton && !root.finding) root.table.openIt() }
    }

    // ================================================================ the table
    Item {
        id: whole
        visible: !root.finding
        anchors { left: parent.left; right: side.left; top: parent.top; bottom: foot.top; leftMargin: 16 }

        Words {
            id: said
            objectName: "workPartsTableSaid"
            y: 10
            width: parent.width - 16
            height: 20
            text: root.table ? root.table.said : ""
            color: Press.ink
            ToolTip.text: text
            ToolTip.visible: truncated && saidOver.hovered
            HoverHandler { id: saidOver }
        }
        Words {
            objectName: "workPartsTableEmpty"
            visible: text !== ""
            anchors.centerIn: parent
            width: Math.min(implicitWidth, parent.width - 40)
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            text: root.table ? root.table.empty : ""
            font.pixelSize: Press.body
        }
        Item {                               // the kinds
            id: head
            visible: root.cols.length > 0
            y: 38
            width: parent.width
            height: root.narrow ? 56 : 42
            Words { width: root.nameW; anchors.bottom: parent.bottom; bottomPadding: 4; leftPadding: 6; text: "Chapter"; font.weight: Font.Bold }
            Item {
                x: root.nameW
                width: root.seenW
                height: parent.height
                clip: true
                Repeater {
                    id: heads
                    model: root.cols.length
                    Rectangle {
                        id: top
                        required property int index
                        readonly property var it: root.cols[index] || ({})
                        readonly property bool marked: root.markR === -1 && root.markC === index
                        objectName: "workPartsKind_" + index
                        x: index * root.colW - root.shift + 2
                        width: root.colW - 4
                        height: head.height - 2
                        radius: 4
                        color: marked ? Press.accentSoft : root.overR === -1 && root.overC === index ? Press.hover : "transparent"
                        border.width: marked ? 2 : 0
                        border.color: Press.accent
                        Words {
                            id: kindWords
                            anchors { fill: parent; bottomMargin: 3 }
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignBottom
                            wrapMode: Text.WordWrap
                            maximumLineCount: root.narrow ? 3 : 2
                            lineHeight: 0.92
                            text: top.it.text || ""
                            font.weight: Font.DemiBold
                            color: Press.ink
                        }
                        Spot { r: -1; c: top.index; Accessible.name: (top.it.text || "") + ", in every chapter"
                            ToolTip.text: top.it.text || ""; ToolTip.visible: containsMouse && kindWords.truncated; ToolTip.delay: 600 }
                    }
                }
            }
            Words { x: root.nameW + root.seenW; width: root.tickW; anchors.bottom: parent.bottom; bottomPadding: 4; horizontalAlignment: Text.AlignHCenter
                text: "Right"; font.weight: Font.Bold }
        }
        ListView {
            id: list
            objectName: "workPartsTableList"
            visible: root.cols.length > 0
            anchors { left: parent.left; right: parent.right; top: head.bottom; bottom: parent.bottom; bottomMargin: sideways.visible ? 13 : 2 }
            clip: true
            model: root.rows.length
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: Lane { policy: list.contentHeight > list.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
            delegate: Item {
                id: line
                required property int index
                readonly property var it: root.rows[index] || ({})
                readonly property bool first: it.first === true
                readonly property alias nameItem: nameBox
                function cellItem(c) { return cells.itemAt(c) }
                objectName: "workPartsRow_" + index
                width: list.width
                height: root.rowH + (first ? 32 : 0)
                Row {
                    visible: line.first
                    height: 32
                    leftPadding: 6
                    spacing: 12
                    Words { height: 32; verticalAlignment: Text.AlignVCenter; text: "After the chapters"; font.weight: Font.Bold }
                    WorkSaves {
                        objectName: "workPartsAfter"
                        anchors.verticalCenter: parent.verticalCenter
                        saves: root.table ? root.table.afterSaves : ""
                        can: root.table !== null && root.table.locked === ""
                        onPressed: { root.settle(); root.table.saveAfter() }
                    }
                }
                Item {
                    y: line.height - root.rowH
                    width: root.nameW + root.seenW + root.tickW
                    height: root.rowH
                    Rectangle { width: parent.width; height: 1; color: Press.line }
                    Rectangle {
                        id: nameBox
                        readonly property bool marked: root.markR === line.index && root.markC === -1
                        objectName: "workPartsChapter_" + line.index
                        x: 1; y: 3
                        width: root.nameW - 6
                        height: root.rowH - 5
                        radius: 4
                        color: marked ? Press.accentSoft : root.overR === line.index && root.overC === -1 ? Press.hover : "transparent"
                        border.width: marked ? 2 : 0
                        border.color: Press.accent
                        Words {
                            id: number
                            x: 5
                            height: parent.height
                            verticalAlignment: Text.AlignVCenter
                            text: line.it.num || ""
                            font.weight: Font.Bold
                        }
                        Words {
                            id: chapterWords
                            x: number.text === "" ? 5 : number.x + number.width + 7
                            width: parent.width - x - 4
                            height: parent.height
                            verticalAlignment: Text.AlignVCenter
                            text: line.it.title || ""
                            color: line.it.off ? Press.ink3 : Press.ink
                            font.strikeout: line.it.off === true
                        }
                        Spot { r: line.index; c: -1; Accessible.name: (line.it.num || "") + " " + (line.it.title || "")
                            ToolTip.text: (line.it.title || "") + (line.it.off ? " (not saved)" : ""); ToolTip.visible: containsMouse && (chapterWords.truncated || line.it.off === true); ToolTip.delay: 600 }
                    }
                    Item {
                        x: root.nameW
                        width: root.seenW
                        height: parent.height
                        clip: true
                        Repeater {
                            id: cells
                            model: root.cols.length
                            Item {
                                id: cell
                                required property int index
                                readonly property var it: (line.it.cells || [])[index] || ({st: "", text: ""})
                                readonly property bool marked: root.markR === line.index && root.markC === index
                                readonly property bool asked: it.st === "none" || it.st === "check"
                                objectName: "workPartsCell_" + line.index + "_" + index
                                x: index * root.colW - root.shift
                                width: root.colW
                                height: root.rowH
                                Rectangle {
                                    id: square
                                    anchors { fill: parent; leftMargin: 2; rightMargin: 2; topMargin: 3; bottomMargin: 2 }
                                    radius: 4
                                    color: cell.asked ? Press.checkSoft : cell.marked ? Press.accentSoft
                                           : root.overR === line.index && root.overC === cell.index ? Press.hover : "transparent"
                                    border.width: cell.marked ? 2 : cell.asked ? 1 : 0
                                    border.color: cell.marked ? Press.accent : Press.checkLine
                                    Row {
                                        anchors.centerIn: parent
                                        spacing: 3
                                        WorkSign { visible: cell.it.st === "check"; st: "check"; size: 14; anchors.verticalCenter: parent.verticalCenter }
                                        Words {
                                            id: cellWords
                                            width: Math.min(implicitWidth, square.width - 3 - (cell.it.st === "check" ? 17 : 0))
                                            text: cell.it.text || ""
                                            font.strikeout: cell.it.st === "off"
                                            font.weight: cell.it.st === "check" ? Font.Bold : Font.Normal
                                            color: cell.it.st === "none" ? Press.check : cell.it.st === "off" || cell.it.st === "not" ? Press.ink3 : Press.ink
                                        }
                                    }
                                }
                                Spot { r: line.index; c: cell.index
                                    Accessible.name: ((root.cols[cell.index] || ({})).text || "") + ", " + (line.it.title || "") + ": " + (cell.it.text || "none")
                                    ToolTip.text: (cell.it.text || "") + (cell.it.st === "off" ? " (no file)" : "")
                                    ToolTip.visible: containsMouse && (cellWords.truncated || cell.it.st === "off"); ToolTip.delay: 600 }
                            }
                        }
                        Words {              // a chapter with nothing in its row says why
                            objectName: "workPartsNote_" + line.index
                            visible: text !== ""
                            x: 10
                            width: parent.width - 20
                            height: parent.height
                            verticalAlignment: Text.AlignVCenter
                            text: line.it.note || ""
                            color: line.it.ask ? Press.check : Press.ink3
                        }
                    }
                    Item {
                        objectName: "workPartsRight_" + line.index
                        x: root.nameW + root.seenW
                        width: root.tickW
                        height: parent.height
                        visible: (line.it.tick || "") !== ""
                        Rectangle {
                            anchors.centerIn: parent
                            width: 30; height: 26; radius: 4
                            color: tickOver.containsMouse ? Press.hover : "transparent"
                        }
                        WorkIcon { anchors.centerIn: parent; visible: line.it.tick === "seen"; name: "check"; size: 17; stroke: 2.4; color: Press.accent }
                        Rectangle { anchors.centerIn: parent; visible: line.it.tick === "new"; width: 14; height: 14; radius: 7; color: "transparent"
                            border.color: Press.ink3; border.width: 1.4 }
                        MouseArea {
                            id: tickOver
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            Accessible.role: Accessible.CheckBox
                            Accessible.checked: line.it.tick === "seen"
                            Accessible.name: "The parts of " + (line.it.title || "") + " are right"
                            Accessible.onPressAction: root.table.tick(line.index)
                            onClicked: { root.settle(); root.table.tick(line.index) }
                            ToolTip.text: line.it.tick === "seen" ? "You said they are right. Press to look at them again." : "Press when this chapter's parts are right."
                            ToolTip.visible: containsMouse
                            ToolTip.delay: 800
                        }
                    }
                }
            }
        }
        Lane {
            id: sideways
            objectName: "workPartsSideways"
            visible: root.most > 0 && root.cols.length > 0
            orientation: Qt.Horizontal
            x: root.nameW
            width: root.seenW
            height: 11
            anchors.bottom: parent.bottom
            policy: ScrollBar.AlwaysOn
            size: root.room / (root.room + root.most)
            position: root.shift / (root.room + root.most)
            onPositionChanged: if (pressed) root.shift = position * (root.room + root.most)
        }
    }

    // ================================================================ what is marked
    Rectangle {
        id: side
        objectName: "workPartsSide"
        visible: !root.finding
        anchors { right: parent.right; top: parent.top; bottom: foot.top }
        width: root.sideW
        color: Press.panel
        Rectangle { width: 1; height: parent.height; color: Press.line }
        Flickable {
            id: sideFlick
            anchors { fill: parent; leftMargin: 16; rightMargin: 14; topMargin: 12; bottomMargin: 6 }
            contentHeight: sideCol.height
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            interactive: contentHeight > height
            ScrollBar.vertical: Lane { policy: sideFlick.contentHeight > sideFlick.height + 1 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
            Column {
                id: sideCol
                width: parent.width - (sideFlick.contentHeight > sideFlick.height + 1 ? 10 : 0)
                spacing: 9
                visible: !!root.one.what
                Words { objectName: "workPartsSideTitle"; width: parent.width; text: root.one.title || ""; font.pixelSize: Press.title; font.weight: Font.Bold; color: Press.ink; wrapMode: Text.WordWrap; maximumLineCount: 2 }
                Words { objectName: "workPartsSideText"; visible: text !== ""; width: parent.width; wrapMode: Text.WordWrap
                    text: [root.one.text || "", root.one.what === "part" ? "" : root.one.count || ""].filter((x) => x).join(" ") }

                // ---- a part: a piece of its page
                Words { visible: root.one.what === "part" && root.one.page > 0; width: parent.width; color: Press.ink
                    text: "Page " + (root.one.page || 0) + (root.one.y > 0 ? ", part-way down" : ", from the top") }
                Rectangle {
                    id: strip
                    objectName: "workPartsStrip"
                    readonly property bool seen: stripPic.seen
                    readonly property real cutY: (root.one.y || 0) * stripPic.paper.height
                    readonly property real from: Math.max(0, Math.min(cutY - Math.min(26, height * 0.2), stripPic.paper.height - height))
                    visible: root.one.what === "part" && root.one.page > 0
                    width: parent.width
                    height: Math.max(110, Math.min(190, side.height - 330))
                    color: Press.paper
                    border.color: Press.line
                    clip: true
                    WorkThumb {
                        id: stripPic
                        y: -strip.from
                        width: strip.width
                        height: Math.round(strip.width * 2)
                        page: strip.visible ? root.one.page || 0 : 0
                        maps: root.maps
                        live: strip.visible && root.visible && root.width > 0
                        leftOut: root.one.out === true
                    }
                    Rectangle { visible: strip.cutY > 0; width: parent.width; height: Math.max(0, Math.round(strip.cutY - strip.from)); color: "#473c4448" }
                    Rectangle { visible: strip.cutY > 0; y: Math.round(strip.cutY - strip.from) - 1; width: parent.width; height: 2; color: Press.cut }
                    MouseArea {
                        id: stripOver
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        ToolTip.text: "Open it with the pages around it (Space)"
                        ToolTip.visible: containsMouse
                        ToolTip.delay: 800
                        Accessible.role: Accessible.Button
                        Accessible.name: "Open this part with the pages around it"
                        onClicked: { root.settle(); root.table.openIt() }
                    }
                }
                Row {
                    visible: (root.one.why || "") !== ""
                    width: parent.width
                    spacing: 7
                    WorkSign { id: whySign; visible: root.one.st === "check" || root.one.st === "none"; st: "check" }
                    Words { objectName: "workPartsWhy"; width: parent.width - (whySign.visible ? 23 : 0); wrapMode: Text.WordWrap; maximumLineCount: 4
                        text: root.one.why || ""; color: whySign.visible ? Press.check : Press.ink2 }
                }
                Words { visible: root.one.what === "part" && text !== ""; width: parent.width; wrapMode: Text.WordWrap; text: root.one.count || "" }

                // ---- the name, of this part or of the kind in the whole book
                Column {
                    visible: root.one.what === "kind" && root.one.kind !== "" || root.one.what === "part" && root.one.page > 0
                    width: parent.width
                    spacing: 3
                    Words { text: "Name"; font.weight: Font.DemiBold }
                    WorkBox {
                        id: box
                        objectName: "workPartsName"
                        width: parent.width
                        readonly property bool ofKind: root.one.what === "kind"
                        about: ofKind ? "kind|" + root.one.kind : "part|" + (root.one.key || "")
                        saved: root.one.name || ""
                        enabled: root.table !== null && root.table.locked === ""
                        placeholderText: "No name"
                        better: activeFocus && root.table ? root.table.nameHint(text) || "" : ""
                        Accessible.name: ofKind ? "Name of this kind in every chapter" : "Name of this part"
                        function follow() { if (!activeFocus) take() }
                        onSave: (about, text) => {
                            if (!about.startsWith("kind|")) { root.table.renamePart(about.slice(5), text); return }
                            const why = root.table.renameKind(about.slice(5), text)
                            if (why !== "") { refused = true; app.message(why) }
                        }
                        onDone: keys.forceActiveFocus()
                        onUndoAsked: { keys.forceActiveFocus(); root.table.undo() }
                        onRedoAsked: { keys.forceActiveFocus(); root.table.redo() }
                    }
                    Words { visible: box.better !== "" && box.better !== box.text; width: parent.width; text: "Enter names it “" + box.better + "”" }
                    Words { visible: root.one.what === "kind"; width: parent.width; wrapMode: Text.WordWrap; text: "A new name here changes it in every chapter." }
                }

                // ---- a kind: its files
                Column {
                    visible: root.one.what === "kind" && root.kindRow.saved !== undefined
                    width: parent.width
                    spacing: 5
                    Words { text: "Files of their own"; font.weight: Font.DemiBold }
                    WorkSegments {
                        objectName: "workPartsSaved"
                        width: parent.width
                        enabled: root.kindRow.canSave === true
                        options: [{id: "yes", text: "Yes", on: root.kindRow.saved === "Yes"}, {id: "no", text: "No, only in the chapter", on: ["Left out", "No", "Not cut"].includes(root.kindRow.saved)}]
                        onPicked: { root.settle(); root.table.kindDo("saved") }
                    }
                    Words { objectName: "workPartsSavedWhy"; visible: root.kindRow.saved !== "Yes"; width: parent.width; wrapMode: Text.WordWrap; maximumLineCount: 4; text: root.kindRow.saveWhy || "" }
                    Words { visible: twice.visible; topPadding: 4; text: "When a chapter has it twice"; font.weight: Font.DemiBold }
                    WorkSegments {
                        id: twice
                        objectName: "workPartsOne"
                        width: parent.width
                        visible: root.kindRow.canOne === true
                        options: [{id: "each", text: "A file each", on: root.kindRow.one !== "One file"}, {id: "one", text: "One file", on: root.kindRow.one === "One file"}]
                        onPicked: { root.settle(); root.table.kindDo("one") }
                    }
                }

                // ---- what can be done with it
                Column {
                    width: parent.width
                    spacing: 6
                    component Way: WorkButton { width: parent.width; wide: true; implicitHeight: Math.max(34, contentItem.implicitHeight + 12) }
                    Way { objectName: "workPartsFind"; visible: root.one.missing === true; text: root.one.none ? "Show me where it can be" : "Mark where it begins"; onClicked: { root.settle(); root.table.find() } }
                    Way { objectName: "workPartsNone"; visible: root.one.none === true; text: "This chapter has none"; keys: "Del"; onClicked: { root.settle(); root.table.noneHere() } }
                    Way { objectName: "workPartsMove"; visible: root.one.canMove === true; text: "Move it"; keys: "M"; onClicked: { root.settle(); root.table.move() } }
                    Way { objectName: "workPartsDrop"; visible: root.one.canDrop === true; text: "Not a part"; keys: "Del"; onClicked: { root.settle(); root.table.no() } }
                    Way { objectName: "workPartsLookAt"; visible: root.one.canLook === true; text: "See them side by side"; onClicked: { root.settle(); root.table.sideBySide() } }
                    Way { objectName: "workPartsNewOne"; visible: root.one.what === "chapter" && root.one.canWhole === true && !root.one.whole; text: "Mark another part"; keys: "P"; onClicked: { root.settle(); root.table.newPart() } }
                    Way { objectName: "workPartsWhole"; visible: root.one.canWhole === true; text: root.one.whole ? "Let it have parts again" : "Keep this chapter whole"; onClicked: { root.settle(); root.table.keepWhole() } }
                    Way { objectName: "workPartsPages"; visible: root.one.what === "kind" && root.kindRow.saved !== undefined; text: "Show every page it begins on"; onClicked: { root.settle(); root.ask("kindPages") } }
                    Way { objectName: "workPartsAlign"; visible: root.one.what === "kind" && root.kindRow.differs > 0; text: "The same in every chapter"; tip: root.kindRow.other || ""; onClicked: { root.settle(); root.table.kindDo("align") } }
                }
            }
        }
    }

    // ================================================================ where does it begin
    Item {
        id: find
        objectName: "workPartsFinding"
        visible: root.finding
        anchors { left: parent.left; right: parent.right; top: parent.top; bottom: foot.top; leftMargin: 16; rightMargin: 16 }
        readonly property var pages: root.gap.pages || []
        WorkButton { id: toBook; objectName: "workPartsToTable"; y: 8; look: "quiet"; iconName: "left"; text: "All the parts"; keys: "Esc"; onClicked: root.table.gapBack() }
        Words { objectName: "workPartsFindTitle"; anchors { left: toBook.right; leftMargin: 14; right: parent.right; baseline: undefined } y: 6; height: 22
            text: root.gap.title || ""; font.pixelSize: Press.title; font.weight: Font.Bold; color: Press.ink; verticalAlignment: Text.AlignVCenter }
        Words { objectName: "workPartsFindText"; anchors { left: toBook.right; leftMargin: 14; right: parent.right } y: 28; height: 18; text: root.gap.text || "" }
        Repeater {
            id: sheets
            model: 3
            Item {
                id: sheet
                required property int index
                readonly property var it: find.pages[index] || null
                readonly property real w: Math.floor((find.width - 2 * 18) / 3)
                x: index * (w + 18)
                y: 54
                width: w
                height: find.height - y - 4
                visible: it !== null
                Words { anchors.horizontalCenter: parent.horizontalCenter; height: 20; text: "Page " + (sheet.it ? sheet.it.page : ""); font.weight: Font.DemiBold; color: Press.ink }
                WorkThumb {
                    id: paper
                    objectName: "workPartsPage_" + sheet.index
                    y: 22
                    width: parent.width
                    height: parent.height - 24
                    page: sheet.it ? sheet.it.page : 0
                    maps: root.maps
                    live: root.finding && root.visible && sheet.it !== null
                    readonly property real lineY: sheet.it && sheet.it.y >= 0 ? sheet.it.y * paper.paper.height : -1
                    Repeater {               // the parts that begin on this page already
                        model: sheet.it ? sheet.it.others : []
                        Item {
                            required property var modelData
                            y: modelData.y * paper.paper.height
                            width: paper.paper.width
                            Rectangle { width: parent.width; height: 1; color: "#5f6d71" }
                            Rectangle { x: parent.width - width - 3; y: -height; width: otherWords.width + 8; height: 18; radius: 3; color: "#5f6d71"
                                Words { id: otherWords; x: 4; height: 18; width: Math.min(implicitWidth, paper.paper.width - 16); verticalAlignment: Text.AlignVCenter; text: modelData.name; color: "white" } }
                        }
                    }
                    Rectangle { visible: over.containsMouse && over.pressable; y: Math.round(over.mouseY); width: parent.width; height: 1; color: Press.cut; opacity: 0.55 }
                    Rectangle { objectName: "workPartsLine_" + sheet.index; visible: paper.lineY >= 0; y: Math.max(0, Math.round(paper.lineY) - 1); width: parent.width; height: 3; color: Press.cut }
                    Rectangle {
                        visible: paper.lineY >= 0
                        x: 3
                        y: paper.lineY < 24 ? 3 : Math.round(paper.lineY) - 22
                        width: lineWords.width + 14; height: 22; radius: 3
                        color: Press.cut
                        Words { id: lineWords; x: 7; height: 22; width: Math.min(implicitWidth, paper.paper.width - 24); verticalAlignment: Text.AlignVCenter
                            text: (root.gap.name || "") + (root.gap.moving && !root.gap.marked ? " begins here now" : " begins"); color: Press.cutInk; font.weight: Font.DemiBold }
                    }
                    MouseArea {
                        id: over
                        objectName: "workPartsPress_" + sheet.index
                        readonly property bool pressable: paper.seen
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        Accessible.role: Accessible.Button
                        Accessible.name: "Page " + (sheet.it ? sheet.it.page : "") + ": press where the part begins"
                        // the second press of a double press on the table's square is not a place on a page
                        onClicked: (ev) => { if (pressable && Date.now() - root.answeredAt >= 300) root.table.gapPress(sheet.it.page, ev.y / height) }
                        // the wheel on a page: it is shown over the whole screen, there (as everywhere)
                        onWheel: (w) => { if (w.angleDelta.y > 0 && pressable) root.enlarge(sheet.it.page, w.x / width, w.y / height) }
                    }
                }
            }
        }
    }

    // ================================================================ the foot
    Rectangle {
        id: foot
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        height: 54
        color: Press.panel
        Rectangle { width: parent.width; height: 1; color: Press.line }
        Row {
            id: ways
            x: 12
            anchors.verticalCenter: parent.verticalCenter
            spacing: 4
            WorkButton { objectName: "workPartsBackToBook"; visible: !root.finding; look: "quiet"; iconName: "left"; text: "Back"; keys: "Esc"; onClicked: { root.settle(); root.back() } }
            WorkButton { objectName: "workPartsBefore"; visible: root.finding; iconName: "left"; text: "Pages before"; keys: "←"; enabled: root.gap.before === true; onClicked: root.table.gapPage(-1) }
            WorkButton { objectName: "workPartsAfterPages"; visible: root.finding; iconName: "right"; iconAfter: true; text: "Pages after"; keys: "→"; enabled: root.gap.after === true; onClicked: root.table.gapPage(1) }
        }
        Words {
            objectName: "workPartsFoot"
            anchors { left: ways.right; right: answers.left; leftMargin: 14; rightMargin: 14; verticalCenter: parent.verticalCenter }
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            maximumLineCount: 2
            text: root.finding ? root.gap.say || "" : root.table ? root.table.count : ""
        }
        Row {
            id: answers
            anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
            spacing: 8
            WorkButton { objectName: "workPartsNotHere"; anchors.verticalCenter: parent.verticalCenter; visible: root.finding && root.gap.canNone === true; text: "Not in this chapter"; keys: "Del"
                onClicked: { root.answeredAt = Date.now(); root.table.gapNone() } }
            WorkButton {
                objectName: "workPartsMain"
                anchors.verticalCenter: parent.verticalCenter
                look: "main"
                visible: text !== ""
                enabled: !root.finding || root.gap.marked === true
                text: root.finding ? root.gap.yes || "" : root.table ? root.table.main.text || "" : ""
                keys: "Enter"
                onClicked: { root.settle(); root.enter(false) }
            }
        }
    }
}
