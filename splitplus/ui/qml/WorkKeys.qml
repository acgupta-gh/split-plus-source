import QtQuick
import QtQuick.Controls

// Every key of the new screens (? or F1). The keys of the place he is in stand first (`place`: "" the
// working screen, "table", "kinds", "pages", "bad", "export", "history", "bychapter").
// tests/test_work_help.py reads the screens' own key code: a key that is not in this list turns it red.
WorkAsk {
    id: root
    property bool textbook: true
    property string place: ""
    readonly property string one: textbook ? "chapter" : "paper"
    most: 1000
    heading: "Keys"
    main: "Close"
    onAboutToShow: list.contentY = 0
    readonly property var all: [
        {name: "Checking", place: "", rows: [
            ["Enter", "Yes, or looks right, and go on"],
            ["Delete or N", "No, join it to the one before"],
            ["Left, Right", "It starts a page earlier or later"],
            ["178 Enter", "It starts on that page"],
            ["Ctrl+Shift+Left, Right", "It ends a page earlier or later"],
            textbook ? ["Shift+Up, Shift+Down", "Move the line on the page"] : null,
            ["F2", "Change the name"],
            textbook ? ["Shift+F2", "Change the number (at a part: the chapter's name)"] : null,
            ["F8 or F9", "Next question, or the first one"]]},
        {name: "Changing", place: "", rows: [
            textbook ? ["1 to 9", "Name the part"] : null,
            ["T", "Take the name from the page: press the heading"],
            ["C", "A new " + one + " begins here"],
            textbook ? ["P", "A new part begins here"] : null,
            ["J", "Join with the next one"],
            ["L", "Leave out, or put back"],
            ["R, Shift+R, U", "Turn the page right, left, upside down"],
            ["Ctrl+Z, Ctrl+Y", "Undo, redo"]]},
        {name: "Going round", place: "", rows: [
            textbook ? ["Up, Down", "Part before, part after"] : null,
            ["PgUp, PgDn", one[0].toUpperCase() + one.slice(1) + " before, " + one + " after"],
            ["Space", "Open the marked start"],
            ["Z", "Enlarge the page, and back"],
            ["+, -, 0", "Enlarged: larger, smaller, the whole page"],
            ["Esc", "Put a move back, or go back"],
            ["Alt+Up, Alt+Down", "Another book in the list"],
            ["Menu or Shift+F10", "The right-click menu"]]},
        {name: "Places", place: "", rows: [
            ["Tab or Ctrl+T", "The table of the book"],
            textbook ? ["W", "All parts of the book in one table"] : null,
            ["G or Ctrl+2", "All pages"],
            ["B or Ctrl+7", "Bad pages"],
            ["Ctrl+6", "What was checked and fixed"],
            ["Ctrl+3", "The questions"],
            ["Ctrl+4", "History"],
            ["Ctrl+5", "One chapter from many books"],
            ["Ctrl+1", "Back to the book"]]},
        {name: "Whole book", place: "", rows: [
            ["Ctrl+E", "Export"],
            ["Ctrl+O", "Add books"],
            ["Ctrl+Shift+O", "Add a folder of books"],
            ["Ctrl+W", "Take this book off the list"],
            ["F5", "Find the " + one + "s again"],
            ["Shift+F5", "Stop finding them"],
            ["Ctrl+Shift+J", "Join PDFs"],
            ["Ctrl+Shift+P", "Cut a chapter file"],
            ["Ctrl+Shift+L", "Light or dark"],
            ["? or F1", "This list"]]},
        {name: "In the table", place: "table", rows: [
            ["Up, Down", "Another row"],
            ["Home, End", "The first row, the last row"],
            ["Left, Right", "Move its start; on the front pages: the next page"],
            ["Tab, Shift+Tab", "In a box: the next box, the one before"],
            ["Enter, Esc", "In a box: keep it, put the old words back"],
            textbook ? ["Space", "Show or hide the parts"] : null,
            ["Tab", "Back to checking"]]},
        textbook ? {name: "Checking the parts of a chapter", place: "parts", rows: [
            ["Arrows", "Another part"],
            ["Space", "Open the marked part, to see or correct it"],
            ["1 to 9, F2", "Name the marked part"],
            ["Delete", "Join it to the one before"],
            ["P", "Mark a part that is missing"],
            ["Enter or PgDn", "Show the rest, then: these parts are right"],
            ["PgUp", "Back"]]} : null,
        textbook ? {name: "In All parts", place: "allparts", rows: [
            ["Arrows, Home, End", "Another part, a chapter, or a kind of part"],
            ["Enter", "The next yellow square; there: yes, it is right"],
            ["Delete or N", "Not a part, or: this chapter has none"],
            ["M", "Move the part"],
            ["P", "Mark another part in this chapter"],
            ["F2", "Change the name"],
            ["L", "Leave out, or put back"],
            ["Space", "Open it with the pages around it"],
            ["W or Esc", "Back to checking"]]} : null,
        textbook ? {name: "Where a part begins", place: "allparts", rows: [
            ["Left, Right", "The pages before, the pages after"],
            ["Up, Down", "Move the line on the page"],
            ["Enter", "Yes, it begins here"],
            ["Delete", "Not in this chapter"],
            ["Esc", "Back to the table"]]} : null,
        textbook ? {name: "The pages of a kind of part", place: "kinds", rows: [
            ["Up, Down", "Another kind of part"],
            ["Enter or F2", "Change its name"],
            ["L", "Save this kind, or not"],
            ["W or Esc", "Back to all parts"]]} : null,
        {name: "In All pages", place: "pages", rows: [
            ["Arrows, PgUp, PgDn", "Another page"],
            ["Home, End", "The first page, the last page"],
            ["Shift with these", "Pick all pages on the way"],
            ["Space, Ctrl+A", "Pick this page, pick all"],
            ["178 Enter", "Go to that page"],
            ["Enter", "Open its " + one],
            ["C or Ctrl+N", "A " + one + " starts here, or not"],
            ["Alt+Left, Alt+Right", "Move the page earlier or later"],
            ["G or Esc", "Back to checking"]]},
        {name: "In Bad pages", place: "bad", rows: [
            ["Up, Down", "Another page of the list"],
            ["Enter", "Do what the first button says"],
            ["Delete", "Take a fix back"],
            ["S", "The page as it was scanned"],
            ["Ctrl+Tab", "The next list"],
            ["B or Esc", "Back to checking"]]},
        {name: "History and By chapter", place: "history bychapter", rows: [
            ["Ctrl+F", "History: search"],
            ["Up, Down", "Another row"],
            ["Enter", "History: open the book again"],
            ["Left, Right", "History: the lines found in a book. By chapter: the files of a chapter"],
            ["Space", "By chapter: tick or untick"],
            ["Tab", "By chapter: the books, or the chapters"],
            ["F2", "By chapter: change a chapter's name"],
            ["Ctrl+A, Ctrl+S", "By chapter: tick all, save the ticked"],
            ["Esc", "Back to the book"]]},
        {name: "In the export", place: "export", rows: [
            ["Enter", "Export these files"],
            textbook ? ["1, 2, 3 or Up, Down", "Chapters and parts, only chapters, or only what you pick"] : null,
            textbook ? ["Arrows, Space", "Picking parts: another square of the table, tick or untick it"] : null,
            textbook ? ["Left, Right", "Folders for the parts"] : null,
            textbook ? ["K", "Picking parts: a file for each part, or one PDF for each kind"] : null,
            textbook ? ["Tab", "Picking parts: the ticks, or what is still open"] : null,
            ["PgUp, PgDn", "Go through the names"],
            ["O", "When it is done: open the folder"],
            ["Esc", "Back to checking: writing goes on"]]},
        {name: "In Join PDFs", place: "", rows: [
            ["Alt+Up, Alt+Down", "Move the marked file up or down"],
            ["Delete", "Take it out of the list"],
            ["F2", "Change the name of the new file"],
            ["Ctrl+Enter", "Join only, without finding chapters"],
            ["R", "Leave a repeated page out, or not"],
            ["F, B", "Save in another folder, or beside the files"],
            ["Space", "Sets in a folder: tick or untick"],
            ["I", "Sets in a folder: look in the folders inside it too"]]}
    ]
    // the place he is in first, the rest in their order, shared out over two columns of about one height
    readonly property var columns: {
        const l = all.filter((g) => g !== null).map((g) => ({name: g.name, place: g.place, rows: g.rows.filter((r) => r !== null)}))
        const here = (g) => place !== "" && g.place.split(" ").indexOf(place) >= 0
        const inOrder = l.filter(here).concat(l.filter((g) => !here(g)))
        const two = [[], []], high = [0, 0]
        for (const g of inOrder) {
            const c = high[1] < high[0] ? 1 : 0
            two[c].push(g)
            high[c] += g.rows.length + 2
        }
        return two
    }

    component Group: Column {
        id: group
        required property var modelData
        spacing: 4
        Text { text: group.modelData.name; font.family: Press.font; font.pixelSize: Press.body; font.weight: Font.Bold; color: Press.ink; bottomPadding: 2 }
        Repeater {
            model: group.modelData.rows
            Item {
                id: line
                required property var modelData
                width: group.width
                height: Math.max(keyWords.height, words.height)
                Rectangle {
                    id: keyWords
                    width: keyText.implicitWidth + 12
                    height: 22
                    radius: 4
                    color: Press.sunk
                    Text { id: keyText; objectName: "workKeyName"; anchors.centerIn: parent; text: line.modelData[0]; font.family: Press.font; font.pixelSize: Press.small; font.weight: Font.DemiBold; color: Press.ink }
                }
                Text {
                    id: words
                    objectName: "workKeyWords"
                    x: 172
                    width: parent.width - x
                    text: line.modelData[1]
                    wrapMode: Text.WordWrap
                    font.family: Press.font
                    font.pixelSize: Press.body
                    color: Press.ink
                }
            }
        }
    }
    Flickable {
        id: list
        objectName: "workKeysScroll"
        width: parent.width
        height: Math.min(both.height, Math.max(120, (root.parent ? root.parent.height : 640) - 190))
        contentHeight: both.height
        clip: true
        focus: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: list.contentHeight > list.height + 1 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
        Keys.onPressed: (ev) => {
            const by = {[Qt.Key_Up]: -40, [Qt.Key_Down]: 40, [Qt.Key_PageUp]: -height, [Qt.Key_PageDown]: height, [Qt.Key_Home]: -1e6, [Qt.Key_End]: 1e6}[ev.key]
            if (by === undefined) return
            contentY = Math.max(0, Math.min(Math.max(0, contentHeight - height), contentY + by))
            ev.accepted = true
        }
        Row {
            id: both
            width: list.width - 14
            spacing: 28
            Repeater {
                model: 2
                Column {
                    id: column
                    required property int index
                    width: (both.width - 28) / 2
                    spacing: 18
                    Repeater { model: root.columns[column.index]; Group { width: column.width } }
                }
            }
        }
    }
}
