import QtQuick
import QtQuick.Controls

// The whole book as a table (Tab): every chapter, part and open question is a row, the marked row's
// number, name, start and end are boxes, and its page stands beside it. What a key or a press MEANS
// is app.workTable's business (worktable.py). The boxes, the strip and the pages are one fixed set
// that is laid over the marked row: a new list never takes away what he is typing or pressing.
FocusScope {
    id: root
    objectName: "workTable"
    property var table: app.workTable
    property bool keysOn: true               // WorkView: this table is in front and no dialog is open
    property bool popupOpen: false           // nothing here takes the keys from the screen
    readonly property bool typing: boxNow() !== null
    signal menuAsked(string key, var item, real x, real y)
    signal back()
    signal ask(string what)
    signal enlarge(int page, real fx, real fy)

    readonly property var mark: table ? table.mark : ({})
    readonly property var head: table ? table.head : ({})
    readonly property var refused: table ? table.refused : ({})
    readonly property int leftW: Math.max(560, Math.min(670, width - 596))
    readonly property int rowsW: leftW - 12  // the scroll bar keeps its place, also when there is none
    readonly property int numbers: 26
    // left edge and width of each column
    readonly property var cols: {
        const wide = leftW > 600 ? 118 : 96, more = rowsW - 34, state = more - 2 - wide, parts = state - 2 - 38
        const pages = parts - 2 - 42, end = pages - 2 - 48, start = end - 2 - 50
        return {number: [26, 34], name: [62, start - 2 - 62], start: [start, 50], end: [end, 48],
                pages: [pages, 42], parts: [parts, 38], state: [state, wide], more: [more, 28]}
    }

    // ---- the boxes and the keys
    function boxNow() {
        for (const c of [numberBox, nameBox, startBox, endBox]) if (c.activeFocus) return c
        return null
    }
    function cellOf(box) { return ({number: numberBox, name: nameBox, start: startBox, end: endBox})[box] || null }
    function home() { keys.forceActiveFocus() }          // the keys go back to the table
    // Before anything else happens: what is typed is kept, on its own row. False = it was refused, and
    // the keys stay in the box with it.
    function free() {
        const c = boxNow()
        if (c === null) return true
        if (!c.keep()) return false
        home()
        return true
    }
    // The same for a press on another row: refused words wait in their box, he may go.
    function leaveBox() { const c = boxNow(); if (c !== null) { c.keep(); home() } }
    // The screen is going away: refused words cannot wait any longer, so that is said.
    function settle() {
        leaveBox()
        for (const c of [numberBox, nameBox, startBox, endBox]) c.flush()
        const r = refused
        if (!r || !r.why) return
        const said = (r.text ? "“" + r.text + "” was not kept. " : "") + r.why
        table.drop(r.key, r.box)
        app.message(said)
    }
    function edit(box, first) {
        const c = cellOf(box)
        if (c === null || !mark[({number: "canNumber", name: "canName", start: "canStart", end: "canEnd"})[box]]) return false
        bring(table.at)
        if (first === undefined) c.edit(); else c.type(first)
        return true
    }
    function goBox(box) { if (!box || !edit(box)) home() }
    function saveCell(about, box, text) { table.keep(about, box, text) }
    function moveBox(cell, dRow, dBox) {
        if (dBox !== 0) goBox(table.nextBox(mark.key || "", cell.box, dBox).box)
        else goBox(table.boxInRow(dRow, cell.box))
    }

    Connections {
        target: root.table || null
        function onEditBox(box) { root.edit(box) }
        function onTypeInto(box, text) { root.edit(box, text) }
        function onScrollTo(index) { root.bring(index) }
    }

    // ---- an answer: never from a key held down, nor from a double press (it would answer the next one)
    property double answeredAt: 0
    function once(held) {
        if (held || Date.now() - answeredAt < 300) return false
        answeredAt = Date.now()
        return true
    }
    function yes(held) {
        if (!free() || !once(held)) return
        if ((mark.main || {}).id === "back") back(); else table.yes()
    }
    function no(held) { if (free() && once(held)) table.no() }
    function menuHere() {
        if (!free()) return
        if (mark.key) menuAsked(mark.key, more.visible && over.seen ? more : rowsArea, over.seen ? 0 : 60, over.seen ? more.height + 2 : 30)
    }

    // ---- the keys, called by WorkView before its own
    function handle(ev, ctrl, shift, alt) {
        if (!keysOn || !table || alt) return false       // Alt+Up / Down: another book
        const k = ev.key, held = ev.isAutoRepeat, up = k === Qt.Key_Up, down = k === Qt.Key_Down
        const pgUp = k === Qt.Key_PageUp, pgDown = k === Qt.Key_PageDown
        // these work from a box too: what is typed is kept first
        if (k === Qt.Key_F2 && !ctrl) { if (!held && free()) table.edit(shift ? "number" : "name"); return true }
        if (k === Qt.Key_F8 || k === Qt.Key_F9 || (ctrl && !shift && k === Qt.Key_3)) { if (!held && free()) table.nextQuestion(); return true }
        if (ctrl && !shift && k === Qt.Key_T) { if (!held && free()) back(); return true }
        if (pgUp || pgDown || (ctrl && (up || down))) { if (free()) table.walk(pgUp || up ? -1 : 1); return true }
        if (k === Qt.Key_Menu || (k === Qt.Key_F10 && shift)) { if (!held) menuHere(); return true }
        if (ctrl && (k === Qt.Key_Z || k === Qt.Key_Y)) {
            if (free()) { if (k === Qt.Key_Y || shift) table.redo(); else table.undo() }
            return true
        }
        if (typing) return false
        const enter = k === Qt.Key_Return || k === Qt.Key_Enter
        if (enter) { yes(held); return true }
        if (k === Qt.Key_Left || k === Qt.Key_Right) { table.draftStep(k === Qt.Key_Left ? -1 : 1); return true }
        if (ctrl) {                          // the old screens' keys for the same things
            const does = {[Qt.Key_R]: () => table.turn(shift ? 270 : 90), [Qt.Key_U]: () => table.turn(180),
                          [Qt.Key_J]: shift ? null : () => table.joinNext(), [Qt.Key_P]: shift ? null : () => newPart()}[k]
            if (!does) return false
            if (!held) does()
            return true
        }
        if (up || down) { if (shift) table.lineStep(up ? -1 : 1); else table.step(up ? -1 : 1); return true }
        if (k === Qt.Key_Delete || k === Qt.Key_N) { no(held); return true }
        const once_ = {[Qt.Key_Tab]: back, [Qt.Key_Backtab]: () => {}, [Qt.Key_Home]: () => table.first(), [Qt.Key_End]: () => table.last(),
                       [Qt.Key_Escape]: () => { if (!table.escape()) back() }, [Qt.Key_Space]: () => table.toggleOpen(""),
                       [Qt.Key_C]: () => table.newChapter(), [Qt.Key_P]: newPart, [Qt.Key_J]: () => table.joinNext(),
                       [Qt.Key_L]: () => table.leaveOut(), [Qt.Key_R]: () => table.turn(shift ? 270 : 90), [Qt.Key_U]: () => table.turn(180),
                       [Qt.Key_W]: () => ask("allParts"), [Qt.Key_G]: () => ask("allPages"), [Qt.Key_B]: () => ask("badPages")}[k]
        if (once_) { if (!held) once_(); return true }
        if (ev.text === "?") { if (!held) ask("keys"); return true }
        if (ev.text.length === 1 && ev.text >= "0" && ev.text <= "9") { if (!held) table.digit(ev.text); return true }
        return false
    }
    function newPart() { if (table.newPart) table.newPart() }

    Item { id: keys; focus: true }
    Rectangle { anchors.fill: parent; color: Press.bg }
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onPressed: root.leaveBox(); onWheel: (w) => w.accepted = true }

    component Words: Text {
        font.family: Press.font
        font.pixelSize: Press.small
        color: Press.ink2
        textFormat: Text.PlainText
        verticalAlignment: Text.AlignVCenter
    }

    // ================================================================ the table
    Rectangle {
        id: left
        width: root.leftW
        height: parent.height
        color: Press.panel

        // ---- its head
        Item {
            width: parent.width
            height: 44
            Words {
                id: title
                x: 16
                height: parent.height
                text: root.head.title || ""
                font.pixelSize: Press.body
                font.weight: Font.Bold
                color: Press.ink
            }
            Words {
                x: title.x + title.width + 12
                width: Math.max(0, tools.x - x - 8)
                height: parent.height
                elide: Text.ElideRight
                text: root.head.said || ""
            }
            Row {
                id: tools
                anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
                spacing: 4
                WorkButton {
                    objectName: "workTableAll"
                    visible: !!root.head.canOpenAll
                    compact: true
                    look: "quiet"
                    text: root.head.allOpen ? "Hide all parts" : "Show all parts"
                    onClicked: if (root.free()) root.table.toggleAllOpen()
                }
                WorkButton {
                    id: book
                    objectName: "workTableBook"
                    compact: true
                    look: "quiet"
                    iconName: "more"
                    tip: "More for the whole table"
                    onClicked: if (root.free()) root.menuAsked("book", book, 0, book.height + 4)
                }
                WorkButton {
                    objectName: "workTableBack"
                    compact: true
                    text: "Back"
                    keys: "Tab"
                    onClicked: if (root.free()) root.back()
                }
            }
        }
        // ---- the names of the columns
        Item {
            y: 44
            width: root.rowsW
            height: root.numbers
            component Name: Words {
                property var col: [0, 0]
                property bool num: true
                x: col[0]
                width: col[1]
                height: 25
                rightPadding: num ? 6 : 0
                horizontalAlignment: num ? Text.AlignRight : Text.AlignLeft
            }
            Name { col: root.cols.number; num: false; horizontalAlignment: Text.AlignHCenter; text: "No." }
            Name { col: root.cols.name; num: false; leftPadding: 6; text: "Name" }
            Name { col: root.cols.start; text: "Starts" }
            Name { col: root.cols.end; text: "Ends" }
            Name { col: root.cols.pages; text: "Pages" }
            Name { col: root.cols.parts; text: root.head.papers ? "" : "Parts" }
            Name { col: root.cols.state; num: false; leftPadding: 8; text: "State" }
        }
        Rectangle { y: 43; width: parent.width; height: 1; color: Press.line }
        Rectangle { y: 69; width: parent.width; height: 1; color: Press.line }

        // ---- the rows
        Item {
            id: body
            y: 70
            width: parent.width - 1
            height: parent.height - y
            clip: true
            ListView {
                id: list
                objectName: "workTableList"
                width: root.rowsW
                height: parent.height
                model: root.table ? root.table.rows : null
                boundsBehavior: Flickable.StopAtBounds
                cacheBuffer: 60
                pixelAligned: true
                delegate: WorkTableRow {
                    id: row
                    width: root.rowsW
                    cols: root.cols
                    strip: root.stripH
                    hovered: rowsArea.over === index
                    function tell() { if (marked) root.markedRow = row; else if (root.markedRow === row) root.markedRow = null }
                    onMarkedChanged: tell()
                    Component.onCompleted: tell()
                    Component.onDestruction: if (root.markedRow === row) root.markedRow = null
                }
                ScrollBar.vertical: ScrollBar {
                    id: bar
                    parent: body
                    anchors { top: parent.top; bottom: parent.bottom; right: parent.right }
                    width: 11
                    padding: 3
                    policy: list.contentHeight > list.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
                    background: null
                    contentItem: Rectangle { implicitWidth: 5; radius: 2.5; color: Press.ink3 }
                    onPressedChanged: if (pressed) root.follow = false
                }
            }
            // One press area for all rows, and the wheel: three rows a notch, at once.
            MouseArea {
                id: rowsArea
                objectName: "workTableRows"
                property string menuFor: ""
                readonly property int over: containsMouse && list.count > 0 ? list.indexAt(5, mouseY + list.contentY) : -1
                readonly property var overRow: over >= 0 ? list.itemAtIndex(over) : null
                width: list.width
                height: list.height
                hoverEnabled: true
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                cursorShape: overRow && root.inRow(overRow, mouseY) && (!overRow.head || root.onSwitch(overRow, mouseX))
                             ? Qt.PointingHandCursor : Qt.ArrowCursor
                onWheel: (w) => root.scroll(w.pixelDelta.y !== 0 ? w.pixelDelta.y : w.angleDelta.y * 0.75)
                onPressed: (ev) => {
                    menuFor = ""
                    const i = list.indexAt(5, ev.y + list.contentY), at = i < 0 ? null : list.itemAtIndex(i)
                    if (at && at.head && at.saves !== "" && root.inRow(at, ev.y)) {
                        const pressed = root.onSwitch(at, ev.x), key = at.rowKey
                        if (!root.free()) return
                        if (ev.button === Qt.RightButton) menuFor = key
                        else if (pressed) root.table.saveAfter()
                        return
                    }
                    if (!at || at.head || !root.inRow(at, ev.y)) { root.leaveBox(); return }
                    root.pressRow(i, at.rowKey, at.canOpen, root.boxAt(ev.x), ev.button === Qt.RightButton)
                }
                onClicked: (ev) => { if (ev.button === Qt.RightButton && menuFor !== "") root.menuAsked(menuFor, rowsArea, ev.x, ev.y) }
            }
            ToolTip {
                id: tip
                parent: rowsArea
                x: Math.min(rowsArea.mouseX, body.width - width - 8)
                y: rowsArea.overRow ? rowsArea.overRow.y - list.contentY + 32 : 0
                delay: 600
                text: root.tipNow
                visible: text !== ""
            }
            Words {
                anchors.centerIn: list
                visible: text !== ""
                text: root.head.empty || ""
                font.pixelSize: Press.body
            }

            // ---- laid over the marked row: its boxes, its "...", and the strip under it
            Item {
                id: over
                readonly property bool seen: root.markedRow !== null && y > -30 && y < body.height
                y: root.markedRow ? root.markedRow.y - list.contentY : -400
                width: root.rowsW
                height: 30 + root.stripH
                opacity: seen ? 1 : 0        // out of sight, but the keys stay in the box

                component Box: WorkCell {
                    id: cell
                    property var col: [0, 0]
                    property bool can: false
                    y: 2
                    x: col[0]
                    width: col[1]
                    height: 26
                    visible: can
                    objectName: "workCell_" + box
                    about: root.mark.key || ""
                    refusedNow: !!root.refused.why && root.refused.key === about && root.refused.box === box
                    refusedText: refusedNow ? root.refused.text || "" : ""
                    onSave: (about, box, text) => root.saveCell(about, box, text)
                    onMoved: (dRow, dBox) => root.moveBox(cell, dRow, dBox)
                    onDone: root.home()
                    onForget: (about, box) => root.table.drop(about, box)
                    onUndoAsked: { root.home(); root.table.undo() }
                    onRedoAsked: { root.home(); root.table.redo() }
                    onMenuAsked: (x, y) => { root.leaveBox(); root.menuAsked(root.mark.key || "", cell, x, y) }
                    onTextEdited: if (!over.seen) root.bring(root.table.at)
                }
                Box {
                    id: numberBox
                    box: "number"
                    col: root.cols.number
                    can: !!root.mark.canNumber
                    saved: root.mark.number || ""
                    horizontalAlignment: TextInput.AlignHCenter
                    Accessible.name: "Number"
                }
                Box {
                    id: nameBox
                    readonly property int inset: root.markedRow && root.markedRow.sub ? 16 : 0
                    box: "name"
                    col: [root.cols.name[0] + inset, root.cols.name[1] - inset]
                    can: !!root.mark.canName
                    saved: root.mark.name || ""
                    vm: root.mark.kind === "part" ? root.table : null
                    Accessible.name: "Name"
                }
                Box {
                    id: startBox
                    box: "start"
                    col: root.cols.start
                    can: !!root.mark.canStart
                    saved: root.mark.start || ""
                    draft: !!root.mark.draft
                    horizontalAlignment: TextInput.AlignRight
                    Accessible.name: "Starts on page"
                }
                Box {
                    id: endBox
                    box: "end"
                    col: root.cols.end
                    can: !!root.mark.canEnd
                    saved: root.mark.end || ""
                    horizontalAlignment: TextInput.AlignRight
                    Accessible.name: "Ends on page"
                }
                WorkButton {
                    id: more
                    objectName: "workTableMore"
                    x: root.cols.more[0]
                    y: 1
                    compact: true
                    look: "quiet"
                    iconName: "more"
                    visible: !!root.mark.key
                    tip: "Everything for this row (right-click)"
                    onClicked: if (root.free()) root.menuAsked(root.mark.key, more, 0, more.height + 2)
                }

                Rectangle {
                    id: strip
                    objectName: "workTableStrip"
                    readonly property string said: root.refused.why && root.refused.key === root.mark.key ? root.refused.why : root.mark.strip || ""
                    readonly property var names: root.mark.names || []
                    readonly property bool shown: !!root.mark.key && (said !== "" || noButton.visible || names.length > 0)
                    readonly property int lineH: Math.max(said !== "" ? Math.ceil(words.implicitHeight) : 0, noButton.visible ? 28 : 0)
                    readonly property int chipsY: 7 + lineH + (lineH > 0 ? 4 : 0)
                    y: 30
                    width: parent.width
                    height: shown ? (names.length > 0 ? chipsY + chips.height : 7 + lineH) + 7 : 0
                    visible: shown
                    color: said !== "" || root.mark.sign || root.mark.draft ? Press.checkSoft : Press.panel
                    onHeightChanged: { root.stripH = height; if (root.follow) Qt.callLater(root.bringMarked) }
                    Words {
                        id: words
                        x: 72
                        y: 7
                        width: parent.width - x - 12 - (noButton.visible ? noButton.width + 10 : 0)
                        height: strip.lineH
                        lineHeightMode: Text.FixedHeight
                        lineHeight: 17
                        wrapMode: Text.WordWrap
                        text: strip.said
                        color: Press.ink
                    }
                    WorkButton {
                        id: noButton
                        objectName: "workTableNo"
                        visible: !!root.mark.no
                        anchors { right: parent.right; rightMargin: 12 }
                        y: 7
                        compact: true
                        text: root.mark.no || ""
                        keys: "Del"
                        onClicked: root.no(false)
                    }
                    Flow {
                        id: chips
                        x: 72
                        y: strip.chipsY
                        width: parent.width - x - 12
                        spacing: 4
                        visible: strip.names.length > 0
                        Repeater {
                            model: 9
                            AbstractButton {
                                id: chip
                                required property int index
                                readonly property var one: strip.names[index] || null
                                readonly property bool used: !!one && !!one.on
                                objectName: "workTableChip_" + (index + 1)
                                visible: one !== null
                                focusPolicy: Qt.NoFocus
                                hoverEnabled: true
                                width: Math.min(200, chipWords.implicitWidth + 12)
                                height: 22
                                text: one ? one.text : ""
                                background: Rectangle { radius: 4; color: chip.used ? Press.accent : chip.hovered ? Press.hover : "transparent" }
                                contentItem: Item {
                                    Words {
                                        id: chipWords
                                        x: 6
                                        width: parent.width - 12
                                        height: 22
                                        elide: Text.ElideRight
                                        textFormat: Text.StyledText
                                        text: chip.one ? chip.one.n + "&nbsp;" + root.plain(chip.one.text) : ""
                                        font.weight: chip.used ? Font.DemiBold : Font.Medium
                                        color: chip.used ? Press.accentInk : Press.ink
                                    }
                                }
                                HoverHandler { cursorShape: Qt.PointingHandCursor }
                                onClicked: if (one && root.free()) root.table.nameKey(one.n)
                            }
                        }
                    }
                    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Press.line }
                }
            }
        }
        Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Press.line }
    }
    function plain(t) { return String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;") }

    // ---- where a press or the pointer is
    function inRow(row, y) { return y + list.contentY - row.y < 30 }
    function onSwitch(row, x) { return row.saves !== "" && x >= cols.state[0] }
    function boxAt(x) {
        if (x < 26) return "open"
        for (const c of ["number", "name", "start", "end"])
            if (x >= cols[c][0] && x < cols[c][0] + cols[c][1]) return c
        return x >= cols.state[0] ? "state" : ""
    }
    function pressRow(index, key, canOpen, box, right) {
        const count = list.count
        leaveBox()
        if (box === "open" && canOpen && !right) { table.toggleOpen(key); return }
        if (mark.key !== key) table.setMark(key)
        // what he typed was kept just now and moved this very row: it is still the row at this place
        if (mark.key !== key && list.count === count && list.itemAtIndex(index)) table.setMark(list.itemAtIndex(index).rowKey)
        if (right) { rowsArea.menuFor = mark.key || ""; return }
        // the name fills most of a row: a press there marks it, the next one is in its box already
        if (box === "number" || box === "start" || box === "end") edit(box)
    }
    readonly property string tipNow: {
        const row = rowsArea.overRow
        if (!row || rowsArea.pressed || !inRow(row, rowsArea.mouseY)) return ""
        if (row.head) return onSwitch(row, rowsArea.mouseX) ? "Save what comes after the chapters, or leave it out" : ""
        const box = boxAt(rowsArea.mouseX)
        if (box === "open") return row.canOpen ? (row.isOpen ? "Hide" : "Show") + " its parts (Space)" : ""
        if (box === "name") return row.nameCut ? row.fullName : ""
        if (box === "state") return row.stateCut ? row.stateText : ""
        return row.marked && box !== "" ? mark[box + "Why"] || "" : ""
    }

    // ---- the marked row, and the place in the list
    property Item markedRow: null
    property int stripH: 0
    property bool follow: true               // the marked row stays in sight until he scrolls himself
    function bring(index) {
        follow = true
        if (index < 0 || index >= list.count || list.height <= 0) return
        chips.forceLayout()
        list.forceLayout()
        list.positionViewAtIndex(index, ListView.Contain)
    }
    function scroll(by) {
        follow = false
        list.contentY = list.originY + Math.max(0, Math.min(list.contentY - list.originY - by, list.contentHeight - list.height))
    }
    function bringMarked() { if (table) bring(table.at) }
    // A new list: the place he was looking at stays. The list goes to its top by itself on a reset, at a
    // moment of its own, so the place is put back once everything of this change has arrived.
    property real wasAt: -1
    Connections {
        target: root.table ? root.table.rows : null
        function onModelAboutToBeReset() { if (root.wasAt < 0) root.wasAt = Math.max(0, list.contentY - list.originY) }
        function onModelReset() { Qt.callLater(root.putBack) }
    }
    function putBack() {
        if (wasAt < 0) return
        list.forceLayout()
        list.contentY = list.originY + Math.max(0, Math.min(wasAt, list.contentHeight - list.height))
        wasAt = -1
        if (follow) bringMarked()
    }
    onHeightChanged: if (follow) Qt.callLater(bringMarked)
    Component.onCompleted: Qt.callLater(bringMarked)

    // ================================================================ the page
    WorkTablePage {
        anchors { left: left.right; right: parent.right; top: parent.top; bottom: parent.bottom }
        view: root
    }
}
