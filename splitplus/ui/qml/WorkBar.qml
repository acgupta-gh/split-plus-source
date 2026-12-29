import QtQuick
import QtQuick.Controls
import QtQml.Models

// The bar over the new working screen: the book, the ways to the other places, what Split+ is doing,
// Undo and Redo, and Export. It does nothing itself: every press is ask(what), and WorkView does it,
// so a key and a button are always the same thing.
Rectangle {
    id: root
    objectName: "workBar"
    signal oldScreens()
    signal ask(string what)
    property string panel: ""                // the place open over the working screen: its button is marked
    readonly property bool menuOpen: menu.visible
    readonly property bool textbook: app.modeLabel === "Chapters"
    readonly property bool home: app.workHome.state !== ""       // no book to work on is in front: only what can be done then
    readonly property Item books: bookButton
    height: Press.bar
    color: Press.panel

    // ---- what fits: the less needed words go first, the book's name takes what is left
    // 0 everything, 1 no keys in the buttons, 2 no "Old screens" (it is under More), 3 the places as pictures only
    readonly property int tight: {
        if (home) return 0
        const name = Math.min(170, bold.advanceWidth(app.bookShort))
        for (let l = 0; l < 3; l++)
            if (fixedWidth(l) + name <= width) return l
        return 3
    }
    function tool(level, words, key, more) {
        return 34 + (level < 3 ? 7 + med.advanceWidth(words) : 0) + (key !== "" && level < 1 ? 7 + small.advanceWidth(key) : 0) + more
    }
    function fixedWidth(level) {
        let w = 16 + 66 + 13                                             // the edges, the book button without its name, a line
        w += tool(level, "Table", "Tab", 4) + tool(level, "All pages", "G", 4) + tool(level, "Bad pages", "B", 4)
        w += root.textbook ? tool(level, "All parts", "W", 4) : 0
        w += app.rescanCount > 0 ? 7 + small.advanceWidth(app.rescanCount) : 0
        w += app.checkingPages ? 24 + small.advanceWidth(checkingWords(level, app.pageCount)) : 0
        w += notices.length > 0 ? 24 + med.advanceWidth("Notices " + notices.length) + 6 : 0
        w += 72 + 13 + 45 + med.advanceWidth("More") + 36                // Undo, Redo, a line, More, ?
        w += level < 2 ? 20 + med.advanceWidth("Old screens") + (level < 1 ? 7 + small.advanceWidth("F12") : 0) : 0
        w += app.exportCheck.lastUnseen ? 24 + med.advanceWidth("Last export") : 0
        w += app.exporting ? stop.implicitWidth + 24 + small.advanceWidth("Exporting 100%") : 0
        w += app.exporting && backWords === "" ? 0 : 28 + bold.advanceWidth(backWords || "Export") + (level < 1 || backWords !== "" ? 7 + small.advanceWidth("Ctrl+E") : 0)
        return w + 12
    }
    function checkingWords(level, done) {
        return level < 1 ? "Checking pages " + done + " of " + app.pageCount : "Checking " + Math.round(100 * done / Math.max(1, app.pageCount)) + "%"
    }
    // over the working screen lies a place whose way back is this button
    readonly property string backWords: panel === "export" || panel === "done" ? "Back to checking" : panel === "settings" ? "Done" : ""
    FontMetrics { id: med; font.family: Press.font; font.pixelSize: Press.body; font.weight: Font.Medium }
    FontMetrics { id: bold; font.family: Press.font; font.pixelSize: Press.body; font.weight: Font.Bold }
    FontMetrics { id: small; font.family: Press.font; font.pixelSize: Press.small }

    // ---- what Split+ wants to say about this book: the notice bar's own lines, and an update
    readonly property string unread: app.work.front.unreadNote || ""      // by itself: app.work follows the book in its own time
    readonly property var notices: {
        const l = [], n = (id, title, text, yes, no) => l.push({id: id, title: title, text: text, yes: yes || "", no: no || ""})
        if (app.problem !== "" && !home) n("problem", "The chapters have a problem", app.problem)
        if (app.mismatchText !== "") n("mismatch", "The chapters do not add up", app.mismatchText, "Type the start pages…")
        if (unread !== "") n("unread", "Some pages could not be read", unread, "Find the chapters again")
        if (app.joinSuggestion !== "") n("join", "This may be one part of a book", app.joinSuggestion, "Join them…", "Not parts")
        if (app.learnedText !== "") n("learned", "Your earlier fixes were applied", app.learnedText, "Undo learned")
        if (app.bookPartsText !== "") n("parts", "This book was joined from several files", app.bookPartsText)
        if (!home && app.checksFailed) n("checks", "The page checks did not finish", "Bad pages may be unmarked. F5 finds the chapters and checks the pages again.", "Find the chapters again")
        if (!home && app.standIn) n("finder", "Basic finder: bookmarks only", "The full chapter finder could not be started, so only the PDF's own bookmarks are used.")
        if (app.updateButtonText !== "") n("update", app.updateButtonText, "Split+ closes, updates and opens again by itself.",
                                           app.updateState === "available" ? "Update now" : "")
        return l
    }

    // ---- the two menus and the notices
    function entries(which) {
        const l = [], rule = {id: ""}, add = (id, text, keys, on) => l.push({id: id, text: text, keys: keys || "", on: on !== false})
        if (which === "books") {
            const can = app.bookActions(app.selectedBook)
            add("addBooks", "Add books", "Ctrl+O")
            add("addFolder", "Add a folder of books", "Ctrl+Shift+O")
            add("findAgain", "Find the chapters again", "F5", !!can.reanalyse)
            add("showFolder", "Show the book's PDF", "", !!can.show)
            add("removeBook", "Take this book off the list", "Ctrl+W", !!can.remove)
            l.push(rule)
            add("exportAll", "Export every book that is ready" + (app.readyCount > 0 ? " (" + app.readyCount + ")" : ""), "", !app.exporting)
            if (app.exportCheck.lastText !== "") add("lastExport", app.exportCheck.lastText)
            add("removeExported", "Take every exported book off the list" + (app.exportedCount > 0 ? " (" + app.exportedCount + ")" : ""), "", app.exportedCount > 0)
            if (app.bookJoined) add("saveJoined", "Save the joined book", "", !app.savingJoined)
            l.push(rule)
            add("throwAway", "Throw away everything I changed", "", app.work.canThrowAway)
        } else if (which === "more") {
            add("history", "History", "Ctrl+4")
            add("byChapter", "By chapter", "Ctrl+5")
            add("joinParts", "Join PDFs", "Ctrl+Shift+J")
            add("joinSets", "Join sets in a folder")
            add("splitChapterFile", "Cut a chapter file", "Ctrl+Shift+P")
            add("fixed", "What was checked and fixed", "Ctrl+6")
            l.push(rule)
            add("output", "Output settings")
            add("openFolder", "Open the output folder")
            add("dark", app.darkLook ? "Light look" : "Dark look", "Ctrl+Shift+L")
            add("keys", "Keys", "F1")
            add("help", "Help and updates")
            l.push(rule)
            add("oldScreens", "Old screens", "F12")
        } else {
            for (const n of root.notices) add("notice:" + n.id, n.title)
        }
        return l
    }
    function openMenu(which, button) { root.ask("settle"); menu.show(entries(which), button, 0, button.height + 4) }
    function openBooks() { root.ask("books") }      // the list of WorkBooks, with the entries above under it
    WorkMenu {
        id: menu
        objectName: "workBarMenu"
        onPicked: (id) => id === "oldScreens" ? root.oldScreens() : root.ask(id)
    }

    component Tool: WorkButton {
        property string what: ""
        property string word: ""
        property string key: ""
        look: "quiet"
        height: 32
        text: root.tight < 3 ? word : ""
        keys: root.tight < 1 ? key : ""
        Accessible.name: word
        onClicked: root.ask(what)
    }
    component Gap: Item {
        width: 9
        height: 32
        Rectangle { anchors.centerIn: parent; width: 1; height: 20; color: Press.line }
    }

    Row {
        id: leftSide
        anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
        spacing: 4
        AbstractButton {
            id: bookButton
            objectName: "workBook"
            focusPolicy: Qt.NoFocus
            hoverEnabled: true
            height: 32
            width: 58 + bookName.width
            text: bookName.text
            background: Rectangle { radius: Press.radius; color: bookButton.hovered || menu.visible ? Press.hover : "transparent" }
            contentItem: Item {
                WorkIcon { x: 8; anchors.verticalCenter: parent.verticalCenter; name: "book" }
                Text {
                    id: bookName
                    objectName: "workBookName"
                    x: 33
                    anchors.verticalCenter: parent.verticalCenter
                    width: root.home ? Math.min(implicitWidth, root.width - 520) : Math.max(60, Math.min(implicitWidth, root.width - root.fixedWidth(root.tight)))
                    text: app.selectedBook >= 0 && app.bookShort !== "" ? app.bookShort : "Split+"
                    elide: Text.ElideRight
                    font.family: Press.font
                    font.pixelSize: Press.body
                    font.weight: Font.Bold
                    color: Press.ink
                }
                WorkIcon { x: 37 + bookName.width; anchors.verticalCenter: parent.verticalCenter; size: 14; name: "down" }
            }
            HoverHandler { cursorShape: Qt.PointingHandCursor }
            ToolTip.visible: hovered && !menu.visible
            ToolTip.delay: 600
            ToolTip.text: (app.selectedBook >= 0 ? app.bookName + "\n" : "") + "The books in the list"
            onClicked: root.openBooks()
        }
        Gap { visible: !root.home }
        Tool { objectName: "workBarTable"; visible: !root.home && !app.isChapterFile; what: "table"; word: "Table"; key: "Tab"; iconName: "table"; on: root.panel === "table"
               tip: on ? "Back to checking (Tab)" : "Every chapter with its start page, in one table (Tab)" }
        Tool { objectName: "workAllPages"; visible: !root.home; what: "allPages"; word: "All pages"; key: "G"; iconName: "grid"; on: root.panel === "pages"
               tip: on ? "Back to checking (G)" : "Every page of the book, small (G)" }
        Tool { objectName: "workAllParts"; visible: root.textbook && !root.home && !app.isChapterFile; what: "allParts"; word: "All parts"; key: "W"; iconName: "cut"; on: root.panel === "kinds"
               tip: on ? "Back to checking (W)" : "The parts of every chapter, by kind (W)" }
        Tool {
            objectName: "workBad"
            visible: !root.home && !app.isChapterFile
            on: root.panel === "bad"
            what: "badPages"
            word: "Bad pages" + (app.rescanCount > 0 ? "  " + app.rescanCount : "")
            key: "B"
            iconName: "page"
            tip: on ? "Back to checking (B)" : "Bad pages (B): " + (app.rescanCount > 0 ? app.rescanCount + " worth scanning again." : "none found.")
        }
    }

    Row {
        id: rightSide
        objectName: "workBarRight"
        anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
        spacing: 4
        Text {
            id: checking
            objectName: "workChecking"
            visible: app.checkingPages
            anchors.verticalCenter: parent.verticalCenter
            rightPadding: 8
            text: root.checkingWords(root.tight, Math.round(app.qualityProgress * app.pageCount))
            font.family: Press.font
            font.pixelSize: Press.small
            color: Press.ink2
            HoverHandler { id: overChecking }
            ToolTip.visible: overChecking.hovered
            ToolTip.delay: 600
            ToolTip.text: "Split+ is looking for turned, blank and badly scanned pages. You can go on meanwhile."
        }
        WorkButton {
            id: noticeButton
            objectName: "workNotices"
            visible: root.notices.length > 0
            look: "quiet"
            height: 32
            text: "Notices " + root.notices.length
            tip: "What Split+ wants to tell you about this book"
            onClicked: root.openMenu("notices", noticeButton)
        }
        WorkButton { objectName: "workStop"; visible: root.home && !!app.workHome.front.canStop; height: 32; text: "Stop"; keys: "Shift+F5"
                     tip: "Stop reading this book"; onClicked: app.workHome.do("stop") }
        WorkButton { objectName: "workUndo"; visible: !root.home; look: "quiet"; height: 32; width: 32; iconName: "undo"; enabled: app.undoText !== ""
                     tip: app.undoText !== "" ? app.undoText + " (Ctrl+Z)" : "Undo (Ctrl+Z)"; onClicked: root.ask("undo") }
        WorkButton { objectName: "workRedo"; visible: !root.home; look: "quiet"; height: 32; width: 32; iconName: "redo"; enabled: app.redoText !== ""
                     tip: app.redoText !== "" ? app.redoText + " (Ctrl+Y)" : "Redo (Ctrl+Y)"; onClicked: root.ask("redo") }
        Gap { visible: !root.home }
        WorkButton { id: moreButton; objectName: "workBarMore"; look: "quiet"; height: 32; text: "More"; iconName: "down"; iconAfter: true
                     onClicked: root.openMenu("more", moreButton) }
        WorkButton { objectName: "workKeys"; look: "quiet"; height: 32; width: 32; text: "?"; tip: "Keys (? or F1)"; onClicked: root.ask("keys") }
        WorkButton { objectName: "workOld"; visible: root.tight < 2; look: "quiet"; height: 32; text: "Old screens"; keys: root.tight < 1 ? "F12" : ""
                     tip: "Back to the screens as they were (F12)"; onClicked: root.oldScreens() }
        Text {
            objectName: "workExporting"
            visible: app.exporting
            anchors.verticalCenter: parent.verticalCenter
            leftPadding: 8
            rightPadding: 8
            text: app.exportStage === "Stopping…" ? "Stopping…" : "Exporting " + Math.round(app.exportProgress * 100) + "%"
            font.family: Press.font
            font.pixelSize: Press.small
            font.weight: Font.DemiBold
            color: Press.ink
            HoverHandler { id: overExporting; cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: if (root.panel !== "export") root.ask("export") }
            ToolTip.visible: overExporting.hovered
            ToolTip.delay: 600
            ToolTip.text: app.exportBookName
        }
        WorkButton { objectName: "workLastExport"; visible: app.exportCheck.lastUnseen; look: "quiet"; height: 32; text: "Last export"
                     tip: app.exportCheck.lastText; onClicked: root.ask("lastExport") }
        WorkButton { id: stop; objectName: "workCancelExport"; visible: app.exporting; height: 32; text: "Cancel"; tip: "Stop the export"; onClicked: root.ask("cancelExport") }
        WorkButton {
            objectName: "workExport"
            visible: root.backWords !== "" || !root.home && !app.exporting
            height: 32
            text: root.backWords || "Export"
            keys: root.backWords !== "" ? "Esc" : root.tight < 1 ? "Ctrl+E" : ""
            tip: root.backWords !== "" ? "" : app.exportWhyNot !== "" ? app.exportWhyNot
                 : (app.partsChosen ? app.exportPartsText : app.exportChaptersText) + " (Ctrl+E)"
                   + (app.exportedText !== "" ? "\n" + app.exportedText : "") + "\nTo " + app.exportTarget
            onClicked: root.ask(root.panel === "settings" ? "output" : root.backWords !== "" ? "work" : "export")
        }
    }
    Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 1; color: Press.line }
}
