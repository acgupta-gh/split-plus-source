import QtQuick
import QtQuick.Controls

// After an export, and "every book that is ready". Four looks of one frame, by app.exportCheck.stage:
//   "done"        what was written, what there is to know about it, the next book
//   "all"         the books that are ready and those left out, before anything is written
//   "allWriting"  the same, while they are written
//   "allDone"     the books written, their notes beside them
// It only shows what app.exportCheck says and hands every press back to it.
Rectangle {
    id: root
    objectName: "workDone"
    color: Press.bg
    clip: true

    property bool keysOn: true
    readonly property bool typing: false
    signal ask(string what)                  // "addBooks", "chooseFolder": what only the window can do
    signal menuAsked(string where, int row, var item, real x, real y)

    readonly property var c: app.exportCheck
    readonly property string stage: c.stage
    readonly property bool one: stage === "done"
    readonly property bool writing: stage === "allWriting"
    readonly property bool narrow: width < 1180
    readonly property var head: c.head || ({})
    readonly property var where: c.where || ({})
    readonly property var main: c.main || ({})
    readonly property string path: where.path || ""
    readonly property bool canOpen: path !== "" && where.reachable !== false
    readonly property string addWords: "Add another book"

    // what the filled button is: the next book, another book, or (it did not finish) the check again
    readonly property string mainText: main.text || ""
    readonly property bool leadsOn: mainText !== "" && !!c.next && mainText === c.next.name
    readonly property bool adds: mainText === addWords
    readonly property bool after: one || stage === "allDone"

    // A press or an Enter meant for the button that stood here a moment ago is not an answer to this screen.
    property real arrivedAt: Date.now()
    onStageChanged: arrivedAt = Date.now()
    onVisibleChanged: if (visible) arrivedAt = Date.now()
    function early(ms) { return Date.now() - arrivedAt < ms }

    function goOn() {
        if (mainText === "" || writing) return
        if (main.on === false) { if (main.why) app.message(main.why) }
        else if (adds) ask("addBooks")
        else c.go()
    }
    function openIt() { if (one && canOpen) c.openFolder(path) }
    function scroll(how) { if (one) files.scroll(how); else shelf.scroll(how) }

    // The keys of this screen. true = it had a use for the key.
    function handle(ev, ctrl, shift, alt) {
        const k = ev.key, held = ev.isAutoRepeat
        if (alt) return false
        if (k === Qt.Key_Menu || (k === Qt.Key_F10 && shift)) {
            if (one) menuAsked("where", -1, whereRow, 26, whereRow.height)
            else menuAsked("", -1, west, west.pad, 60)
            return true
        }
        if (ctrl) {
            if (k !== Qt.Key_O || shift || !after) return false
            if (!held) ask("addBooks")
            return true
        }
        if (k === Qt.Key_Return || k === Qt.Key_Enter) { if (!held && !early(350)) goOn(); return true }
        if (k === Qt.Key_Escape) { if (!held) c.close(); return true }
        if (k === Qt.Key_O && one) { if (!held) openIt(); return true }
        const how = {[Qt.Key_Up]: "up", [Qt.Key_Down]: "down", [Qt.Key_PageUp]: "pageUp", [Qt.Key_PageDown]: "pageDown",
                     [Qt.Key_Home]: "home", [Qt.Key_End]: "end"}[k]
        if (how === undefined) return false
        scroll(how)
        return true
    }

    component Words: Text {
        textFormat: Text.PlainText
        wrapMode: Text.WrapAtWordBoundaryOrAnywhere
        font.family: Press.font
        font.pixelSize: Press.body
        color: Press.ink2
    }
    component Lane: ScrollBar {
        width: 11
        padding: 3
        background: null
        contentItem: Rectangle { implicitWidth: 5; radius: 2.5; color: Press.ink3 }
    }
    component Whole: Item {                  // the tip of words that were cut
        property string text: ""
        property bool cut: false
        anchors.fill: parent
        HoverHandler { id: over }
        ToolTip.visible: over.hovered && cut
        ToolTip.delay: 600
        ToolTip.text: text
    }
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.RightButton
        onClicked: (e) => root.menuAsked("", -1, root, e.x, e.y)
    }

    // ---------------------------------------------------------------- left: what was written, or the books
    Item {
        id: west
        readonly property int pad: root.narrow ? 24 : 32
        anchors { left: parent.left; right: east.left; top: parent.top; bottom: parent.bottom }

        Flickable {
            id: page
            objectName: "workDoneLeft"
            anchors { fill: parent; topMargin: 24; bottomMargin: 16 }
            contentHeight: lower.y + lower.height
            interactive: contentHeight > height + 1
            clip: interactive
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: Lane { policy: page.interactive ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }

            Column {
                id: upper
                x: west.pad
                width: page.width - 2 * west.pad
                Words {
                    objectName: "workDoneTitle"
                    width: parent.width
                    text: root.head.title || ""
                    font.pixelSize: 20
                    font.weight: Font.Bold
                    lineHeight: 26
                    lineHeightMode: Text.FixedHeight
                    color: Press.ink
                }
                Words { objectName: "workDoneSub"; width: parent.width; visible: text !== ""; text: root.head.sub || "" }
                Repeater {
                    model: root.head.notes || []
                    Words { required property string modelData; width: upper.width; topPadding: 6; text: modelData; color: Press.ink }
                }
                Item { width: 1; height: 14 }
                Item {
                    id: whereRow
                    objectName: "workDoneWhere"
                    visible: root.one && root.path !== ""
                    width: parent.width
                    height: 46
                    MouseArea {
                        anchors.fill: parent
                        acceptedButtons: Qt.RightButton
                        onClicked: (e) => root.menuAsked("where", -1, whereRow, e.x, e.y)
                    }
                    WorkIcon { id: folderIcon; name: "folder"; y: 9 }
                    TextMetrics {
                        id: cutPath
                        font: pathText.font
                        text: root.path
                        elide: Qt.ElideMiddle
                        elideWidth: Math.max(60, pathText.width - 6)
                    }
                    TextInput {              // may be marked and copied; whole while he does
                        id: pathText
                        objectName: "workDonePath"
                        anchors { left: folderIcon.right; leftMargin: 9; right: folderButtons.left; rightMargin: 12 }
                        y: 0
                        height: 36
                        verticalAlignment: TextInput.AlignVCenter
                        text: activeFocus ? root.path : cutPath.elidedText
                        readOnly: true
                        selectByMouse: true
                        clip: true
                        color: Press.ink
                        selectionColor: Press.accent
                        selectedTextColor: Press.accentInk
                        font.family: Press.font
                        font.pixelSize: Press.body
                        font.weight: Font.DemiBold
                        Whole { text: root.path; cut: cutPath.elidedText !== root.path && !pathText.activeFocus }
                    }
                    Row {
                        id: folderButtons
                        anchors.right: parent.right
                        y: 3
                        spacing: 6
                        WorkButton {
                            objectName: "workDoneOther"
                            visible: root.where.other === true || root.where.reachable === false
                            height: 30
                            compact: true
                            text: "Another folder"
                            onClicked: root.ask("chooseFolder")
                        }
                        WorkButton {
                            objectName: "workDoneOpen"
                            height: 30
                            compact: true
                            enabled: root.canOpen
                            text: "Open the folder"
                            keys: "O"
                            onClicked: root.openIt()
                        }
                    }
                }
                Rectangle { width: parent.width; height: 1; color: Press.line }
                Item { width: 1; height: 6 }
            }
            Item {
                id: lower
                x: west.pad
                y: upper.height
                width: page.width - 2 * west.pad
                height: Math.max(4 * 26, page.height - upper.height)
                WorkFiles {
                    id: files
                    visible: root.one
                    anchors.fill: parent
                    rows: root.one ? root.c.files : null
                    onMenuAsked: (row, item, x, y) => root.menuAsked("files", row, item, x, y)
                }
                Flickable {
                    id: shelf
                    objectName: "workDoneBooks"
                    visible: !root.one
                    anchors.fill: parent
                    contentHeight: books.height
                    clip: true
                    interactive: contentHeight > height
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: Lane { policy: shelf.interactive ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
                    function scroll(how) {
                        const most = Math.max(0, contentHeight - height)
                        const to = {up: contentY - 52, down: contentY + 52, pageUp: contentY - height + 52, pageDown: contentY + height - 52, home: 0, end: most}[how]
                        contentY = Math.max(0, Math.min(most, to))
                    }
                    Column {
                        id: books
                        width: shelf.width - (shelf.interactive ? 16 : 0)
                        Repeater {
                            model: root.c.books
                            Item {
                                id: book
                                required property int index
                                required property string name
                                required property string count
                                required property string where
                                required property bool ok
                                objectName: "workBook_" + index
                                visible: ok
                                width: books.width
                                height: ok ? 52 : 0
                                MouseArea {
                                    anchors.fill: parent
                                    acceptedButtons: Qt.RightButton
                                    onClicked: (e) => root.menuAsked("book", book.index, book, e.x, e.y)
                                }
                                WorkIcon { y: 8; name: "book"; color: Press.ink3 }
                                Words {
                                    id: bookName
                                    x: 27
                                    y: 7
                                    width: bookCount.x - x - 12
                                    text: book.name
                                    wrapMode: Text.NoWrap
                                    elide: Text.ElideRight
                                    font.weight: Font.DemiBold
                                    color: Press.ink
                                    Whole { text: book.name; cut: bookName.truncated }
                                }
                                Words {
                                    id: bookWhere
                                    x: 27
                                    y: 27
                                    width: bookCount.x - x - 12
                                    text: book.where
                                    wrapMode: Text.NoWrap
                                    elide: Text.ElideMiddle
                                    font.pixelSize: Press.small
                                    Whole { text: book.where; cut: bookWhere.truncated }
                                }
                                Words {
                                    id: bookCount
                                    anchors.right: bookOpen.visible ? bookOpen.left : parent.right
                                    anchors.rightMargin: bookOpen.visible ? 10 : 0
                                    anchors.verticalCenter: parent.verticalCenter
                                    wrapMode: Text.NoWrap
                                    text: book.count
                                    font.weight: Font.DemiBold
                                    color: Press.ink
                                }
                                WorkButton {
                                    id: bookOpen
                                    objectName: "workBookOpen_" + book.index
                                    visible: root.stage === "allDone" && book.where !== ""
                                    anchors.right: parent.right
                                    anchors.verticalCenter: parent.verticalCenter
                                    compact: true
                                    text: "Open the folder"
                                    onClicked: root.c.openFolder(book.where)
                                }
                                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Press.line }
                            }
                        }
                    }
                }
            }
        }
    }

    // ---------------------------------------------------------------- right: what there is to know, and what comes next
    Rectangle {
        id: east
        anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
        width: root.narrow ? 400 : 480
        color: Press.panel
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.RightButton
            onClicked: (e) => root.menuAsked("", -1, east, e.x, e.y)
        }
        Rectangle { width: 1; height: parent.height; color: Press.line }
        Words {
            id: heading
            x: 24
            y: 24
            width: parent.width - 48
            text: root.one ? "To know about these files" : root.stage === "allDone" ? "To know about these books" : "Left out"
            font.pixelSize: 16
            font.weight: Font.Bold
            color: Press.ink
        }
        WorkLines {
            id: known
            objectName: "workDoneLines"
            visible: root.one
            anchors { left: parent.left; leftMargin: 24; right: parent.right; rightMargin: 24; top: heading.bottom; topMargin: 8; bottom: foot.top; bottomMargin: 14 }
            lines: root.one ? (root.c.lines || []) : []
            onPressed: (key) => root.c.line(key)
            onMenuAsked: (row, item, x, y) => root.menuAsked("line", row, item, x, y)
        }
        Flickable {
            id: said
            objectName: "workDoneSaid"
            visible: !root.one
            anchors.fill: known
            contentHeight: about.height
            clip: true
            interactive: contentHeight > height
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: Lane { policy: said.interactive ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
            Column {
                id: about
                width: said.width - (said.interactive ? 14 : 0)
                Words {
                    visible: bad.height + good.height === 0
                    topPadding: 8
                    text: root.stage === "allDone" ? "Nothing." : "No book is left out."
                }
                Said { id: bad; bad: true }          // failed or left out: first
                Said { id: good; bad: false }        // written, with something to say
            }
        }

        // ---- the foot: it never moves
        Column {
            id: foot
            anchors { left: parent.left; leftMargin: 24; right: parent.right; rightMargin: 24; bottom: parent.bottom; bottomMargin: 24 }
            spacing: 8
            Words {
                visible: root.after && root.leadsOn
                text: "Next in your list"
                font.pixelSize: Press.small
                font.weight: Font.DemiBold
            }
            WorkBarLine { visible: root.writing; width: parent.width; f: root.c.progress.f || 0 }
            Item {
                visible: root.writing
                width: parent.width
                height: 40
                Words {
                    id: atBook
                    objectName: "workDoneAt"
                    anchors { left: parent.left; right: stopButton.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
                    wrapMode: Text.NoWrap
                    elide: Text.ElideRight
                    text: root.c.progress.stopping ? "Stopping…" : root.c.progress.text || ""
                    color: Press.ink
                    Whole { text: root.c.progress.tip || atBook.text; cut: atBook.truncated || !!root.c.progress.tip }
                }
                WorkButton {
                    id: stopButton
                    objectName: "workDoneStop"
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    enabled: !root.c.progress.stopping
                    text: "Stop"
                    onClicked: if (!root.early(500)) root.c.stop()
                }
            }
            Words {
                objectName: "workDoneWhy"
                visible: !root.writing && text !== ""
                width: parent.width
                text: root.main.on === false ? root.main.why || "" : ""
            }
            WorkButton {
                objectName: "workDoneMain"
                visible: !root.writing && root.mainText !== ""
                width: parent.width
                height: Math.max(44, implicitHeight)
                wide: true
                look: "main"
                enabled: root.main.on !== false
                text: root.mainText
                keys: "Enter"
                onClicked: if (!root.early(500)) root.goOn()
            }
            WorkButton {
                objectName: "workDoneSecond"
                readonly property bool add: root.after && root.leadsOn
                visible: !(root.after && root.adds)      // then the filled one adds, and the bar goes back
                width: parent.width
                height: 44
                wide: true
                text: add ? root.addWords : "Back to checking"
                keys: add ? "Ctrl+O" : "Esc"
                onClicked: if (root.early(500)) return; else if (add) root.ask("addBooks"); else root.c.close()
            }
        }
    }

    // one group of books on the right: name, and under it why, or its notes
    component Said: Column {
        id: group
        property bool bad: false
        width: parent.width
        Repeater {
            model: root.c.books
            Item {
                id: entry
                required property int index
                required property int uid
                required property string name
                required property string why
                required property bool ok
                required property var notes
                readonly property var list: notes || []
                readonly property bool here: group.bad ? !ok : ok && list.length > 0
                objectName: here ? "workSaid_" + index : ""
                visible: here
                width: group.width
                height: here ? words.height + 19 : 0
                MouseArea {
                    anchors.fill: parent
                    acceptedButtons: Qt.RightButton
                    onClicked: (e) => root.menuAsked("book", entry.index, entry, e.x, e.y)
                }
                WorkSign {
                    visible: !entry.ok || root.stage === "allDone"
                    y: 10
                    size: 18
                    st: entry.ok ? "" : root.stage === "allDone" ? "check" : "new"
                }
                WorkIcon { visible: entry.ok; y: 10; name: "page"; size: 16; color: Press.ink3 }
                Column {
                    id: words
                    x: 27
                    y: 9
                    width: parent.width - x - (openButton.visible ? openButton.width + 10 : 0)
                    spacing: 2
                    Words { width: parent.width; text: entry.name; font.weight: Font.DemiBold; color: Press.ink }
                    Words { visible: text !== ""; width: parent.width; text: entry.why }
                    Repeater {
                        model: entry.here ? entry.list : []
                        Words { required property string modelData; width: words.width; text: modelData }
                    }
                }
                WorkButton {
                    id: openButton
                    objectName: "workSaidOpen_" + entry.index
                    visible: !entry.ok && !root.writing
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    compact: true
                    text: "Open it"
                    onClicked: root.c.menuDo("book:" + entry.uid)     // the vm finds the book: rows here are not the list's
                }
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Press.line }
            }
        }
    }
}
