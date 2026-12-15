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
            chapterMenu.popup(at, x, y)
            return
        }
        if (atRow) {
            planList.positionViewAtIndex(i, ListView.Contain)
            const it = planList.itemAtIndex(i)
            if (it) {
                chapterMenu.popup(it, 48, it.height - 6)
                return
            }
        }
        chapterMenu.popup()
    }
    function openPartMenu(i, k, page, check, title, at, x, y) {
        app.selectSection(i)
        partMenu.si = i
        partMenu.k = k
        partMenu.page = page
        partMenu.check = check
        partMenu.partTitle = title
        partMenu.popup(at, x, y)
    }

    AppMenu {
        id: chapterMenu
        objectName: "chapterMenu"
        readonly property bool rowOpen: {
            const it = app.selectedSection >= 0 ? planList.itemAtIndex(app.selectedSection) : null
            return !!it && it.open
        }
        readonly property int rowParts: {
            const it = app.selectedSection >= 0 ? planList.itemAtIndex(app.selectedSection) : null
            return it ? it.subCount : 0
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
            text: "Looks right"; keys: "Ctrl+Enter"
            enabled: app.sectionWhy !== ""
            onTriggered: app.markLooksRight()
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
        MenuEntry {
            objectName: "chapterMenuPartsEditor"
            text: "Split into parts…"; keys: "Ctrl+P"
            enabled: app.sectionIsChapter
            onTriggered: app.partsEditor.openSelected()
        }
        MenuEntry { objectName: "chapterMenuTable"; text: "Chapter table…"; keys: "Ctrl+T"; enabled: !app.isChapterFile; onTriggered: app.chapterTable.open() }
        MenuEntry { objectName: "chapterMenuJoinNext"; text: "Join with next"; keys: "Ctrl+J"; enabled: !app.isChapterFile; onTriggered: app.mergeWithNext() }
        MenuEntry {
            objectName: "chapterMenuJoinBefore"
            text: "Join with the one before"
            enabled: app.canJoinBefore
            onTriggered: app.mergeWithPrevious()
        }
        MenuEntry {
            objectName: "chapterMenuLeaveOut"
            text: app.sectionIncluded ? "Leave out of export" : "Export this one"
            enabled: !app.isChapterFile
            onTriggered: app.toggleIncluded()
        }
        MenuLine {}
        MenuEntry {
            objectName: "chapterMenuParts"
            text: chapterMenu.rowOpen ? "Hide its parts" : "Show its parts" + (chapterMenu.rowParts ? " (" + chapterMenu.rowParts + ")" : "")
            enabled: chapterMenu.rowParts > 0
            onTriggered: {
                const it = planList.itemAtIndex(app.selectedSection)
                if (it) it.open = !it.open
            }
        }
        MenuEntry {
            objectName: "chapterMenuUndo"
            text: app.undoText !== "" ? app.undoText : "Undo"
            keys: "Ctrl+Z"
            enabled: app.undoText !== ""
            onTriggered: app.undoEdit()
        }
    }

    // Right-click on a part inside a chapter (MCQs, exercises...): that part only
    AppMenu {
        id: partMenu
        objectName: "partMenu"
        property int si: -1
        property int k: -1
        property int page: 0
        property bool check: false
        property string partTitle: ""
        MenuEntry {
            text: partMenu.partTitle + "  ·  from p. " + partMenu.page
            enabled: false
        }
        MenuLine {}
        MenuEntry {
            objectName: "partMenuLooksRight"
            text: "Looks right"
            enabled: partMenu.check
            onTriggered: app.partLooksRight(partMenu.si, partMenu.k)
        }
        MenuEntry {
            objectName: "partMenuDrop"
            text: "Not a separate part"
            onTriggered: app.dropPart(partMenu.si, partMenu.k)
        }
        MenuEntry {
            objectName: "partMenuEdit"
            text: "Move or name it…"; keys: "Ctrl+P"
            onTriggered: app.partsEditor.openFor(partMenu.si)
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
        title: app.bookState === "failed" ? "This book could not be split" : "Analysis stopped"
        body: app.bookMessage
        ActionButton { glyph: ""; text: "Analyse again"; onClicked: app.reanalyse() }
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
            // 2.5 C6: Undo as a button, not Ctrl+Z and menus only
            ActionButton {
                objectName: "planUndo"
                text: "Undo (Ctrl+Z)"
                enabled: app.undoText !== ""
                ToolTip.visible: hovered && enabled
                ToolTip.text: app.undoText
                onClicked: app.undoEdit()
            }
        }
        StepBar {
            Layout.fillWidth: true
            onGo: function(v) { root.go(v) }
            onOutputSettings: root.outputSettings()
        }
        Rectangle {
            objectName: "joinSuggestBar"
            visible: app.joinSuggestion !== ""
            Layout.fillWidth: true
            implicitHeight: 40
            radius: 6
            color: Theme.accentSoft
            RowLayout {
                anchors { fill: parent; leftMargin: 12; rightMargin: 6 }
                spacing: 8
                Icon { glyph: ""; size: 14; color: Theme.accent }
                Label {
                    Layout.fillWidth: true
                    text: app.joinSuggestion
                    elide: Text.ElideMiddle
                    font.pixelSize: 13
                    color: Theme.accent
                }
                ActionButton {
                    objectName: "joinSuggestButton"
                    flat: true
                    text: "Join them…"
                    onClicked: app.acceptJoinSuggestion()
                }
                ActionButton {
                    objectName: "joinSuggestNo"
                    flat: true
                    text: "Not parts"
                    onClicked: app.dismissJoinSuggestion()
                }
            }
        }
        Rectangle {
            visible: app.bookPartsText !== ""
            Layout.fillWidth: true
            implicitHeight: 30
            color: "transparent"
            Label {
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 2 }
                text: app.bookPartsText
                elide: Text.ElideMiddle
                font.pixelSize: 12
                color: Theme.subtext
            }
        }
        Rectangle {
            objectName: "mismatchBar"
            visible: app.mismatchText !== ""
            Layout.fillWidth: true
            implicitHeight: 40
            radius: 6
            color: Theme.checkSoft
            RowLayout {
                anchors { fill: parent; leftMargin: 12; rightMargin: 6 }
                spacing: 8
                Label {
                    objectName: "mismatchLabel"
                    Layout.fillWidth: true
                    text: "The chapters do not add up. " + app.mismatchText
                    elide: Text.ElideRight
                    font.pixelSize: 13
                    color: Theme.check
                    ToolTip.visible: mismatchHover.hovered && truncated
                    ToolTip.text: app.mismatchText
                    HoverHandler { id: mismatchHover }
                }
                ActionButton {
                    objectName: "mismatchTableButton"
                    text: "Type the start pages…"
                    onClicked: app.chapterTable.open()
                }
            }
        }
        Rectangle {
            objectName: "learnedBar"
            visible: app.learnedText !== ""
            Layout.fillWidth: true
            implicitHeight: 40
            radius: 6
            color: Theme.accentSoft
            RowLayout {
                anchors { fill: parent; leftMargin: 12; rightMargin: 6 }
                spacing: 8
                Icon { glyph: ""; size: 14; color: Theme.accent }
                Label {
                    Layout.fillWidth: true
                    text: app.learnedText
                    elide: Text.ElideRight
                    font.pixelSize: 13
                    color: Theme.accent
                }
                ActionButton {
                    objectName: "undoLearnedButton"
                    flat: true
                    text: "Undo learned"
                    onClicked: app.undoLearned()
                }
            }
        }
        Rectangle {
            visible: app.problem !== ""
            Layout.fillWidth: true
            implicitHeight: problemLabel.implicitHeight + 16
            radius: 6
            color: Theme.badSoft
            Label {
                id: problemLabel
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 12 }
                text: app.problem
                wrapMode: Text.WordWrap
                font.pixelSize: 13
                color: Theme.bad
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Theme.gap
            Panel {
                objectName: "planPanel"
                Layout.fillHeight: true
                Layout.fillWidth: !app.pagePanelOpen
                Layout.preferredWidth: Math.max(380, root.width * 0.45)
                ListView {
                    id: planList
                    objectName: "planList"
                    anchors.fill: parent
                    anchors.margins: 6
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
                        onPartMenuAsked: function(k, page, check, partTitle, at, x, y) {
                            root.openPartMenu(index, k, page, check, partTitle, at, x, y)
                        }
                    }
                    ScrollBar.vertical: ScrollBar {}
                    Connections {
                        target: app
                        function onSelectedSectionChanged() {
                            if (app.selectedSection >= 0)
                                Qt.callLater(function() { planList.positionViewAtIndex(app.selectedSection, ListView.Contain) })
                        }
                    }
                }
            }
            SectionDetail {
                objectName: "sectionDetail"
                visible: app.pagePanelOpen
                Layout.fillWidth: true
                Layout.fillHeight: true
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
