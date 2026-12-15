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
    signal turnPages(int degrees)        // Main turns the picked pages (All pages) or the page in view
    property int view: 0                 // the place in front (6 = All pages)
    readonly property bool turnsPicked: view === 6 && app.pickedCount > 0

    color: Theme.raised
    implicitHeight: tabRow.height + (collapsed ? 0 : bodyHolder.height) + 1
    z: 20

    function selectTab(i) {
        current = i
        if (collapsed) drop.open()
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
                        large: true; glyph: ""; text: "Chapter file"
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
                            glyph: ""; text: "Re-analyse"; compact: ribbon.compact
                            keyTip: "R"; shortcut: "F5"
                            hint: app.terms.reanalyse
                            enabled: app.hasBook && !app.exporting && !app.bookHeld
                            onClicked: app.reanalyse()
                        }
                        RibbonButton {
                            objectName: "ribbonStop"
                            glyph: ""; text: "Stop"; compact: ribbon.compact
                            keyTip: "S"; shortcut: "Shift+F5"
                            enabled: app.analysing
                            onClicked: app.cancelAnalysis()
                        }
                        RibbonButton {
                            objectName: "ribbonRemove"
                            glyph: ""; text: "Remove"; compact: ribbon.compact
                            keyTip: "D"; shortcut: "Ctrl+W"
                            hint: "Takes the book off the list. The PDF itself is not touched."
                            enabled: app.hasBook
                            onClicked: app.removeSelectedBook()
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
                    RibbonButton {
                        objectName: "ribbonNextDoubt"
                        large: true; glyph: ""; text: words.next
                        keyTip: "N"; shortcut: "F8"
                        enabled: app.needsCount > 0
                        onClicked: ribbon.showView(-1)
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
                            hint: "Exports, one after another, every book with nothing left in doubt. Books that still need you are skipped and listed."
                            enabled: app.readyCount > 0 && !app.exporting
                            onClicked: app.exportAllReady()
                        }
                        RibbonButton {
                            objectName: "ribbonOpenOutput"
                            glyph: ""; text: "Open output folder"; compact: ribbon.compact
                            keyTip: "O"
                            onClicked: app.openOutputFolder()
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
                RibbonGroup {
                    label: "First page"
                    ColumnLayout {
                        spacing: 1
                        RibbonButton {
                            objectName: "ribbonStartEarlier"
                            glyph: ""; text: "Start earlier"; compact: ribbon.compact
                            hint: "The first page of this chapter moves one page earlier."
                            keyTip: "1"; shortcut: "Ctrl+Left"
                            enabled: app.selectedSection >= 0 && !app.isChapterFile
                            onClicked: app.nudgeStart(-1)
                        }
                        RibbonButton {
                            objectName: "ribbonStartLater"
                            glyph: ""; text: "Start later"; compact: ribbon.compact
                            hint: "The first page of this chapter moves one page later."
                            keyTip: "2"; shortcut: "Ctrl+Right"
                            enabled: app.selectedSection >= 0 && !app.isChapterFile
                            onClicked: app.nudgeStart(1)
                        }
                    }
                }
                RibbonGroup {
                    label: "Last page"
                    ColumnLayout {
                        spacing: 1
                        RibbonButton {
                            objectName: "ribbonEndEarlier"
                            glyph: ""; text: "End earlier"; compact: ribbon.compact
                            hint: "The last page of this chapter moves one page earlier."
                            keyTip: "3"; shortcut: "Ctrl+Shift+Left"
                            enabled: app.selectedSection >= 0 && !app.isChapterFile
                            onClicked: app.nudgeEnd(-1)
                        }
                        RibbonButton {
                            objectName: "ribbonEndLater"
                            glyph: ""; text: "End later"; compact: ribbon.compact
                            hint: "The last page of this chapter moves one page later."
                            keyTip: "4"; shortcut: "Ctrl+Shift+Right"
                            enabled: app.selectedSection >= 0 && !app.isChapterFile
                            onClicked: app.nudgeEnd(1)
                        }
                    }
                }
                RibbonGroup {
                    label: "Check"
                    RibbonButton {
                        objectName: "ribbonLooksRight"
                        large: true; glyph: ""; text: "Looks right"
                        keyTip: "L"; shortcut: "Ctrl+Enter"
                        hint: "The start of this chapter is right: it leaves Needs you."
                        enabled: app.sectionIsCheck
                        onClicked: app.markLooksRight()
                    }
                    RibbonButton {
                        objectName: "ribbonChapterTable"
                        large: true; glyph: "\uE8FD"; text: "Chapter table"
                        keyTip: "T"; shortcut: "Ctrl+T"
                        hint: "All chapters in one table: type the page each one starts on."
                        enabled: app.hasPlan && !app.isChapterFile
                        onClicked: app.chapterTable.open()
                    }
                }
                RibbonGroup {
                    label: "Arrange"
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
                            hint: "This chapter and the one after it become one file."
                            enabled: app.canMerge
                            onClicked: app.mergeWithNext()
                        }
                        RibbonButton {
                            objectName: "ribbonInclude"
                            glyph: app.sectionIncluded ? "" : ""
                            text: app.selectedSection >= 0 && !app.sectionIncluded ? "Export this one" : "Leave out of export"
                            compact: ribbon.compact
                            keyTip: "X"
                            enabled: app.selectedSection >= 0 && !app.isChapterFile
                            onClicked: app.toggleIncluded()
                        }
                    }
                }
                RibbonGroup {
                    label: "Parts"
                    RibbonButton {
                        objectName: "ribbonPartsEditor"
                        large: true; glyph: ""; text: "Split into parts…"
                        keyTip: "P"; shortcut: "Ctrl+P"
                        hint: "Cut this chapter into parts (MCQs, exercises…): each part a file of its own, in a folder beside the chapter."
                        enabled: app.sectionIsChapter
                        onClicked: app.partsEditor.openSelected()
                    }
                }
                RibbonGroup {
                    label: "Change"
                    ColumnLayout {
                        spacing: 1
                        RibbonButton {
                            objectName: "ribbonRename"
                            glyph: ""; text: "Rename"; compact: ribbon.compact
                            keyTip: "N"; shortcut: "F2"
                            hint: "Type this chapter's name and number (they go into the file name)."
                            enabled: app.selectedSection >= 0
                            onClicked: app.requestRename()
                        }
                        RibbonButton {
                            objectName: "ribbonJoinBefore"
                            glyph: ""; text: "Join with the one before"; compact: ribbon.compact
                            keyTip: "B"
                            hint: "This is not a new chapter: its pages go to the end of the one before."
                            enabled: app.canJoinBefore
                            onClicked: app.mergeWithPrevious()
                        }
                        RibbonButton {
                            objectName: "ribbonUndo"
                            glyph: ""; text: "Undo"; compact: ribbon.compact
                            keyTip: "Z"; shortcut: "Ctrl+Z"
                            hint: app.undoText !== "" ? app.undoText + "." : "Nothing to undo yet."
                            enabled: app.undoText !== ""
                            onClicked: app.undoEdit()
                        }
                    }
                }
                RibbonGroup {
                    label: "Go to"
                    separator: false
                    ColumnLayout {
                        spacing: 1
                        RibbonButton {
                            objectName: "ribbonPrevSection"
                            glyph: ""; text: "Previous"; compact: ribbon.compact
                            keyTip: "K"; shortcut: "Ctrl+Up"
                            enabled: app.sectionCount > 0
                            onClicked: app.selectSectionOffset(-1)
                        }
                        RibbonButton {
                            objectName: "ribbonNextSection"
                            glyph: ""; text: "Next"; compact: ribbon.compact
                            keyTip: "M"; shortcut: "Ctrl+Down"
                            enabled: app.sectionCount > 0
                            onClicked: app.selectSectionOffset(1)
                        }
                    }
                }
            }

            // --------------------------------------------------------- Pages
            Row {
                objectName: "pane_pages"
                RibbonGroup {
                    label: "Page"
                    RibbonButton {
                        objectName: "ribbonAllPages"
                        large: true; glyph: ""; text: "All pages"
                        keyTip: "P"; shortcut: "Ctrl+7"
                        hint: "Every page small: spot sideways pages, pick several and turn them together"
                        enabled: app.hasPlan
                        onClicked: ribbon.showView(6)
                    }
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
                    label: "Blank pages"
                    ColumnLayout {
                        spacing: 1
                        RibbonButton {
                            objectName: "ribbonLeaveOut"
                            glyph: ""; text: "Leave page out"; compact: ribbon.compact
                            keyTip: "O"
                            enabled: app.currentPage > 0 && !app.pageLeftOut
                            onClicked: app.leaveOutPage()
                        }
                        RibbonButton {
                            objectName: "ribbonKeep"
                            glyph: ""; text: "Keep page"; compact: ribbon.compact
                            keyTip: "K"
                            enabled: app.currentPage > 0 && app.pageLeftOut
                            onClicked: app.keepPage()
                        }
                    }
                }
                RibbonGroup {
                    label: "Fixed for you"
                    RibbonButton {
                        objectName: "ribbonUndoFix"
                        large: true
                        glyph: app.selectedFix >= 0 && !app.fixApplied ? "" : ""
                        text: app.selectedFix >= 0 && !app.fixApplied ? "Redo fix" : "Undo fix"
                        keyTip: "Z"
                        hint: app.selectedFix >= 0 ? app.fixLabel : "Pick a fix under Fixed for you."
                        enabled: app.selectedFix >= 0
                        onClicked: app.toggleSelectedFix()
                    }
                }
                RibbonGroup {
                    label: "Suggestion"
                    separator: false
                    ColumnLayout {
                        spacing: 1
                        RibbonButton {
                            objectName: "ribbonTakeSuggestion"
                            glyph: ""; text: "Take the suggestion"; compact: ribbon.compact
                            keyTip: "T"
                            enabled: app.pageDoubt >= 0
                            onClicked: app.acceptDoubtHere()
                        }
                        RibbonButton {
                            objectName: "ribbonLeaveAsIs"
                            glyph: ""; text: "Leave as it is"; compact: ribbon.compact
                            keyTip: "A"
                            enabled: app.pageDoubt >= 0
                            onClicked: app.dismissDoubtHere()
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
                            onClicked: app.openOutputFolder()
                        }
                    }
                }
                RibbonGroup {
                    label: "Files"
                    ColumnLayout {
                        spacing: 1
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
                        RibbonCombo {
                            objectName: "sizeCap"
                            boxWidth: ribbon.compact ? 140 : 168
                            popupWidth: 250
                            shortModel: ["Size: no limit", "Size: 10 MB", "Size: 25 MB", "Size: 50 MB"]
                            keyTip: "S"
                            model: app.sizeCapOptions
                            currentIndex: app.sizeCapIndex
                            hint: "For WhatsApp or e-mail: bigger chapters are split into Part 1, Part 2…"
                            onActivated: function(i) { app.setSizeCap(i) }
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
                            boxWidth: ribbon.compact ? 136 : 176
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
                            boxWidth: ribbon.compact ? 136 : 176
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
                    ColumnLayout {
                        spacing: 2
                        RibbonCombo {
                            objectName: "preset"
                            caption: "Quality"
                            boxWidth: ribbon.compact ? 140 : 168
                            keyTip: "Q"
                            model: app.presetOptions
                            currentIndex: app.presetIndex
                            hint: app.presetMeaning
                            onActivated: function(i) { app.setPreset(i) }
                        }
                        RibbonCombo {
                            objectName: "compression"
                            boxWidth: ribbon.compact ? 140 : 168
                            popupWidth: 250
                            shortModel: ["Compression: off", "Smaller (identical)", "Much smaller"]
                            keyTip: "Z"
                            model: app.compressionOptions
                            currentIndex: app.compressionIndex
                            hint: app.compressionMeaning
                            onActivated: function(i) { app.setCompression(i) }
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
                    label: "Look"
                    RibbonButton {
                        objectName: "ribbonDark"
                        large: true
                        glyph: app.darkLook ? "" : ""
                        text: app.darkLook ? "Light look" : "Dark look"
                        keyTip: "L"
                        onClicked: app.setDarkLook(!app.darkLook)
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
