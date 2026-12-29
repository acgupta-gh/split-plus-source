import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The ribbon, after PDFrig's: tab names with an accent underline on the one in
// front, a row of labelled groups under it (large buttons for a group's main
// command, small ones stacked beside them). Alt shows key tips; Ctrl+F1, a
// double-click on a tab or the arrow at the end of the tab row collapses it to
// the tab names, and a tab pressed then drops its row over the page until a
// command runs. Every command calls `app`; nothing here decides anything.
Rectangle {
    id: ribbon
    objectName: "ribbon"
    property int current: 0
    readonly property bool collapsed: app.ribbonCollapsed
    property bool compact: false
    readonly property var tabs: [
        { key: "home", label: "Home", tip: "H" },
        { key: "chapters", label: app.modeLabel === "Chapters" ? "Chapters" : "Papers", tip: "C" },
        { key: "pages", label: "Pages", tip: "P" },
        { key: "output", label: "Output", tip: "O" },
        { key: "help", label: "Help", tip: "Y" }
    ]
    signal addBooks()
    signal addFolder()
    signal joinParts()
    signal joinSets()
    signal splitChapterFile()
    signal chooseOutputFolder()
    signal splitAsk()
    signal showShortcuts()
    signal showAbout()
    signal showView(int view)
    signal newScreen()                   // the Preview only: the new working screen
    signal pickRescan(bool insert)       // Main asks for the rescan's file
    signal turnPages(int degrees)        // Main turns the picked pages (All pages) or the page in view
    property int view: 0                 // the place in front (6 = All pages)
    readonly property bool partFront: view === 0 && app.partView.selected     // Join acts on the part, as Ctrl+J
    readonly property bool turnsPicked: view === 6 && app.pickedCount > 0

    color: Theme.raised
    implicitHeight: tabRow.height + (collapsed ? 0 : bodyHolder.height) + 1
    z: 20

    function selectTab(i) {
        current = i
        if (collapsed) drop.open()
    }
    // All pages brings the Pages tab in front, and leaving it the tab that was there before
    // (unless he chose another one himself meanwhile). A folded ribbon stays as it is.
    property int tabBefore: -1
    onViewChanged: {
        if (view === 6) { if (current !== 2) { tabBefore = current; current = 2 } }
        else if (tabBefore >= 0) { if (current === 2) current = tabBefore; tabBefore = -1 }
    }
    function commandDone() { if (drop.opened) drop.close() }
    // "More" on the Output tab. A press outside the panel closes it, its own button included:
    // the click that ends that press (however slow) must not open it again.
    property bool moreWasOpen: false
    function toggleMore() {
        const was = moreWasOpen
        moreWasOpen = false
        if (more.visible) { more.close(); return }
        if (was) return
        more.x = Math.max(8, Math.min(moreButton.mapToItem(ribbon, 0, 0).x, ribbon.width - more.width - 10))
        more.open()
    }
    function findTip(item, letter) {
        if (!item) return null
        for (var i = 0; i < item.children.length; i++) {
            var c = item.children[i]
            if (c.keyTip === letter && c.visible && c.enabled && typeof c.activate === "function") return c
            var r = findTip(c, letter)
            if (r) return r
        }
        return null
    }
    function wire(item) {
        for (var i = 0; i < item.children.length; i++) {
            var c = item.children[i]
            if (c.ran !== undefined && typeof c.ran.connect === "function") c.ran.connect(ribbon.commandDone)
            wire(c)
        }
    }

    Connections {
        target: keyTips
        function onTipPressed(letter) {
            if (keyTips.level === 1) {
                for (var i = 0; i < ribbon.tabs.length; i++) {
                    if (ribbon.tabs[i].tip === letter) {
                        ribbon.selectTab(i)
                        keyTips.setLevel(2)
                        return
                    }
                }
                keyTips.setLevel(0)
            } else if (keyTips.level === 2) {
                var c = (more.visible ? ribbon.findTip(moreBody, letter) : null)
                        || ribbon.findTip(stack.children[ribbon.current], letter)
                keyTips.setLevel(0)
                if (c) { c.activate(); ribbon.commandDone() }
                if (c === moreButton && more.visible) keyTips.setLevel(2)    // on to the letters inside it
            }
        }
        function onLevelChanged() {
            if (keyTips.level === 0 && drop.opened && !drop.keepOpen) drop.close()
        }
    }

    // ---- the tab row
    Item {
        id: tabRow
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: 38
        z: 2   // the tab key tips hang over the row below

        Row {
            id: tabButtons
            anchors { left: parent.left; leftMargin: 10; bottom: parent.bottom }
            height: parent.height
            spacing: 2
            Repeater {
                model: ribbon.tabs
                delegate: AbstractButton {
                    id: tab
                    required property var modelData
                    required property int index
                    objectName: "tab_" + modelData.key
                    readonly property bool active: ribbon.current === index
                    height: tabButtons.height
                    width: tabText.implicitWidth + 24
                    hoverEnabled: true
                    focusPolicy: Qt.NoFocus
                    text: modelData.label
                    Accessible.role: Accessible.PageTab
                    contentItem: Text {
                        id: tabText
                        text: tab.text
                        font.pixelSize: 14
                        font.weight: tab.active ? Font.DemiBold : Font.Normal
                        color: tab.active || tab.hovered ? Theme.text : Theme.subtext
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Item {
                        Rectangle {
                            anchors { left: parent.left; right: parent.right; bottom: parent.bottom
                                      leftMargin: 8; rightMargin: 8 }
                            height: 3
                            radius: 1.5
                            color: tab.active && !(ribbon.collapsed && !drop.opened) ? Theme.accent : "transparent"
                        }
                    }
                    onClicked: ribbon.selectTab(index)
                    onDoubleClicked: { app.setRibbonCollapsed(!ribbon.collapsed); drop.close() }
                    KeyTip {
                        tip: tab.modelData.tip
                        visible: !!keyTips && keyTips.level === 1
                        x: (tab.width - width) / 2
                        y: tab.height - 8          // under the name, as PDFrig's
                    }
                }
            }
        }

        // right end: export progress, an update, and the collapse arrow
        RowLayout {
            anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
            spacing: 10
            RowLayout {
                visible: app.exporting
                spacing: 8
                Label {
                    objectName: "ribbonExportText"
                    text: app.exportStage === "Stopping…" ? "Stopping…"
                          : "Exporting " + app.exportBookName + " · " + Math.round(app.exportProgress * 100) + "%"
                    font.pixelSize: 13
                    color: Theme.subtext
                    elide: Text.ElideRight
                    Layout.maximumWidth: 300
                }
                ProgressBar {
                    Layout.preferredWidth: 110
                    from: 0; to: 1
                    value: app.exportProgress
                }
                ActionButton {
                    objectName: "cancelExportButton"
                    implicitHeight: 26
                    text: "Cancel"
                    onClicked: app.cancelExport()
                }
            }
            ActionButton {
                objectName: "updateButton"
                visible: app.updateButtonText !== ""
                implicitHeight: 26
                glyph: ""
                text: app.updateButtonText
                enabled: app.updateState === "available"
                onClicked: app.installUpdate()
            }
            // Undo and Redo, always in view whatever tab or place is in front (his pick, 19 Dec 2026:
            // Undo was on four places' own rows, Redo nowhere)
            RowLayout {
                spacing: 2
                RibbonButton {
                    objectName: "undoButton"
                    glyph: "\uE7A7"; text: "Undo"
                    implicitHeight: 26
                    shortcut: "Ctrl+Z"
                    hint: app.undoText !== "" ? app.undoText + "." : "Nothing to undo yet."
                    enabled: app.undoText !== ""
                    onClicked: app.undoEdit()
                }
                RibbonButton {
                    objectName: "redoButton"
                    glyph: "\uE7A6"; text: "Redo"
                    implicitHeight: 26
                    shortcut: "Ctrl+Y"
                    hint: app.redoText !== "" ? app.redoText + "." : "Nothing to redo."
                    enabled: app.redoText !== ""
                    onClicked: app.redoEdit()
                }
            }
            Loader {
                active: app.offersNew
                visible: active
                sourceComponent: Component {
                    ActionButton {
                        objectName: "newScreenButton"
                        implicitHeight: 26
                        text: "New screens (F12)"
                        focusPolicy: Qt.NoFocus
                        onClicked: ribbon.newScreen()
                    }
                }
            }
            // the look switch, where Tax+ keeps its own: top right, one click
            ToolButton {
                objectName: "themeSwitch"
                implicitWidth: 30
                implicitHeight: 26
                focusPolicy: Qt.NoFocus
                contentItem: Icon {
                    glyph: app.darkLook ? "" : ""   // sun to go light, moon to go dark
                    size: 14
                    color: Theme.subtext
                }
                background: Rectangle { radius: 4; color: parent.hovered ? Theme.hover : "transparent" }
                ToolTip.visible: hovered
                ToolTip.text: app.darkLook ? "Light look (Ctrl+Shift+L)" : "Dark look (Ctrl+Shift+L)"
                Accessible.name: app.darkLook ? "Light look" : "Dark look"
                onClicked: app.setDarkLook(!app.darkLook)
            }
            // the page panel on the right (F6)
            ToolButton {
                objectName: "pagePanelSwitch"
                implicitWidth: 30
                implicitHeight: 26
                focusPolicy: Qt.NoFocus
                checkable: false
                contentItem: Icon {
                    glyph: ""      // dock right
                    size: 14
                    color: app.pagePanelOpen ? Theme.accent : Theme.subtext
                }
                background: Rectangle { radius: 4; color: parent.hovered ? Theme.hover : "transparent" }
                ToolTip.visible: hovered
                ToolTip.text: app.pagePanelOpen ? "Hide the page panel (F6)" : "Show pages on the right (F6)"
                Accessible.name: "Page panel"
                onClicked: app.setPagePanelOpen(!app.pagePanelOpen)
            }
            ToolButton {
                objectName: "collapseRibbonButton"
                implicitWidth: 28
                implicitHeight: 26
                focusPolicy: Qt.NoFocus
                contentItem: Icon {
                    glyph: ribbon.collapsed ? "" : ""
                    size: 11
                    color: Theme.subtext
                }
                background: Rectangle { radius: 4; color: parent.hovered ? Theme.hover : "transparent" }
                ToolTip.visible: hovered
                ToolTip.text: ribbon.collapsed ? "Always show the ribbon (Ctrl+F1)" : "Show tab names only (Ctrl+F1)"
                onClicked: { app.setRibbonCollapsed(!ribbon.collapsed); drop.close() }
            }
        }
    }

    // ---- the row of the tab in front
    Item {
        id: bodyHolder
        anchors { left: parent.left; right: parent.right; top: tabRow.bottom }
        height: 92
        visible: !ribbon.collapsed
        Rectangle { anchors { left: parent.left; right: parent.right; top: parent.top } height: 1; color: Theme.lineSoft }
    }
    Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 1; color: Theme.line }

    Popup {
        id: drop
        property bool keepOpen: false
        y: tabRow.height
        width: ribbon.width
        height: 93
        padding: 0
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        background: Rectangle {
            color: Theme.raised
            border.color: Theme.line
        }
    }

    // ---- Output > More: the settings chosen once (each saves at once; Esc, Close or a click outside closes)
    Popup {
        id: more
        objectName: "morePanel"
        y: ribbon.height - 4
        padding: 16
        focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle {
            radius: 8
            color: Theme.card
            border.color: Theme.line
        }
        component MoreTitle: Label {
            font.pixelSize: 12
            font.weight: Font.DemiBold
            color: Theme.subtext
            Layout.bottomMargin: 2
        }
        contentItem: ColumnLayout {
            id: moreBody
            objectName: "moreBody"
            spacing: 12
            RowLayout {
                spacing: 28
                ColumnLayout {
                    Layout.alignment: Qt.AlignTop
                    spacing: 6
                    MoreTitle { text: "What is saved" }
                    RibbonCheck {
                        objectName: "subsectionFilesCheck"
                        text: "Parts as files"
                        keyTip: "R"
                        checked: app.subsectionFiles
                        hint: "Also save each part of a chapter (MCQs, short answers...) as a file of its own. The same as the button Export chapters + parts."
                        onChangedByHim: function(on) { app.setSubsectionFiles(on) }
                    }
                    RibbonCheck {
                        objectName: "frontMatterCheck"
                        text: "Front matter too"
                        keyTip: "M"
                        checked: app.includeFrontMatter
                        hint: "Also export the cover and contents pages as a file."
                        onChangedByHim: function(on) { app.setIncludeFrontMatter(on) }
                    }
                }
                ColumnLayout {
                    Layout.alignment: Qt.AlignTop
                    spacing: 6
                    MoreTitle { text: "Inside each file" }
                    RibbonCheck {
                        objectName: "bookmarksCheck"
                        text: "Bookmarks"
                        keyTip: "B"
                        checked: app.bookmarks
                        enabled: app.bookmarksSupported
                        hint: "A clickable outline in every file: its parts (MCQs, answers...), or the paper and its marking scheme."
                        onChangedByHim: function(on) { app.setBookmarks(on) }
                    }
                    RibbonCheck {
                        objectName: "searchableTextCheck"
                        text: "Searchable text"
                        keyTip: "T"
                        checked: app.searchableText
                        hint: "Adds invisible text to scanned pages so they can be searched. Takes about 0.1 to 0.3 s a page."
                        onChangedByHim: function(on) { app.setSearchableText(on) }
                    }
                    RibbonCombo {
                        objectName: "midPage"
                        boxWidth: 172
                        popupWidth: 330
                        shortModel: ["Shared page: cut", "Shared page: whole"]
                        keyTip: "D"
                        model: app.midPageOptions
                        currentIndex: app.midPageIndex
                        hint: "When a chapter starts part-way down a page: cut the page at the line (text stays selectable), or put the whole page in both files."
                        onActivated: function(i) { app.setMidPage(i) }
                    }
                }
                ColumnLayout {
                    Layout.alignment: Qt.AlignTop
                    spacing: 6
                    MoreTitle { text: "Folders" }
                    RibbonCheck {
                        objectName: "cocFoldersCheck"
                        text: "Class folders"
                        keyTip: "C"
                        checked: app.cocFolders
                        hint: "Only for books named class_WB_type_publisher_year, like 11A_WB_TB_ABC_2025-26: "
                              + "they go into <class>\\<type>\\<book> folders (11A\\TB\\…). Other books are not affected."
                        onChangedByHim: function(on) { app.setCocFolders(on) }
                    }
                    RibbonCheck {
                        objectName: "partFoldersCheck"
                        text: "Part folders"
                        keyTip: "G"
                        checked: app.partFolders
                        enabled: app.partFoldersSupported
                        hint: app.partFoldersSupported
                              ? "A book with Parts (Part A, Part B...): one folder for each Part."
                              : "One folder for each Part of a book: comes with the next engine update."
                        onChangedByHim: function(on) { app.setPartFolders(on) }
                    }
                    RibbonCombo {
                        objectName: "partLayout"
                        boxWidth: 172
                        popupWidth: 370
                        shortModel: ["Parts: by chapter", "Parts: by part", "Parts: both ways"]
                        keyTip: "H"
                        model: app.partLayoutOptions
                        currentIndex: app.partLayoutIndex
                        hint: "Where the part files go when parts are saved as files. By chapter: one folder for each chapter, "
                              + "with its parts. By part: one folder for each part, for example MCQs, with a file for each chapter. "
                              + "Both: every part file is there twice."
                        onActivated: function(i) { app.setPartLayout(i) }
                    }
                    RibbonCheck {
                        objectName: "indexFileCheck"
                        text: "Index file"
                        keyTip: "X"
                        checked: app.indexFile
                        hint: "An Index.pdf and Index.csv listing every file with its title and source pages."
                        onChangedByHim: function(on) { app.setIndexFile(on) }
                    }
                }
                ColumnLayout {
                    Layout.alignment: Qt.AlignTop
                    spacing: 6
                    MoreTitle { text: "After export" }
                    RibbonCheck {
                        objectName: "openAfterExportCheck"
                        text: "Open the folder"
                        keyTip: "A"
                        checked: app.openAfterExport
                        hint: "When an export finishes, open the book's folder in Explorer."
                        onChangedByHim: function(on) { app.setOpenAfterExport(on) }
                    }
                    RibbonCombo {
                        objectName: "ifSplitCombo"
                        caption: "Already split"
                        boxWidth: 190
                        keyTip: "L"
                        model: app.ifSplitOptions
                        currentIndex: app.ifSplitIndex
                        hint: "When the book's folder already has files from an earlier split."
                        onActivated: function(i) { app.setIfSplit(i) }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Label {
                    Layout.fillWidth: true
                    text: "Saved as you change them, for every book."
                    font.pixelSize: 12
                    color: Theme.faint
                }
                ActionButton {
                    objectName: "moreClose"
                    implicitHeight: 28
                    text: "Close"
                    onClicked: more.close()
                }
            }
        }
    }

    Flickable {
        id: flick
        parent: ribbon.collapsed ? drop.contentItem : bodyHolder
        anchors.fill: parent
        anchors.topMargin: 1
        contentWidth: Math.max(width, (stack.children[ribbon.current] ? stack.children[ribbon.current].implicitWidth : 0) + 16)
        contentHeight: height
        clip: true
        flickableDirection: Flickable.HorizontalFlick
        boundsBehavior: Flickable.StopAtBounds
        interactive: contentWidth > width
        ScrollBar.horizontal: ScrollBar { policy: flick.interactive ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }

        StackLayout {
            id: stack
            x: 6
            y: 0
            height: 90
            currentIndex: ribbon.current
            Component.onCompleted: ribbon.wire(stack)

            // ---------------------------------------------------------- Home
            Row {
                objectName: "pane_home"
                RibbonGroup {
                    label: "Add"
                    RibbonButton {
                        objectName: "ribbonAddBooks"
                        large: true; glyph: ""; text: "Add books"
                        keyTip: "A"; shortcut: "Ctrl+O"
                        hint: "Pick one or more PDF books. Several at once are worked on one after another."
                        onClicked: ribbon.addBooks()
                    }
                    RibbonButton {
                        objectName: "ribbonAddFolder"
                        large: true; glyph: ""; text: "Add folder"
                        keyTip: "F"; shortcut: "Ctrl+Shift+O"
                        hint: "Every PDF in a folder and its subfolders, with duplicates marked before you choose."
                        onClicked: ribbon.addFolder()
                    }
                    ColumnLayout {       // 2.7: Join only is a tool of its own, one set or many
                        spacing: 1
                        RibbonButton {
                            objectName: "ribbonJoinParts"
                            glyph: ""; text: "Join PDFs"; compact: ribbon.compact
                            keyTip: "J"; shortcut: "Ctrl+Shift+J"
                            hint: "Pick PDF files (a book scanned in parts, or any PDFs): Split+ joins them into one, "
                                  + "then finds its chapters, or just saves the one PDF where you choose. "
                                  + "Your files are not changed."
                            enabled: !app.joinParts.working && !app.joinSets.working
                            onClicked: ribbon.joinParts()
                        }
                        RibbonButton {
                            objectName: "ribbonJoinSets"
                            glyph: ""; text: "Join sets in a folder"; compact: ribbon.compact
                            keyTip: "G"
                            hint: "Every set of files named _P1, _P2 (or Part 1, Vol 1) in a folder, joined in one run: "
                                  + "you tick the sets and name each joined PDF. Nothing is split and nothing is "
                                  + "written over."
                            enabled: !app.joinParts.working && !app.joinSets.working
                            onClicked: ribbon.joinSets()
                        }
                    }
                    RibbonButton {
                        objectName: "ribbonChapterFile"
                        large: true; glyph: ""; text: "Cut a chapter file"
                        keyTip: "C"; shortcut: "Ctrl+Shift+P"
                        hint: "A chapter (or part) file you split before: cut it into parts (MCQs, Exercise...). "
                              + "The parts go to a new folder beside it; the file itself is not changed."
                        onClicked: ribbon.splitChapterFile()
                    }
                }
                RibbonGroup {
                    label: "Book"
                    ColumnLayout {
                        spacing: 1
                        RibbonButton {
                            objectName: "ribbonReanalyse"
                            glyph: ""; text: "Find chapters again"; compact: ribbon.compact
                            keyTip: "R"; shortcut: "F5"
                            hint: app.terms.reanalyse
                            enabled: app.hasBook && !app.exporting && !app.bookHeld
                            onClicked: app.reanalyse()
                        }
                    }
                }
                RibbonGroup {
                    label: "Joined"
                    visible: app.bookJoined
                    RibbonButton {
                        objectName: "ribbonSaveJoined"
                        large: true; glyph: ""; text: "Save joined book"
                        keyTip: "B"
                        hint: "Saves this joined book as one PDF beside its parts. Nothing there is overwritten."
                        enabled: app.bookJoined && !app.savingJoined && !app.analysing
                        onClicked: app.saveJoinedBook()
                    }
                }
                RibbonGroup {
                    label: "Check"
                    RibbonButton {
                        objectName: "ribbonReview"
                        large: true; glyph: "\uE8A7"; text: words.review
                        keyTip: "V"; shortcut: "F9"
                        hint: "Go through every chapter, its pages large: answer its questions (Enter = yes, Delete = no), put its start (← →) or name right, click where its parts begin. Esc = done."
                        enabled: app.hasPlan
                        onClicked: app.partsEditor.openSelected()
                    }
                }
                RibbonGroup {
                    label: "Export"
                    separator: false
                    RibbonButton {
                        objectName: "exportButton"
                        large: true; accent: true; glyph: ""
                        text: app.exportLabel
                        keyTip: "E"; shortcut: "Ctrl+E"
                        hint: !app.hasPlan ? "" : (app.partsChosen ? "Chapters and their parts" : "Writes " + app.planSummary) + ", to " + app.exportTarget + (app.canMakeParts ? ". The bar over the chapter list has a button for each way." : "")
                        enabled: app.exportEnabled
                        onClicked: app.requestExport()
                    }
                    ColumnLayout {
                        spacing: 1
                        RibbonButton {
                            objectName: "ribbonExportAll"
                            glyph: "\uE8F1"; text: "Export all ready (" + app.readyCount + ")"; compact: ribbon.compact
                            keyTip: "Y"
                            hint: "Exports, one after another, every book with nothing left in doubt. Books that still have questions are skipped and listed."
                            enabled: app.readyCount > 0 && !app.exporting
                            onClicked: app.exportAllReady()
                        }
                        RibbonButton {
                            objectName: "ribbonCancelExport"
                            glyph: ""; text: "Cancel export"; compact: ribbon.compact
                            keyTip: "X"
                            enabled: app.exporting
                            onClicked: app.cancelExport()
                        }
                    }
                }
            }

            // ------------------------------------------------------ Chapters
            Row {
                objectName: "pane_chapters"
                // Start / end earlier or later, the name, "Looks right", leave out and join with the one
                // before are in the panel beside the list, on right-click and on their keys
                // (19 Dec 2026, his pick: one place and one name for each job)
                RibbonGroup {
                    label: "Chapters"
                    RibbonButton {
                        objectName: "ribbonChapterTable"
                        large: true; glyph: "\uE8FD"; text: "Chapter table"
                        keyTip: "T"; shortcut: "Ctrl+T"
                        hint: "All chapters in one table: type the page each one starts on."
                        enabled: app.hasPlan && !app.isChapterFile
                        onClicked: app.chapterTable.open()
                    }
                    ColumnLayout {
                        spacing: 1
                        RibbonButton {
                            objectName: "ribbonSplit"
                            glyph: ""; text: "Split in two…"; compact: ribbon.compact
                            keyTip: "S"
                            hint: "Cut this chapter into two files at a page you choose."
                            enabled: app.canSplit
                            onClicked: ribbon.splitAsk()
                        }
                        RibbonButton {
                            objectName: "ribbonJoin"
                            glyph: ""; text: "Join with next"; compact: ribbon.compact
                            keyTip: "J"; shortcut: "Ctrl+J"
                            hint: ribbon.partFront ? "This part and the one after it become one part."
                                                   : "This chapter and the one after it become one file."
                            enabled: ribbon.partFront ? app.partView.canMoveEnd : app.canMerge
                            onClicked: ribbon.partFront ? app.partView.joinNext() : app.mergeWithNext()
                        }
                    }
                }
                RibbonGroup {
                    label: "Look through"
                    separator: false
                    RibbonButton {
                        objectName: "ribbonReviewChapter"
                        large: true; glyph: "\uE8A7"; text: words.review
                        keyTip: "V"; shortcut: "F9"
                        hint: "Go through every chapter, its pages large: answer its questions (Enter = yes, Delete = no), put its start (← →) or name right, click where its parts begin. Esc = done."
                        enabled: app.hasPlan
                        onClicked: app.partsEditor.openSelected()
                    }
                    RibbonButton {
                        objectName: "ribbonPartsPlan"
                        large: true; glyph: "\uE8FD"; text: "Parts for the whole book"
                        keyTip: "W"
                        hint: "Every kind of part in the book (MCQs, exercises…) in one list: name each once, and choose which are cut into files."
                        enabled: app.hasPlan && !app.isChapterFile && app.canMakeParts
                        onClicked: app.partsPlan.open()
                    }
                }
            }

            // --------------------------------------------------------- Pages
            Row {
                objectName: "pane_pages"
                RibbonGroup {
                    label: "Page"
                    ColumnLayout {
                        Layout.preferredWidth: 104
                        spacing: 0
                        Label {
                            objectName: "ribbonCurrentPage"
                            text: ribbon.turnsPicked ? app.pickedCount + (app.pickedCount === 1 ? " page" : " pages")
                                  : app.currentPage > 0 ? "Page " + app.currentPage : "No page"
                            font.family: Theme.displayFont
                            font.pixelSize: 20
                            font.weight: Font.DemiBold
                            color: app.currentPage > 0 ? Theme.text : Theme.faint
                        }
                        Label {
                            Layout.preferredWidth: 104
                            text: ribbon.turnsPicked ? "picked in All pages"
                                  : app.currentPage > 0
                                  ? (app.pageLeftOut ? "left out" : app.pageRotation ? "turned " + app.pageRotation + "°" : "as scanned")
                                  : "click a page picture"
                            wrapMode: Text.WordWrap
                            font.pixelSize: 12
                            color: Theme.subtext
                        }
                    }
                }
                RibbonGroup {
                    label: "Turn"
                    RibbonButton {
                        objectName: "ribbonTurnRight"
                        large: true; glyph: ""; text: "Turn right"
                        keyTip: "R"; shortcut: "Ctrl+R"
                        enabled: app.currentPage > 0 || ribbon.turnsPicked
                        onClicked: ribbon.turnPages(90)
                    }
                    ColumnLayout {
                        spacing: 1
                        RibbonButton {
                            objectName: "ribbonTurnLeft"
                            glyph: ""; flip: true; text: "Turn left"; compact: ribbon.compact
                            keyTip: "L"; shortcut: "Ctrl+Shift+R"
                            enabled: app.currentPage > 0 || ribbon.turnsPicked
                            onClicked: ribbon.turnPages(270)
                        }
                        RibbonButton {
                            objectName: "ribbonTurn180"
                            glyph: ""; text: "Upside down"; compact: ribbon.compact
                            keyTip: "U"; shortcut: "Ctrl+U"
                            enabled: app.currentPage > 0 || ribbon.turnsPicked
                            onClicked: ribbon.turnPages(180)
                        }
                    }
                }
                RibbonGroup {
                    label: "Order in the file"
                    ColumnLayout {
                        spacing: 1
                        RibbonButton {
                            objectName: "ribbonMoveEarlier"
                            glyph: "\uE72B"; text: "Move earlier"; compact: ribbon.compact
                            keyTip: "E"; shortcut: "Alt+Left"
                            hint: "This page goes one place earlier in its chapter's file."
                            enabled: app.currentPage > 0
                            onClicked: app.movePageBy(-1)
                        }
                        RibbonButton {
                            objectName: "ribbonMoveLater"
                            glyph: "\uE72A"; text: "Move later"; compact: ribbon.compact
                            keyTip: "M"; shortcut: "Alt+Right"
                            hint: "This page goes one place later in its chapter's file."
                            enabled: app.currentPage > 0
                            onClicked: app.movePageBy(1)
                        }
                    }
                }
                RibbonGroup {
                    label: "Leave out"
                    ColumnLayout {
                        spacing: 1
                        RibbonButton {
                            objectName: "ribbonLeaveOut"
                            glyph: "\uE711"; text: ribbon.turnsPicked ? "Leave pages out" : "Leave page out"; compact: ribbon.compact
                            keyTip: "O"
                            hint: "Not written to any file. The book PDF is not changed."
                            enabled: ribbon.turnsPicked || (app.currentPage > 0 && !app.pageLeftOut)
                            onClicked: ribbon.turnsPicked ? app.leaveOutPicked(true) : app.leaveOutPage()
                        }
                        RibbonButton {
                            objectName: "ribbonKeep"
                            glyph: "\uE73E"; text: ribbon.turnsPicked ? "Keep pages" : "Keep page"; compact: ribbon.compact
                            keyTip: "K"
                            hint: "A page left out goes back into its file."
                            enabled: ribbon.turnsPicked || (app.currentPage > 0 && app.pageLeftOut)
                            onClicked: ribbon.turnsPicked ? app.leaveOutPicked(false) : app.keepPage()
                        }
                    }
                }
                // these were on a right-click in All pages only (his pick, 19 Dec 2026)
                RibbonGroup {
                    label: "Repair"
                    separator: false
                    RibbonButton {
                        objectName: "ribbonStraighten"
                        large: true; glyph: "\uE7A8"; text: "Straighten…"
                        keyTip: "S"
                        hint: "Level a page that was scanned at a slant."
                        enabled: app.currentPage > 0
                        onClicked: app.straightenOpen(app.currentPage)
                    }
                    ColumnLayout {
                        spacing: 1
                        RibbonButton {
                            objectName: "ribbonReplacePage"
                            glyph: "\uE8AB"; text: "Replace with rescan…"; compact: ribbon.compact
                            keyTip: "W"
                            hint: "Pick a better scan of this page: it is used in the files instead."
                            enabled: app.currentPage > 0
                            onClicked: ribbon.pickRescan(false)
                        }
                        RibbonButton {
                            objectName: "ribbonInsertPage"
                            glyph: "\uE710"; text: "Insert page after…"; compact: ribbon.compact
                            keyTip: "I"
                            hint: "Pick the scan of a page that is missing after this one."
                            enabled: app.currentPage > 0
                            onClicked: ribbon.pickRescan(true)
                        }
                        RibbonButton {
                            objectName: "ribbonTakeOff"
                            glyph: "\uE894"; text: "Take the rescan off"; compact: ribbon.compact
                            keyTip: "T"
                            hint: "The book's own page is used again."
                            enabled: app.currentHasRescan
                            onClicked: app.takeRescanOff()
                        }
                    }
                }
            }

            // -------------------------------------------------------- Output
            // One tab since 2.8 (it was two, Output and Files): what is chosen per book is here,
            // what is set once and forgotten is under More. A key-tip letter is used once in all of it.
            Row {
                objectName: "pane_output"
                RibbonGroup {
                    label: "Save to"
                    RibbonButton {
                        objectName: "ribbonOutputFolder"
                        large: true; glyph: ""; text: "Folder…"
                        keyTip: "F"
                        hint: "Save every book's PDFs inside one folder you choose. Each book gets its own folder inside."
                        onClicked: ribbon.chooseOutputFolder()
                    }
                    RibbonButton {
                        objectName: "ribbonBesideBook"
                        large: true; glyph: "\uE8B7"; text: "Beside the book"
                        keyTip: "E"
                        checked: app.besideBook
                        hint: "The default: each book's PDFs go into a folder next to the book, named after it."
                        onClicked: app.useBesideBook()
                    }
                    ColumnLayout {
                        spacing: 4
                        Label {
                            objectName: "outputFolderLabel"
                            Layout.preferredWidth: ribbon.compact ? 96 : 130
                            Layout.maximumWidth: 130
                            text: app.outputFolder !== "" ? app.outputFolder : "Beside each book"
                            elide: Text.ElideMiddle
                            font.pixelSize: 12
                            color: Theme.text
                            ToolTip.visible: outMouse.containsMouse
                            ToolTip.text: "This book goes to: " + app.exportTarget
                            MouseArea { id: outMouse; anchors.fill: parent; hoverEnabled: true }
                        }
                        RibbonButton {
                            objectName: "ribbonOpenOutput2"
                            glyph: ""; text: "Open folder"; compact: ribbon.compact
                            keyTip: "O"
                            onClicked: app.openBookFolder()
                        }
                    }
                }
                RibbonGroup {
                    label: "Names"
                    GridLayout {
                        columns: 2
                        rowSpacing: 8
                        columnSpacing: 8
                        Label { text: "Chapters"; font.pixelSize: 12; color: Theme.subtext }
                        RibbonCombo {
                            objectName: "naming"
                            boxWidth: ribbon.compact ? 108 : 176
                            popupWidth: 330
                            shortModel: ["Book - Ch-06 - Title", "06 Title", "Chapter 06 - Title"]
                            keyTip: "N"
                            model: app.namingOptions
                            currentIndex: app.namingIndex
                            hint: "How each chapter file is named. The first keeps the book's own file name in front."
                            onActivated: function(i) { app.setNaming(i) }
                        }
                        Label { text: "Papers"; font.pixelSize: 12; color: Theme.subtext }
                        RibbonCombo {
                            objectName: "layout"
                            boxWidth: ribbon.compact ? 108 : 176
                            popupWidth: 330
                            shortModel: ["Two files", "One file", "Two folders"]
                            keyTip: "P"
                            model: app.layoutOptions
                            currentIndex: app.layoutIndex
                            hint: "Sample-paper books: how papers and their marking schemes are saved."
                            onActivated: function(i) { app.setLayout(i) }
                        }
                    }
                }
                RibbonGroup {
                    label: "Quality and size"
                    RowLayout {             // three stacked boxes would not fit the ribbon's height
                        spacing: 6
                        RibbonCombo {
                            objectName: "preset"
                            caption: "Quality"
                            boxWidth: ribbon.compact ? 90 : 120
                            keyTip: "Q"
                            model: app.presetOptions
                            currentIndex: app.presetIndex
                            hint: app.presetMeaning
                            onActivated: function(i) { app.setPreset(i) }
                        }
                        ColumnLayout {
                            spacing: 2
                            RibbonCombo {
                                objectName: "compression"
                                boxWidth: ribbon.compact ? 100 : 124
                                popupWidth: 250
                                shortModel: ["Compress: off", "Smaller", "Much smaller"]
                                keyTip: "Z"
                                model: app.compressionOptions
                                currentIndex: app.compressionIndex
                                hint: app.compressionMeaning
                                onActivated: function(i) { app.setCompression(i) }
                            }
                            RibbonCombo {
                                objectName: "sizeCap"
                                boxWidth: ribbon.compact ? 100 : 124
                                popupWidth: 250
                                shortModel: ["Size: any", "Size: 10 MB", "Size: 25 MB", "Size: 50 MB"]
                                keyTip: "S"
                                model: app.sizeCapOptions
                                currentIndex: app.sizeCapIndex
                                hint: "For WhatsApp or e-mail: bigger chapters are split into Part 1, Part 2…"
                                onActivated: function(i) { app.setSizeCap(i) }
                            }
                        }
                    }
                }
                RibbonGroup {
                    label: "Set once"
                    separator: false
                    RibbonButton {
                        id: moreButton
                        objectName: "ribbonMore"
                        large: true; glyph: "\uE712"; text: "More"
                        keyTip: "V"
                        hint: "Settings you choose once: bookmarks, searchable text, shared pages, folders, the index file, and what happens after an export."
                        onPressed: ribbon.moreWasOpen = more.visible
                        onClicked: ribbon.toggleMore()
                    }
                }
            }

            // ---------------------------------------------------------- Help
            Row {
                objectName: "pane_help"
                RibbonGroup {
                    label: "Updates"
                    RibbonButton {
                        objectName: "ribbonCheckUpdates"
                        large: true; glyph: ""; text: "Check for updates"
                        keyTip: "U"
                        hint: app.updateStatus !== "" ? app.updateStatus : "Checked each time Split+ starts."
                        onClicked: app.checkForUpdates()
                    }
                    ColumnLayout {
                        spacing: 1
                        RibbonButton {
                            objectName: "ribbonInstallUpdate"
                            glyph: ""
                            text: app.updateButtonText !== "" ? app.updateButtonText : "No update waiting"
                            compact: ribbon.compact
                            keyTip: "I"
                            enabled: app.updateState === "available"
                            onClicked: app.installUpdate()
                        }
                        Label {
                            Layout.maximumWidth: 200
                            text: app.updateStatus
                            elide: Text.ElideRight
                            font.pixelSize: 12
                            color: Theme.subtext
                        }
                    }
                }
                RibbonGroup {
                    label: "Help"
                    separator: false
                    ColumnLayout {
                        spacing: 1
                        RibbonButton {
                            objectName: "ribbonShortcuts"
                            glyph: ""; text: "Keyboard shortcuts"; compact: ribbon.compact
                            keyTip: "K"; shortcut: "F1"
                            onClicked: ribbon.showShortcuts()
                        }
                        RibbonButton {
                            objectName: "ribbonLogFolder"
                            glyph: ""; text: "Open the log folder"; compact: ribbon.compact
                            keyTip: "G"
                            hint: "The details of anything that went wrong. Report a problem copies them for you."
                            onClicked: app.openLogFolder()
                        }
                        RibbonButton {
                            objectName: "ribbonAbout"
                            glyph: ""; text: "About Split+"; compact: ribbon.compact
                            keyTip: "A"
                            onClicked: ribbon.showAbout()
                        }
                    }
                    ColumnLayout {
                        spacing: 1
                        RibbonButton {
                            objectName: "ribbonWelcome"
                            glyph: ""; text: "Welcome guide"; compact: ribbon.compact
                            keyTip: "W"
                            hint: "What Split+ does in three steps, and its own words in plain English."
                            onClicked: app.showWelcome()
                        }
                        RibbonButton {
                            objectName: "ribbonReportProblem"
                            glyph: ""; text: "Report a problem"; compact: ribbon.compact
                            keyTip: "P"
                            hint: "Copies the details of what went wrong and opens the problem page "
                                  + "(Split+'s releases page on GitHub; a free account is needed)."
                            onClicked: app.reportProblem()
                        }
                    }
                }
            }
        }
    }
}
