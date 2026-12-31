import QtQuick
import QtQuick.Controls

// The new working screen: the bar, and under it either the list, the page and the question, or three
// starts side by side. It holds the keys, the menus and the boxes; what a key or a press MEANS is
// app.work's business (workvm.py). Everything here ends with the keys back on this screen, so Enter
// and the arrows go on working after every press, menu, box and notice.
Rectangle {
    id: root
    objectName: "workView"
    color: Press.bg
    focus: true

    property bool keysOn: false              // Main.qml: this screen is in front and no dialog is open
    signal goOld(int view)                   // -1: the old screens, where they were
    signal closeAgain()                      // he closed the window, and has answered about the move not kept
    signal ask(string what)                  // what only the window can do: file pickers
    signal cutFileIn(var folder)             // the picker of a chapter file, starting in that folder

    readonly property var front: app.work.front
    readonly property string kind: front.kind || ""
    readonly property bool three: kind === "look"
    readonly property bool parts: kind === "parts"           // the parts of one chapter side by side
    readonly property bool cards: three || parts
    readonly property var cardsLook: (parts ? app.work.partsLook : app.work.look) || ({})
    readonly property bool placing: kind === "new"
    readonly property bool textbook: bar.textbook
    readonly property bool busy: menu.visible || bar.menuOpen || throwBox.visible || noticeBox.visible
                                 || keysBox.visible || moveBox.visible || again.visible || bookMenu.visible || books.busy
                                 || orderBox.visible || straightBox.visible || zoomBox.visible || helpBox.visible || aboutBox.visible || welcomeBox.visible
                                 || boxUp(joinLoader) || boxUp(joinSetsLoader) || (bychapterPlace.item !== null && bychapterPlace.item.busy)
                                 || (home && homeLoader.item !== null && homeLoader.item.popupOpen)
                                 || (panelItem !== null && (panelItem.popupOpen === true || panelItem.busy === true))
    readonly property bool showsByChapter: bychapterPlace.item !== null      // it tells how its own job ended
    function boxUp(loader) { return loader.item !== null && loader.item.visible }
    // no book to work on is in front (none yet, a folder's list, one being read, one that failed): its own screen
    readonly property bool home: app.workHome.state !== ""
    readonly property bool ownPlace: ["settings", "history", "bychapter"].includes(panel)      // about no book in front
    onHomeChanged: { if (home && !ownPlace && panel !== "done") dropPanel(); answeredAt = Date.now() }
    readonly property bool unsaved: panel === "table" ? !!app.workTable.mark.draft : !!front.draft || placing

    // ---- the places: one at a time lies over the working screen (a Place below for each), and closing it
    // finds that screen as it was left. Built when first opened, then kept: what a key pressed in it does
    // may close it, and a thing must never be taken away in the middle of its own key.
    // "" = checking; "table", "allparts" (every part in one table), "kinds" (each kind with all its pages), "pages", "bad"; "export" and "done" follow app.exportCheck.stage;
    // "settings", "history", "bychapter"
    property string panel: ""
    property bool toTable: false             // the parts were opened from the table: closing them goes back there
    readonly property Item panelItem: ({"table": tablePlace, "allparts": allpartsPlace, "kinds": kindsPlace, "pages": pagesPlace, "bad": badPlace, "export": exportPlace, "done": donePlace,
                                          "settings": settingsPlace, "history": historyPlace, "bychapter": bychapterPlace})[panel]?.item ?? null
    readonly property bool listSeen: !home && (panel === "kinds" || panel === "pages" || (panel === "" && !cards))
    // which of the four places of the bar is in front; "" = none of them (the start page, History, By chapter, everything done)
    readonly property string place: ({"table": "chapters", "allparts": "parts", "kinds": "parts", "pages": "pages", "bad": "pages", "export": "export", "done": "export",
                                      "settings": "export", "history": "", "bychapter": ""})[panel] ?? (home ? "" : front.place || "")
    function goPlaceOf(name) {               // a press on a place in the bar: its first view, unless he is in it already
        if (place === name) return
        if (placing) { app.message("Place the new one first, or press Esc."); return }
        leave()
        if (name === "parts" && textbook && !app.isChapterFile) openPanel("allparts")
        else if (name === "pages" && !(app.work.places.pages > 0)) openPanel("pages")
        else { dropPanel(); app.work.openPlaceOf(name) }
    }
    function openPanel(name) {
        if (panel === name) { closePanel(); return }
        if (placing) { app.message("Place the new one first, or press Esc."); return }
        if (home && !["settings", "history", "bychapter"].includes(name)) return
        const seen = app.currentPage
        leave()
        if ((name === "pages" || name === "bad") && seen > 0 && seen !== app.currentPage) app.selectPage(seen)    // (a move let go)
        const at = standing(), returns = panel === "allparts" && name === "table" && toTable || panel === "kinds" && name === "allparts"
        toTable = panel === "table" && name === "allparts" || toTable && [panel, name].includes("kinds") && [panel, name].includes("allparts")
        panel = name
        showPlaces()
        if (returns) {}                      // (its row is still marked)
        else if (name === "table") app.workTable.openAt(at.kind, at.page, at.y)
        else if (name === "allparts") app.partsTable.openAt(at.page, at.y)
        else if (name === "kinds" && at.what === "kind") app.workKinds.setMark(at.kind)
        else if (name === "kinds") app.workKinds.openAt(at.page, at.y)
        if (name === "settings") settingsPlace.item.takeKeys()
        else {
            root.forceActiveFocus()
            app.exportCheck.close()          // (what is being written goes on)
        }
        answeredAt = Date.now()
    }
    function goKind(page, y) {               // "Rename ... in every chapter": its column in the table of all parts, the name open
        if (panel !== "allparts") openPanel("allparts")
        if (panel === "allparts") app.partsTable.openKind(page, y)
    }
    function closePanel() {                  // back: to what was in front
        if (panel === "") return
        if (panel === "settings" && app.exportCheck.stage !== "") { settle(); panel = ""; followExport(); return }
        if (panel === "kinds") { openPanel("allparts"); return }
        if (panel === "allparts" && toTable) { openPanel("table"); return }
        dropPanel()
    }
    function dropPanel() {
        if (panel === "") return
        settle()
        panel = ""
        showPlaces()
        app.exportCheck.close()
        root.forceActiveFocus()
        answeredAt = Date.now()
    }
    // The export check comes and goes by itself (asked for, finished, another book): the place follows it.
    // Settings opened over it stay until he is done with them.
    function followExport() {
        const s = app.exportCheck.stage, to = s === "" ? "" : s === "check" || s === "writing" ? "export" : "done"
        if (panel === to || panel === "settings") return
        if (to === "") {
            if (panel === "export" || panel === "done") dropPanel()
            return
        }
        settle()
        panel = to
        showPlaces()
        root.forceActiveFocus()
        answeredAt = Date.now()
    }
    Connections {
        target: app.exportCheck
        function onTold() { root.followExport() }
        function onGoPlace(what) {
            if (what === "folder") root.ask("chooseFolder")
            else root.act(what === "settings" ? "output" : what)
        }
    }
    function showPlaces() {                  // (only what is seen keeps itself up to date)
        app.workTable.shown = visible && panel === "table"
        app.partsTable.shown = visible && panel === "allparts"
        app.workKinds.shown = visible && panel === "kinds"
        const pages = visible && (panel === "pages" || panel === "bad") ? panel : ""
        if (pages !== app.workPages.panel) app.workPages.show(pages)
    }
    // "Show in all pages" of a menu, a line of a check: that place, at the page picked already
    function showPages() { if (panel === "pages") app.workPages.show("pages"); else openPanel("pages") }
    function showBad(list) {
        if (panel !== "bad") openPanel("bad")
        if (panel === "bad") app.workPages.showList(list)
    }
    function goTo(v) {                       // the old screens' places, by their numbers (app.goToPlace)
        app.workHome.leaveStart()
        if (v === 0) dropPanel()
        else if (v === 1 || v === -1) { if (!placing) { settle(); dropPanel(); app.work.openNeed() } }
        else if (v === 2) showBad(2)
        else if (v === 3 || v === -2) showBad(1)
        else if (v === 6) showPages()
        else if (v === 4 || v === 5) { const to = v === 4 ? "history" : "bychapter"; if (panel !== to) openPanel(to) }
        else return false
        return true
    }
    // the place open now, by those numbers: the next start opens on it (a place about one row or one export is not kept)
    function placeNumber() { return ({"history": 4, "bychapter": 5, "pages": 6, "bad": 3})[panel] || 0 }
    Connections { target: app.workPages; function onWent() { root.dropPanel() } function onAskOrder(row) { orderBox.openFor(row) } }
    function standing() {                    // what is in front, as the places know it
        if (panel === "table") return app.workTable.here()
        if (panel === "allparts") return app.partsTable.here()
        const card = three ? (app.work.look.cards || [])[app.work.look.focus || 0] : null
        if (card) return {kind: "chapter", page: card.page, y: 0}
        const part = parts ? (cardsLook.cards || [])[cardsLook.focus || 0] : null
        if (part) return {kind: "part", page: part.page, y: part.y}
        return {kind: ["part", "page", "missing"].includes(kind) ? kind : "chapter", page: front.page || 0, y: front.y || 0}
    }
    function goPlace(kind, page, y) { dropPanel(); app.work.openPlace(kind, page, y) }
    readonly property string bookNow: app.bookKey
    onBookNowChanged: {
        if (["table", "allparts", "kinds"].includes(panel)) dropPanel()
        else if ((panel === "pages" || panel === "bad") && !home) app.workPages.show(panel)      // (the other book's pages)
    }
    Connections {
        target: app.workTable
        function onLeaving(kind, page, y) { root.goPlace(kind, page, y) }
        function onNewOne(what) { root.dropPanel(); if (what === "part") app.work.newPart(); else app.work.newChapter() }
    }
    Connections { target: app; function onKindWanted(page, y) { if (root.visible && root.place !== "") root.goKind(page, y) } }
    Connections { target: app.workKinds; function onOpening(kind, page, y) { root.goPlace(kind, page, y) } }
    Connections {
        target: app.partsTable
        function onOpening(kind, page, y) { root.goPlace(kind === "new" ? "part" : kind, page, y); if (kind === "new") app.work.newPart() }
        function onGoing(what) { root.act(what) }
    }
    component Place: Loader {
        id: place
        required property string name
        property bool wanted: false
        readonly property bool here: root.panel === name
        onHereChanged: if (here) wanted = true
        active: wanted
        visible: here
        onLoaded: if (item.keysOn !== undefined) item.keysOn = Qt.binding(() => root.keysOn && place.here && !root.busy)
        Connections {
            target: place.item
            ignoreUnknownSignals: true
            function onBack() { root.closePanel() }
            function onDone() { root.closePanel() }
            function onAsk(what) {
                if (["chooseFolder", "chooseChapterFolder", "saveList", "chapterRoot", "splitFolder"].includes(what)) root.ask(what)
                else root.act(what)
            }
            function onSplitChapterFile(folder) { root.cutFileIn(folder) }
        }
    }
    function askBeforeClosing() { moveBox.open() }

    // ---- the keys come back
    function within(item) {
        for (let p = item; p; p = p.parent)
            if (p === root) return true
        return false
    }
    function boxOf() {                       // the box he is typing in, or null
        const at = root.Window.activeFocusItem
        return at && at.isTextBox === true && within(at) ? at : null
    }
    // A half-typed name is kept, on what it was typed on, before anything else happens.
    function settle() {
        if (panelItem !== null && panelItem.settle !== undefined) panelItem.settle()
        if (panel !== "settings" && boxOf() !== null) root.forceActiveFocus()
    }
    function takeKeys() {
        if (!keysOn || within(root.Window.activeFocusItem) && !(panel === "settings" && root.activeFocus)) return
        if (panel === "settings" && panelItem !== null) panelItem.takeKeys()       // its keys are its own
        else root.forceActiveFocus()
    }
    onKeysOnChanged: Qt.callLater(takeKeys)
    onVisibleChanged: {
        showPlaces()
        if (visible) answeredAt = Date.now() // a key pressed as this screen came up answers nothing
    }
    Connections {
        target: root.Window.window
        function onActiveFocusItemChanged() { Qt.callLater(root.takeKeys) }
    }
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onPressed: root.settle(); onWheel: (w) => w.accepted = true }

    Connections {
        target: app.work
        function onGoOld(view) { root.goOld(view) }
        function onEditBox(what) { root.edit(what) }
    }
    function edit(what) { if (panel === "") (three ? look : parts ? partsLoader.item : side)?.edit(what) }

    // ---- away from a start that was moved but not kept: said, so it is never lost unseen
    function leave() {
        settle()
        if (panel !== "" || home || !front.draft && !placing) return
        const said = front.dropText || ""
        app.work.escape()
        app.message(said)
    }

    // ---- what the bar, its menus and the whole-book keys do
    function act(what) {
        if (what === "settle") { settle(); return }
        if (what === "undo" || what === "redo") {      // the place in front shows the row that changed
            settle()
            const at = panel === "table" ? app.workTable : panel === "allparts" ? app.partsTable : panel === "kinds" ? app.workKinds : app.work
            if (what === "undo") at.undo(); else at.redo()
            return
        }
        if (what === "keys") { settle(); keysBox.open(); return }
        if (what === "help") { settle(); helpBox.open(); return }
        if (what === "about") { settle(); aboutBox.open(); return }
        if (what === "dark") { app.setDarkLook(!app.darkLook); return }
        if (what === "cancelExport") { app.cancelExport(); return }
        if (what.startsWith("notice:")) { noticeBox.show(what.slice(7)); return }
        if (!home && app.isChapterFile && ["table", "allParts", "badPages", "badList", "fixed"].includes(what)) {
            app.message("This is one chapter file: its parts are at the right, and G shows all its pages.")
            return
        }
        if (what === "start") {
            if (home && !app.workHome.adding || placing) { app.message(placing ? "Place the new one first, or press Esc." : "The start page opens when this is done."); return }
            leave()
            if (panel !== "") dropPanel()
            if (app.workHome.state === "start") app.workHome.leaveStart(); else app.workHome.goStart()
            return
        }
        if (["chapters", "parts", "pages"].includes(what)) { if (!home) goPlaceOf(what); return }
        if (what === "oneByOne" || what === "pagesAsk") {
            leave()
            dropPanel()
            app.work.openPlaceOf(what === "oneByOne" ? "chapters" : "pages")
            return
        }
        if (what === "partsOne") {           // the chapter that is marked in the table, else the first one left
            const at = panel === "allparts" ? app.partsTable.here() : ({})
            if (at.page > 0 && at.what !== "kind") goPlace("parts", at.page, at.y)
            else { dropPanel(); app.work.openPlaceOf("parts") }
            return
        }
        if (what === "table" || what === "work") { if (what === "table") openPanel("table"); else { dropPanel(); app.workHome.leaveStart() } return }
        if (what === "output") { openPanel("settings"); return }
        if (what === "history" || what === "byChapter") { openPanel(what === "history" ? "history" : "bychapter"); return }
        if (what === "allParts") { if (textbook) openPanel("allparts"); return }
        if (what === "kindPages") { if (textbook) openPanel("kinds"); return }
        if (what === "allPages") { openPanel("pages"); return }
        if (what === "badPages") { openPanel("bad"); return }
        if (what === "badList" || what === "fixed") { showBad(what === "fixed" ? 2 : 1); return }
        if (what === "books") { settle(); books.take(bar.entries("books")); books.openUnder(bar.books); return }
        if (home && what === "export") { app.message(app.exportWhyNot || "There is no book to export yet."); return }
        leave()
        if (what.startsWith("book:")) app.workHome.openBook(parseInt(what.slice(5)))
        else if (what === "export") app.exportCheck.open("")
        else if (what === "exportAll") app.exportCheck.openAll()
        else if (what === "lastExport") app.exportCheck.showLast()
        else if (what === "findAgain") app.reanalyse()
        else if (what === "showFolder") app.showBookInFolder(app.selectedBook)
        else if (what === "removeBook") app.removeSelectedBook()
        else if (what === "removeExported") app.removeExportedBooks()
        else if (what === "saveJoined") app.saveJoinedBook()
        else if (what === "openFolder") app.openBookFolder()
        else if (what === "throwAway") { if (app.work.canThrowAway) throwBox.open() }
        else ask(what)
    }

    // ---- the pieces
    WorkBar {
        id: bar
        width: parent.width
        panel: root.panel
        place: root.place
        onAsk: (what) => root.act(what)
        onOldScreens: { root.leave(); root.goOld(-1) }
    }
    WorkStrip {
        id: strip
        anchors.top: bar.bottom
        width: parent.width
        visible: root.place !== "" && needed
        panel: root.panel
        place: root.place
        onAsk: (what) => root.act(what)
    }
    Item {
        id: under
        anchors { left: parent.left; right: parent.right; top: strip.visible ? strip.bottom : bar.bottom; bottom: parent.bottom }
        Loader {
            id: homeLoader
            objectName: "workHomeLoader"
            property bool wanted: false      // built at its first use, then kept (as the places below)
            readonly property bool here: root.home && root.panel === ""
            onHereChanged: if (here) wanted = true
            Component.onCompleted: if (here) wanted = true
            active: wanted
            visible: here
            z: 1
            anchors.fill: parent
            source: "WorkHome.qml"
            onLoaded: item.keysOn = Qt.binding(() => root.keysOn && homeLoader.here && !root.busy)
            Connections {
                target: homeLoader.item
                function onAsk(what) { root.act(what) }
                function onBack() { app.workHome.leaveStart() }
                function onMenuAsked(key, item, x, y) { root.settle(); bookMenu.show(app.workHome.bookMenu(parseInt(key.slice(5))), item, x, y) }
            }
        }
        WorkList {
            id: list
            visible: root.listSeen
            width: 252
            height: parent.height
            onGoing: root.dropPanel()
            onMenuAsked: (key, item, x, y) => root.menuFor(key, 0, 0, item, x, y)
        }
        WorkPage {
            id: page
            visible: root.panel === "" && !root.cards && !root.home
            anchors { left: list.right; right: side.left; top: parent.top; bottom: parent.bottom }
            onMenuAsked: (key, page, at, item, x, y) => root.menuFor(key, page, at, item, x, y)
            onEnlarge: (page, fx, fy) => root.enlarge(page, fx, fy)
        }
        WorkSide {
            id: side
            visible: root.panel === "" && !root.cards && !root.home
            drawn: root.drawn
            anchors.right: parent.right
            width: 276
            height: parent.height
            onMenuAsked: (key, item, x, y) => root.menuFor(key, 0, 0, item, x, y)
        }
        WorkLook {
            id: look
            visible: root.panel === "" && root.three && !root.home
            anchors.fill: parent
            onAsk: (what) => root.act(what)
            onDone: root.settle()
            onMenuAsked: (key, item, x, y) => root.menuFor(key, 0, 0, item, x, y)
        }
        Loader {
            id: partsLoader
            property bool wanted: false      // built at its first use, then kept (as the places below)
            readonly property bool here: root.parts && root.panel === "" && !root.home
            onHereChanged: if (here) wanted = true
            active: wanted
            visible: here
            anchors.fill: parent
            source: "WorkParts.qml"
            Connections {
                target: partsLoader.item
                function onAsk(what) { root.act(what) }
                function onDone() { root.settle() }
                function onMenuAsked(key, item, x, y) { root.menuFor(key, 0, 0, item, x, y) }
            }
        }
        Place {
            id: exportPlace
            objectName: "workExportPlace"
            name: "export"
            anchors.fill: parent
            source: "WorkExport.qml"
            Connections {
                target: exportPlace.item
                function onMenuAsked(where, row, item, x, y) { root.showMenu(app.exportCheck.menu(where, row), app.exportCheck, item, x, y) }
            }
        }
        Place {
            id: donePlace
            objectName: "workDonePlace"
            name: "done"
            anchors.fill: parent
            source: "WorkDone.qml"
            Connections {
                target: donePlace.item
                function onMenuAsked(where, row, item, x, y) { root.showMenu(app.exportCheck.menu(where, row), app.exportCheck, item, x, y) }
            }
        }
        Place { id: settingsPlace; objectName: "workSettingsPlace"; name: "settings"; anchors.fill: parent; source: "WorkSettings.qml" }
        Place { id: historyPlace; objectName: "workHistoryPlace"; name: "history"; anchors.fill: parent; source: "WorkHistory.qml" }
        Place {
            id: bychapterPlace
            objectName: "workByChapterPlace"
            name: "bychapter"
            anchors.fill: parent
            source: "WorkByChapter.qml"
            Binding { target: bychapterPlace.item; property: "here"; value: root.visible; when: bychapterPlace.item !== null }
        }
        Place {
            id: tablePlace
            objectName: "workTablePlace"
            name: "table"
            anchors.fill: parent
            source: "WorkTableView.qml"
            Connections {
                target: tablePlace.item
                function onMenuAsked(key, item, x, y) { root.showMenu(app.workTable.menu(key), app.workTable, item, x, y) }
                function onEnlarge(page, fx, fy) { root.enlarge(page, fx, fy) }
            }
        }
        Place {
            id: allpartsPlace
            objectName: "workAllPartsPlace"
            name: "allparts"
            anchors.fill: parent
            source: "WorkPartsTable.qml"
            Connections {
                target: allpartsPlace.item
                function onMenuAsked(row, col, item, x, y) { root.showMenu(app.partsTable.menu(row, col), app.partsTable, item, x, y) }
                function onEnlarge(page, fx, fy) { root.enlarge(page, fx, fy) }
            }
        }
        Place {
            id: kindsPlace
            objectName: "workKindsPlace"
            name: "kinds"
            anchors { left: list.right; right: parent.right; top: parent.top; bottom: parent.bottom }
            source: "WorkKindsView.qml"
            Connections {
                target: kindsPlace.item
                function onMenuAsked(key, item, x, y) { root.showMenu(app.workKinds.menu(key), app.workKinds, item, x, y) }
            }
        }
        Place {
            id: pagesPlace
            objectName: "workPagesPlace"
            name: "pages"
            anchors { left: list.right; right: parent.right; top: parent.top; bottom: parent.bottom }
            source: "WorkAllPages.qml"
            Binding { target: pagesPlace.item; property: "jumpOn"; value: true; when: pagesPlace.item !== null }     // (he asked for it, 28 Dec)
            Connections {
                target: pagesPlace.item
                function onMenuAsked(key, item, x, y) { root.showMenu(app.workPages.menu(key === "grid" ? 0 : parseInt(key.slice(5)), "pages"), app.workPages, item, x, y, key === "grid" ? 0 : parseInt(key.slice(5))) }
            }
        }
        Place {
            id: badPlace
            objectName: "workBadPlace"
            name: "bad"
            anchors.fill: parent
            source: "WorkBad.qml"
            Connections {
                target: badPlace.item
                function onEnlarge(page, fx, fy) { root.enlarge(page, fx, fy) }
                function onMenuAsked(key, item, x, y) {
                    root.showMenu(key.startsWith("row:") ? app.workPages.rowMenu(key.slice(4)) : app.workPages.menu(parseInt(key.slice(5)), "bad"),
                                  app.workPages, item, x, y, key.startsWith("row:") ? 0 : parseInt(key.slice(5)))
                }
            }
        }
    }

    // ---- short notices, over the foot of the page. Not a Popup: a press goes through it, to the page under it
    function tell(text) { said.text = app.work.words(text); note.on = text !== ""; if (!note.waits) saidTimer.restart() }
    Rectangle {
        id: note
        objectName: "workNotice"
        // over an open box too: what went wrong in it is said while it stays open
        parent: root.Overlay.overlay !== null && root.Overlay.overlay.visible ? root.Overlay.overlay : root
        // never over the buttons at the right: where they stand depends on the place in front
        readonly property bool exporting: root.panel === "export" || root.panel === "done"
        readonly property real from: root.panel === "table" && tablePlace.item ? tablePlace.item.leftW + 12
                                     : exporting || root.panel === "allparts" || root.panel === "bad" || root.ownPlace || (root.home && root.panel === "") ? 12 : 276
        readonly property real room: root.width - from - (exporting ? (root.width < 1180 ? 412 : 492) : root.panel === "bad" ? root.width * 0.45 + 12
                                                          : root.panel === "allparts" ? (app.partsTable.gapView.on ? 12 : 342)
                                                          : root.panel === "" && !root.home ? 276 : 12)
        property bool on: false
        // a menu's words are never covered: the notice waits, and has its whole time after it
        readonly property bool waits: menu.visible || bar.menuOpen || bookMenu.visible
        onWaitsChanged: if (on) waits ? saidTimer.stop() : saidTimer.restart()
        visible: on && !waits
        z: 50
        x: from + (room - width) / 2
        y: root.height - height - (root.panel === "table" ? 74 : root.panel === "allparts" ? 66 : 62)       // (the table's buttons stand higher)
        width: said.width + 28
        height: said.height + 24
        radius: 8
        color: Theme.toast
        Text {
            id: said
            objectName: "workNoticeText"
            x: 14
            y: 12
            width: Math.min(implicitWidth, note.room - 52)
            wrapMode: Text.WordWrap
            textFormat: Text.PlainText
            color: "white"
            font.family: Press.font
            font.pixelSize: Press.body
        }
        Timer { id: saidTimer; interval: Math.min(12000, Math.max(4500, said.text.length * 55)); onTriggered: note.on = false }
    }

    // ---- the right-click menus, all from app.work
    WorkMenu {
        id: menu
        objectName: "workMenu"
        property var owner: null             // whose menu it is: its answer goes there
        property real onY: 0                 // ... and how far down it
        property int onPage: 0               // the page it was asked for on (0 = the one in front)
        onPicked: (id) => {
            if (id === "takename") { const large = root.find("workLarge"); if (large) app.takeName.take(large.address, onY); return }
            if (id === "zoom" || id === "pg:zoom") { root.enlarge(onPage); return }
            if (owner === app.work) root.dropPanel()       // (the list beside a place: what it does is seen on this screen)
            owner.menuDo(id)
        }
    }
    function showMenu(entries, owner, item, x, y, page) { menu.owner = owner; menu.onPage = page || 0; menu.show(entries, item, x, y) }
    function menuFor(key, page, at, item, x, y) {
        settle()
        menu.onY = at
        showMenu(app.work.menu(key, page, at), app.work, item, x, y, page)
    }
    function find(name, item) {
        for (const c of (item || root).children) {
            if (c.objectName === name) return c
            const deeper = find(name, c)
            if (deeper !== null) return deeper
        }
        return null
    }
    function menuHere() {                    // the Menu key: the menu of what is in front, beside it
        if (placing) return
        if (three) {
            const card = (app.work.look.cards || [])[app.work.look.focus || 0]
            const at = find("workCard_" + (app.work.look.focus || 0))
            if (card) menuFor(card.key, 0, 0, at || look, 40, 60)
        } else if (parts) {
            const part = (cardsLook.cards || [])[cardsLook.focus || 0], where = find("workPartPaper_" + (cardsLook.focus || 0))
            if (part) menuFor(part.key, 0, 0, where || partsLoader, 40, 30)
        } else if (kind === "page") {
            menuFor("page", front.page, 0, page, page.width / 2 - 110, 60)
        } else if (front.key) {
            const more = find("workMore", side)
            menuFor(front.key, 0, 0, more && more.visible ? more : side, 0, more && more.visible ? more.height + 4 : 60)
        }
    }

    // ---- the book list, a book's own menu, and the two questions about a book
    WorkBooks {
        id: books
        onPicked: (id) => root.act(id)
        onRowDone: (id) => { root.leave(); app.workHome.bookMenuDo(id) }
        onTakeOff: (i) => { root.leave(); app.askRemoveBook(i) }
    }
    Connections { target: app; enabled: books.visible; function onStateChanged() { books.take(bar.entries("books")) } }
    WorkMenu { id: bookMenu; objectName: "workBookMenuHere"; onPicked: (id) => { root.leave(); app.workHome.bookMenuDo(id) } }
    function askRemove(uid, text) { books.askRemove(uid, text) }
    function askAgain(uid, text) { books.askAgain(uid, text) }
    WorkOrder { id: orderBox }
    WorkStraighten { id: straightBox }
    // ---- a name taken from the page: T, then a press on the heading; Esc lets it go
    readonly property bool taking: app.takeName.on
    function takeName() {
        if (panel !== "" || cards || home || !(front.boxes || {}).show) return
        app.takeName.set(!taking)
    }
    readonly property string inFront: front.key || ""
    onInFrontChanged: app.takeName.set(false)
    onPanelChanged: app.takeName.set(false)
    onCardsChanged: app.takeName.set(false)
    Connections {
        target: app.takeName
        function onGot(key, text) {
            zoomBox.close()
            if (root.visible && root.panel === "" && root.front.key === key) side.edit("name", text)
        }
    }
    WorkZoom { id: zoomBox; onUndoAsked: (again) => root.act(again ? "redo" : "undo") }
    // the page in front, whatever the place, over the whole screen. fx, fy = the place on it he pointed at
    function enlarge(n, fx, fy) {
        const o = {}, bad = panel === "bad" ? badPlace.item : null
        let p = n || 0
        settle()
        if (panel === "" && !cards) {
            p = p || front.page || 0
            o.line = () => app.work.front
            o.place = (pg, y) => app.work.goPlace(pg, y)
            o.names = !!(front.boxes || {}).show
        } else if (panel === "") p = p || ((cardsLook.cards || [])[cardsLook.focus || 0] || {}).page || 0
        else if (panel === "table") {
            p = p || app.workTable.page.page || 0
            o.line = () => app.workTable.page
            o.place = (pg, y) => app.workTable.draftPlace(y)
        } else if (panel === "allparts") p = p || allpartsPlace.item.pageInFront
        else if (panel === "pages") p = p || app.currentPage
        else if (bad) { p = p || bad.page; o.asBook = bad.asScanned }
        const there = find({"": "workLarge", "table": "workTableLarge", "bad": "workBadPage"}[panel] || "-")
        if (there && there.page === p) { o.small = there.address; o.smallAsk = there.ask }
        if (p > 0) zoomBox.show(p, o, fx === undefined ? -1 : fx, fy === undefined ? -1 : fy)
    }
    // Z (a box he types in takes its own keys first), only where a page is in front
    function enlarges(ev, ctrl, shift, alt) {
        if (ev.key !== Qt.Key_Z || ctrl || shift || alt || home || !["", "table", "allparts", "pages", "bad"].includes(panel)) return false
        if (!ev.isAutoRepeat) enlarge()
        return true
    }
    function straighten(page, start, note) { straightBox.openFor(page, start, app.work.words(note)) }

    // ---- the boxes
    WorkAsk {
        id: moveBox
        objectName: "workMoveBox"
        heading: root.placing ? "The new " + (root.front.what || "") + " is not made yet"
                 : root.panel === "table" ? "Keep the move of “" + (app.workTable.mark.name || "") + "”?" : (root.front.heading || "")
        text: root.placing ? "Go back to finish it, or close without it." : "This move is shown, and not kept yet."
        main: root.placing ? "Go back" : "Yes, keep it"
        second: root.placing ? "Close without it" : "No, leave it as it was"
        third: root.placing ? "" : "Don't close"
        readonly property var at: root.panel === "table" ? app.workTable : app.work
        onMainPressed: if (!root.placing) { at.yes(); if (!root.unsaved) root.closeAgain() }
        onSecondPressed: { at.escape(); root.closeAgain() }
    }
    WorkAsk {
        id: throwBox
        objectName: "workThrowBox"
        heading: "Throw away everything you changed in this book?"
        text: "Chapters, parts, names and turned pages go back to how they were when this book was opened today. Ctrl+Z brings your changes back."
        main: "Keep my changes"
        second: "Throw them away"
        onSecondPressed: app.work.throwAway()
    }
    WorkAsk {
        id: noticeBox
        objectName: "workNoticeBox"
        property var one: ({})
        // "Undo learned" is never the button Enter presses: Enter is how a notice he has read is closed
        readonly property bool careful: one.id === "learned" || !one.yes
        function show(id) {
            one = bar.notices.find((n) => n.id === id) || ({})
            if (one.id) open()
        }
        heading: one.title || ""
        text: one.text || ""
        main: careful ? "Close" : one.yes
        second: careful ? (one.yes || "") : (one.no || "Close")
        third: !careful && one.no ? "Close" : ""
        onMainPressed: if (!careful) yes()
        onSecondPressed: if (careful) yes(); else if (one.no) app.dismissJoinSuggestion()
        function yes() {
            if (one.id === "mismatch") { root.leave(); app.chapterTable.open() }
            else if (one.id === "unread" || one.id === "checks") { root.leave(); app.reanalyse() }
            else if (one.id === "join") { root.leave(); app.acceptJoinSuggestion() }
            else if (one.id === "learned") { root.leave(); app.undoLearned() }
            else if (one.id === "update") app.installUpdate()
        }
    }
    WorkAgain { id: again }                  // "these files are already in the folder": opens and answers by itself
    WorkKeys { id: keysBox; objectName: "workKeysBox"; textbook: root.textbook; place: root.panel === "" && root.parts ? "parts" : root.panel }
    WorkHelp { id: helpBox; onAsk: (what) => root.act(what) }
    WorkAbout { id: aboutBox }
    WorkWelcome { id: welcomeBox }
    Connections { target: app; enabled: root.visible; function onWelcomeAsked() { welcomeBox.open() } }
    // Joining: each box is built when its first list is ready, and opens itself from then on (Main.qml asks need())
    component Box: Loader { active: false; onLoaded: item.here = Qt.binding(() => root.visible) }
    Box { id: joinLoader; source: "WorkJoin.qml" }
    Box { id: joinSetsLoader; source: "WorkJoinSets.qml" }
    function openJoin(sets) {
        const l = sets ? joinSetsLoader : joinLoader
        settle()
        l.active = true
        if (!l.item.visible) l.item.open()
    }

    // ---- the keys, in the order of the drawing's table (docs/redesign): the first rule that takes one has it
    property real answeredAt: 0
    readonly property bool drawn: three ? look.drawn : parts ? partsLoader.item !== null && partsLoader.item.drawn : page.drawn
    // An answer: never from a key held down, nor from a double press, nor for a page not on the screen yet.
    // The time is taken after it too: on a large book the answer takes longer than a double press.
    function once(ev, what) {
        if (ev.isAutoRepeat || Date.now() - answeredAt < 300 || !drawn) return
        what()
        answeredAt = Date.now()
    }
    Keys.onPressed: (ev) => {
        if (!keysOn) return
        const ctrl = !!(ev.modifiers & Qt.ControlModifier), shift = !!(ev.modifiers & Qt.ShiftModifier)
        const alt = !!(ev.modifiers & Qt.AltModifier)
        // Enter pressed for the screen before this one (a book became ready, or failed, as he pressed it)
        if ((ev.key === Qt.Key_Return || ev.key === Qt.Key_Enter) && panel === "" && app.workHome.justChanged()) { ev.accepted = true; return }
        if (home && panel === "") {          // never here(): its keys act on a book that is not on the screen
            if (!(homeLoader.item !== null && homeLoader.item.handle(ev, ctrl, shift, alt))) wholeBook(ev, ctrl, shift, alt)
            ev.accepted = true
            return
        }
        // the place in front has the first word, also while he types in it; the screen under it none
        const did = enlarges(ev, ctrl, shift, alt) ? true
                  : panel !== "" ? (panelItem !== null && panelItem.handle !== undefined && panelItem.handle(ev, ctrl, shift, alt))
                                    || wholeBook(ev, ctrl, shift, alt)
                  : boxOf() !== null ? wholeBook(ev, ctrl, shift, alt)
                                     : wholeBook(ev, ctrl, shift, alt) || here(ev, ctrl, shift, alt)
        // what this screen has no use for is not passed on: nothing beneath it may act on it
        ev.accepted = did || boxOf() === null
    }

    // the keys that work in a box too: what is typed is kept first
    function wholeBook(ev, ctrl, shift, alt) {
        const k = ev.key
        if (alt && !ctrl && (k === Qt.Key_Up || k === Qt.Key_Down)) { leave(); app.selectEntryOffset(k === Qt.Key_Up ? -1 : 1); return true }
        if (alt) return false
        if (ctrl && k === Qt.Key_Z) { if (!ev.isAutoRepeat) act(shift ? "redo" : "undo"); return true }
        if (ctrl && k === Qt.Key_Y) { if (!ev.isAutoRepeat) act("redo"); return true }
        if (k === Qt.Key_F1 && !ctrl) { act("keys"); return true }
        if (home) {}                         // (nothing of a book in front below)
        else if (k === Qt.Key_F2) {
            if (shift && panel === "" && kind === "part") { settle(); app.work.toChapter(); edit("name") }      // a part has no number: its chapter's name
            else edit(shift ? "number" : "name")
            return true
        }
        if (k === Qt.Key_F5) { if (!ev.isAutoRepeat) { if (shift) app.cancelAnalysis(); else act("findAgain") } return true }
        if (home) {}
        else if (k === Qt.Key_F8) { if (!placing) { settle(); dropPanel(); app.work.nextQuestion() } return true }
        else if (k === Qt.Key_F9) { if (!placing) { settle(); dropPanel(); app.work.openNeed() } return true }
        if (!ctrl) return false
        const plain = {[Qt.Key_1]: "work", [Qt.Key_O]: "addBooks", [Qt.Key_E]: "export", [Qt.Key_W]: "removeBook", [Qt.Key_T]: "table", [Qt.Key_2]: "allPages",
                       [Qt.Key_4]: "history", [Qt.Key_5]: "byChapter", [Qt.Key_6]: "fixed", [Qt.Key_7]: "badList"}
        const shifted = {[Qt.Key_O]: "addFolder", [Qt.Key_J]: "joinParts", [Qt.Key_P]: "splitChapterFile", [Qt.Key_L]: "dark"}
        const what = (shift ? shifted : plain)[k]
        if (what !== undefined) {
            if (!ev.isAutoRepeat) act(what)
            return true
        }
        if (k === Qt.Key_3 && !shift && !home) { if (!placing) { settle(); dropPanel(); app.work.openNeed() } return true }
        return false
    }

    function here(ev, ctrl, shift, alt) {
        if (alt) return false
        const k = ev.key, w = app.work, held = ev.isAutoRepeat
        if (k === Qt.Key_Menu || (k === Qt.Key_F10 && shift)) { menuHere(); return true }
        if (ctrl) {                          // the old screens' own keys for the same things
            if (k === Qt.Key_Up || k === Qt.Key_Down) return walk(k === Qt.Key_Up ? -1 : 1, ev)
            if (k === Qt.Key_Left || k === Qt.Key_Right) {
                if (held && (shift || cards)) return true          // each one is a change of its own
                if (shift) { if (kind !== "page") w.endStep(k === Qt.Key_Left ? -1 : 1) }       // its END, as in the old screens
                else if (cards) w.cardNudge(cardsLook.focus || 0, k === Qt.Key_Left ? -1 : 1)
                else if (kind !== "page") w.step(k === Qt.Key_Left ? -1 : 1)
                return true
            }
            if (k === Qt.Key_Return || k === Qt.Key_Enter) return answer(ev)
            if (held) return true
            if (k === Qt.Key_R) turn(shift ? 270 : 90)
            else if (k === Qt.Key_U) turn(180)
            else if (k === Qt.Key_J && !shift) { if (!placing && kind !== "page") w.joinNext() }
            else if (k === Qt.Key_P && !shift) { if (textbook && !placing) w.newPart() }
            return true
        }
        if (k === Qt.Key_Tab || k === Qt.Key_Backtab) { if (!held && !shift) act("table"); return true }
        if (k === Qt.Key_PageUp) return walk(-1, ev)
        if (k === Qt.Key_PageDown) return walk(1, ev)
        if (k === Qt.Key_Return || k === Qt.Key_Enter) return answer(ev)
        if (k === Qt.Key_Escape) { if (held) return true; if (taking) app.takeName.set(false); else w.escape(); return true }
        if (k === Qt.Key_Delete || k === Qt.Key_N) { once(ev, () => w.no()); return true }
        if (k === Qt.Key_Left || k === Qt.Key_Right) {
            const by = k === Qt.Key_Left ? -1 : 1
            if (cards) w.cardStep(by)
            else if (kind !== "page" || front.shown) w.step(by)
            return true
        }
        if (k === Qt.Key_Up || k === Qt.Key_Down) {
            const by = k === Qt.Key_Up ? -1 : 1
            if (three) { if (by > 0 && !held) w.cardOpen(w.look.focus || 0) }
            else if (parts) w.cardStep(by * 3)
            else if (kind === "page") return true
            else if (shift) w.lineStep(by)
            else if (!placing) w.walkPart(by)
            return true
        }
        if (k === Qt.Key_Space) { if (cards && !held) w.cardOpen(cardsLook.focus || 0); return true }
        if (held) return true
        if (ev.text === "?") { act("keys"); return true }
        if (ev.text >= "0" && ev.text <= "9" && ev.text.length === 1) { digit(ev.text); return true }
        if (k === Qt.Key_G) { act("allPages"); return true }
        if (k === Qt.Key_W) { act("allParts"); return true }
        if (k === Qt.Key_B) { act("badPages"); return true }
        if (k === Qt.Key_T) { takeName(); return true }
        if (placing) return true             // one thing at a time: Enter makes it, Esc gets out
        if (k === Qt.Key_R) turn(shift ? 270 : 90)
        else if (k === Qt.Key_U) turn(180)
        else if (k === Qt.Key_L) { if (kind === "page") w.leavePage(); else w.leaveOut() }
        else if (k === Qt.Key_P) { if (textbook) w.newPart() }
        else if (kind === "page") return true
        else if (k === Qt.Key_C) w.newChapter()
        else if (k === Qt.Key_J) w.joinNext()
        return true
    }
    function answer(ev) {
        if (parts) once(ev, () => { if (!partsLoader.item.scrollOn()) app.work.yes() })     // the rest is shown first
        else if (kind !== "end") once(ev, () => app.work.yes())   // nothing is ever exported by Enter
        return true
    }
    function walk(by, ev) {
        if (!cards) app.work.walk(by)
        else if (by < 0) { if (!ev.isAutoRepeat) app.work.lookBack() }
        else answer(ev)
        return true
    }
    function turn(degrees) { if (!placing) app.work.turn(degrees) }
    function digit(d) {
        const part = kind === "part" || parts || (placing && front.what === "part")
        if (three || kind === "page") return
        if (part) { if (d !== "0") app.work.nameKey(parseInt(d)); return }
        if (!(front.boxes && front.boxes.canStart)) return
        side.edit("page", d)
    }
}
