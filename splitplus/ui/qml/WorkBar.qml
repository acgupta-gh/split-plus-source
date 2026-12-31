import QtQuick
import QtQuick.Controls
import QtQml.Models

// The bar over the new working screen: the start page, the book, and the order of the work: Chapters, Parts,
// Pages, Export, each with what is left there; what Split+ is doing, Undo and Redo, and the menu (since
// 31 Dec 2026; the views of a place are in the line under it, WorkStrip). It does nothing itself: every press is ask(what), and WorkView does it,
// so a key and a button are always the same thing.
Rectangle {
    id: root
    objectName: "workBar"
    signal oldScreens()
    signal ask(string what)
    property string panel: ""                // the place open over the working screen
    property string place: ""                // "chapters", "parts", "pages", "export": its button is marked
    readonly property var todo: app.work.places || ({})
    readonly property bool menuOpen: menu.visible
    readonly property bool textbook: app.modeLabel === "Chapters"
    readonly property bool home: app.workHome.state !== ""       // no book to work on is in front: only what can be done then
    readonly property Item books: bookButton
    height: Press.bar
    color: Press.panel

    // ---- what fits: the less needed words go first, the book's name takes what is left
    // 0 everything, 1 how far the page check is in per cent, 2 no numbers beside the places
    readonly property int tight: {
        if (home) return 0
        const name = Math.min(170, bold.advanceWidth(app.bookShort))
        for (let l = 0; l < 2; l++)
            if (fixedWidth(l) + name <= width) return l
        return 2
    }
    function count(id) {                     // -1 = nothing is said beside it
        const n = todo[id]
        if (n === undefined || id === "pages" && n === 0 && app.checkingPages) return -1
        return n
    }
    function nounWidth(level, words, n) { return 20 + bold.advanceWidth(words) + (level > 1 || n < 0 ? 0 : n === 0 ? 22 : 18 + small.advanceWidth(n)) + 4 }
    function fixedWidth(level) {
        let w = 16 + 36 + 66 + 13                                        // the edges, the start page, the book button without its name, a line
        w += nounWidth(level, chaptersWord, count("chapters")) + nounWidth(level, "Pages", count("pages") === 0 && app.rescanCount > 0 ? app.rescanCount : count("pages")) + nounWidth(level, "Export", -1)
        w += root.textbook ? nounWidth(level, "Parts", count("parts")) : 0
        w += app.checkingPages ? 24 + small.advanceWidth(checkingWords(level, app.pageCount)) : 0
        w += notices.length > 0 ? 24 + med.advanceWidth("Notices " + notices.length) + 6 : 0
        w += 72 + 13 + 45 + med.advanceWidth("Menu")                     // Undo, Redo, a line, the menu
        w += app.exportCheck.lastUnseen ? 24 + med.advanceWidth("Last export") : 0
        w += app.exporting ? stop.implicitWidth + 24 + small.advanceWidth("Exporting 100%") : 0
        return w + 12
    }
    readonly property string chaptersWord: textbook ? "Chapters" : "Papers"
    function checkingWords(level, done) {
        return level < 1 ? "Checking pages " + done + " of " + app.pageCount : "Checking " + Math.round(100 * done / Math.max(1, app.pageCount)) + "%"
    }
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
            add("openFolder", "Open the output folder")
            add("output", "Output settings")
            l.push(rule)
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

    // One of the four places: its word, and what is left there (a number), or a tick when nothing is.
    component Noun: AbstractButton {
        id: noun
        property string what: ""
        property string tip: ""
        property int n: -1
        property int bad: 0                  // no question, and never "done": bad pages stay bad. In grey, in place of the tick
        readonly property bool grey: said === 0 && bad > 0
        readonly property bool on: root.place === what
        readonly property int said: root.tight > 1 ? -1 : n
        focusPolicy: Qt.NoFocus
        hoverEnabled: true
        height: 32
        width: 10 + noun.contentItem.implicitWidth
        Accessible.name: text + (n > 0 ? ", " + n + " left" : grey ? ", " + bad + " bad" : n === 0 ? ", done" : "")
        background: Rectangle { radius: Press.radius; color: noun.on ? Press.accentSoft : noun.hovered ? Press.hover : "transparent" }
        contentItem: Item {
            implicitWidth: word.implicitWidth + (noun.said < 0 ? 0 : noun.said === 0 && !noun.grey ? 22 : badge.width + 6)
            Text {
                id: word
                x: 0
                anchors.verticalCenter: parent.verticalCenter
                leftPadding: 10
                rightPadding: 0
                width: implicitWidth
                text: noun.text
                font.family: Press.font
                font.pixelSize: Press.body
                font.weight: Font.Bold
                color: Press.ink
            }
            Rectangle {
                id: badge
                objectName: "workLeftIn_" + noun.what
                visible: noun.said > 0 || noun.grey
                x: word.width + 6
                anchors.verticalCenter: parent.verticalCenter
                width: Math.max(20, number.implicitWidth + 12)
                height: 20
                radius: 10
                color: noun.grey ? "transparent" : Press.checkSoft
                border.width: noun.grey ? 1 : 0
                border.color: Press.ink3
                Text { id: number; anchors.centerIn: parent; text: noun.grey ? noun.bad : noun.said; font.family: Press.font; font.pixelSize: Press.small; font.weight: Font.DemiBold; color: noun.grey ? Press.ink2 : Press.check }
            }
            WorkIcon { objectName: "workDone_" + noun.what; visible: noun.said === 0 && !noun.grey; x: word.width + 6; anchors.verticalCenter: parent.verticalCenter; size: 16; name: "check"; color: Press.accent }
        }
        HoverHandler { cursorShape: Qt.PointingHandCursor }
        ToolTip.visible: hovered && tip !== ""
        ToolTip.delay: 600
        ToolTip.text: tip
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
        WorkButton { objectName: "workStartPage"; look: "quiet"; height: 32; width: 32; iconName: "home"; on: app.workHome.adding
                     tip: app.workHome.adding && !root.home ? "" : "Start page: split a book, join PDFs, one chapter from many books"; onClicked: root.ask("start") }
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
                    width: root.home ? Math.min(implicitWidth, root.width - 560) : Math.max(60, Math.min(implicitWidth, root.width - root.fixedWidth(root.tight)))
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
        Noun { objectName: "workNoun_chapters"; visible: !root.home && !app.isChapterFile; what: "chapters"; text: root.chaptersWord; n: root.count("chapters")
               tip: root.todo.chaptersText || "" }
        Noun { objectName: "workNoun_parts"; visible: root.textbook && !root.home; what: "parts"; text: "Parts"; n: root.count("parts")
               tip: root.todo.partsText || "" }
        Noun { objectName: "workNoun_pages"; visible: !root.home; what: "pages"; text: "Pages"; n: root.count("pages")
               bad: app.isChapterFile ? 0 : app.rescanCount; tip: root.todo.pagesText || "" }
        Noun {
            objectName: "workExport"
            visible: !root.home
            what: "export"
            text: "Export"
            tip: app.exportWhyNot !== "" ? app.exportWhyNot
                 : (app.partsChosen ? app.exportPartsText : app.exportChaptersText) + " (Ctrl+E)"
                   + (app.exportedText !== "" ? "\n" + app.exportedText : "") + "\nTo " + app.exportTarget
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
        WorkButton { id: moreButton; objectName: "workBarMore"; look: "quiet"; height: 32; text: "Menu"; iconName: "down"; iconAfter: true
                     onClicked: root.openMenu("more", moreButton) }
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
    }
    Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 1; color: Press.line }
}
