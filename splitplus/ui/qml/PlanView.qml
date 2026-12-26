import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The Chapters (or Papers) screen: the plan of the selected book beside the
// opened chapter's first and last page. Before there is a plan it says where
// the book is: no books yet, being analysed, stopped, could not be read, or
// held as a likely duplicate.
Item {
    id: root
    objectName: "planView"
    signal go(int view)
    signal addBooks()
    signal addFolder()
    signal splitAsk()
    signal outputSettings()

    // Right-click on a chapter row (or the Menu key / Shift+F10 on the open one): the row
    // is opened first, so every item acts on the chapter he clicked and on no other.
    // atRow: open under the row (keys); otherwise where he clicked (at, x, y).
    function openChapterMenu(i, atRow, at, x, y) {
        app.selectSection(i)
        if (at) {
            const clicked = planList.itemAtIndex(i)
            chapterMenu.rowParts = clicked ? clicked.subCount : 0
            chapterMenu.popup(at, x, y)
            return
        }
        if (atRow) {
            planList.positionViewAtIndex(i, ListView.Contain)
            const it = planList.itemAtIndex(i)
            if (it) {
                chapterMenu.rowParts = it.subCount
                chapterMenu.popup(it, 48, it.height - 6)
                return
            }
        }
        chapterMenu.popup()
    }
    function openPartMenu(i, k, page, check, title, joinable, cuts, leftOut, at, x, y) {
        if (app.selectedSection !== i)
            app.selectSection(i)
        partMenu.joinable = joinable
        partMenu.cuts = cuts
        partMenu.leftOut = leftOut
        partMenu.si = i
        partMenu.k = k
        partMenu.page = page
        partMenu.check = check
        partMenu.partTitle = title
        partMenu.named = app.partView.countNamed(title, leftOut)
        partMenu.popup(at, x, y)
    }

    // ---- keeping what is picked in sight (a chapter with its parts open can be taller than the list)
    function revealInList(y, h) {
        if (y < planList.contentY)
            planList.contentY = y
        else if (y + h > planList.contentY + planList.height)
            planList.contentY = y + h - planList.height
    }
    function partRow() {
        const i = app.selectedSection
        if (i < 0 || !app.partView.selected)
            return null
        let row = planList.itemAtIndex(i)
        if (!row) {
            planList.positionViewAtIndex(i, ListView.Contain)
            planList.forceLayout()
            row = planList.itemAtIndex(i)
        }
        return row ? row.partItem(app.partView.selectedKey) : null
    }
    function showPartRow() {
        const p = partRow()
        if (p)
            revealInList(p.mapToItem(planList.contentItem, 0, 0).y, p.height)
    }
    // the Menu key with a part in front: that part's menu
    function openSelectedPartMenu() {
        showPartRow()
        const p = partRow()
        if (p)
            p.askMenu(48, p.height - 6)
    }
    property string shownPart: ""
    Timer { id: partScroll; interval: 40; onTriggered: root.showPartRow() }   // after the rows are made
    Connections {
        target: app.partView
        function onChanged() {
            const now = app.partView.selected
                      ? app.selectedSection + ":" + app.partView.selectedKey + ":" + app.partView.startPage : ""
            if (now !== root.shownPart) {
                root.shownPart = now
                if (now !== "")
                    partScroll.restart()
            }
        }
    }

    AppMenu {
        id: chapterMenu
        objectName: "chapterMenu"
        readonly property bool rowOpen: !!app.partView.openChapters[String(app.selectedSection)]
        property int rowParts: 0       // set as the menu is opened
        property bool rowLooked: false
        onAboutToShow: rowLooked = app.sectionLooked()
        // in working order (his pick, 19 Dec 2026): look and name, its pages, cut and join, parts and export
        MenuEntry {
            objectName: "chapterMenuPartsEditor"
            text: words.review; keys: "F9"
            enabled: app.sectionIsChapter
            onTriggered: app.partsEditor.openSelected()
        }
        MenuEntry {
            objectName: "chapterMenuRename"
            text: "Rename"; keys: "F2"
            onTriggered: {
                app.setPagePanelOpen(true)      // the name box is in the page panel
                app.requestRename()
            }
        }
        MenuEntry {
            objectName: "chapterMenuLooksRight"
            // one line for both: a chapter already ticked can be un-ticked here
            text: chapterMenu.rowLooked ? "Not looked at yet" : "Looks right"
            keys: chapterMenu.rowLooked ? "" : "Ctrl+Enter"
            enabled: app.selectedSection >= 0
            onTriggered: chapterMenu.rowLooked ? app.markNotLooked() : app.markLooksRight()
        }
        MenuLine {}
        // a chapter file stays one chapter: its start, end, cut, join and leave-out are greyed
        MenuEntry { objectName: "chapterMenuStartEarlier"; text: "Start a page earlier"; keys: "Ctrl+Left"; enabled: !app.isChapterFile; onTriggered: app.nudgeStart(-1) }
        MenuEntry { objectName: "chapterMenuStartLater"; text: "Start a page later"; keys: "Ctrl+Right"; enabled: !app.isChapterFile; onTriggered: app.nudgeStart(1) }
        MenuEntry { objectName: "chapterMenuEndEarlier"; text: "End a page earlier"; keys: "Ctrl+Shift+Left"; enabled: !app.isChapterFile; onTriggered: app.nudgeEnd(-1) }
        MenuEntry { objectName: "chapterMenuEndLater"; text: "End a page later"; keys: "Ctrl+Shift+Right"; enabled: !app.isChapterFile; onTriggered: app.nudgeEnd(1) }
        MenuLine {}
        MenuEntry {
            objectName: "chapterMenuSplit"
            text: "Split in two…"
            enabled: app.canSplit
            onTriggered: root.splitAsk()
        }
        MenuEntry { objectName: "chapterMenuJoinNext"; text: "Join with next"; keys: "Ctrl+J"; enabled: !app.isChapterFile; onTriggered: app.mergeWithNext() }
        MenuEntry {
            objectName: "chapterMenuJoinBefore"
            text: "Join with the one before"
            enabled: app.canJoinBefore
            onTriggered: app.mergeWithPrevious()
        }
        MenuEntry { objectName: "chapterMenuTable"; text: "Chapter table…"; keys: "Ctrl+T"; enabled: !app.isChapterFile; onTriggered: app.chapterTable.open() }
        MenuLine {}
        MenuEntry {
            objectName: "chapterMenuParts"
            text: chapterMenu.rowOpen ? "Hide its parts" : "Show its parts" + (chapterMenu.rowParts ? " (" + chapterMenu.rowParts + ")" : "")
            enabled: chapterMenu.rowParts > 0
            onTriggered: app.partView.toggleOpen(app.selectedSection)
        }
        MenuEntry {
            objectName: "chapterMenuWhole"
            text: app.sectionWhole ? "Allow parts in this chapter" : "Keep whole, no parts"
            enabled: app.sectionIsChapter && !app.isChapterFile
            onTriggered: app.toggleWhole()
        }
        MenuEntry {
            objectName: "chapterMenuLeaveOut"
            text: app.sectionIncluded ? "Leave out of export" : "Export this one"
            enabled: !app.isChapterFile
            onTriggered: app.toggleIncluded()
        }
        MenuLine {}
        MenuEntry {
            objectName: "chapterMenuUndo"
            text: app.undoText !== "" ? app.undoText : "Undo"
            keys: "Ctrl+Z"
            enabled: app.undoText !== ""
            onTriggered: app.undoEdit()
        }
        RedoEntry {}
    }

    // Right-click on a part inside a chapter (MCQs, exercises...): that part only
    AppMenu {
        id: partMenu
        objectName: "partMenu"
        property int si: -1
        property int k: -1
        property int page: 0
        property bool check: false
        property bool joinable: false
        property bool cuts: false
        property bool leftOut: false
        property string partTitle: ""
        property int named: 0          // parts of this name in the book that are as this one is (left out, or not)
        MenuEntry {
            text: partMenu.partTitle + "  ·  from p. " + partMenu.page
            enabled: false
        }
        MenuLine {}
        MenuEntry {
            objectName: "partMenuShow"
            text: "Show this part"
            onTriggered: app.partView.select(partMenu.si, partMenu.k)
        }
        MenuEntry {
            objectName: "partMenuLooksRight"
            text: "Looks right"
            enabled: partMenu.check
            onTriggered: app.partLooksRight(partMenu.si, partMenu.k)
        }
        MenuEntry {
            objectName: "partMenuJoinBefore"
            text: "Join with the part before"
            enabled: partMenu.joinable
            onTriggered: {
                app.partView.select(partMenu.si, partMenu.k)
                app.partView.joinBefore()
            }
        }
        MenuEntry {
            objectName: "partMenuDrop"
            text: "Not a separate part"
            enabled: partMenu.k >= 0
            onTriggered: app.dropPart(partMenu.si, partMenu.k)
        }
        MenuEntry {
            objectName: "partMenuLeaveOut"
            text: partMenu.leftOut ? "Put it back in the export" : "Leave this part out"
            enabled: partMenu.cuts
            onTriggered: {
                app.partView.select(partMenu.si, partMenu.k)
                app.partView.toggleLeftOut()
            }
        }
        MenuEntry {
            objectName: "partMenuLeaveAll"
            text: (partMenu.leftOut ? "Put every “%1” back (%2 parts)" : "Leave out every “%1” (%2 parts)").arg(partMenu.partTitle).arg(partMenu.named)
            visible: partMenu.cuts && partMenu.named > 1
            height: visible ? implicitHeight : 0
            onTriggered: app.partView.leaveOutNamed(partMenu.partTitle, !partMenu.leftOut)
        }
        MenuEntry {
            objectName: "partMenuEdit"
            text: "Move or name it…"; keys: "Ctrl+P"
            onTriggered: app.partsEditor.openPart(partMenu.si, partMenu.k)
        }
        MenuLine {}
        MenuEntry {
            objectName: "partMenuShowPage"
            text: "Show in All pages"
            onTriggered: app.showInAllPages(partMenu.page)
        }
        MenuEntry {
            objectName: "partMenuUndo"
            text: app.undoText !== "" ? app.undoText : "Undo"
            keys: "Ctrl+Z"
            enabled: app.undoText !== ""
            onTriggered: app.undoEdit()
        }
        RedoEntry {}
    }

    // ---- no books at all: one big, friendly drop zone
    DropZone {
        objectName: "dropZone"
        anchors.fill: parent
        visible: !app.hasBooks
        onClicked: root.addBooks()
        onFolderClicked: root.addFolder()
    }

    // ---- books, none picked
    EmptyState {
        anchors.centerIn: parent
        width: Math.min(parent.width - 80, 420)
        visible: app.hasBooks && !app.hasBook
        glyph: ""
        title: "Pick a book on the left"
        body: "Its chapters appear here, ready to export."
    }

    // ---- still analysing
    ColumnLayout {
        anchors.centerIn: parent
        width: Math.min(parent.width - 80, 460)
        visible: app.analysing
        spacing: 12
        Label {
            Layout.alignment: Qt.AlignHCenter
            text: app.bookShort
            font.pixelSize: 13
            color: Theme.subtext
        }
        Label {
            Layout.alignment: Qt.AlignHCenter
            text: app.bookState === "queued" ? "Waiting for its turn…" : "Finding the chapters…"
            font.family: Theme.displayFont
            font.pixelSize: 22
            font.weight: Font.DemiBold
            color: Theme.text
        }
        ProgressBar { Layout.fillWidth: true; from: 0; to: 1; value: app.progress }
        Label {
            Layout.alignment: Qt.AlignHCenter
            text: Math.round(app.progress * 100) + "%  ·  " + app.stage
            font.pixelSize: 14
            color: Theme.subtext
        }
        Label {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            text: "The chapter plan shows up first; page checks finish quietly in the background."
            font.pixelSize: 13
            color: Theme.faint
        }
        ActionButton {
            objectName: "cancelAnalysisButton"
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 6
            glyph: ""
            text: "Stop  (Shift+F5)"
            onClicked: app.cancelAnalysis()
        }
    }

    // ---- stopped, or could not be read
    EmptyState {
        anchors.centerIn: parent
        width: Math.min(parent.width - 80, 500)
        visible: app.bookState === "cancelled" || app.bookState === "failed"
        glyph: app.bookState === "failed" ? "" : ""
        tint: app.bookState === "failed" ? Theme.bad : Theme.faint
        title: app.bookState === "failed" ? "This book could not be split" : "Stopped before the chapters were found"
        body: app.bookMessage
        ActionButton { glyph: ""; text: "Find the chapters again"; onClicked: app.reanalyse() }
        ActionButton { glyph: ""; text: "Remove from the list"; onClicked: app.removeSelectedBook() }
    }

    // ---- held: it looks like a book already in the list or split before
    Panel {
        objectName: "duplicateCard"
        anchors.centerIn: parent
        width: Math.min(parent.width - 80, 660)
        height: heldCol.implicitHeight + 48
        visible: app.bookHeld
        color: Theme.card
        ColumnLayout {
            id: heldCol
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 24 }
            spacing: 10
            RowLayout {
                spacing: 10
                Rectangle {
                    width: 32; height: 32; radius: 16
                    color: Theme.checkSoft
                    Icon { anchors.centerIn: parent; glyph: ""; size: 15; color: Theme.check }
                }
                Label {
                    text: "Seen this book before"
                    font.family: Theme.displayFont
                    font.pixelSize: 19
                    font.weight: Font.DemiBold
                    color: Theme.text
                }
            }
            Label {
                objectName: "duplicateText"
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: app.bookDuplicate
                font.pixelSize: 14
                color: Theme.subtext
            }
            Label {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: "Nothing has been done with it yet. Add it anyway to find its chapters, or skip it."
                font.pixelSize: 13
                color: Theme.faint
            }
            RowLayout {
                Layout.topMargin: 6
                spacing: 10
                AccentButton { objectName: "addAnywayButton"; text: "Add anyway"; onClicked: app.addAnyway() }
                ActionButton { objectName: "skipButton"; text: "Skip it"; onClicked: app.skipHeld() }
                ActionButton {
                    objectName: "heldOpenFolder"
                    // the folder of the earlier split, when there is one (the History screen's own opener)
                    visible: app.bookHeld && (app.bookDuplicate, heldBook.folder()) !== ""
                    text: "Open the earlier folder"
                    onClicked: heldBook.openFolder()
                }
            }
        }
    }

    // ---- the plan
    ColumnLayout {
        anchors.fill: parent
        spacing: 10
        visible: app.hasPlan

        ViewHeader {
            Layout.fillWidth: true
            title: app.bookShort
            subtitle: (app.bookGroup !== "Other books" ? app.bookGroup + "  ·  " + app.bookName + "  ·  " : "")
                      + app.modeLabel + ": " + app.planSummary
            note: app.standIn ? "basic finder: bookmarks only" : ""
        }
        StepBar {
            Layout.fillWidth: true
            onGo: function(v) { root.go(v) }
            onOutputSettings: root.outputSettings()
        }
        // one bar for every notice (join suggestion, parts, chapters do not add up, learned, problem)
        NoticeBar {}
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Theme.gap
            Panel {
                objectName: "planPanel"
                Layout.fillHeight: true
                Layout.fillWidth: !app.pagePanelOpen
                Layout.preferredWidth: Math.max(380, root.width * 0.45)
                RowLayout {
                    id: partsBar
                    objectName: "partsBar"
                    visible: app.partView.anyParts || app.chaptersSeenText !== ""
                    anchors { left: parent.left; right: parent.right; top: parent.top; topMargin: 4; leftMargin: 14; rightMargin: 8 }
                    height: Math.max(28, seenLines.implicitHeight + 4)
                    spacing: 8
                    ColumnLayout {      // two short lines: side by side they were cut at 1100 wide
                        id: seenLines
                        Layout.fillWidth: true
                        spacing: 0
                        Label {
                            objectName: "chaptersSeen"
                            Layout.fillWidth: true
                            visible: text !== ""
                            text: app.chaptersSeenText
                            elide: Text.ElideRight
                            font.pixelSize: 12
                            color: Theme.subtext
                        }
                        Label {
                            objectName: "partsSeen"
                            visible: app.partView.anyParts
                            Layout.fillWidth: true
                            readonly property int out: app.partView.leftOutCount
                            text: app.partView.partCount
                                  ? app.partView.seenCount + " of " + app.partView.partCount + " parts looked at"
                                    + (out ? "  ·  " + out + " left out" : "")
                                  : out ? "Every part is left out" : "The parts here are bookmarks only"
                            elide: Text.ElideRight
                            font.pixelSize: 12
                            color: Theme.subtext
                        }
                    }
                    ActionButton {
                        objectName: "showAllParts"
                        visible: app.partView.anyParts
                        flat: true
                        implicitHeight: 28
                        font.pixelSize: 12
                        text: app.partView.allOpen ? "Hide all parts" : "Show all parts"
                        onClicked: app.partView.setAllOpen(!app.partView.allOpen)
                    }
                }
                ListView {
                    id: planList
                    objectName: "planList"
                    anchors { left: parent.left; right: parent.right; bottom: parent.bottom
                              top: partsBar.visible ? partsBar.bottom : parent.top
                              leftMargin: 6; rightMargin: 6; bottomMargin: 6; topMargin: partsBar.visible ? 2 : 6 }
                    clip: true
                    spacing: 2
                    model: app.sections
                    boundsBehavior: Flickable.StopAtBounds
                    cacheBuffer: 0      // rows are made as they come into view; a book switch never cancels one half-made
                    highlightFollowsCurrentItem: false
                    delegate: SectionRow {
                        objectName: "sectionRow_" + index
                        width: planList.width - 10
                        current: app.selectedSection === index
                        onClicked: app.selectSection(index)
                        onMenuAsked: function(at, x, y) { root.openChapterMenu(index, false, at, x, y) }
                        onPartMenuAsked: function(k, page, check, partTitle, joinable, cuts, leftOut, at, x, y) {
                            root.openPartMenu(index, k, page, check, partTitle, joinable, cuts, leftOut, at, x, y)
                        }
                        onPartClicked: function(k) { app.partView.select(index, k) }
                    }
                    ScrollBar.vertical: ScrollBar {}
                    Connections {
                        target: app
                        function onSelectedSectionChanged() {
                            if (app.selectedSection >= 0)
                                Qt.callLater(function() {
                                    planList.positionViewAtIndex(app.selectedSection, ListView.Contain)
                                    const it = planList.itemAtIndex(app.selectedSection)
                                    if (it && it.height > planList.height)      // its own line, not its last part
                                        root.revealInList(it.y, it.headH + 60)
                                })
                        }
                    }
                }
            }
            Item {     // the chapter's page panel, or the part's while a part is in front
                visible: app.pagePanelOpen
                Layout.fillWidth: true
                Layout.fillHeight: true
                SectionDetail {
                    objectName: "sectionDetail"
                    anchors.fill: parent
                    visible: !app.partView.selected
                }
                PartDetail {
                    objectName: "partDetail"
                    anchors.fill: parent
                    visible: app.partView.selected
                }
                // hide the page panel: the chapter list takes the whole width (F6 brings it back)
                ToolButton {
                    objectName: "hidePagePanel"
                    anchors { right: parent.right; top: parent.top; margins: 6 }
                    z: 5
                    implicitWidth: 28
                    implicitHeight: 26
                    focusPolicy: Qt.NoFocus
                    contentItem: Icon { glyph: ""; size: 11; color: Theme.subtext }   // chevron right
                    background: Rectangle { radius: 4; color: parent.hovered ? Theme.hover : "transparent" }
                    ToolTip.visible: hovered
                    ToolTip.text: "Hide the page panel (F6)"
                    onClicked: app.setPagePanelOpen(false)
                }
            }
            // the page panel hidden: a slim strip to bring it back
            Rectangle {
                objectName: "showPagePanel"
                visible: !app.pagePanelOpen
                Layout.fillHeight: true
                Layout.preferredWidth: 30
                radius: 6
                color: stripMouse.containsMouse ? Theme.hover : Theme.card
                border.color: Theme.line
                Icon {
                    anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 12 }
                    glyph: ""      // chevron left
                    size: 11
                    color: Theme.subtext
                }
                Label {
                    anchors.centerIn: parent
                    rotation: -90
                    text: "Pages  (F6)"
                    font.pixelSize: 12
                    color: Theme.subtext
                }
                MouseArea {
                    id: stripMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: app.setPagePanelOpen(true)
                }
                ToolTip.visible: stripMouse.containsMouse
                ToolTip.text: "Show the first and last page of a chapter (F6)"
            }
        }
    }
}
