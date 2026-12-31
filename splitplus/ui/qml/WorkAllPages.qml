import QtQuick
import QtQuick.Controls

// Every page of the book, small, in the new screen (G). Pick one or many and turn them, leave them out,
// or begin a chapter there. What may be done and what it means is app.workPages' business; the words of
// the first button are app.chapterStart's. The grid makes its pages only where he looks (no store of
// pages outside the view) and uses them again, so a book of any length opens and scrolls the same.
Rectangle {
    id: root
    objectName: "workPagesPanel"
    color: Press.bg
    signal menuAsked(string key, var item, real x, real y)      // "page:<n>" or "grid"
    signal back()
    signal ask(string what)                  // WorkView's act(): the other places
    property bool keysOn: false
    readonly property bool typing: false     // no box here
    readonly property bool popupOpen: false
    readonly property bool textbook: app.modeLabel === "Chapters"
    readonly property bool several: app.pickedCount > 1

    // Type a page's number, then Enter: built, and off until the lead switches it on (PLAN4, his answers).
    property bool jumpOn: false
    property string jump: ""

    function settle() { jump = "" }
    readonly property var vm: app.workPages

    // ---- the page in front stays in view
    function show(page, centre) {
        if (page > 0 && page <= grid.count)
            grid.positionViewAtIndex(page - 1, centre ? GridView.Center : GridView.Contain)
        const top = grid.originY - grid.topMargin, it = page > 0 ? grid.itemAtIndex(page - 1) : null
        // the first row keeps its space above, unless that would push the page's own foot out at the bottom
        if (grid.contentY > top && grid.contentY <= grid.originY && (it === null || it.y + it.height <= top + grid.height)) grid.contentY = top
    }
    function follow() { show(app.currentPage, false) }
    Component.onCompleted: Qt.callLater(show, app.currentPage, true)
    Connections {
        target: root.vm
        // later, never at once: the pages made for it would start their pictures while Python still
        // holds its lock (the standstill of 12 Dec 2026, tests/test_listmodel_freeze.py)
        function onReveal(page) { Qt.callLater(root.show, page, false) }
    }

    property real movedAt: 0
    property real moveTook: 0

    // ---- the keys, all of them; false = the screen's own (Undo, Export, F-keys)
    function handle(ev, ctrl, shift, alt) {
        const k = ev.key, held = ev.isAutoRepeat
        if (alt) {
            if (ctrl || (k !== Qt.Key_Left && k !== Qt.Key_Right)) return false
            if (!held) { jump = ""; vm.move(k === Qt.Key_Left ? -1 : 1); follow() }
            return true
        }
        if (jumpOn && !ctrl && typed(ev, held)) return true
        const by = {[Qt.Key_Left]: -1, [Qt.Key_Right]: 1, [Qt.Key_Up]: -grid.cols, [Qt.Key_Down]: grid.cols,
                    [Qt.Key_PageUp]: -grid.cols * grid.rowsSeen, [Qt.Key_PageDown]: grid.cols * grid.rowsSeen}[k]
        if (by !== undefined) {
            // Held down, on a slow or busy PC, the key comes faster than the grid can move: what came
            // meanwhile is let go, else the pages would run on after he has let go of the key.
            if (held && Date.now() - movedAt < moveTook) return true
            const from = Date.now()
            if (held) grid.flying = true     // before the move: its pages wait too
            vm.step(by, shift)
            follow()
            movedAt = Date.now()
            moveTook = movedAt - from
            return true
        }
        if (k === Qt.Key_Home || k === Qt.Key_End) {
            vm.pick(k === Qt.Key_Home ? 1 : grid.count, shift, false)
            follow()
            return true
        }
        const go = keyJob(ev, ctrl, shift)
        if (go === null) return !ctrl && ev.text !== "" && ev.text > " "   // a letter without a meaning here does nothing at all
        if (!held) go()
        return true
    }
    function keyJob(ev, ctrl, shift) {       // what a key does once, however long it is held; null = nothing here
        const k = ev.key
        if (k === Qt.Key_Menu || (k === Qt.Key_F10 && shift && !ctrl)) return menuHere
        if (k === Qt.Key_R) return () => vm.turn(shift ? 270 : 90)
        if (k === Qt.Key_U && !shift) return () => vm.turn(180)
        if (ctrl)
            return shift ? null : ({[Qt.Key_A]: () => vm.pickAll(), [Qt.Key_N]: () => vm.start(), [Qt.Key_2]: () => back()})[k] || null
        if (ev.text === "?") return () => ask("keys")
        return ({[Qt.Key_Space]: () => vm.space(),
                 [Qt.Key_Return]: () => vm.openChapter(), [Qt.Key_Enter]: () => vm.openChapter(),
                 [Qt.Key_Escape]: () => { if (!vm.escape()) back() },
                 [Qt.Key_G]: () => back(),
                 [Qt.Key_C]: () => vm.start(),
                 [Qt.Key_P]: partHere,
                 [Qt.Key_L]: () => vm.leaveOrKeep(),
                 [Qt.Key_Tab]: () => ask("table"), [Qt.Key_Backtab]: () => {},
                 [Qt.Key_W]: () => ask("allParts"), [Qt.Key_B]: () => ask("badPages")})[k] || null
    }
    function partHere() { if (textbook) vm.part() }          // (several picked: it says why not)
    function typed(ev, held) {               // the digits of a page, Enter goes there, Esc clears them
        const k = ev.key
        if (ev.text.length === 1 && ev.text >= "0" && ev.text <= "9") {
            if (!held && jump.length < 5 && (jump !== "" || ev.text !== "0")) jump += ev.text
            return true
        }
        if (jump === "") return false
        const to = parseInt(jump)
        if (k === Qt.Key_Backspace) { jump = jump.slice(0, -1); return true }
        if (k !== Qt.Key_Escape && k !== Qt.Key_Return && k !== Qt.Key_Enter) { jump = ""; return false }
        jump = ""
        if (k === Qt.Key_Escape) return true
        if (vm.jump(to)) show(to, true)      // (no such page: it says which there are)
        return true
    }

    // ---- the menus: the lines are app.workPages.menu's
    function menuHere() {
        const page = app.currentPage
        if (page <= 0) { menuAsked("grid", grid, grid.width / 2, 40); return }
        show(page, false)
        const at = grid.itemAtIndex(page - 1)
        menuAsked("page:" + page, at || grid, at ? at.width / 2 : grid.width / 2, at ? at.height / 2 : 40)
    }

    // ---- the header
    // What fits: the keys in the buttons go first, then "Look sideways" (it is in every menu here).
    readonly property int tight: {
        for (let l = 0; l < 2; l++)
            if (headWidth(l) <= width) return l
        return 2
    }
    function headWidth(level) {
        const key = (words, k, icon) => 16 + (icon ? 20 : 0) + bold.advanceWidth(words) + (level < 1 ? 4 + med.advanceWidth(k) : 0) + 8
        return 16 + title.implicitWidth + 12 + Math.max(110, Math.min(230, say.implicitWidth)) + 12
               + (app.markedCount > 0 && level < 2 ? 16 + bold.advanceWidth(marked.text) + 8 : 0)
               + key(start.text, "C", false) + (textbook ? key(part.text, "P", false) : 0) + key("Turn", "R", true) + key(out.text, "L", true)
               + 28 + 8 + 28 + 8
    }
    FontMetrics { id: bold; font.family: Press.font; font.pixelSize: Press.small; font.weight: Font.DemiBold }
    FontMetrics { id: med; font.family: Press.font; font.pixelSize: Press.small }

    // A button that is off still says why: a WorkButton that is off does not feel the mouse.
    component Tool: Item {
        id: tool
        property alias text: button.text
        property alias iconName: button.iconName
        property alias look: button.look
        property string key: ""
        property string tip: ""
        property bool on: true
        property string name: ""
        readonly property alias button: button
        signal pressed()
        implicitWidth: button.implicitWidth
        implicitHeight: 28
        anchors.verticalCenter: parent ? parent.verticalCenter : undefined
        WorkButton {
            id: button
            objectName: tool.name
            compact: true
            enabled: tool.on
            keys: root.tight < 1 ? tool.key : ""
            onClicked: tool.pressed()
            Accessible.name: text !== "" ? text : tool.tip
        }
        HoverHandler { id: over }
        ToolTip.visible: over.hovered && tool.tip !== ""
        ToolTip.delay: 600
        ToolTip.text: tool.tip
    }

    Item {
        id: head
        width: parent.width
        height: 44
        Text {
            id: title
            x: 16
            anchors.verticalCenter: parent.verticalCenter
            text: "All pages"
            font.family: Press.font
            font.pixelSize: Press.body
            font.weight: Font.Bold
            color: Press.ink
        }
        Text {
            id: say
            objectName: "workPagesSay"
            anchors { left: title.right; leftMargin: 12; right: tools.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
            text: root.jump !== "" ? "Go to page " + root.jump + ": press Enter" : root.vm.sayText
            textFormat: Text.PlainText
            elide: Text.ElideRight
            font.family: Press.font
            font.pixelSize: Press.small
            color: Press.ink2
            HoverHandler { id: sayOver }
            ToolTip.visible: sayOver.hovered && say.truncated
            ToolTip.delay: 600
            ToolTip.text: text
        }
        Row {
            id: tools
            objectName: "workPagesTools"
            anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
            height: 28
            spacing: 8
            Tool {
                id: marked
                name: "workPagesMarked"
                visible: app.markedCount > 0 && root.tight < 2
                look: "quiet"
                text: "Look sideways: " + app.markedCount
                tip: "Pick the pages that look turned the wrong way, to turn them together"
                onPressed: root.vm.pickMarked()
            }
            Tool {
                id: start
                name: "workPagesStart"
                text: app.chapterStart.shortText
                key: "C"
                on: app.chapterStart.can
                tip: app.chapterStart.hint
                onPressed: root.vm.start()
            }
            Tool {
                id: part
                name: "workPagesPart"
                visible: root.textbook
                text: "A part begins here"
                key: "P"
                on: !root.several && app.currentPage > 0
                tip: on ? "Shows this page large, to put the line where the part begins" : "Pick one page."
                onPressed: root.partHere()
            }
            Tool {
                name: "workPagesTurn"
                iconName: "turn"
                text: "Turn"
                key: "R"
                on: app.currentPage > 0 || app.pickedCount > 0
                tip: (root.several ? "Turn the " + app.pickedCount + " picked pages" : "Turn the page") + " to the right (R). Left: Shift+R. Upside down: U"
                onPressed: root.vm.turn(90)
            }
            Tool {
                id: out
                name: "workPagesOut"
                iconName: "out"
                text: root.vm.outText
                key: "L"
                on: app.currentPage > 0 || app.pickedCount > 0
                tip: "A page left out is in no file. Your book file is never changed (L)"
                onPressed: root.vm.leaveOrKeep()
            }
            Tool {
                id: more
                name: "workPagesMore"
                iconName: "more"
                tip: "More for the picked pages"
                onPressed: root.menuAsked(app.currentPage > 0 ? "page:" + app.currentPage : "grid", more, 0, more.height + 4)
            }
            Tool {
                name: "workPanelClose"
                look: "quiet"
                iconName: "x"
                tip: "Close (Esc)"
                onPressed: root.back()
            }
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Press.line }
    }

    // ---- the pages
    MouseArea {                              // the empty places of the grid
        anchors.fill: grid
        acceptedButtons: Qt.RightButton
        onClicked: (e) => root.menuAsked("grid", grid, e.x, e.y)
    }
    GridView {
        id: grid
        objectName: "workGrid"
        anchors { left: parent.left; right: parent.right; top: head.bottom; bottom: note.top; leftMargin: 12 }
        readonly property int cols: Math.max(5, Math.floor((root.width - 24) / 108))
        readonly property int rowsSeen: Math.max(1, Math.floor((height - topMargin) / cellHeight))
        cellWidth: Math.floor((root.width - 24) / cols)
        cellHeight: 172
        topMargin: 8
        bottomMargin: 8
        clip: true
        model: root.vm.cells
        cacheBuffer: 0                       // pages are made only in view: a switch of book never cancels one half-made
        reuseItems: true
        keyNavigationEnabled: false          // the keys are handle()'s
        currentIndex: -1
        // A key held down flies over hundreds of pages: they stay blank paper, and what he stops at is
        // drawn at once, not behind the pages passed (a scanned page can take a third of a second).
        property bool flying: false
        onFlyingChanged: if (flying) stopped.restart()
        onContentYChanged: if (flying) stopped.restart()
        Timer { id: stopped; interval: 120; onTriggered: grid.flying = false }
        boundsBehavior: Flickable.StopAtBounds
        readonly property var maps: ({turns: app.pageTurns, sources: app.pageSources, tilts: app.pageTilts})
        Accessible.role: Accessible.List
        Accessible.name: "All pages"

        delegate: WorkGridPage {
            id: cell
            width: grid.cellWidth
            height: grid.cellHeight
            maps: grid.maps
            live: root.visible
            wait: grid.flying
            GridView.onPooled: away = true
            GridView.onReused: { away = false; grid.fitSoon() }
            onTagChanged: grid.fitSoon()
            onTagKindChanged: grid.fitSoon()
            onXChanged: grid.fitSoon()       // laid out anew (the window's size): only now it stands in its row
            onYChanged: grid.fitSoon()
            Component.onCompleted: grid.fitSoon()
            onPressed: (page, shift, ctrl) => { root.jump = ""; root.vm.pick(page, shift, ctrl) }
            onOpened: root.vm.openChapter()  // the first of the two presses picked it
            onAsked: (page, x, y) => {
                root.jump = ""
                if (!cell.picked) root.vm.pick(page, false, false)
                root.menuAsked("page:" + page, cell, x, y)
            }
        }
        // The first row in view. After a jump the first page need not lie at 0: hence originY.
        readonly property int topRow: Math.floor((contentY - originY) / cellHeight)
        onTopRowChanged: fitSoon()
        onColsChanged: fitSoon()
        onCellWidthChanged: fitSoon()

        // How far each ribbon may reach: to the next tag of its row, or to the row's end, and then it
        // moves left as far as nothing stands there, neither a tag nor the ribbon before it.
        function fitSoon() { Qt.callLater(fitTags) }
        function fitTags() {
            const first = Math.max(0, topRow - 1) * cols
            const last = Math.min(count, (topRow + Math.ceil(height / cellHeight) + 2) * cols)
            for (let row = first; row < last; row += cols) {
                const line = []
                for (let i = 0; i < cols; i++) line.push(itemAtIndex(row + i))
                let used = 0                 // the row is taken up to here
                line.forEach((c, i) => {
                    if (!c || c.tag === "") return
                    const x = i * cellWidth + 5
                    if (c.starts) {
                        let to = i + 1
                        while (to < cols && !(line[to] && line[to].tag !== "")) to++
                        c.room = (to - i) * cellWidth - 10
                        c.back = to === cols ? Math.max(0, x - used) : 0
                    }
                    used = c.starts ? x + c.ribbon.x - 5 + c.ribbon.width + 6 : x + cellWidth
                })
            }
        }
        ScrollBar.vertical: ScrollBar {
            objectName: "workGridBar"
            width: 11
            padding: 3
            policy: grid.contentHeight + 16 > grid.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
            background: null
            contentItem: Rectangle { implicitWidth: 5; implicitHeight: 40; radius: 2.5; color: Press.ink3 }
        }
    }
    Text {
        visible: grid.count === 0
        anchors.centerIn: grid
        text: "The pages show here once the book is read."
        font.family: Press.font
        font.pixelSize: Press.body
        color: Press.ink2
    }

    // ---- while the pages are still being checked: under the pages, so nothing moves when it goes
    Rectangle {
        id: note
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        height: noteText.text !== "" ? 28 : 0
        visible: height > 0
        color: Press.panel
        Rectangle { width: parent.width; height: 1; color: Press.line }
        Text {
            id: noteText
            objectName: "workPagesNote"
            x: 16
            width: parent.width - 32
            anchors.verticalCenter: parent.verticalCenter
            text: root.vm.checksNote
            textFormat: Text.PlainText
            elide: Text.ElideRight
            font.family: Press.font
            font.pixelSize: Press.small
            color: Press.ink2
        }
    }
}
