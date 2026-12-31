import QtQuick
import QtQuick.Controls

// The line under the bar: the views of the place that is in front (Chapters, Parts, Pages, Export), always at the
// left, always in the same order; how much is left there at the right, and the way back where a place needs one.
// It does nothing itself: every press is ask(what), and WorkView does it, as for the bar.
Rectangle {
    id: root
    objectName: "workStrip"
    signal ask(string what)
    property string place: ""                // "chapters", "parts", "pages", "export", "" = none
    property string panel: ""
    readonly property bool textbook: app.modeLabel === "Chapters"
    readonly property bool home: app.workHome.state !== ""
    readonly property var todo: app.work.places || ({})
    readonly property string backWords: panel === "done" ? "Back to checking" : panel === "settings" ? "Done" : ""
    height: Press.strip
    color: Press.bg

    readonly property var views: {
        const one = (id, name, words, tip, n) => ({id: id, name: name, words: words, tip: tip, n: n || 0})
        const what = textbook ? "chapter" : "paper"
        if (place === "chapters")
            return [one("oneByOne", "workOneByOne", "One by one", "One question after the other, then the starts, three at a time"),
                    one("table", "workBarTable", "As a table", "Every " + what + " with its start page, in one table (Tab)")]
        if (place === "parts")
            return app.isChapterFile ? [] : [one("allParts", "workAllParts", "Whole book", "Every part of the book, in one table (W)"),
                    one("partsOne", "workPartsOne", "Chapter by chapter", "The parts of one chapter side by side")]
        if (place === "pages") {
            if (app.isChapterFile) return []
            const l = [one("allPages", "workAllPages", "All pages", "Every page of the book, small (G)"),
                       one("badPages", "workBad", "Bad pages", "Pages worth scanning again, and what was checked (B)", app.rescanCount)]
            if (app.fixedCount > 0) l.push(one("fixed", "workFixed", "Fixed by Split+", "What was fixed, to look at or take back (Ctrl+6)", app.fixedCount))
            if ((todo.pages || 0) > 0 || now === "pagesAsk") l.unshift(one("pagesAsk", "workPagesAsk", "Questions", "The pages Split+ asks about", todo.pages))
            return l
        }
        if (place === "export") {
            if (home) return [one("output", "workSettingsView", "Settings", "Where the files go, their names, what is written")]
            const l = [one("export", "workFiles", "The files", "What is written, and where (Ctrl+E)"),
                       one("output", "workSettingsView", "Settings", "Where the files go, their names, what is written")]
            if (app.exportCheck.lastText !== "") l.push(one("lastExport", "workLastView", "Last export", app.exportCheck.lastText))
            return l
        }
        return []
    }
    readonly property string now: place === "chapters" ? (panel === "table" ? "table" : "oneByOne")
                                  : place === "parts" ? (panel === "" ? "partsOne" : "allParts")
                                  : place === "pages" ? (panel === "" ? "pagesAsk" : panel === "pages" ? "allPages" : app.workPages.listAt === 2 ? "fixed" : "badPages")
                                  : panel === "settings" ? "output" : panel === "done" ? "lastExport" : "export"
    readonly property bool needed: views.length > 1 || backWords !== ""

    // a new list only when it is really another one, so that a press is never lost
    property var shown: []
    function take() { if (JSON.stringify(views) !== JSON.stringify(shown)) shown = views }
    onViewsChanged: take()
    Component.onCompleted: take()

    Row {
        id: segs
        anchors { left: parent.left; leftMargin: 12; verticalCenter: parent.verticalCenter }
        spacing: 2
        Repeater {
            model: root.shown
            WorkButton {
                required property var modelData
                objectName: modelData.name
                compact: true
                look: "quiet"
                on: root.now === modelData.id
                text: modelData.words + (modelData.n > 0 ? "  " + modelData.n : "")
                tip: modelData.tip
                onClicked: if (!on) root.ask(modelData.id)
            }
        }
    }
    Text {
        objectName: "workStripLeft"
        anchors { left: segs.right; leftMargin: 16; right: back.visible ? back.left : parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
        horizontalAlignment: Text.AlignRight
        elide: Text.ElideRight
        text: root.todo[root.place + "Text"] || ""
        font.family: Press.font
        font.pixelSize: Press.small
        color: Press.ink2
    }
    WorkButton {
        id: back
        objectName: "workStripBack"
        visible: root.backWords !== ""
        anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
        compact: true
        text: root.backWords
        keys: "Esc"
        onClicked: root.ask(root.panel === "settings" ? "output" : "work")
    }
    Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 1; color: Press.line }
}
