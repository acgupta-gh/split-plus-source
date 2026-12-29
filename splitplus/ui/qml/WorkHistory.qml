import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The place "History" of the new screens: every book split on this PC, under the bar. All it knows and
// does is app.history (libraryvm.py), as in the old screens; here are only the row in front, the menus
// and the question before a split is taken off the list.
// A split's number in app.history moves when another book finishes meanwhile, so whatever waits for him
// (a menu, the question) holds the split by what it is, and looks its number up again when he answers.
Rectangle {
    id: root
    objectName: "workHistory"
    color: Press.bg
    focus: true

    signal back()
    signal ask(string what)                  // another place, for WorkView.act: "allPages", "allParts", "badPages", "table", "keys"
    signal splitChapterFile(var folder)      // the picker of a chapter file, starting in this folder
    property bool keysOn: true
    readonly property bool busy: menu.visible || takeOff.visible

    readonly property var vm: app.history
    readonly property var model: vm.model
    readonly property bool filtered: vm.filterText.trim() !== ""
    readonly property int wide: Math.min(980, width - 32)

    property int front: -1                   // the row in front: its split's number in app.history ...
    property int frontAt: -1                 // ... and its place in the list
    property int line: -1                    // the found chapter or part in front in that row, -1 = the row itself
    property var held: null                  // what the row in front is
    property bool chosen: false              // he put it in front himself; else it is simply the first
    property string shownFor: ""             // the search and the sort the list was last seen with

    // ---- the rows (roles: libraryvm.History._KEYS, in that order)
    readonly property int firstRole: 257
    function get(at, role) { return model.data(model.index(at, 0), firstRole + role) }
    function rowCount() { return model.rowCount() }
    function what(at) { return [get(at, 1), get(at, 4), get(at, 5), get(at, 6)].join("\n") }   // name, date, files, folder
    function hold(at) { return {rec: get(at, 0), of: vm.count, what: what(at), title: get(at, 2)} }
    // Where a held split stands now: {at, rec}, or null when it has gone or cannot be told from another.
    // New splits come in front of the others, so counted from the end its number stays the same.
    function find(h) {
        if (!h) return null
        const n = rowCount(), rec = h.rec + vm.count - h.of
        for (let i = 0; i < n; i++)
            if (get(i, 0) === rec && what(i) === h.what) return {at: i, rec: rec}
        let got = null
        for (let i = 0; i < n; i++)
            if (what(i) === h.what) {
                if (got !== null) return null
                got = {at: i, rec: get(i, 0)}
            }
        return got
    }
    function linesAt(at) { return at >= 0 && at < rowCount() ? get(at, 8) || [] : [] }

    // ---- the row in front
    function put(at) {
        const n = rowCount()
        at = n === 0 ? -1 : Math.max(0, Math.min(at, n - 1))
        const now = at < 0 ? null : hold(at)
        if (!now || !held || now.what !== held.what || line >= linesAt(at).length) line = -1
        held = now
        frontAt = at
        front = now ? now.rec : -1
    }
    function choose(at) { chosen = true; line = -1; put(at) }
    function chooseRec(rec) {
        for (let i = 0; i < rowCount(); i++)
            if (get(i, 0) === rec) { choose(i); return }
    }
    // Before the list is made anew (a book finished meanwhile, or one was taken off): the topmost row he
    // sees and how far down it stands, so that the list does not move under his eyes.
    property var stood: null
    property int lastCount: 0                // app.history counts the new list already when the old one goes
    Connections {
        target: root.model
        function onModelAboutToBeReset() {
            const at = list.atYBeginning ? -1 : list.indexAt(5, list.contentY + 12), it = at < 0 ? null : list.itemAtIndex(at)
            root.stood = it ? {row: Object.assign(root.hold(at), {of: root.lastCount}), at: at, y: it.y - list.contentY} : null
        }
    }
    Connections {
        target: root.vm
        function onChanged() { root.take() }
    }
    function take() {
        const now = vm.filterText + "\n" + vm.sortByName, fresh = now !== shownFor
        shownFor = now
        if (fresh) { chosen = false; line = -1 }
        const got = chosen ? find(held) : null
        put(got ? got.at : chosen ? frontAt : 0)
        lastCount = vm.count
        if (fresh) list.positionViewAtBeginning()
        else if (stood !== null && frontAt >= 0) {
            const top = find(stood.row)
            list.forceLayout()
            list.positionViewAtIndex(top ? top.at : Math.min(stood.at, rowCount() - 1), ListView.Beginning)
            list.contentY -= stood.y
            list.returnToBounds()
        }
        stood = null
    }
    function opened() {                      // each time the place comes: the first is in front
        chosen = false
        line = -1
        shownFor = ""
        take()
    }
    Component.onCompleted: opened()
    onVisibleChanged: if (visible) opened()

    // ---- what a press, a key or an entry does
    function openAgain(rec) { settle(); if (vm.openBook(rec)) back() }       // false: app.history says why
    function doLine(at, i) {
        const x = linesAt(at)[i]
        if (x) vm.showFile(x.file)           // one that has gone: app.history says so
    }
    property var asked: null                 // what the menu or the question is about
    property string askedFile: ""
    function rowMenu(at, item, x, y) {
        settle()
        choose(at)
        asked = hold(at)
        const p = item.mapToItem(root, x, y)           // on the screen itself: the row may be made anew meanwhile
        menu.show([{id: "open", text: "Open again", keys: "Enter"}, {id: "folder", text: "Open the folder"},
                   {id: "cut", text: "Cut a chapter file of it…"}, {id: ""},
                   {id: "off", text: "Take it off the history…"}], root, p.x, p.y)
    }
    function lineMenu(at, i, item, x, y) {
        settle()
        choose(at)
        line = i
        const one = linesAt(at)[i]
        if (!one) return
        askedFile = one.file
        const p = item.mapToItem(root, x, y)
        menu.show([{id: "file", text: "Open the file", on: one.there},
                   {id: "show", text: "Show in folder", keys: "Enter", on: one.there}], root, p.x, p.y)
    }
    function menuDo(id) {
        if (id === "file") { vm.openFile(askedFile); return }
        if (id === "show") { vm.showFile(askedFile); return }
        const got = find(asked)
        if (got === null) { app.message("The list has changed. Choose the book again."); return }
        if (id === "open") openAgain(got.rec)
        else if (id === "folder") vm.openFolder(got.rec)
        else if (id === "cut") splitChapterFile(vm.folderUrl(got.rec))
        else if (id === "off") takeOff.open()
    }

    // ---- the keys, asked first by WorkView: true = done here, false = the key is for the whole app
    function settle() { if (search.activeFocus) root.forceActiveFocus() }
    function keys(ev, inBox) {
        return handle(ev, !!(ev.modifiers & Qt.ControlModifier), !!(ev.modifiers & Qt.ShiftModifier),
                      !!(ev.modifiers & Qt.AltModifier))
    }
    function handle(ev, ctrl, shift, alt) {
        const k = ev.key, typing = search.activeFocus
        if (alt) return false
        if (ctrl) {
            if (k === Qt.Key_F) { search.edit(); return true }
            if (k === Qt.Key_4 || k === Qt.Key_1) { if (!ev.isAutoRepeat) { settle(); back() } return true }
            // these change the book or go to it: back to it first, so nothing changes unseen
            if ([Qt.Key_Z, Qt.Key_Y, Qt.Key_E, Qt.Key_W, Qt.Key_T, Qt.Key_3].indexOf(k) >= 0) { settle(); back(); return false }
            // the working screen's own Ctrl keys (turn, join, the chapter before) would change the book unseen
            return [Qt.Key_R, Qt.Key_U, Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right, Qt.Key_Return, Qt.Key_Enter].indexOf(k) >= 0
                   || (!shift && (k === Qt.Key_J || k === Qt.Key_P))
        }
        if (k === Qt.Key_F2 || k === Qt.Key_F5 || k === Qt.Key_F8 || k === Qt.Key_F9) { settle(); back(); return false }
        if (k === Qt.Key_Menu || (k === Qt.Key_F10 && shift)) { menuHere(); return true }
        if (k === Qt.Key_Down || k === Qt.Key_Up) {
            if (typing) { if (k === Qt.Key_Down) settle(); return true }       // from the box to the first found
            walk(k === Qt.Key_Down ? 1 : -1)
            return true
        }
        if (typing || (k >= Qt.Key_F1 && k <= Qt.Key_F12)) return false
        if (k === Qt.Key_Return || k === Qt.Key_Enter) {
            if (ev.isAutoRepeat || front < 0) return true
            if (line >= 0) doLine(frontAt, line); else openAgain(front)
            return true
        }
        if (k === Qt.Key_Escape) {
            if (ev.isAutoRepeat) return true
            if (vm.filterText !== "") vm.setFilter(""); else back()
            return true
        }
        const page = Math.max(1, Math.floor(list.height / 90))
        if (k === Qt.Key_PageDown || k === Qt.Key_PageUp) far(frontAt + (k === Qt.Key_PageDown ? page : -page))
        else if (k === Qt.Key_Home) far(0)
        else if (k === Qt.Key_End) far(rowCount() - 1)
        else if (k === Qt.Key_Right) { if (line < 0 && linesAt(frontAt).length > 0) { chosen = true; line = 0 } }
        else if (k === Qt.Key_Left) line = -1
        else if (!ev.isAutoRepeat) {         // the bar's own places, as its buttons say; every other letter is dead here
            const place = {[Qt.Key_G]: "allPages", [Qt.Key_W]: "allParts", [Qt.Key_B]: "badPages", [Qt.Key_Tab]: "table"}[k]
            if (place !== undefined || ev.text === "?") ask(place || "keys")
        }
        return true
    }
    function far(at) { choose(at); list.positionViewAtIndex(frontAt, ListView.Contain) }
    function walk(by) {
        if (frontAt < 0) return
        const n = linesAt(frontAt).length
        if (line >= 0 && line + by < n) { line += by; return }        // up from the first line: the row itself
        far(frontAt + by)
    }
    function menuHere() {
        const row = frontAt < 0 ? null : (list.positionViewAtIndex(frontAt, ListView.Contain), list.itemAtIndex(frontAt))
        if (row) row.menuHere()
    }

    // a press beside everything: what is typed is kept; nothing underneath hears it
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onPressed: root.settle(); onWheel: (w) => w.accepted = true }

    // ---- what is cut short, whole
    component Tip: ToolTip {
        id: tip
        delay: 600
        padding: 8
        contentItem: Text {
            width: Math.min(implicitWidth, 520)
            text: tip.text
            textFormat: Text.PlainText
            wrapMode: Text.WrapAtWordBoundaryOrAnywhere
            font.family: Press.font
            font.pixelSize: Press.small
            color: Press.ink
        }
        width: Math.min(536, all.implicitWidth + 17)
        background: Rectangle { radius: Press.radius; color: Press.raised; border.color: Press.line }
        Text { id: all; visible: false; text: tip.text; textFormat: Text.PlainText; font.family: Press.font; font.pixelSize: Press.small }
    }
    component Words: Text {
        textFormat: Text.PlainText
        elide: Text.ElideRight
        font.family: Press.font
        font.pixelSize: Press.small
        color: Press.ink2
    }

    // ---- the head
    Rectangle {
        id: head
        width: parent.width
        height: 48
        color: Press.panel
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Press.line }
        RowLayout {
            anchors { fill: parent; leftMargin: 8; rightMargin: 16; bottomMargin: 1 }
            spacing: 6
            WorkButton {
                objectName: "workHistoryBack"
                look: "quiet"
                iconName: "left"
                text: app.hasBook ? "Back to the book" : "Back"
                keys: "Esc"
                onClicked: { root.settle(); root.back() }
            }
            Text {
                Layout.leftMargin: 4
                text: "History"
                font.family: Press.font
                font.pixelSize: Press.title
                font.weight: Font.Bold
                color: Press.ink
            }
            Words {
                id: said
                objectName: "workHistorySaid"
                Layout.fillWidth: true
                Layout.leftMargin: 6
                Layout.minimumWidth: 40
                readonly property string splits: root.vm.count === 1 ? " split" : " splits"
                text: root.vm.count === 0 ? "Books split on this PC"
                      : root.filtered ? root.vm.shownCount + " of " + root.vm.count + splits
                      : root.vm.count + splits + " on this PC, " + (root.vm.sortByName ? "by name" : "newest first")
                HoverHandler { id: saidHover }
                Tip { visible: saidHover.hovered && said.truncated; text: said.text }
            }
            WorkBox {
                id: search
                objectName: "workHistorySearch"
                visible: root.vm.count > 0
                Layout.preferredWidth: 340
                Layout.minimumWidth: 200
                Layout.fillWidth: true
                Layout.maximumWidth: 340
                leftPadding: 32
                rightPadding: 34
                placeholderText: "Find a book, chapter, part, class or folder"
                about: "search"
                saved: root.vm.filterText
                onTextEdited: {
                    const at = cursorPosition          // back at the words he began with, the box starts at its first letter
                    root.vm.setFilter(text)
                    cursorPosition = at
                }
                Keys.onEscapePressed: root.vm.setFilter("")      // and the box gives the keys back
                onDone: root.forceActiveFocus()
                HoverHandler { id: searchHover }
                Tip { visible: searchHover.hovered && !search.activeFocus; text: "Find a book, chapter, part, class or folder (Ctrl+F)" }
                WorkIcon { x: 9; anchors.verticalCenter: parent.verticalCenter; name: "search"; size: 16; color: Press.ink3 }
                WorkButton {
                    objectName: "workHistoryClear"
                    visible: search.text !== ""
                    anchors { right: parent.right; rightMargin: 1; verticalCenter: parent.verticalCenter }
                    compact: true
                    look: "quiet"
                    iconName: "x"
                    tip: "Clear the search"
                    onClicked: { search.text = ""; root.vm.setFilter("") }      // he can type on at once
                }
            }
            WorkButton {
                objectName: "workHistoryNewest"
                visible: root.vm.count > 0
                Layout.leftMargin: 6
                look: "quiet"
                text: "Newest first"
                on: !root.vm.sortByName
                onClicked: { root.settle(); root.vm.setSortByName(false) }
            }
            WorkButton {
                objectName: "workHistoryByName"
                visible: root.vm.count > 0
                look: "quiet"
                text: "By name"
                on: root.vm.sortByName
                onClicked: { root.settle(); root.vm.setSortByName(true) }
            }
        }
    }

    // ---- while he searches: what the search could not look at. Never taken for "no match"
    Words {
        id: inside
        objectName: "workHistoryInside"
        visible: root.filtered && list.visible
        anchors { top: head.bottom; topMargin: 8; horizontalCenter: parent.horizontalCenter }
        width: root.wide - 24
        height: 20
        text: root.vm.insideText
        HoverHandler { id: insideHover }
        Tip { visible: insideHover.hovered && root.vm.insideWhy !== ""; text: root.vm.insideWhy }
    }

    // ---- the splits
    ListView {
        id: list
        objectName: "workHistoryList"
        visible: root.vm.shownCount > 0
        anchors { top: inside.visible ? inside.bottom : head.bottom; bottom: parent.bottom; left: parent.left; right: parent.right }
        clip: true
        model: root.model
        boundsBehavior: Flickable.StopAtBounds
        currentIndex: -1
        header: Item { width: 1; height: inside.visible ? 4 : 10 }
        footer: Item { width: 1; height: 6 }
        ScrollBar.vertical: ScrollBar {
            width: 11
            padding: 3
            policy: list.contentHeight > list.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
            background: null
            contentItem: Rectangle { implicitWidth: 5; radius: 2.5; color: Press.ink3 }
        }
        delegate: Item {
            id: row
            objectName: "workHistoryRow"
            required property int index      // the split's number in app.history, not the row's place
            required property string name
            required property string title
            required property string group
            required property string dateText
            required property string filesText
            required property string folder
            required property bool exists
            required property var lines      // its chapters and parts the search found
            required property int more       // ... and how many of them are not shown
            readonly property bool inFront: index === root.front
            readonly property bool enters: inFront && root.line < 0      // Enter opens this book again
            readonly property int textWidth: buttons.x - 24 - 16
            width: list.width
            height: card.height + 8
            function place() {               // where it stands now: `index` above hides Qt's own
                for (let i = 0; i < root.rowCount(); i++) if (root.get(i, 0) === index) return i
                return -1
            }
            function menuHere() {
                const at = root.line >= 0 ? found.itemAt(root.line) : null
                if (at) root.lineMenu(root.frontAt, root.line, at, 40, at.height)
                else root.rowMenu(root.frontAt, more_, 0, more_.height + 4)
            }

            Rectangle {
                id: card
                anchors.horizontalCenter: parent.horizontalCenter
                width: root.wide
                height: 82 + (inner.visible ? inner.height + 8 : 0)
                radius: Press.radius
                color: Press.raised
                border.color: row.inFront ? Press.accent : mouse.containsMouse ? Press.ink3 : Press.line
                Rectangle {
                    visible: row.inFront
                    x: 0; y: 5
                    width: 3; height: parent.height - 10
                    radius: 1.5
                    color: Press.accent
                }
                MouseArea {
                    id: mouse
                    objectName: "workHistoryPress"
                    anchors.fill: parent
                    hoverEnabled: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    Accessible.role: Accessible.ListItem
                    Accessible.name: [row.title, row.name, row.group, row.dateText, row.filesText].join(", ")
                    Accessible.onPressAction: root.chooseRec(row.index)
                    onPressed: { root.settle(); root.chooseRec(row.index) }
                    onClicked: (e) => { if (e.button === Qt.RightButton) root.rowMenu(row.place(), mouse, e.x, e.y) }
                    onDoubleClicked: (e) => { if (e.button === Qt.LeftButton) root.openAgain(row.index) }
                }
                Item {                       // the words; the tip says whole what is cut short, and always the folder
                    x: 14
                    y: 12
                    width: row.textWidth
                    height: 58
                    HoverHandler { id: wordsHover }
                    Tip {
                        visible: wordsHover.hovered && (titleText.truncated || nameText.truncated || folderText.truncated || !row.exists)
                        text: row.title + "\n" + row.name + (row.folder === "" ? "" : "\n" + row.folder)
                              + (row.exists ? "" : "\nThis folder is no longer there.")
                    }
                    Words {
                        id: titleText
                        objectName: "workHistoryTitle"
                        width: parent.width
                        text: row.title
                        font.pixelSize: Press.body
                        font.weight: Font.DemiBold
                        color: Press.ink
                    }
                    Words { id: nameText; objectName: "workHistoryName"; y: 20; width: parent.width; text: row.name }
                    Row {
                        y: 40
                        spacing: 8
                        Words {
                            id: facts
                            objectName: "workHistoryFacts"
                            text: (row.group !== "Other books" ? row.group + "  ·  " : "") + row.dateText + "  ·  " + row.filesText
                            color: Press.ink
                        }
                        Words {
                            id: folderText
                            objectName: "workHistoryFolder"
                            width: Math.min(implicitWidth, row.textWidth - facts.width - 8)
                            text: row.folder
                            elide: Text.ElideMiddle
                            color: Press.ink3
                        }
                    }
                }
                Row {
                    id: buttons
                    anchors { right: parent.right; rightMargin: 12 }
                    y: 25
                    spacing: 6
                    Item {                   // the same room whether its key is shown or not
                        width: 148
                        height: 32
                        WorkButton {
                            objectName: "workHistoryOpen"
                            anchors.right: parent.right
                            height: 32
                            look: row.enters ? "main" : ""
                            text: "Open again"
                            keys: row.enters ? "Enter" : ""
                            tip: "Open this book in Split+ again"
                            onClicked: { root.chooseRec(row.index); root.openAgain(row.index) }
                        }
                    }
                    WorkButton {
                        objectName: "workHistoryOpenFolder"
                        width: 134
                        text: row.exists ? "Open the folder" : "Folder gone"
                        enabled: row.exists
                        onClicked: { root.settle(); root.chooseRec(row.index); root.vm.openFolder(row.index) }
                    }
                    WorkButton {
                        id: more_
                        objectName: "workHistoryMore"
                        look: "quiet"
                        iconName: "more"
                        tip: "More for this book"
                        onClicked: root.rowMenu(row.place(), more_, 0, more_.height + 4)
                    }
                }
                Column {                     // the chapters and parts inside it that the search found
                    id: inner
                    visible: row.lines.length > 0
                    x: 14
                    y: 78
                    width: parent.width - 26
                    Repeater {
                        id: found
                        model: row.lines
                        Rectangle {
                            id: one
                            objectName: "workHistoryLine"
                            required property var modelData
                            required property int index
                            readonly property bool there: modelData.there
                            readonly property bool inFront: row.inFront && root.line === index
                            readonly property string pages: modelData.pages.replace(/^pp\. /, "pages ").replace(/^p\. /, "page ")
                            width: inner.width
                            height: 28
                            radius: 4
                            color: inFront ? Press.accentSoft : there && lineMouse.containsMouse ? Press.hover : "transparent"
                            MouseArea {      // a line that has gone takes its press too: it must not open the book
                                id: lineMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                acceptedButtons: Qt.LeftButton | Qt.RightButton
                                cursorShape: one.there ? Qt.PointingHandCursor : Qt.ArrowCursor
                                Accessible.role: Accessible.Button
                                Accessible.name: [one.modelData.chapter, one.modelData.name, one.pages,
                                                  one.there ? "" : "not there any more"].filter(t => t !== "").join(", ")
                                Accessible.onPressAction: clicked(null)
                                onClicked: (e) => {
                                    root.settle()
                                    if (e && e.button === Qt.RightButton) { root.lineMenu(row.place(), one.index, one, e.x, e.y); return }
                                    root.chooseRec(row.index)
                                    root.line = one.index
                                    if (one.there) root.vm.showFile(one.modelData.file)
                                }
                                onDoubleClicked: {}          // else Explorer would open twice
                            }
                            RowLayout {
                                anchors { fill: parent; leftMargin: 8; rightMargin: 10 }
                                spacing: 7
                                WorkIcon { name: "page"; size: 15; color: one.there ? Press.ink2 : Press.ink3 }
                                Words {
                                    id: chapterText
                                    visible: text !== ""
                                    Layout.fillWidth: true
                                    Layout.maximumWidth: Math.min(implicitWidth + 1, one.width * 0.42)
                                    text: one.modelData.chapter
                                    color: one.there ? Press.ink2 : Press.ink3
                                }
                                Words { visible: chapterText.visible; text: "·"; color: Press.ink3 }
                                Words {
                                    id: lineName
                                    objectName: "workHistoryLineName"
                                    Layout.fillWidth: true
                                    Layout.maximumWidth: implicitWidth + 1
                                    text: one.modelData.name
                                    font.weight: Font.Medium
                                    color: one.there ? Press.ink : Press.ink3
                                }
                                Words { visible: one.pages !== ""; text: "·"; color: Press.ink3 }
                                Words { visible: one.pages !== ""; text: one.pages; color: one.there ? Press.ink2 : Press.ink3 }
                                Item { Layout.fillWidth: true; Layout.preferredWidth: 0 }
                                Words { objectName: "workHistoryLineDoes"; visible: one.inFront && one.there; text: "Show in folder  Enter" }
                                Words { objectName: "workHistoryGone"; visible: !one.there; text: "not there any more"; color: Press.ink3 }
                            }
                            Tip {
                                visible: lineMouse.containsMouse && (lineName.truncated || chapterText.truncated)
                                text: one.modelData.name + (one.modelData.chapter !== "" ? "\nin " + one.modelData.chapter : "")
                            }
                        }
                    }
                    Words {
                        objectName: "workHistoryLinesMore"
                        visible: row.more > 0
                        height: 24
                        leftPadding: 30
                        verticalAlignment: Text.AlignVCenter
                        text: "and " + row.more + " more"
                        MouseArea { width: inner.width; height: parent.height; onPressed: root.settle(); onDoubleClicked: {} }
                    }
                }
            }
        }
    }

    // ---- nothing to show, and why
    Column {
        id: none
        objectName: "workHistoryNone"
        readonly property bool never: root.vm.count === 0
        visible: root.vm.shownCount === 0
        anchors { horizontalCenter: parent.horizontalCenter; verticalCenter: parent.verticalCenter }
        width: Math.min(parent.width - 48, 480)
        spacing: 10
        WorkIcon { anchors.horizontalCenter: parent.horizontalCenter; name: none.never ? "history" : "search"; size: 34; color: Press.ink3 }
        Text {
            objectName: "workHistoryNoneTitle"
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WrapAtWordBoundaryOrAnywhere
            maximumLineCount: 4
            elide: Text.ElideRight
            textFormat: Text.PlainText
            text: none.never ? "No books split yet" : root.vm.looking ? "Looking inside the books…"
                  : "No splits match “" + root.vm.filterText.trim() + "”"
            font.family: Press.font
            font.pixelSize: Press.title
            font.weight: Font.Bold
            color: Press.ink
        }
        Text {
            objectName: "workHistoryNoneText"
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            text: none.never ? "Each book you export is listed here, so the same book added again is recognised."
                  : root.vm.looking ? "Their chapters and parts are being read."
                  : "Try fewer words, or part of the book's, chapter's or part's name."
            font.family: Press.font
            font.pixelSize: Press.body
            color: Press.ink2
        }
        Words {                              // "no match" is not the whole truth when a book could not be read
            objectName: "workHistoryNoneInside"
            visible: !none.never && !root.vm.looking && text !== ""
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            text: root.vm.insideText
            HoverHandler { id: noneHover }
            Tip { visible: noneHover.hovered && root.vm.insideWhy !== ""; text: root.vm.insideWhy }
        }
        WorkButton {
            objectName: "workHistoryNoneClear"
            visible: !none.never
            anchors.horizontalCenter: parent.horizontalCenter
            text: "Clear the search"
            keys: "Esc"
            onClicked: { root.settle(); root.vm.setFilter("") }
        }
    }

    WorkMenu { id: menu; objectName: "workHistoryMenu"; onPicked: (id) => root.menuDo(id) }

    WorkAsk {
        id: takeOff
        objectName: "workHistoryAsk"
        heading: "Take this off the history?"
        text: "“" + (root.asked ? root.asked.title : "") + "” will be taken off this list. Its chapter files and the book "
              + "stay where they are; nothing on disk is deleted.\n\nIf this was its only split, Split+ "
              + "will no longer recognise the book as already split."
        main: "Keep it"
        second: "Take it off"
        onSecondPressed: {
            const got = root.find(root.asked)
            if (got) root.vm.forget(got.rec)
            else app.message("The list has changed, so nothing was taken off. Choose the book again.")
        }
    }
}
