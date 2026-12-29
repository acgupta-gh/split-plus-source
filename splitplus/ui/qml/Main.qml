import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

// The window: the left panel (places and books), the ribbon over the page,
// and the page for the place in front. Every decision is in `app`; this file
// only lays things out, opens dialogs and maps keys to commands.
ApplicationWindow {
    id: win
    objectName: "mainWindow"
    width: 1366
    height: 768
    minimumWidth: 1100
    minimumHeight: 640
    visible: true
    title: (app.isPreview ? "PREVIEW  —  " : "") + (app.hasBook ? app.bookShort + "  —  Split+ by AC GUPTA" : "Split+ by AC GUPTA")
    color: Theme.bg
    palette.window: Theme.bg
    palette.windowText: Theme.text
    palette.text: Theme.text
    palette.buttonText: Theme.text
    palette.base: Theme.field
    palette.highlight: Theme.accent

    // 0 chapters, 1 needs you, 2 fixed for you, 3 rescan list, 4 history, 5 by chapter (across books),
    // 6 all pages (2.4: the grid where pages are picked and turned)
    property int view: 0
    property bool closeConfirmed: false
    // Start-up speed (7 Dec 2026): the places other than Chapters, the review, and the
    // big dialogs are built only after the window's first frame (in the background), or
    // at once when one is needed first. `built` is set by app.py after that frame;
    // buildNow() builds everything immediately (tests, screenshots).
    property bool built: false
    // The new screens (WorkView.qml): F12 and a button change over and back, with the same book, changes and Undo.
    // The Preview starts on them; the installed app (2.20) on the screens he left it on, the old ones at first.
    property bool newScreen: app.startsNew
    property bool workWanted: false                  // built the first time it shows, and kept
    readonly property bool workCan: app.offersNew && newScreen && (app.hasPlan || app.workHome.state !== "")
    property bool workOn: false
    // Chapters that are found while he is in another place, or types, do not bring the new screen up by themselves:
    // his next letters would edit the book. Then it waits (workHeld) until he goes to Chapters or presses F12.
    property bool workHeld: false
    // The place open last time, for the new screens: History and By chapter open at once, All pages and Bad pages once
    // the book of last time is back. A book he adds instead opens on its own chapters.
    property int placeAgain: 0
    function placeBack() {
        const w = workOn ? workLoader.item : null, v = placeAgain
        if (v === 0 || w === null) return
        if (v === 3 || v === 6) {
            if (w.home) return
            placeAgain = 0
            if (w.panel === "" && app.frontCameBack()) w.goTo(v)
            return
        }
        placeAgain = 0
        if (v === 4 || v === 5) w.goTo(v)
    }
    function placeNow() { return !workOn || workLoader.item === null ? view : placeAgain !== 0 ? placeAgain : workLoader.item.placeNumber() }
    function placeWork() {
        if (workCan && !workOn && !workHeld && (view !== 0 || typing || dialogOpen || app.partsEditor.isOpen)) {
            workHeld = true
            showToast("The chapters are found. F12 opens the new screen.")
        } else if (!workCan)
            workHeld = false
        workOn = workCan && !workHeld
    }
    onWorkCanChanged: placeWork()
    onViewChanged: if (view === 0 && workHeld) { workHeld = false; placeWork() }
    readonly property bool workKeys: workOn && !dialogOpen && !existingDialog.visible && !app.partsEditor.isOpen
    function showNewScreen(on) {
        if (!app.offersNew) return
        if (!on && workOn && workLoader.item !== null) workLoader.item.leave()      // a move not kept: said
        if (on && typing) win.contentItem.forceActiveFocus()        // a name half typed in the old panel is kept first
        if (on) { view = 0; workHeld = false }
        newScreen = on
        app.keepNewScreens(on)
        placeWork()
        if (!on && ["scanning", "done"].includes(app.folderScan.state)) openFolderScan()    // (a folder's list goes on there)
    }
    function workChanged() {
        if (app.offersNew) app.work.shown = workOn       // first: the screen, as it is made, finds the book read already
        if (workOn) workWanted = true
        // a box of the new screen does not go on holding the keys once that screen is gone (it would look like typing)
        else if (workLoader.item !== null && workLoader.item.within(win.activeFocusItem)) win.contentItem.forceActiveFocus()
        keyTips.setOff(workOn)
    }
    onWorkOnChanged: workChanged()
    readonly property bool allBuilt: needsPlace.status === Loader.Ready && fixedPlace.status === Loader.Ready
                                     && rescanPlace.status === Loader.Ready && historyPlace.status === Loader.Ready
                                     && chaptersPlace.status === Loader.Ready && reviewLoader.status === Loader.Ready
                                     && allPagesPlace.status === Loader.Ready
                                     && folderScanLoader.status === Loader.Ready && joinLoader.status === Loader.Ready
                                     && shortcutsLoader.status === Loader.Ready
    function buildNow() {
        built = true
        const all = [needsPlace, fixedPlace, rescanPlace, historyPlace, chaptersPlace, allPagesPlace, reviewLoader,
                     folderScanLoader, joinLoader, shortcutsLoader]
        for (let i = 0; i < all.length; i++) all[i].want = true
    }
    function shown(loader) { return loader.item !== null && loader.item.visible }
    readonly property bool dialogOpen: shown(folderScanLoader) || confirmDialog.visible || resultDialog.visible
                                       || errorDialog.visible || closeDialog.visible || splitDialog.visible
                                       || unexportedDialog.visible || removeDialog.visible
                                       || reanalyseDialog.visible || welcomeDialog.visible
                                       || shown(shortcutsLoader) || aboutDialog.visible
                                       || chaptersResultDialog.visible || shown(joinLoader) || shown(joinSetsLoader)
                                       || app.chapterTable.isOpen || straightenDialog.visible || app.partsPlan.isOpen
                                       || (workLoader.item !== null && workLoader.item.busy)
    // a chapter file that waited does not come to the front now (Backend._screen_free)
    readonly property bool screenBusy: dialogOpen || typing || existingDialog.visible || rescanPicker.visible
                                       || fileDialog.visible || addFolderDialog.visible || joinFileDialog.visible
                                       || joinSetsFolderDialog.visible || chapterFileDialog.visible
                                       || (workOn && workLoader.item !== null && workLoader.item.panel !== "")
                                       || (workOn && app.workHome.state === "folder")
                                       || workScanPicker.visible || saveListDialog.visible
                                       || folderDialog.visible || chapterRootDialog.visible || splitFolderDialog.visible
    onScreenBusyChanged: app.setScreenBusy(screenBusy)
    // Review has its own keys (Ctrl+Z among them): the window's are off while it is open
    readonly property bool keysOn: !workOn && !dialogOpen && !app.partsEditor.isOpen
    // the built item of a lazy loader, built now if it was not yet
    function need(loader) { loader.want = true; return loader.item }
    function openFolderScan() { const d = need(folderScanLoader); if (!d.visible) d.open() }
    function openShortcutsDialog() { need(shortcutsLoader).open() }

    Binding { target: Theme; property: "dark"; value: app.darkLook }

    function addBooks() { fileDialog.open() }
    function addFolder() { addFolderDialog.open() }
    function joinParts() { joinFileDialog.open() }
    function joinSets() { joinSetsFolderDialog.open() }
    function splitChapterFile(folder) {
        chapterFileDialog.currentFolder = (folder && folder.toString() !== "") ? folder : app.lastAddFolder
        chapterFileDialog.open()
    }
    // the Check place (2.10): the tab with something in it, Needs you first
    function askRescan(insert) { rescanPicker.insert = insert; rescanPicker.open() }
    function goCheck() { go(app.needsCount > 0 ? 1 : (app.rescanCount > 0 ? 3 : 2)) }
    function go(v) {
        if (v === -2) { goCheck(); return }
        if (v < 0) { nextToCheck(); return }
        view = v
        if (v === 5) app.byChapter.refresh()
        if (v === 1 && app.needsCount > 0 && app.selectedNeed < 0) app.selectNeed(0)
    }
    function nextToCheck() {
        if (app.needsCount === 0) {
            showToast(app.hasPlan ? "No questions in this book." : "Nothing to check yet.")
            return
        }
        view = 1
        app.selectNeed(app.selectedNeed < 0 ? 0 : (app.selectedNeed + 1) % app.needsCount)
    }
    // Turn from the ribbon or the keys: in All pages the picked pages, elsewhere the page in view
    function turn(deg) { 
        if (view === 6) app.turnPicked(deg)
        else if (view === 1 && app.needKind === "page") app.reviewTurn(deg)   // from the turn shown
        else app.turnPage(deg)
    }
    function askSplit() {
        splitSpin.value = Math.min(app.lastPage, app.firstPage + Math.max(1, Math.floor(app.sectionPages / 2)))
        splitDialog.open()
    }
    // The Menu key or Shift+F10 (2.4): the right-click menu of what is picked in the place in
    // front, opened under it: the chapter (Chapters), the doubt (Needs you), the picked page
    // (All pages); with nothing picked there, the book's own menu in the left panel.
    function openMenuHere() {
        if (partFront && app.hasPlan) {
            planView.openSelectedPartMenu()
            return
        }
        if (view === 0 && app.hasPlan && app.selectedSection >= 0) {
            planView.openChapterMenu(app.selectedSection, true)
            return
        }
        if (view === 1 && app.selectedNeed >= 0 && shown(needsPlace)) {
            needsPlace.item.openNeedMenu(app.selectedNeed, true)
            return
        }
        if (view === 6 && app.hasPlan && app.currentPage > 0 && shown(allPagesPlace)) {
            allPagesPlace.item.openPageMenu()
            return
        }
        if (app.hasBook && (view <= 3 || view === 6))
            sidebar.openBookMenu()
    }
    // a part of a chapter is in front (Chapters only): the edge keys act on it
    readonly property bool partFront: view === 0 && app.partView.selected
    // plain arrows walk the chapter list, never while typing
    readonly property bool arrowsOn: keysOn && view === 0 && !typing && app.hasPlan
    // typing in a box: the Menu key is the box's own (cut, copy, paste)
    readonly property bool typing: activeFocusItem instanceof TextInput || activeFocusItem instanceof TextEdit
    Connections {
        target: app
        function onGoToPlace(v) {
            if (win.workOn && workLoader.item !== null && workLoader.item.goTo(v)) return
            if (win.workOn && v !== 0) win.showNewScreen(false)      // a place of the old screens: seen, not beneath
            win.go(v)
        }
    }
    function showToast(text) {
        const work = workOn ? workLoader.item : null
        if (work !== null && (workKeys || work.busy)) { work.tell(text); return }      // (over a dialog: the pop-up one)
        toast.text = text; toast.open(); toastTimer.restart()
    }
    // for screenshots and tests
    function showTab(i) { ribbon.current = i }
    function openSettings() { ribbon.selectTab(3) }      // the Output tab (dropped down when the ribbon is folded)
    function openShortcuts() { openShortcutsDialog() }

    onClosing: function(close) {
        if (workOn && workLoader.item !== null) {
            workLoader.item.settle()                                          // a name half typed is kept
            if (workLoader.item.unsaved) {                                    // a move shown and not kept: asked once
                close.accepted = false
                workLoader.item.askBeforeClosing()
                return
            }
        }
        // files being made: one question about all of it, and about changes that would be lost with it
        const losing = !closeConfirmed && app.unexportedCount > 0 && !app.keepOpenBooks()
        const ask = closeConfirmed ? ({}) : app.closeQuestion(losing)
        if (ask.text) {
            close.accepted = false
            closeDialog.title = ask.title
            closeDialog.text = ask.text
            closeDialog.rejectText = ask.keep
            closeDialog.toldOfLoss = losing
            closeDialog.open()
            return
        }
        // the open books and his changes are kept for next time; only when that fails does closing
        // lose them, and then it asks (19 Dec 2026; before, it always asked: review, 9 Dec)
        if (losing) {
            close.accepted = false
            unexportedDialog.open()
            return
        }
        // remember where the window was, how big, and the place open (his pick, 7 Dec 2026).
        // A maximised window saves the last size it had while NOT maximised (kept as it
        // moves), so un-maximising next time gives the size he last chose.
        const maxed = win.visibility === Window.Maximized
        if (win.normW > 0)
            app.saveWindowState(win.normX, win.normY, win.normW, win.normH, maxed, win.placeNow())
        else
            app.saveWindowState(win.x, win.y, win.width, win.height, maxed, win.placeNow())
    }

    // the last place and size while the window was neither maximised nor minimised
    property int normX: 0
    property int normY: 0
    property int normW: 0
    property int normH: 0
    function keepNormal() {
        if (win.visibility === Window.Windowed && win.width > 0) {
            normX = win.x; normY = win.y; normW = win.width; normH = win.height
        }
    }
    onXChanged: keepNormal()
    onYChanged: keepNormal()
    onWidthChanged: keepNormal()
    onHeightChanged: keepNormal()

    // put the window back where it was: on the screen it was on if that screen is still
    // there, never larger than that screen (or the first one), else centred on the first
    function restorePlace() {
        const p = app.windowPlace
        if (p.length === 5) {
            const screens = Qt.application.screens
            const cx = p[0] + p[2] / 2, cy = p[1] + 40
            let home = null
            for (let i = 0; i < screens.length; i++) {
                const s = screens[i]
                if (cx >= s.virtualX && cx < s.virtualX + s.width && cy >= s.virtualY && cy < s.virtualY + s.height)
                    home = s
            }
            const scr = home !== null ? home : (screens.length > 0 ? screens[0] : null)
            const maxW = scr !== null ? scr.width : p[2]
            const maxH = scr !== null ? scr.height - 40 : p[3]      // leave room for the taskbar
            win.width = Math.max(Math.min(win.minimumWidth, maxW), Math.min(p[2], maxW))
            win.height = Math.max(Math.min(win.minimumHeight, maxH), Math.min(p[3], maxH))
            if (home !== null) {
                win.x = Math.min(Math.max(p[0], scr.virtualX), scr.virtualX + scr.width - win.width)
                win.y = Math.min(Math.max(p[1], scr.virtualY), scr.virtualY + maxH - win.height)
            } else if (scr !== null) {
                win.x = scr.virtualX + Math.max(0, (scr.width - win.width) / 2)
                win.y = scr.virtualY + Math.max(0, (maxH - win.height) / 2)
            }
            keepNormal()
            if (p[4]) win.visibility = Window.Maximized
        }
        if (app.startsNew) placeAgain = app.lastView
        else if (app.lastView > 0) win.go(app.lastView)
    }
    Component.onCompleted: {
        restorePlace()
        offerWelcome()
        workChanged()
        placeBack()
    }
    // the welcome card: first run only (the real app, never tests), once the window is active,
    // so the card has the keys (opened during start-up it did not get Esc)
    property bool welcomeOffered: false
    function offerWelcome() {
        if (active && !welcomeOffered && app.welcomeDue) { welcomeOffered = true; if (workOn && workLoader.item !== null) app.welcomeAsked(); else welcomeDialog.open() }
    }
    onActiveChanged: offerWelcome()

    RowLayout {
        objectName: "oldScreens"
        visible: !win.workOn
        anchors.fill: parent
        spacing: 0

        Sidebar {
            id: sidebar
            Layout.fillHeight: true
            view: win.view
            folded: app.sidebarFolded
            onNavigate: function(v) { win.go(v) }
            onAddBooks: win.addBooks()
            onAddFolder: win.addFolder()
            onToggleFold: app.setSidebarFolded(!app.sidebarFolded)
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            Ribbon {
                id: ribbon
                Layout.fillWidth: true
                Layout.preferredHeight: implicitHeight
                compact: width < 1000
                onAddBooks: win.addBooks()
                onAddFolder: win.addFolder()
                onJoinParts: win.joinParts()
        onJoinSets: win.joinSets()
                onSplitChapterFile: win.splitChapterFile("")
                view: win.view
                onPickRescan: function(insert) { win.askRescan(insert) }
                onTurnPages: function(degrees) { win.turn(degrees) }
                onChooseOutputFolder: folderDialog.open()
                onSplitAsk: win.askSplit()
                onShowShortcuts: win.openShortcutsDialog()
                onShowAbout: aboutDialog.open()
                onShowView: function(v) { win.go(v) }
                onNewScreen: win.showNewScreen(true)
            }

            // the one Check place: Needs you / Fixed for you / Rescan list as tabs (2.10)
            CheckTabs {
                Layout.fillWidth: true
                visible: win.view >= 1 && win.view <= 3
                view: win.view
                onGo: function(v) { win.go(v) }
            }

            StackLayout {
                id: pages
                objectName: "pages"
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.margins: 16
                Layout.topMargin: 14
                currentIndex: win.view

                PlanView {
                    id: planView
                    onGo: function(v) { win.go(v) }
                    onSplitAsk: win.askSplit()
                    onOutputSettings: win.openSettings()
                    onAddBooks: win.addBooks()
                    onAddFolder: win.addFolder()
                }
                LazyPlace { id: needsPlace; place: 1; sourceComponent: Component { NeedsView {} } }
                LazyPlace { id: fixedPlace; place: 2; sourceComponent: Component { FixedView {} } }
                LazyPlace { id: rescanPlace; place: 3; sourceComponent: Component { RescanView {} } }
                LazyPlace { id: historyPlace; place: 4; sourceComponent: Component { HistoryView { onGoTo: function(v) { win.go(v) }; onSplitChapterFile: function(f) { win.splitChapterFile(f) } } } }
                LazyPlace {
                    id: chaptersPlace
                    place: 5
                    sourceComponent: Component {
                        ChaptersView {
                            onChooseRoot: chapterRootDialog.open()
                            onAddSplitFolder: splitFolderDialog.open()
                        }
                    }
                }
                // the StackLayout shows its children by ORDER: this must stay the 7th (view 6)
                LazyPlace { id: allPagesPlace; place: 6; sourceComponent: Component { AllPagesView { onPickRescan: function(insert) { win.askRescan(insert) } } } }
            }
        }
    }

    // A part of the window built after the first frame (see `built`), in the background;
    // at once (not in the background) when `want` is set or its place is in front.
    component Lazy: Loader {
        property bool want: false
        property bool needed: want
        active: win.built || needed
        asynchronous: !needed
    }
    component LazyPlace: Lazy {
        property int place: 0
        needed: want || win.view === place
    }

    // ---- keys (the ribbon names each in its tooltip) ------------------------
    component Key: Shortcut {
        context: Qt.WindowShortcut
        enabled: win.keysOn
    }
    Key { sequence: "Ctrl+O"; onActivated: win.addBooks() }
    Key { sequence: "Ctrl+Shift+O"; onActivated: win.addFolder() }
    Key { sequence: "Ctrl+E"; onActivated: app.requestExport() }
    Key { sequence: "F5"; onActivated: app.reanalyse() }
    Key { sequence: "Shift+F5"; onActivated: app.cancelAnalysis() }
    Key { sequence: "Ctrl+W"; onActivated: app.removeSelectedBook() }
    Key { sequence: "F8"; onActivated: win.nextToCheck() }
    Key { sequence: "F9"; onActivated: if (win.view === 1 && app.needsCount > 0) app.startReview(); else app.partsEditor.openSelected() }
    // 2.10 (his pick "E"): Ctrl+1..5 follow the left panel from the top; 6 and 7 are the
    // Check place's other two tabs; Ctrl+Tab goes round its tabs
    Key { sequence: "Ctrl+1"; onActivated: win.go(0) }
    Key { sequence: "Ctrl+2"; onActivated: win.go(6) }
    Key { sequence: "Ctrl+3"; onActivated: win.go(1) }
    Key { sequence: "Ctrl+4"; onActivated: win.go(4) }
    Key { sequence: "Ctrl+5"; onActivated: win.go(5) }
    Key { sequence: "Ctrl+6"; onActivated: win.go(2) }
    Key { sequence: "Ctrl+7"; onActivated: win.go(3) }
    Key { sequence: "Ctrl+Tab"; enabled: win.keysOn && win.view >= 1 && win.view <= 3; onActivated: win.go(win.view % 3 + 1) }
    Key { sequence: "Ctrl+Shift+Tab"; enabled: win.keysOn && win.view >= 1 && win.view <= 3; onActivated: win.go((win.view + 1) % 3 + 1) }
    // 2.10: move the page in view one page earlier / later in its chapter's file (All pages)
    Key { sequence: "Alt+Left"; enabled: win.keysOn && win.view === 6; onActivated: app.movePageBy(-1) }
    Key { sequence: "Alt+Right"; enabled: win.keysOn && win.view === 6; onActivated: app.movePageBy(1) }
    Key { sequence: "Ctrl+N"; autoRepeat: false; enabled: win.keysOn && win.view === 6; onActivated: app.chapterStart.toggle() }
    Key { sequence: "Ctrl+Left"; onActivated: win.partFront ? app.partView.nudgeStart(-1) : app.nudgeStart(-1) }
    Key { sequence: "Ctrl+Right"; onActivated: win.partFront ? app.partView.nudgeStart(1) : app.nudgeStart(1) }
    Key { sequence: "Ctrl+Shift+Left"; onActivated: win.partFront ? app.partView.nudgeEnd(-1) : app.nudgeEnd(-1) }
    Key { sequence: "Ctrl+Shift+Right"; onActivated: win.partFront ? app.partView.nudgeEnd(1) : app.nudgeEnd(1) }
    Key { sequences: ["Ctrl+Return", "Ctrl+Enter"]; onActivated: win.partFront ? app.partView.looksRight() : app.markLooksRight() }
    Key { sequence: "Ctrl+J"; onActivated: win.partFront ? app.partView.joinNext() : app.mergeWithNext() }
    Key { sequence: "Up"; enabled: win.arrowsOn; onActivated: app.partView.step(-1) }
    Key { sequence: "Down"; enabled: win.arrowsOn; onActivated: app.partView.step(1) }
    Key { sequence: "Right"; enabled: win.arrowsOn && app.selectedSection >= 0; onActivated: app.partView.setOpen(app.selectedSection, true) }
    Key { sequence: "Left"; enabled: win.arrowsOn && app.selectedSection >= 0; onActivated: app.partView.setOpen(app.selectedSection, false) }
    Key {
        sequence: "F2"
        onActivated: {
            if (win.view === 0 && app.selectedSection >= 0)
                app.setPagePanelOpen(true)      // the name box is in the page panel: it did nothing while hidden
            app.requestRename()
        }
    }
    Key { sequence: "Ctrl+Z"; onActivated: app.undoEdit() }
    Key { sequences: ["Ctrl+Y", "Ctrl+Shift+Z"]; onActivated: app.redoEdit() }
    Key { sequence: "Ctrl+Shift+J"; onActivated: win.joinParts() }
    Key { sequence: "Ctrl+Shift+P"; onActivated: win.splitChapterFile("") }
    Key { sequence: "Ctrl+P"; onActivated: app.partsEditor.openSelected() }
    Key { sequence: "Ctrl+T"; onActivated: app.chapterTable.open() }
    Key { sequence: "Ctrl+Up"; onActivated: app.selectSectionOffset(-1) }
    Key { sequence: "Ctrl+Down"; onActivated: app.selectSectionOffset(1) }
    Key { sequence: "Alt+Up"; onActivated: app.selectEntryOffset(-1) }
    Key { sequence: "Alt+Down"; onActivated: app.selectEntryOffset(1) }
    Key { sequence: "Ctrl+R"; onActivated: win.turn(90) }
    Key { sequence: "Ctrl+Shift+R"; onActivated: win.turn(270) }
    Key { sequence: "Ctrl+U"; onActivated: win.turn(180) }
    Key { sequence: "Ctrl+F1"; onActivated: app.setRibbonCollapsed(!app.ribbonCollapsed) }
    Key { sequence: "Ctrl+B"; onActivated: app.setSidebarFolded(!app.sidebarFolded) }
    Key { sequence: "F6"; onActivated: app.setPagePanelOpen(!app.pagePanelOpen) }
    Key { sequence: "Ctrl+Shift+L"; onActivated: app.setDarkLook(!app.darkLook) }
    Key { sequence: "F1"; onActivated: win.openShortcutsDialog() }
    Key { sequences: ["Menu", "Shift+F10"]; enabled: win.keysOn && !win.typing; onActivated: win.openMenuHere() }

    // ---- drag PDFs anywhere onto the window -----------------------------------
    DropArea {
        id: drop
        anchors.fill: parent
        z: win.workOn ? 45 : 0
        keys: ["text/uri-list"]
        onDropped: function(d) {
            if (d.hasUrls) { app.addUrls(d.urls); d.acceptProposedAction() }
        }
        Rectangle {
            anchors.fill: parent
            visible: drop.containsDrag
            color: Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.16)
            border.color: Theme.accent
            border.width: 3
            Label {
                anchors.centerIn: parent
                text: "Drop to add these books"
                font.family: Theme.displayFont
                font.pixelSize: 24
                font.weight: Font.DemiBold
                color: Theme.accent
            }
        }
    }

    // ---- dialogs -----------------------------------------------------------
    FileDialog {
        id: fileDialog
        title: "Add PDF books"
        currentFolder: app.lastAddFolder
        fileMode: FileDialog.OpenFiles
        nameFilters: ["PDF books (*.pdf)"]
        onAccepted: app.addUrls(selectedFiles)
    }
    FolderDialog {
        id: addFolderDialog
        title: "Add every PDF book in a folder"
        currentFolder: app.lastAddFolder
        onAccepted: app.scanFolder(selectedFolder)
    }
    FolderDialog {
        id: folderDialog
        property bool thenExport: false
        title: "Where should the PDFs be saved?"
        onAccepted: {
            app.setOutputFolder(selectedFolder)
            if (thenExport) { if (win.workOn) app.exportCheck.open(""); else app.requestExport() }
            thenExport = false
        }
        onRejected: thenExport = false
    }

    // the new screens' own pickers: a rescan for the page or row it was asked for, and the list of bad pages
    FileDialog {
        id: workScanPicker
        property string what: ""
        property int arg: 0
        title: what === "insert" ? "Pick the rescanned page(s) to put in after page " + arg : "Pick the rescan"
        currentFolder: app.rescanFolder
        nameFilters: rescanPicker.nameFilters
        onAccepted: app.workPages.filePicked(what, arg, selectedFile)
    }
    Connections {
        target: app.workPages
        function onPickFile(what, arg) { workScanPicker.what = what; workScanPicker.arg = arg; workScanPicker.open() }
    }
    FileDialog {
        id: saveListDialog
        title: "Save the list of bad pages"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "csv"
        currentFolder: app.rescanFolder
        currentFile: app.rescanFolder + "/" + app.rescanFileName
        nameFilters: ["Spreadsheet (*.csv)", "Text file (*.txt)"]
        onAccepted: app.exportRescanList(selectedFile)
    }
    FolderDialog {
        id: chapterRootDialog
        title: "Where should the chapter folders go?"
        currentFolder: app.byChapter.root !== "" ? "file:///" + app.byChapter.root : app.lastAddFolder
        onAccepted: app.byChapter.setRoot(selectedFolder)
        onRejected: app.byChapter.cancelRootChoice()
    }
    FolderDialog {
        id: splitFolderDialog
        title: "A split book's folder (the one with its chapter files)"
        currentFolder: app.lastAddFolder
        onAccepted: app.byChapter.addFolder(selectedFolder)
    }
    AskDialog {
        id: chaptersResultDialog
        objectName: "chaptersResultDialog"
        property string folder: ""
        title: "By chapter"
        acceptText: folder !== "" ? "Open folder" : ""
        rejectText: "Close"
        onAccepted: app.byChapter.openFolder(folder)
    }

    Lazy { id: folderScanLoader; sourceComponent: Component { FolderScanDialog {} } }
    FileDialog {
        id: joinFileDialog
        title: "Pick the PDF files to join"
        currentFolder: app.lastAddFolder
        fileMode: FileDialog.OpenFiles
        nameFilters: ["PDF files (*.pdf)"]
        onAccepted: app.joinParts.open(selectedFiles)
    }
    FileDialog {
        id: chapterFileDialog
        title: "A chapter file to split into parts (the file itself is not changed)"
        fileMode: FileDialog.OpenFiles
        nameFilters: ["PDF files (*.pdf)"]
        onAccepted: app.addChapterFiles(selectedFiles)
    }
    Lazy { id: joinLoader; sourceComponent: Component { JoinDialog { here: !win.workOn } } }
    FolderDialog {
        id: joinSetsFolderDialog
        title: "A folder holding sets of files to join (_P1, _P2...)"
        currentFolder: app.lastAddFolder
        onAccepted: app.joinSets.openFolder(selectedFolder)
    }
    Lazy { id: joinSetsLoader; sourceComponent: Component { JoinSetsDialog { here: !win.workOn } } }
    Lazy { id: chapterTableLoader; sourceComponent: Component { ChapterTableDialog {} } }
    Lazy { id: partsPlanLoader; sourceComponent: Component { PartsPlanDialog {} } }
    Connections {   // the parts plan for the whole book (18 Dec 2026): built the first time it opens
        target: app.partsPlan
        function onOpenChanged() {
            if (app.partsPlan.isOpen && partsPlanLoader.item === null) {
                const d = win.need(partsPlanLoader)
                if (!d.visible) d.open()
            }
        }
    }
    Connections {   // built the first time it opens; it opens and closes itself from then on
        target: app.chapterTable
        function onOpenChanged() {
            if (app.chapterTable.isOpen && chapterTableLoader.item === null) {
                const d = win.need(chapterTableLoader)
                if (!d.visible) d.open()
            }
        }
    }
    Connections {
        target: app.joinSets
        function onReady() {
            if (win.workOn && workLoader.item !== null) { workLoader.item.openJoin(true); return }
            if (joinSetsLoader.item === null) { const d = win.need(joinSetsLoader); if (!d.visible) d.open() }
        }
    }
    Connections {   // the dialog opens itself on ready(); if it was not built yet, build and open it
        target: app.joinParts
        function onReady() {
            if (win.workOn && workLoader.item !== null) { workLoader.item.openJoin(false); return }
            if (joinLoader.item === null) { const d = win.need(joinLoader); if (!d.visible) d.open() }
        }
    }

    Lazy {
        id: reviewLoader
        anchors.fill: parent
        z: 50
        needed: want || app.partsEditor.isOpen
        sourceComponent: Component { ReviewView {} }
        onLoaded: if (app.partsEditor.isOpen) item.forceActiveFocus()
    }

    // The new working screen, over the old ones and under Review, which can still open above it.
    // By file name: a type named here would be read at every start, in the installed app too.
    Loader {
        id: workLoader
        objectName: "workLoader"
        anchors.fill: parent
        z: 40
        active: win.workWanted
        visible: win.workOn
        source: win.workWanted ? "WorkView.qml" : ""
        onLoaded: item.keysOn = Qt.binding(function() { return win.workKeys })
    }
    Connections {
        target: workLoader.item
        function onHomeChanged() { Qt.callLater(win.placeBack) }
        function onGoOld(v) { win.showNewScreen(false); if (v >= 0) win.go(v) }
        function onCloseAgain() { Qt.callLater(win.close) }
        function onCutFileIn(folder) { win.splitChapterFile(folder) }
        function onAsk(what) {
            if (what === "addBooks") win.addBooks()
            else if (what === "addFolder") win.addFolder()
            else if (what === "joinParts") win.joinParts()
            else if (what === "joinSets") win.joinSets()
            else if (what === "splitChapterFile") win.splitChapterFile("")
            else if (what === "saveList") saveListDialog.open()
            else if (what === "chooseFolder") { folderDialog.thenExport = false; folderDialog.open() }
            else if (what === "chooseChapterFolder") { app.byChapter.cancelRootChoice(); chapterRootDialog.open() }
            else if (what === "chapterRoot") chapterRootDialog.open()
            else if (what === "splitFolder") splitFolderDialog.open()
        }
    }
    Loader {
        active: app.offersNew
        sourceComponent: Component {
            Item {
                Shortcut {
                    sequence: "F12"
                    enabled: !win.dialogOpen && !existingDialog.visible && !app.partsEditor.isOpen
                    onActivated: win.showNewScreen(!win.newScreen)
                }
            }
        }
    }

    AskDialog {
        id: confirmDialog
        objectName: "confirmExportDialog"
        title: "Export anyway?"
        acceptText: "Export anyway"
        rejectText: "Not yet"
        onAccepted: app.exportNow()
    }
    AskDialog {
        id: existingDialog
        objectName: "existingDialog"
        title: "Already split here"
        property int missing: 0
        width: Math.min(680, win.width - 80)
        acceptText: "Keep both"
        otherText: "Replace"               // the text above says what it overwrites and removes
        secondText: missing > 0 ? "Only the missing " + (missing === 1 ? "file" : missing + " files") : ""
        rejectText: "Cancel"
        onAccepted: app.exportKeepBoth()
        onOther: app.exportReplace()
        onSecond: app.exportMissing()
    }
    AskDialog {
        id: resultDialog
        objectName: "exportResultDialog"
        title: "Export finished"
        acceptText: "Open folder"
        rejectText: "Close"
        onAccepted: app.openOutputFolder()
        bottomPadding: resultNotes.visible ? 24 : 12     // (the empty place for notes adds a gap of 12)
        // What is said goes in the box as before; many notes go in a list that scrolls, so the
        // buttons stay in view. Its height is fixed: one taken from the text can go round in circles.
        function say(what) {
            const cut = what.indexOf("\n\n")
            const many = cut >= 0 && (what.length > 900 || what.split("\n").length > 10)
            text = many ? what.slice(0, cut) : what
            resultNotes.notes = many ? what.slice(cut + 2) : ""
            resultNotes.scrollTo(0)
        }
        ScrollView {
            id: resultNotes
            objectName: "resultNotes"
            property string notes: ""
            visible: notes !== ""
            Layout.fillWidth: true
            Layout.preferredHeight: 260
            clip: true
            contentWidth: availableWidth
            ScrollBar.vertical.policy: ScrollBar.AlwaysOn    // (there is more than fits)
            // the keys scroll it wherever the focus is; the focus itself stays on the box, as before
            function scrollTo(y) {
                contentItem.contentY = Math.max(0, Math.min(y, contentItem.contentHeight - contentItem.height))
            }
            function scrollBy(d) { scrollTo(contentItem.contentY + d) }
            Shortcut { enabled: resultNotes.visible; sequence: "Up"; onActivated: resultNotes.scrollBy(-40) }
            Shortcut { enabled: resultNotes.visible; sequence: "Down"; onActivated: resultNotes.scrollBy(40) }
            Shortcut { enabled: resultNotes.visible; sequence: "PgUp"; onActivated: resultNotes.scrollBy(-240) }
            Shortcut { enabled: resultNotes.visible; sequence: "PgDown"; onActivated: resultNotes.scrollBy(240) }
            Shortcut { enabled: resultNotes.visible; sequence: "Home"; onActivated: resultNotes.scrollTo(0) }
            Shortcut { enabled: resultNotes.visible; sequence: "End"; onActivated: resultNotes.scrollTo(1e9) }
            Label {
                width: resultNotes.availableWidth
                text: resultNotes.notes
                wrapMode: Text.WordWrap
                font.pixelSize: 14
                lineHeight: 1.15
                color: Theme.text
            }
        }
    }
    AskDialog {
        id: errorDialog
        title: "Something went wrong"
        acceptText: "OK"
        rejectText: ""
    }
    AskDialog {
        id: closeDialog
        objectName: "closeDialog"
        property bool toldOfLoss: false        // its words already say that changes would be lost
        acceptText: "Stop and close"           // title, text and rejectText: Backend.closeQuestion
        // Enter keeps working, as Esc does
        Shortcut { sequences: ["Return", "Enter"]; enabled: closeDialog.visible; onActivated: closeDialog.reject() }
        onAccepted: {
            app.cancelExport()
            if (!toldOfLoss && app.unexportedCount > 0 && !app.keepOpenBooks()) {
                unexportedDialog.open()        // edits that could be kept when it asked, and now cannot
                return
            }
            win.closeConfirmed = true
            win.close()
        }
    }
    AskDialog {
        id: unexportedDialog
        objectName: "unexportedDialog"
        title: "Changes not exported"
        text: app.unexportedText
        acceptText: "Close and lose them"
        rejectText: "Keep working"
        onAccepted: { win.closeConfirmed = true; win.close() }
    }
    // "Straighten by hand…" from All pages' or Needs you's menu, or a tilted page's card (2.10)
    StraightenDialog { id: straightenDialog }
    // Remove a book with edits not exported yet: asked first (2.5 A1). Esc = Keep it.
    AskDialog {
        id: removeDialog
        objectName: "removeDialog"
        property int uid: -1
        title: "Remove this book?"
        acceptText: "Remove"
        rejectText: "Keep it"
        onAccepted: app.confirmRemoveBook(uid)
    }
    AskDialog {
        id: reanalyseDialog
        objectName: "reanalyseDialog"
        property int uid: -1
        title: "Find the chapters again?"
        acceptText: "Find them again"
        rejectText: "Keep my changes"
        onAccepted: app.confirmReanalyse(uid)
    }
    AskDialog {
        // first run (audit #5): what Split+ does in three steps, and its own words in plain
        // English; Help > Welcome guide opens it again. Closing it any way = seen.
        id: welcomeDialog
        objectName: "welcomeDialog"
        title: "Welcome to Split+"
        width: Math.min(600, win.width - 80)
        acceptText: "Got it"
        rejectText: ""
        onClosed: app.welcomeClosed()
        Repeater {
            model: app.welcomeSteps
            Label {
                required property int index
                required property string modelData
                Layout.fillWidth: true
                text: (index + 1) + ".  " + modelData
                wrapMode: Text.WordWrap
                font.pixelSize: 14
                color: Theme.text
            }
        }
        Label {
            Layout.topMargin: 6
            text: "Words you will see"
            font.pixelSize: 13
            font.weight: Font.DemiBold
            color: Theme.subtext
        }
        Repeater {
            model: app.welcomeTerms
            Label {
                required property string modelData
                Layout.fillWidth: true
                text: modelData
                wrapMode: Text.WordWrap
                font.pixelSize: 13
                color: Theme.text
            }
        }
    }
    FileDialog {
        id: rescanPicker
        objectName: "gridRescanPicker"
        property bool insert: false
        title: insert ? "Pick the rescanned page(s) to insert after page " + app.currentPage
                      : "Pick the rescan of page " + app.currentPage
        nameFilters: ["PDF or picture (*.pdf *.png *.jpg *.jpeg *.tif *.tiff *.bmp)"]
        onAccepted: insert ? app.insertAfterCurrent(selectedFile) : app.replaceCurrentPage(selectedFile)
    }
    AskDialog {
        id: splitDialog
        objectName: "splitDialog"
        // the number as typed, not the one before it; one that cannot be is put right first, not split
        function enterSplits(ev) {
            if (ev.isAutoRepeat) return
            const n = parseInt(splitSpin.contentItem.text)
            const ok = n >= splitSpin.from && n <= splitSpin.to
            if (!isNaN(n)) splitSpin.value = Math.max(splitSpin.from, Math.min(splitSpin.to, n))
            if (ok) accept()
        }
        width: Math.min(620, win.width - 80)
        title: "Split this chapter"
        text: "“" + app.sectionTitle + "” runs from page " + app.firstPage + " to " + app.lastPage
              + ". The second part starts on:"
        acceptText: "Split here"
        rejectText: "Cancel"
        onAccepted: app.splitSectionAt(splitSpin.value)
        // the page number takes the keys at once: type it, Enter splits (28 Dec 2026)
        onOpened: { splitSpin.forceActiveFocus(); if (splitSpin.contentItem.selectAll) splitSpin.contentItem.selectAll() }
        // the two pages either side of the cut, so nobody has to know the page number (his pick, 19 Dec 2026)
        RowLayout {
            Layout.fillWidth: true
            spacing: 14
            Repeater {
                model: 2
                ColumnLayout {
                    id: side
                    required property int index
                    spacing: 4
                    Label {
                        Layout.fillWidth: true
                        text: side.index === 0 ? "The first part ends on page " + (splitSpin.value - 1)
                                               : "The second part starts on page " + splitSpin.value
                        font.pixelSize: 12
                        font.weight: side.index === 1 ? Font.DemiBold : Font.Normal
                        color: side.index === 1 ? Theme.text : Theme.subtext
                    }
                    PagePicture {
                        objectName: side.index === 0 ? "splitPictureBefore" : "splitPicture"
                        Layout.preferredWidth: 270
                        Layout.preferredHeight: Math.max(180, Math.min(380, win.height - 330))
                        visible: splitDialog.visible
                        bookKey: app.bookKey
                        page: side.index === 0 ? splitSpin.value - 1 : splitSpin.value
                        selectable: false
                    }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            ActionButton {
                objectName: "splitEarlier"
                glyph: "\ue72b"
                text: "Page before"
                enabled: splitSpin.value > splitSpin.from
                onClicked: splitSpin.value -= 1
            }
            SpinBox {
                id: splitSpin
                objectName: "splitSpin"
                background: Rectangle {   // a visible outline (audit 2.9 T1)
                    radius: 5
                    color: Theme.field
                    border.width: 1
                    border.color: splitSpin.activeFocus ? Theme.accent : Theme.fieldEdge
                }
                from: app.firstPage + 1
                to: Math.max(app.firstPage + 1, app.lastPage)
                editable: true
                Layout.preferredWidth: 140
                Keys.onReturnPressed: ev => splitDialog.enterSplits(ev)
                Keys.onEnterPressed: ev => splitDialog.enterSplits(ev)
            }
            ActionButton {
                objectName: "splitLater"
                glyph: "\ue72a"
                text: "Page after"
                enabled: splitSpin.value < splitSpin.to
                onClicked: splitSpin.value += 1
            }
        }
    }
    AskDialog {
        id: aboutDialog
        objectName: "aboutDialog"
        title: app.versionText
        text: "Splits a scanned book into one PDF per chapter, or per paper and marking scheme. "
              + "Chapters are found first; page checks finish in the background. "
              + "Anything in doubt is listed under " + words.needs + ", and every automatic fix can be undone."
        acceptText: "OK"
        rejectText: ""
        Label {
            objectName: "aboutLegal"
            Layout.fillWidth: true
            Layout.maximumWidth: 520
            wrapMode: Text.WordWrap
            color: Theme.subtext
            textFormat: Text.StyledText
            linkColor: Theme.accent
            text: app.legalText + "<br><br>Source code: <a href=\"" + app.sourceUrl + "\">"
                  + app.sourceUrl + "</a>"
            onLinkActivated: (link) => Qt.openUrlExternally(link)
        }
    }
    Lazy { id: shortcutsLoader; sourceComponent: Component { AskDialog {
        objectName: "shortcutsDialog"
        title: "Keyboard shortcuts"
        width: Math.min(900, win.width - 80)
        acceptText: "OK"
        rejectText: ""
        GridLayout {
            Layout.fillWidth: true
            columns: 4
            columnSpacing: 14
            rowSpacing: 2          // every line must fit a 640 px high window
            Repeater {
                model: [
                    ["Alt", "Key tips: letters for tabs and commands"],
                    ["Ctrl+O", "Add books"], ["Ctrl+Shift+O", "Add a folder"],
                    ["Ctrl+E", "Export"], ["F8", "Next question"],
                    ["F5", "Find the chapters again"], ["Shift+F5", "Stop finding them"],
                    ["Ctrl+W", "Remove the book"], ["Alt+Up / Down", "Previous / next book"], ["Alt+Left / Right", "All pages: move the page earlier / later"],
                    ["Ctrl+N", "All pages: a chapter starts here / not a start"],
                    ["Ctrl+1 … 5", "Chapters, All pages, Check (Questions), History, By chapter"],
                    ["Ctrl+6, Ctrl+7", "Check: Auto fixes, Bad pages (Ctrl+Tab: next tab)"],
                    ["Ctrl+Up / Down", "Previous / next chapter"],
                    ["Ctrl+Left / Right", "Start a page earlier / later"],
                    ["Ctrl+Shift+Left / Right", "End a page earlier / later"],
                    ["Ctrl+Enter", "Looks right"], ["Ctrl+J", "Join with the next"], ["Ctrl+Shift+J", "Join PDF files into one"], ["Ctrl+Shift+P", "Cut a chapter file into parts"], ["Ctrl+T", "Chapter table: type the start pages"],
                    ["Ctrl+R", "Turn the page (or the picked pages) right"], ["Ctrl+Shift+R", "Turn left"],
                    ["Ctrl+U", "Turn upside down"], ["Ctrl+A / Esc", "All pages: pick all / none"],
                    ["Ctrl+F1", "Show or hide the ribbon"], ["Ctrl+B", "Fold the left panel"],
                    ["Ctrl+Shift+L", "Light or dark look"],
                    ["F2", "Rename the chapter or part"], ["Ctrl+Z", "Undo"], ["Ctrl+Y", "Redo"],
                    ["Menu / Shift+F10", "The right-click menu"], ["F6", "Show or hide the page panel"],
                    ["Up / Down", "Previous / next chapter or part"], ["Right / Left", "Show / hide its parts"],
                    ["Part picked", "Ctrl+arrows, Enter, J then act on that part"],
                    ["F9", "Review: every chapter, its questions and its parts (Enter, Delete, arrows, 1-9, Esc; Shift+Up / Down moves a part line)"],
                    ["Ctrl+P", "Review at the chapter picked: split it into parts (1-9 name, Delete removes)"],
                    ["F1", "This list"]
                ]
                delegate: RowLayout {
                    required property var modelData
                    Layout.columnSpan: modelData[0] === "Alt" || modelData[0].indexOf("…") >= 0 || modelData[1].length > 60 ? 4 : 2
                    Layout.fillWidth: true
                    spacing: 10
                    Rectangle {
                        implicitWidth: keyLabel.implicitWidth + 12
                        implicitHeight: 20
                        radius: 4
                        color: Theme.sunken
                        border.color: Theme.line
                        Label {
                            id: keyLabel
                            anchors.centerIn: parent
                            text: modelData[0]
                            font.family: Theme.monoFont
                            font.pixelSize: 12
                            color: Theme.text
                        }
                    }
                    Label {
                        Layout.fillWidth: true
                        text: modelData[1]
                        objectName: "shortcutText"
                        wrapMode: Text.WordWrap      // a long line wraps; nothing is cut off
                        font.pixelSize: 13
                        color: Theme.subtext
                    }
                }
            }
        }
    } } }

    // short notices
    Popup {
        id: toast
        objectName: "toast"
        readonly property real left: sidebar.width
        readonly property real room: parent.width - left
        x: left + (room - width) / 2      // in the middle of what is right of the panel
        // Review has its question at the top and its buttons at the bottom: the notice stands above
        // the buttons, over the foot of the page (at the top it covered "Yes" for 7 s, 28 Dec 2026)
        y: parent.height - height - (app.partsEditor.isOpen ? 62 : 28)
        // never wider than that space: a long notice ran off the right edge (24 Dec 2026)
        width: Math.min(implicitWidth, room - 40)
        padding: 14
        // NOT CloseOnEscape: Qt blocks every window shortcut while a popup that
        // closes on Esc is open, so each notice (4.5 s) killed Ctrl+Z, F2, Ctrl+J... (8 Dec 2026)
        closePolicy: Popup.CloseOnPressOutside
        property alias text: toastLabel.text
        background: Rectangle { radius: 8; color: Theme.toast }
        Label {
            id: toastLabel
            color: "white"
            font.pixelSize: 14
            wrapMode: Text.WordWrap
            width: Math.min(implicitWidth, toast.room - 68)
        }
        Timer { id: toastTimer; objectName: "toastTimer"; onTriggered: toast.close()
                // time to read it: a long one stays up to 12 s
                interval: Math.min(12000, Math.max(4500, toastLabel.text.length * 55)) }
        onOpened: toastTimer.restart()
    }
    Connections {
        target: app
        function onMessage(text) { win.showToast(text) }
        function onAskOutputFolder() { folderDialog.thenExport = true; folderDialog.open() }
        // with the new screens in front their own export check says all of this (app.exportCheck.takes)
        function onConfirmExport(text) { if (app.exportCheck.takes) return; confirmDialog.text = text; confirmDialog.open() }
        function onBatchFinished(text) {
            if (app.exportCheck.takes) return
            resultDialog.title = "Export all ready books"
            resultDialog.say(text)
            resultDialog.acceptText = app.lastExportFolder !== "" ? "Open last folder" : ""
            resultDialog.open()
        }
        function onAskExisting(text, missing) { if (app.exportCheck.takes) return; existingDialog.text = text; existingDialog.missing = missing; existingDialog.open() }
        function onStraightenAsked(page, start, note) {
            if (win.workOn && workLoader.item !== null) { workLoader.item.straighten(page, start, note); return }
            straightenDialog.openFor(page, start, note)
        }
        function onRemoveAsked(uid, text) {
            if (win.workOn && workLoader.item !== null) { workLoader.item.askRemove(uid, text); return }
            removeDialog.uid = uid; removeDialog.text = text; removeDialog.open()
        }
        function onReanalyseAsked(uid, text) {
            if (win.workOn && workLoader.item !== null) { workLoader.item.askAgain(uid, text); return }
            reanalyseDialog.uid = uid; reanalyseDialog.text = text; reanalyseDialog.open()
        }
        function onWelcomeAsked() { if (!win.workOn) welcomeDialog.open() }
        function onExportFinished(text, ok) {
            if (app.exportCheck.takes) return
            // the folder opened itself; several notes stay in the box until he has read them
            if (ok && app.openAfterExport && text.indexOf("\n") < 0) { win.showToast(text); return }
            resultDialog.title = ok ? "Export finished" : "Export did not finish"
            resultDialog.say(text)
            resultDialog.acceptText = app.lastExportFolder !== "" ? "Open folder" : ""
            resultDialog.open()
        }
        function onErrorShown(text) { errorDialog.text = text; errorDialog.open() }
        function onRaiseWindow() { win.raise(); win.requestActivate() }
    }
    Connections {
        target: app.folderScan
        function onChanged() {
            if (app.folderScan.state === "scanning" && !win.workOn) win.openFolderScan()
        }
        function onReady() { if (!win.workOn) win.openFolderScan() }     // (the new screens show it themselves)
    }
    Connections {
        target: app.byChapter
        function onAskRoot() { chapterRootDialog.open() }
        function onFinished(text, folder) {
            if (win.workOn && workLoader.item !== null && workLoader.item.showsByChapter) return      // said there
            chaptersResultDialog.text = text
            chaptersResultDialog.folder = folder
            chaptersResultDialog.open()
        }
    }
}
