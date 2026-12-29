import QtQuick
import QtQuick.Controls
import QtQml.Models

// By chapter (More > By chapter): the same chapter gathered from several split books. Books at the
// left, their matched chapters at the right, the files in the foot. Every decision is in
// app.byChapter (chaptersvm.py); this file only lays it out and passes on what is pressed.
// Nothing is copied or joined by Enter or by a double press: see `once`.
FocusScope {
    id: root
    objectName: "workByChapter"
    property bool keysOn: true               // WorkView: this place is in front and no dialog is open
    readonly property bool busy: menu.visible || resultBox.visible || againBox.visible
    readonly property bool typing: boxOf() !== null
    property bool here: true                 // its screens are the ones in front (the other ones have a box of their own)
    signal back()
    signal ask(string what)                  // "chapterRoot" | "splitFolder": the window's own folder pickers

    readonly property var vm: app.byChapter
    readonly property bool running: vm.busyNow
    property bool grey: false                // a job that takes longer than a moment
    readonly property string kind: vm.gatherKind
    readonly property bool subjectTyped: subjectBox.text.trim() !== ""
    readonly property bool needSubject: vm.chosenCount > 0 && !subjectTyped
    readonly property bool canMatch: !running && vm.chosenCount > 0 && subjectTyped
    readonly property bool matched: vm.groupCount > 0 && !vm.stale        // then Copy is the main button

    // ---- where he stands: a book, a chapter, or one book's chip under it
    property bool inBooks: true
    property int bookAt: 0
    property int matchAt: 0
    property int chipAt: -1                  // -1 = the chapter itself
    property var groups: []                  // a plain copy of vm.groups: its rows below are never made again
    property int pool: 0
    property bool fromTop: false

    // ---- opened: the split books are read again, as the old place did
    function opened() { vm.refresh(); if (keysOn) home() }
    Component.onCompleted: { take(); if (visible) opened() }
    onVisibleChanged: if (visible) opened(); else settle()
    onKeysOnChanged: if (keysOn && !typing) home()

    // ---- the keys, and the box he is typing in
    Item { id: keys; focus: true }
    function home() { keys.forceActiveFocus() }
    function boxOf() {
        const at = root.Window.activeFocusItem
        if (!at || at.isTextBox !== true) return null
        for (let p = at; p; p = p.parent) if (p === root) return at
        return null
    }
    function settle() { if (boxOf() !== null) home() }   // what is typed is kept, on what it was typed on

    // ---- a job's start and end change what stands under the mouse: "Stop" comes where "Copy" was and
    // goes again. The second press of a double press must not land on it.
    property double turnedAt: 0
    onRunningChanged: { turnedAt = Date.now(); if (!running) grey = false }
    Timer { interval: 200; running: root.running; onTriggered: root.grey = true }
    function once() { return Date.now() - turnedAt > 400 }

    // ---- what the buttons, keys and menus do
    // asked of the rows themselves, not of the copy in `groups`: that is a moment behind a name just typed
    function changedCount() {
        let n = 0
        for (let i = 0; i < feed.count; i++) if ((feed.objectAt(i) || {}).stateText === "Changed, not saved") n++
        return n
    }
    function match() {
        settle()
        if (running) return
        if (changedCount() > 0) againBox.open(); else matchNow()
    }
    function matchNow() { fromTop = true; vm.match() }
    function tickAll() { settle(); vm.tickAll(vm.tickedCount === 0) }
    function save() { settle(); vm.saveTicked() }
    function files(which, i) {
        settle()
        if (!once()) return
        if (which === "copy") vm.copyFolders()
        else if (which === "all") vm.joinAll()
        else vm.joinOne(i)
    }
    function rename() {
        const r = lines.itemAt(matchAt)
        if (running || groups.length === 0 || !r) return
        stand(matchAt, -1)
        r.nameBox.edit()
    }
    function stand(i, chip) {
        inBooks = false; matchAt = i; chipAt = chip
        const r = lines.itemAt(i)
        if (!r) return
        if (!r.made) make(r)
        const c = chip >= 0 ? r.chipItem(chip) : null
        const top = c ? r.y + c.mapToItem(r, 0, 0).y : r.y, high = c ? c.height : Math.min(r.height, flick.height)
        if (top < flick.contentY) put(chip < 1 ? r.y : top)
        else if (top + high > flick.contentY + flick.height) put(top + high - flick.height)
    }
    // Forty chapters of twelve books are 480 chips: they are made as their rows come near the view. A row
    // above the view may turn out higher or lower than was guessed: what he looks at stays where it is.
    property bool filling: false
    function fill() {
        if (filling) return
        filling = true
        for (let i = 0; i < groups.length; i++) {
            const r = lines.itemAt(i)
            if (r && !r.made && r.y + r.height > flick.contentY - flick.height && r.y < flick.contentY + 2 * flick.height) make(r)
        }
        filling = false
    }
    function make(r) {
        const above = r.y + r.height <= flick.contentY, was = r.height
        r.made = true
        r.flow.forceLayout()
        column.forceLayout()
        if (above) flick.contentY += r.height - was
    }
    function put(y) { flick.contentY = Math.max(0, Math.min(y, column.height - flick.height)) }
    function standBook(i) {
        inBooks = true; bookAt = Math.max(0, Math.min(i, vm.bookCount - 1))
        bookList.positionViewAtIndex(bookAt, ListView.Contain)
    }
    function space() {
        if (inBooks) { if (bookAt < vm.bookCount) vm.toggleBook(bookAt) }
        else if (matchAt >= groups.length) return
        else if (chipAt < 0) vm.toggleGroup(matchAt)
        else vm.toggleMember(matchAt, chipAt)
    }

    // WorkView passes every key here before its own. True = used here. A key of the working screen that
    // has no use here is taken too: a letter must never change a book he does not see.
    function handle(ev, ctrl, shift, alt) {
        if (!keysOn) return false
        if (alt) return false                            // Alt+Up / Down: another book
        const k = ev.key, held = ev.isAutoRepeat
        if (k === Qt.Key_F2 && !ctrl) { if (!held) rename(); return true }
        if (k === Qt.Key_F5) { if (!held && !ctrl) { settle(); vm.refresh() } return true }
        if (ctrl && !shift && k === Qt.Key_S) { if (!held) save(); return true }
        if (k === Qt.Key_Menu || (k === Qt.Key_F10 && shift)) { if (!held) menuHere(); return true }
        if (ctrl && (k === Qt.Key_Z || k === Qt.Key_Y || k === Qt.Key_E)) {
            if (typing && k !== Qt.Key_E) return true    // the box's own undo, nothing else
            settle(); back()                             // first the book, so nothing changes unseen
            return false
        }
        if (typing) return false
        if (ctrl) {
            if (k === Qt.Key_A && !shift) { if (!held && groups.length > 0) tickAll(); return true }
            return [Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right, Qt.Key_Return, Qt.Key_Enter, Qt.Key_R, Qt.Key_U].indexOf(k) >= 0
                   || (!shift && (k === Qt.Key_J || k === Qt.Key_P))
        }
        if (k >= Qt.Key_F1 && k <= Qt.Key_F12) return false
        if (ev.text === "?") return false
        if (k === Qt.Key_Escape) { if (!held) back(); return true }
        if (k === Qt.Key_Return || k === Qt.Key_Enter) { if (!held && !matched) match(); return true }
        if (k === Qt.Key_Space) { if (!held) space(); return true }
        if (k === Qt.Key_Tab || k === Qt.Key_Backtab) { if (inBooks && groups.length > 0) stand(matchAt, -1); else standBook(bookAt); return true }
        if (k === Qt.Key_Right) {
            if (inBooks) { if (groups.length > 0) stand(matchAt, -1) }
            else if (chipAt < (groups[matchAt] || {members: []}).members.length - 1) stand(matchAt, chipAt + 1)
        } else if (k === Qt.Key_Left) {
            if (!inBooks) { if (chipAt >= 0) stand(matchAt, chipAt - 1); else standBook(bookAt) }
        } else {
            const by = {[Qt.Key_Up]: -1, [Qt.Key_Down]: 1, [Qt.Key_PageUp]: -6, [Qt.Key_PageDown]: 6, [Qt.Key_Home]: -9999, [Qt.Key_End]: 9999}[k]
            if (by !== undefined && inBooks) standBook(bookAt + by)
            else if (by !== undefined && groups.length > 0) stand(Math.max(0, Math.min(matchAt + by, groups.length - 1)), -1)
        }
        return true
    }

    // ---- the copy of the matched chapters
    Instantiator {
        id: feed
        model: root.vm.groups
        delegate: QtObject {
            required property string name
            required property int place
            required property string kind
            required property string stateText
            required property var members
            required property bool checked
            required property bool canJoin
            required property int bookCount
            required property string kindText
            required property int kindCount
        }
        onObjectAdded: Qt.callLater(root.take)
        onObjectRemoved: Qt.callLater(root.take)
    }
    Connections {
        target: root.vm.groups
        function onDataChanged() { Qt.callLater(root.take) }
        function onModelReset() { Qt.callLater(root.take) }
    }
    Connections {
        target: root.vm
        function onFinished(text, folder) { if (root.here) resultBox.show(text, folder) }
    }
    function take() {
        const was = groups[matchAt], now = []
        for (let i = 0; i < feed.count; i++) {
            const o = feed.objectAt(i)
            if (o) now.push({name: o.name, place: o.place, kind: o.kind, stateText: o.stateText, members: o.members || [], ticked: o.checked,
                             canJoin: o.canJoin, bookCount: o.bookCount, kindText: o.kindText, kindCount: o.kindCount})
        }
        if (now.length > pool) pool = Math.ceil(now.length / 20) * 20
        groups = now
        // he stays on the same chapter: Save puts them in the subject's order
        if (fromTop && now.length > 0) { fromTop = false; matchAt = 0; chipAt = -1; put(0) }
        else if (was && (now[matchAt] || {}).name !== was.name && now.length > 0) {
            const at = now.findIndex((g) => g.name === was.name)
            matchAt = at >= 0 ? at : Math.min(matchAt, now.length - 1)
        }
        if (now.length === 0) { matchAt = 0; chipAt = -1; inBooks = true }
        else if (chipAt >= now[matchAt].members.length) chipAt = now[matchAt].members.length - 1
        column.forceLayout()
        put(flick.contentY)
        fill()
    }

    // ================================================================ small pieces
    component Words: Text {
        font.family: Press.font
        font.pixelSize: Press.small
        color: Press.ink2
        textFormat: Text.PlainText
        verticalAlignment: Text.AlignVCenter
    }
    component Tick: Rectangle {
        property bool on: false
        property int size: 18
        width: size
        height: size
        radius: 4
        color: on ? Press.accent : Press.raised
        border.color: on ? Press.accent : Press.ink3
        WorkIcon { visible: parent.on; anchors.centerIn: parent; name: "check"; size: parent.size - 4; stroke: 3; color: Press.accentInk }
    }
    // a press area with a tip: one tip shared by all of them, since a tip for each chip costs more than the chip
    component Area: MouseArea {
        property string tip: ""
        hoverEnabled: true
        ToolTip.visible: containsMouse && tip !== "" && !menu.visible
        ToolTip.delay: 600
        ToolTip.text: tip
    }

    Rectangle { anchors.fill: parent; color: Press.bg }
    MouseArea {
        objectName: "bycGround"
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        onWheel: (w) => w.accepted = true
        onPressed: root.settle()
        onClicked: (ev) => { if (ev.button === Qt.RightButton) root.wholeMenu(this, ev.x, ev.y) }
    }

    // ================================================================ the head
    Item {
        id: head
        width: parent.width
        height: 48
        WorkButton {
            id: backButton
            objectName: "bycBack"
            x: 12
            anchors.verticalCenter: parent.verticalCenter
            look: "quiet"
            iconName: "left"
            text: app.hasBook ? "Back to the book" : "Back"
            keys: "Esc"
            onClicked: { root.settle(); root.back() }
        }
        Words {
            id: title
            anchors { left: backButton.right; leftMargin: 12; verticalCenter: parent.verticalCenter }
            text: "By chapter"
            font.pixelSize: Press.title
            font.weight: Font.Bold
            color: Press.ink
        }
        Words {
            anchors { left: title.right; leftMargin: 12; right: parent.right; rightMargin: 16; baseline: title.baseline }
            elide: Text.ElideRight
            text: "One chapter from several books: chapter folders, or one PDF per chapter"
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Press.line }
    }

    // ================================================================ the split books
    Rectangle {
        id: left
        anchors { top: head.bottom; bottom: foot.top }
        width: 276
        color: Press.panel
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.AllButtons
            onPressed: root.settle()
            onClicked: (ev) => { if (ev.button === Qt.RightButton) root.wholeMenu(this, ev.x, ev.y) }
        }
        Words {
            id: leftTitle
            objectName: "bycBooksTitle"
            x: 14
            height: 46
            text: "Split books"
            font.pixelSize: Press.body
            font.weight: Font.Bold
            color: Press.ink
        }
        Words {
            objectName: "bycTicked"
            x: leftTitle.x + leftTitle.width
            height: 46
            text: root.vm.chosenCount > 0 ? " · " + root.vm.chosenCount + " ticked" : ""
        }
        WorkButton {
            objectName: "bycAddFolder"
            anchors { right: parent.right; rightMargin: 9 }
            y: 9
            compact: true
            text: "Add a folder"
            tip: "A split book folder that is not in History"
            enabled: !root.running
            onClicked: { root.settle(); root.ask("splitFolder") }
        }
        Words {
            objectName: "bycNoBooks"
            visible: root.vm.bookCount === 0 && !root.running
            x: 14
            y: 50
            width: parent.width - 28
            wrapMode: Text.WordWrap
            lineHeight: 1.2
            text: "Books you split are listed here. Split a few books of one class first, then tick them."
        }
        ListView {
            id: bookList
            objectName: "bycBooks"
            anchors { fill: parent; topMargin: 46; leftMargin: 6; rightMargin: 1 }
            clip: true
            model: root.vm.books
            cacheBuffer: 0
            boundsBehavior: Flickable.StopAtBounds
            opacity: root.grey ? 0.5 : 1
            bottomMargin: 6
            ScrollBar.vertical: Bar { flat: bookList }
            delegate: Item {
                id: book
                required property int index
                required property string title
                required property string group
                required property string detail
                required property string note
                required property bool warn
                required property var model
                readonly property bool ticked: model.checked
                readonly property bool usable: model.enabled
                readonly property bool front: root.inBooks && root.bookAt === index
                objectName: "bycBook_" + index
                width: bookList.width - 14
                height: what2.y + what2.height + (note !== "" ? noteText.height : 0) + 6
                Rectangle {
                    anchors { fill: parent; topMargin: 1; bottomMargin: 1 }
                    radius: Press.radius
                    color: bookMouse.containsMouse && book.usable && !root.running ? Press.hover : "transparent"
                    Rectangle { visible: book.front; width: 3; height: parent.height - 12; y: 6; radius: 1.5; color: Press.accent }
                }
                Tick { x: 11; y: 9; on: book.ticked; opacity: book.usable ? 1 : 0.4 }
                Words {
                    x: 38; y: 7
                    width: parent.width - 44
                    height: 20
                    elide: Text.ElideRight
                    text: book.title
                    font.pixelSize: Press.body
                    font.weight: Font.DemiBold
                    color: book.usable ? Press.ink : Press.ink3
                }
                Words {
                    id: what2
                    x: 38; y: 27
                    width: parent.width - 44
                    wrapMode: Text.WordWrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    text: (book.group !== "" ? book.group + " · " : "") + book.detail
                }
                Words {
                    id: noteText
                    visible: book.note !== ""
                    x: 38; y: what2.y + what2.height
                    width: parent.width - 44
                    wrapMode: Text.WordWrap
                    maximumLineCount: 3
                    elide: Text.ElideRight
                    text: book.note
                    color: book.warn ? Press.check : Press.ink2
                }
                Area {
                    id: bookMouse
                    anchors.fill: parent
                    tip: [book.title, book.group, book.detail, book.note].filter((t) => t !== "").join("\n")
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    cursorShape: book.usable && !root.running ? Qt.PointingHandCursor : Qt.ArrowCursor
                    onClicked: (ev) => {
                        root.settle()
                        root.standBook(book.index)
                        if (ev.button === Qt.RightButton) root.bookMenu(book.index, book.ticked, book.usable, bookMouse, ev.x, ev.y)
                        else root.vm.toggleBook(book.index)
                    }
                }
            }
        }
        Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Press.line }
    }
    component Bar: ScrollBar {
        id: scroll
        property Flickable flat: null
        width: 11
        padding: 3
        policy: flat && flat.contentHeight > flat.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
        background: null
        contentItem: Rectangle { implicitWidth: 5; radius: 2.5; color: Press.ink3 }
    }

    // ================================================================ what to gather, the subject, Match
    Item {
        id: tools
        anchors { left: left.right; right: parent.right; top: head.bottom }
        height: 52 + (hint.text !== "" ? hint.implicitHeight + 8 : 0)
        Row {
            x: 16
            y: 9
            height: 36
            spacing: 8
            Words { height: 36; text: "Gather" }
            WorkButton {
                id: gather
                objectName: "bycGather"
                anchors.verticalCenter: parent.verticalCenter
                text: root.kind === "" ? "Whole chapters" : root.kind
                iconName: "down"
                iconAfter: true
                on: menu.visible && menu.about === "gather"
                enabled: !root.running
                tip: "Whole chapters, or one kind of part: only the kinds the ticked books were exported with (Export chapters + parts) are listed"
                onClicked: { root.settle(); root.gatherMenu() }
            }
            Item { width: 8; height: 1 }
            Words { height: 36; text: "Subject" }
            WorkBox {
                id: subjectBox
                objectName: "bycSubject"
                anchors.verticalCenter: parent.verticalCenter
                width: 120
                height: 32
                saved: root.vm.subject
                enabled: !root.running
                placeholderText: "e.g. 11A"
                onSave: (about, text) => root.vm.setSubject(text)
                onDone: root.home()
                // after the box has kept its words: an empty box is told so by the line below, never filled and matched unseen
                Keys.onReturnPressed: (ev) => { if (!ev.isAutoRepeat && text.trim() !== "") root.match() }
                Keys.onEnterPressed: (ev) => { if (!ev.isAutoRepeat && text.trim() !== "") root.match() }
                HoverHandler { id: subjectHover }
                ToolTip.visible: subjectHover.hovered && !activeFocus && root.vm.subjectNote !== ""
                ToolTip.delay: 600
                ToolTip.text: root.vm.subjectNote
            }
            WorkButton {
                objectName: "bycMatch"
                anchors.verticalCenter: parent.verticalCenter
                height: 36
                look: root.matched ? "" : "main"
                text: root.vm.groupCount > 0 ? "Match again" : "Match the chapters"
                keys: root.matched ? "" : "Enter"
                enabled: root.canMatch
                onClicked: root.match()
            }
        }
        Words {
            id: hint
            objectName: "bycHint"
            readonly property bool warn: root.needSubject || root.vm.subjectNote !== "" || root.vm.stale
            x: 16
            y: 52
            width: parent.width - 32
            wrapMode: Text.WordWrap
            text: root.needSubject ? "Type a subject first (for example 11A): chapters are matched within one subject."
                  : root.vm.subjectNote !== "" ? root.vm.subjectNote
                  : root.vm.stale ? "The books or subject changed: press Match again."
                  : root.vm.status
            color: warn ? Press.check : Press.ink2
        }
    }

    // ================================================================ the matched chapters
    Column {
        objectName: "bycEmpty"
        visible: root.groups.length === 0
        anchors { horizontalCenter: tools.horizontalCenter; verticalCenter: flick.verticalCenter }
        width: Math.min(460, tools.width - 48)
        spacing: 8
        Words {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            text: "No chapters matched yet"
            font.pixelSize: Press.title
            font.weight: Font.Bold
            color: Press.ink
        }
        Words {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            lineHeight: 1.2
            font.pixelSize: Press.body
            text: "Tick split books of one class on the left and press Match the chapters. Matches that are clearly the same chapter come ticked; "
                  + "you check the rest once, and Split+ remembers them for that subject."
        }
    }
    Flickable {
        id: flick
        objectName: "bycMatches"
        anchors { left: left.right; right: parent.right; top: tools.bottom; bottom: foot.top; leftMargin: 16; rightMargin: 1 }
        clip: true
        contentHeight: column.height
        onContentYChanged: root.fill()
        onHeightChanged: root.fill()
        boundsBehavior: Flickable.StopAtBounds
        opacity: root.grey ? 0.5 : 1
        ScrollBar.vertical: Bar { flat: flick }
        Column {
            id: column
            width: flick.width - 15
            spacing: 6
            bottomPadding: 8
            Repeater {
                id: lines
                model: root.pool
                delegate: Rectangle {
                    id: line
                    required property int index
                    readonly property var g: root.groups[index] || ({name: "", place: 0, kind: "", stateText: "", members: [], ticked: false,
                                                                     canJoin: false, bookCount: 0, kindText: "", kindCount: 0})
                    readonly property bool front: !root.inBooks && root.matchAt === index
                    property bool made: false          // its chips: only once it comes near the view (see fill)
                    property int chips: 0
                    property alias flow: flow
                    onMadeChanged: chips = g.members.length
                    property alias nameBox: name
                    function chipItem(j) { return chipsOf.itemAt(j) }
                    onGChanged: if (made && g.members.length > chips) chips = g.members.length
                    objectName: "bycMatch_" + index
                    visible: index < root.groups.length
                    width: column.width
                    height: inside.y + inside.height + 9
                    radius: Press.radius
                    color: Press.raised
                    border.color: Press.line
                    Rectangle { visible: line.front; x: 1; y: 8; width: 3; height: parent.height - 16; radius: 1.5; color: Press.accent }
                    MouseArea {
                        id: lineMouse
                        anchors.fill: parent
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        onPressed: { root.settle(); root.stand(line.index, -1) }
                        onClicked: (ev) => { if (ev.button === Qt.RightButton) root.rowMenu(line.index, -1, lineMouse, ev.x, ev.y) }
                    }
                    Tick { x: 14; y: 14; on: line.g.ticked }
                    Area {
                        objectName: "bycTick_" + line.index
                        width: 40; height: 44
                        tip: "Tick to save this match"
                        enabled: !root.running
                        cursorShape: Qt.PointingHandCursor
                        onClicked: { root.settle(); root.stand(line.index, -1); root.vm.toggleGroup(line.index) }
                    }
                    Words {
                        x: 38; width: 24; y: 8; height: 30
                        horizontalAlignment: Text.AlignRight
                        text: line.g.place > 0 ? (line.g.place < 10 ? "0" : "") + line.g.place : ""
                    }
                    WorkBox {
                        id: name
                        objectName: "bycName_" + line.index
                        x: 64; y: 8
                        width: said.x - 8 - x
                        plain: true
                        about: String(line.index)
                        saved: line.g.name
                        enabled: !root.running
                        font.weight: Font.DemiBold
                        onSave: (about, text) => {
                            if (text.trim() === "") app.message("A chapter needs a name: “" + line.g.name + "” stays.")
                            else root.vm.renameGroup(parseInt(about), text)
                        }
                        onDone: root.home()
                        // a name too long for its place ends in "…" until he is in the box
                        readonly property bool cut: !activeFocus && contentWidth > width - 14
                        color: cut ? "transparent" : Press.ink
                        Words {
                            visible: name.cut
                            x: 7
                            width: parent.width - 14
                            height: parent.height
                            elide: Text.ElideRight
                            text: name.text
                            font.pixelSize: name.font.pixelSize
                            font.weight: name.font.weight
                            color: Press.ink
                        }
                        onActiveFocusChanged: if (activeFocus) root.stand(line.index, -1)
                        ToolTip.visible: hovered && !activeFocus
                        ToolTip.delay: 600
                        ToolTip.text: (cut ? line.g.name + "\n" : "") + "The chapter's name: its folder and file are named after it"
                    }
                    Row {
                        id: said
                        objectName: "bycState_" + line.index
                        x: oneButton.x - 8 - width; y: 8
                        width: 158
                        height: 30
                        spacing: 6
                        WorkSign { visible: line.g.kind === "check"; st: "check"; anchors.verticalCenter: parent.verticalCenter }
                        Words {
                            height: 30
                            text: line.g.stateText
                            font.weight: line.g.kind === "check" ? Font.DemiBold : Font.Normal
                            color: line.g.kind === "check" ? Press.check : Press.ink3
                        }
                    }
                    WorkButton {
                        id: oneButton
                        objectName: "bycOne_" + line.index
                        x: more.x - 2 - width; y: 9
                        width: 74
                        compact: true
                        text: "One PDF"
                        visible: line.g.canJoin
                        enabled: !root.running
                        tip: root.kind === "" ? "Join this chapter from all " + line.g.bookCount + " books into one PDF (each book a bookmark)"
                                              : "Join only the " + root.kind + " of this chapter into one PDF (each book a bookmark)"
                        onClicked: root.files("one", line.index)
                    }
                    WorkButton {
                        id: more
                        objectName: "bycMore_" + line.index
                        x: line.width - 8 - width; y: 9
                        compact: true
                        look: "quiet"
                        iconName: "more"
                        tip: "More for this chapter"
                        onClicked: { root.settle(); root.stand(line.index, -1); root.rowMenu(line.index, -1, more, 0, more.height + 4) }
                    }
                    Column {
                        id: inside
                        x: 70; y: 42
                        width: line.width - x - 12
                        spacing: 6
                        Words {
                            objectName: "bycKind_" + line.index
                            visible: line.g.kindText !== ""
                            text: line.g.kindText
                            font.weight: Font.DemiBold
                            color: line.g.kindCount < line.g.bookCount ? Press.check : Press.ink2
                        }
                        Flow {
                            id: flow
                            width: parent.width
                            height: line.made ? implicitHeight : 34 * Math.ceil(line.g.members.length / Math.max(1, Math.floor(width / 380))) - 6
                            spacing: 6
                            Repeater {
                                id: chipsOf
                                model: line.chips
                                delegate: Rectangle {
                                    id: chip
                                    required property int index
                                    readonly property var m: line.g.members[index] || ({label: "", full: "", reason: "", on: false, gap: ""})
                                    readonly property bool gap: m.gap !== "" && m.on
                                    readonly property bool front: line.front && root.chipAt === index
                                    readonly property int most: inside.width - 26 - 26 - why.width - 8
                                    objectName: "bycChip_" + line.index + "_" + index
                                    visible: index < line.g.members.length
                                    width: 26 + what.width + 8 + why.width + 26
                                    height: 28
                                    radius: Press.radius
                                    color: chipMouse.containsMouse && !root.running ? Press.hover : m.on ? Press.panel : "transparent"
                                    border.width: front ? 2 : 1
                                    border.color: front ? Press.accent : Press.line
                                    Tick { x: 7; y: 7; size: 14; on: chip.m.on }
                                    Words {
                                        id: what
                                        x: 26
                                        width: Math.min(Math.ceil(implicitWidth), Math.max(60, chip.most))
                                        height: 28
                                        elide: Text.ElideRight
                                        text: chip.m.label
                                        font.strikeout: !chip.m.on
                                        color: chip.m.on ? Press.ink : Press.ink3
                                    }
                                    Words {
                                        id: why
                                        x: what.x + what.width + 8
                                        width: Math.min(Math.ceil(implicitWidth), 190)
                                        height: 28
                                        elide: Text.ElideRight
                                        text: chip.gap ? chip.m.gap : chip.m.reason
                                        color: chip.gap ? Press.check : Press.ink3
                                    }
                                    Rectangle {
                                        objectName: "bycChipMore_" + line.index + "_" + chip.index
                                        x: parent.width - 26; y: 2
                                        width: 24; height: 24
                                        radius: 4
                                        color: chipMouse.overMore ? Press.accentSoft : "transparent"
                                        Words { anchors.centerIn: parent; anchors.verticalCenterOffset: -3; text: "…"; font.pixelSize: 16; font.weight: Font.Bold; color: Press.ink2 }
                                    }
                                    Area {
                                        id: chipMouse
                                        readonly property bool overMore: containsMouse && mouseX > width - 28
                                        anchors.fill: parent
                                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                                        cursorShape: root.running ? Qt.ArrowCursor : Qt.PointingHandCursor
                                        tip: overMore ? "Put this book’s chapter under another chapter"
                                                      : chip.m.full + (chip.m.reason !== "" ? "\n" + chip.m.reason : "")
                                        onPressed: { root.settle(); root.stand(line.index, chip.index) }
                                        onClicked: (ev) => {
                                            if (ev.button === Qt.RightButton) root.rowMenu(line.index, chip.index, chipMouse, ev.x, ev.y)
                                            else if (ev.x > width - 28) root.rowMenu(line.index, chip.index, chipMouse, width - 26, 30)
                                            else root.vm.toggleMember(line.index, chip.index)
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // ================================================================ the foot: the folder and the files
    Rectangle {
        id: foot
        objectName: "bycFoot"
        readonly property bool twoRows: where.implicitWidth + changeRoot.width + 40 + (buttons.visible ? buttons.width + 24 : 0) > width
        anchors.bottom: parent.bottom
        width: parent.width
        height: twoRows ? where.height + 24 + (buttons.visible ? 40 : 0) : 56
        color: Press.panel
        Rectangle { width: parent.width; height: 1; color: Press.line }
        MouseArea {
            id: footMouse
            anchors.fill: parent
            acceptedButtons: Qt.AllButtons
            onWheel: (w) => w.accepted = true
            onPressed: root.settle()
            onClicked: (ev) => { if (ev.button === Qt.RightButton) root.wholeMenu(footMouse, ev.x, ev.y) }
        }
        Item {
            anchors.fill: parent
            visible: !root.running
            Words {
                id: where
                objectName: "bycWhere"
                x: 16
                y: foot.twoRows ? 12 : Math.round((56 - height) / 2)
                width: Math.min(Math.ceil(implicitWidth), foot.width - 40 - changeRoot.width)
                wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                text: root.vm.root !== "" ? "Chapter folders go to: " + root.vm.root : "You choose where chapter folders go the first time."
            }
            WorkButton {
                id: changeRoot
                objectName: "bycRoot"
                x: where.x + where.width + 8
                y: where.y + Math.round((where.height - height) / 2)
                compact: true
                look: "quiet"
                text: root.vm.root !== "" ? "Change…" : "Choose…"
                tip: root.vm.root !== "" ? "Pick another folder for the chapter folders" : "Pick the folder for the chapter folders now"
                onClicked: { root.settle(); root.ask("chapterRoot") }
            }
            Row {
                id: buttons
                visible: root.vm.groupCount > 0
                anchors { right: parent.right; rightMargin: 16; bottom: parent.bottom; bottomMargin: 10 }
                height: 36
                spacing: 8
                component FootButton: WorkButton { height: 36; anchors.verticalCenter: parent.verticalCenter }
                FootButton {
                    objectName: "bycTickAll"
                    look: "quiet"
                    text: root.vm.tickedCount > 0 ? "Untick all" : "Tick all"
                    keys: "Ctrl+A"
                    onClicked: root.tickAll()
                }
                FootButton {
                    objectName: "bycSave"
                    text: "Save ticked (" + root.vm.tickedCount + ")"
                    keys: "Ctrl+S"
                    tip: "Remembers the ticked matches for this subject"
                    onClicked: root.save()
                }
                FootButton {
                    objectName: "bycJoinAll"
                    text: "One PDF per chapter"
                    tip: "Joins each saved chapter from its books into one PDF (each book a bookmark)"
                    onClicked: root.files("all")
                }
                FootButton {
                    objectName: "bycCopy"
                    look: root.matched ? "main" : ""
                    text: "Copy to chapter folders"
                    tip: root.kind === "" ? "Copies each saved chapter into <folder>\\<subject>\\<chapter>\\. Nothing there is replaced."
                                          : "Copies only the " + root.kind + " files of each saved chapter into <folder>\\<subject>\\<chapter>\\" + root.kind + "\\."
                    onClicked: root.files("copy")
                }
            }
        }
        Item {
            anchors.fill: parent
            visible: root.running
            Words {
                id: jobText
                objectName: "bycJob"
                x: 16
                width: Math.min(implicitWidth, parent.width * 0.55)
                height: parent.height
                elide: Text.ElideMiddle
                text: root.vm.text
                color: Press.ink
            }
            Rectangle {
                visible: root.vm.progress > 0
                anchors { left: jobText.right; leftMargin: 16; right: stop.visible ? stop.left : parent.right; rightMargin: 16; verticalCenter: parent.verticalCenter }
                height: 8
                radius: 4
                color: Press.sunk
                Rectangle { objectName: "bycProgress"; width: Math.round(parent.width * Math.max(0, Math.min(1, root.vm.progress))); height: 8; radius: 4; color: Press.accent }
            }
            WorkButton {
                id: stop
                objectName: "bycStop"
                visible: root.vm.job === "copying" || root.vm.job === "joining"
                anchors { right: parent.right; rightMargin: 16; verticalCenter: parent.verticalCenter }
                height: 36
                text: "Stop"
                onClicked: if (root.once()) root.vm.cancel()
            }
        }
    }

    // ================================================================ the menus
    WorkMenu {
        id: menu
        objectName: "bycMenu"
        property string about: ""
        property var then: null
        function open_(what, entries, item, x, y, does) { about = what; then = does; show(entries, item, x, y) }
        onPicked: (id) => { if (then) then(id) }
    }
    function bookMenu(i, ticked, usable, item, x, y) {
        menu.open_("book", [{id: "tick", text: ticked ? "Untick" : "Tick", keys: "Space", on: usable && !running},
                            {id: ""}, {id: "whole", text: "For the whole list…"}], item, x, y,
                   (id) => { if (id === "tick") vm.toggleBook(i); else wholeMenu(item, x, y) })
    }
    // gi: the chapter; mj: one book's chip under it, or -1
    function rowMenu(gi, mj, item, x, y) {
        const g = groups[gi], m = mj >= 0 && g ? g.members[mj] : null
        if (!g) return
        const l = [{id: "rename", text: "Rename this chapter", keys: "F2", on: !running},
                   {id: "tick", text: g.ticked ? "Untick: do not save this match" : "Tick: save this match", keys: m ? "" : "Space", on: !running}]
        if (g.canJoin) l.push({id: "one", text: kind === "" ? "One PDF of this chapter" : "One PDF of this chapter’s " + kind, on: !running})
        if (m) l.push({id: ""}, {id: "member", text: m.on ? "Untick: not this chapter" : "Tick: this chapter after all", keys: "Space", on: !running},
                      {id: "move", text: "Move to another chapter…", on: !running})
        l.push({id: ""}, {id: "whole", text: "For the whole list…"})
        menu.open_("row", l, item, x, y, (id) => {
            if (id === "rename") { matchAt = gi; rename() }
            else if (id === "tick") vm.toggleGroup(gi)
            else if (id === "one") files("one", gi)
            else if (id === "member") vm.toggleMember(gi, mj)
            else if (id === "move") moveMenu(gi, mj, item, x, y)
            else wholeMenu(item, x, y)
        })
    }
    function moveMenu(gi, mj, item, x, y) {
        const l = [{id: "own", text: "A chapter of its own"}, {id: ""}]
        groups.forEach((g, i) => { if (i !== gi) l.push({id: "to:" + i, text: g.name}) })
        if (l.length === 2) l.pop()
        menu.open_("move", l, item, x, y, (id) => vm.moveMember(gi, mj, id === "own" ? -1 : parseInt(id.slice(3))))
    }
    function gatherMenu() {
        menu.open_("gather", vm.gatherChoices.map((t, i) => ({id: "g" + i, text: t, keys: i === vm.gatherIndex ? "now" : ""})),
                   gather, 0, gather.height + 4, (id) => vm.setGather(parseInt(id.slice(1))))
    }
    // the buttons of the head and the foot, for the keyboard and for a right-press beside the rows
    function wholeMenu(item, x, y) {
        const some = groups.length > 0 && !running
        const l = [{id: "match", text: vm.groupCount > 0 ? "Match again" : "Match the chapters", on: canMatch},
                   {id: "gather", text: "Gather whole chapters or one kind…", on: !running},
                   {id: "folder", text: "Add a split book’s folder…", on: !running},
                   {id: "read", text: "Read the split books again", keys: "F5", on: !running}, {id: ""}]
        if (groups.length > 0) l.push({id: "all", text: vm.tickedCount > 0 ? "Untick all" : "Tick all", keys: "Ctrl+A", on: some},
                                      {id: "save", text: "Save ticked (" + vm.tickedCount + ")", keys: "Ctrl+S", on: some},
                                      {id: "copy", text: "Copy to chapter folders", on: some}, {id: "join", text: "One PDF per chapter", on: some}, {id: ""})
        l.push({id: "root", text: vm.root !== "" ? "Change where chapter folders go…" : "Choose where chapter folders go…", on: !running})
        menu.open_("whole", l, item, x, y, (id) => {
            if (id === "match") match()
            else if (id === "gather") gatherMenu()
            else if (id === "folder") ask("splitFolder")
            else if (id === "read") vm.refresh()
            else if (id === "all") tickAll()
            else if (id === "save") save()
            else if (id === "copy") files("copy")
            else if (id === "join") files("all")
            else ask("chapterRoot")
        })
    }
    function menuHere() {
        settle()
        const r = inBooks ? bookList.itemAtIndex(bookAt) : lines.itemAt(matchAt)
        if (!r || (!inBooks && matchAt >= groups.length)) wholeMenu(left, 40, 60)
        else if (inBooks) bookMenu(bookAt, r.ticked, r.usable, r, 40, 30)
        else if (chipAt >= 0) rowMenu(matchAt, chipAt, r.chipItem(chipAt), 0, 32)
        else rowMenu(matchAt, -1, r, 64, 42)
    }

    // ================================================================ the boxes
    WorkAsk {
        id: againBox
        objectName: "bycAgain"
        readonly property int n: visible || opened ? root.changedCount() : 0
        heading: "Match again and lose your changes?"
        text: (n === 1 ? "1 chapter you changed is not saved." : n + " chapters you changed are not saved.")
              + " Matching again starts from the books’ own titles and what you saved before."
              + (root.vm.stale ? " To save first, put the ticked books and the subject back as they were."
                               : " To save first, tick them and press Save ticked.")
        main: "Keep my changes"
        second: "Match again"
        onSecondPressed: root.matchNow()
    }
    // comes over whatever is in front: the files may be ready while he works on a book
    WorkAsk {
        id: resultBox
        objectName: "bycResult"
        property string folder: ""
        property string notes: ""
        function show(said, where) {
            const cut = said.indexOf("\n\n")
            text = cut < 0 ? said : said.slice(0, cut)
            notes = cut < 0 ? "" : said.slice(cut + 2)
            folder = where
            notesFlick.contentY = 0
            open()
        }
        heading: "By chapter"
        main: "Close"
        second: folder !== "" ? "Open the folder" : ""
        onSecondPressed: root.vm.openFolder(folder)
        Flickable {
            id: notesFlick
            objectName: "bycNotes"
            visible: resultBox.notes !== ""
            width: parent.width
            height: resultBox.notes === "" ? 0 : Math.min(notesText.implicitHeight, 300)
            contentHeight: notesText.implicitHeight
            clip: true
            focus: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: Bar { flat: notesFlick }
            function by(d) { contentY = Math.max(0, Math.min(contentY + d, contentHeight - height)) }
            Keys.onPressed: (ev) => {
                const d = {[Qt.Key_Up]: -40, [Qt.Key_Down]: 40, [Qt.Key_PageUp]: -240, [Qt.Key_PageDown]: 240, [Qt.Key_Home]: -1e6, [Qt.Key_End]: 1e6}[ev.key]
                if (d !== undefined) { by(d); ev.accepted = true }
            }
            Words {
                id: notesText
                width: parent.width - 16
                wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                lineHeight: 1.2
                font.pixelSize: Press.body
                text: resultBox.notes
            }
        }
    }
}
