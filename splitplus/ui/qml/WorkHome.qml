import QtQuick
import QtQuick.Controls
import QtQuick.Shapes

// What the new screen shows while no book's chapters are in front: the place to add books, the books of a
// folder, a book waiting or being read, and a book that was stopped, could not be split or was seen before.
// app.workHome says which (`state`) and in what words (`front`); every press and key goes back to it.
Rectangle {
    id: root
    objectName: "workHome"
    color: Press.bg

    // the members every panel of the new screen has (WorkView treats them alike)
    signal menuAsked(string key, var item, real x, real y)      // "book:<entryIndex>"
    signal back()
    signal ask(string what)                  // "addBooks", "addFolder", "history", "keys": WorkView does it
    property bool keysOn: false
    readonly property bool typing: false
    readonly property bool popupOpen: menu.visible
    function settle() {}

    readonly property var home: app.workHome
    readonly property string state_: home.state
    readonly property var front: home.front
    readonly property bool adding: home.adding           // the start page: no book in front, or he went to it from one
    readonly property bool started: state_ === "start"   // ... from one: it lies over that book, whose keys do nothing here
    readonly property bool folder: state_ === "folder"
    readonly property bool reading: state_ === "finding" || state_ === "waiting"
    readonly property bool card: state_ === "stopped" || state_ === "failed" || state_ === "held"

    // ---- the buttons: a new list only when it is really another one, so a press is never lost
    property var buttons: []
    function take() {
        const now = front.buttons || []
        if (JSON.stringify(now) !== JSON.stringify(buttons)) buttons = now
    }
    property string mark: ""                 // the row at the right the arrows are on; "" = Enter means the main button
    onState_Changed: mark = ""
    Component.onCompleted: take()
    Connections {
        target: root.home
        function onTold() { root.take() }
        function onAsk(what) { root.ask(what) }
    }

    // ---- the keys. What this screen has no use for stops here, or it would act on the chapters that are not shown
    function handle(ev, ctrl, shift, alt) {
        const k = ev.key, held = ev.isAutoRepeat
        if (menu.visible) return true
        if (k === Qt.Key_F1 || k === Qt.Key_F12) return false
        if (ev.text === "?" && !ctrl && !alt) { if (!held) ask("keys"); return true }
        if (ctrl && shift && k === Qt.Key_L) return false
        if (folder) {                        // the list lies over the book in front: nothing may reach that book
            if (alt) return true
            if (books.item && books.item.handle(k, ctrl, shift, held)) return true
        } else {
            if (alt) return !(k === Qt.Key_Up || k === Qt.Key_Down)
            if (started && (k === Qt.Key_F5 || ctrl && !shift && [Qt.Key_W, Qt.Key_E].includes(k))) return true
            if (started && ctrl && !shift && k === Qt.Key_1) return false            // "Back to the book"
            if (k === Qt.Key_F5) return false
            if (ctrl && shift) return ![Qt.Key_O, Qt.Key_J, Qt.Key_P].includes(k)
            if (ctrl && [Qt.Key_O, Qt.Key_W, Qt.Key_E, Qt.Key_4, Qt.Key_5].includes(k)) return false
        }
        if (k === Qt.Key_Menu || (k === Qt.Key_F10 && shift)) { menuHere(); return true }
        if (ctrl || held && k !== Qt.Key_Up && k !== Qt.Key_Down) return true
        if (k === Qt.Key_Return || k === Qt.Key_Enter) {
            if (mark !== "") home.open(mark)
            else home.enter()
        } else if (k === Qt.Key_Delete) {
            if (mark !== "") home.takeOff(mark)
        } else if (k === Qt.Key_Escape) {
            if (mark !== "") mark = ""
            else if (!home.escape()) back()
        } else if (k === Qt.Key_Up || k === Qt.Key_Down) {
            step(k === Qt.Key_Up ? -1 : 1)
        }
        return true
    }
    function step(by) {
        if (!aside.visible) return
        let at = -1
        for (let i = 0; i < rows.count; i++) if (rows.itemAt(i).key === mark) at = i
        if (at < 0 && by < 0) return
        at = Math.min(rows.count - 1, at + by)
        mark = at < 0 ? "" : rows.itemAt(at).key
    }

    // ---- the menus: a book's own comes from outside; the rows here have small ones of their own
    WorkMenu {
        id: menu
        objectName: "workHomeMenu"
        property var what: null              // {key} a row at the right, {row} a row of the folder
        onPicked: (id) => {
            if (id === "open") root.home.open(what.key)
            else if (id === "openFolder") root.home.openFolder(what.key)
            else if (id === "takeOff") root.home.takeOff(what.key)
            else if (id === "tick") app.folderScan.toggle(what.row)
            else if (id === "tickAll" && books.item) books.item.tickAll()
        }
    }
    function rowMenu(row, item, x, y) {
        menu.what = {key: row.key}
        const l = [{id: "open", text: "Open it", keys: "Enter"}]
        if (row.folder) l.push({id: "openFolder", text: row.there ? "Open the folder" : "The folder is not there any more", keys: "", on: row.there})
        if (row.off) l.push({id: "takeOff", text: "Take it off the list", keys: "Del"})
        menu.show(l, item, x, y)
    }
    function folderMenu(row, item, x, y) {
        menu.what = {row: row}
        const l = [{id: "tick", text: item.ticked ? "Untick it" : "Tick it", keys: "Space", on: item.usable}]
        if (app.folderScan.count > 1) l.push({id: "tickAll", text: app.folderScan.chosenCount > 0 ? "Untick all" : "Tick all", keys: "Ctrl+A"})
        menu.show(l, item, x, y)
    }
    function menuHere() {
        if (folder) {
            const f = books.item, row = f && !f.looking && !f.none ? f.rowItem() : null
            if (row) folderMenu(f.at, row, 44, row.height)
            return
        }
        for (let i = 0; i < rows.count; i++)
            if (mark !== "" && rows.itemAt(i).key === mark) { rowMenu(rows.itemAt(i), rows.itemAt(i).line, 30, rows.itemAt(i).line.height); return }
        if (!adding && app.selectedBook >= 0) menuAsked("book:" + app.selectedBook, middle, 24, 24)
    }
    MouseArea {                              // right-click on a book's screen = that book's menu
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onPressed: root.mark = ""
        onClicked: (m) => {
            if (m.button === Qt.RightButton && !root.adding && !root.folder && app.selectedBook >= 0)
                root.menuAsked("book:" + app.selectedBook, root, m.x, m.y)
        }
        onWheel: (w) => w.accepted = true
    }

    component Words: Text {
        font.family: Press.font
        font.pixelSize: Press.body
        color: Press.ink2
    }
    component TwoLines: Words {              // a long name: two lines, then "…"; its file name is in the tip
        property string whole: ""
        wrapMode: Text.WrapAtWordBoundaryOrAnywhere
        maximumLineCount: 2
        elide: Text.ElideRight
        HoverHandler { id: overWords }
        ToolTip.visible: overWords.hovered && ToolTip.text !== ""
        ToolTip.delay: 600
        ToolTip.text: whole !== "" ? whole : truncated ? text : ""
    }
    component Job: AbstractButton {          // one of the other jobs: a picture, its name, what it is for
        id: job
        property string what: ""
        property string iconName: ""
        property string title: ""
        property string words: ""
        property string also: ""             // a second job of the same kind, as a small button in it
        property string alsoWords: ""
        property string tip: ""
        readonly property real wants: about.implicitHeight + 24
        objectName: "workJob_" + what
        focusPolicy: Qt.NoFocus
        hoverEnabled: true
        width: (parent.width - 2 * parent.spacing) / 3
        height: parent.most
        text: title
        HoverHandler { cursorShape: Qt.PointingHandCursor }
        ToolTip.visible: hovered && tip !== ""
        ToolTip.delay: 600
        ToolTip.text: tip
        onClicked: root.ask(what)
        background: Rectangle { radius: Press.radius; color: job.hovered ? Press.hover : Press.panel; border.color: job.hovered ? Press.accent : Press.line }
        contentItem: Item {
            Column {
                id: about
                x: 14
                y: 12
                width: parent.width - 28
                spacing: 5
                Row {
                    width: parent.width
                    spacing: 9
                    WorkIcon { id: sketch; name: job.iconName; size: 20; color: Press.accent }
                    Words { width: parent.width - 29; text: job.title; wrapMode: Text.WordWrap; font.weight: Font.Bold; color: Press.ink }
                }
                Words { width: parent.width; text: job.words; wrapMode: Text.WordWrap; font.pixelSize: Press.small }
                WorkButton { objectName: "workJob_" + job.also; visible: job.also !== ""; compact: true; text: job.alsoWords; onClicked: root.ask(job.also) }
            }
        }
    }
    component Do: WorkButton {
        required property var modelData
        objectName: "workHomeDo_" + modelData.id
        look: modelData.look || ""
        text: modelData.text || ""
        keys: modelData.keys || ""
        enabled: modelData.on !== false
        height: 36
        iconName: modelData.id === "addFolder" ? "folder" : ""
        onClicked: root.home.do(modelData.id)
    }

    // ---- the left column while a book waits or is read
    Rectangle {
        id: column
        visible: root.reading
        width: visible ? 320 : 0
        height: parent.height
        color: Press.panel
        Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Press.line }
        Column {
            anchors { fill: parent; margins: 24 }
            spacing: 8
            Words {
                objectName: "workHomeTitle"
                width: parent.width
                text: root.front.title || ""
                wrapMode: Text.WordWrap
                font.pixelSize: Press.title
                font.weight: Font.Bold
                color: Press.ink
            }
            Item { visible: root.state_ === "finding"; width: 1; height: 2 }
            Rectangle {
                visible: root.state_ === "finding"
                width: parent.width
                height: 8
                radius: 4
                color: Press.sunk
                Rectangle {
                    objectName: "workHomeBar"
                    width: Math.round(parent.width * Math.max(0, Math.min(1, app.progress)))
                    height: parent.height
                    radius: 4
                    color: Press.accent
                }
            }
            Words {
                objectName: "workHomeShare"
                visible: root.state_ === "finding"
                text: Math.round(app.progress * 100) + " %"
                font.weight: Font.DemiBold
                color: Press.ink
            }
            Words {
                objectName: "workHomeStage"
                visible: root.state_ === "finding" && text !== ""
                width: parent.width
                text: app.stage
                wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                maximumLineCount: 4
                elide: Text.ElideRight
            }
            Words {
                objectName: "workHomeText"
                visible: text !== ""
                width: parent.width
                topPadding: 8
                text: root.front.text || ""
                wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                maximumLineCount: 8
                elide: Text.ElideRight
                font.pixelSize: Press.small
                lineHeight: 1.15
            }
            Words {
                objectName: "workHomeNote"
                visible: text !== ""
                width: parent.width
                text: root.front.note || ""
                wrapMode: Text.WordWrap
                font.pixelSize: Press.small
                lineHeight: 1.15
                color: Press.ink3
            }
        }
    }

    // ---- the middle
    Item {
        id: middle
        anchors { left: column.right; right: aside.left; top: parent.top; bottom: parent.bottom }

        // no book: the place to drop one
        Column {
            visible: root.adding
            anchors { fill: parent; leftMargin: 48; rightMargin: 48; topMargin: 24; bottomMargin: 20 }
            spacing: 12
            Words { text: "Split a book"; font.pixelSize: 18; font.weight: Font.Bold; color: Press.ink }
            AbstractButton {
                id: drop
                objectName: "workDrop"
                focusPolicy: Qt.NoFocus
                hoverEnabled: true
                width: parent.width
                height: Math.max(120, Math.min(340, middle.height - 44 - 24 - 36 - jobs.height - 12 * 4 - 8))
                text: root.front.title || "Drop a book here"
                Accessible.name: "Add books"
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                onClicked: root.home.do("add")
                background: Shape {
                    preferredRendererType: Shape.CurveRenderer
                    ShapePath {
                        strokeColor: drop.hovered ? Press.accent : Press.ink3
                        strokeWidth: 2
                        strokeStyle: ShapePath.DashLine
                        dashPattern: [3, 2]
                        fillColor: drop.hovered ? Press.accentSoft : Press.panel
                        PathRectangle { x: 1; y: 1; width: drop.width - 2; height: drop.height - 2; radius: Press.radius }
                    }
                }
                contentItem: Item {
                    Column {
                        anchors.centerIn: parent
                        width: parent.width - 48
                        spacing: 6
                        WorkIcon { anchors.horizontalCenter: parent.horizontalCenter; name: "add"; size: 32; color: Press.accent }
                        Words {
                            objectName: "workDropWords"
                            width: parent.width
                            horizontalAlignment: Text.AlignHCenter
                            wrapMode: Text.WordWrap
                            text: drop.text
                            font.pixelSize: 18
                            font.weight: Font.Bold
                            color: Press.ink
                        }
                        Words {
                            width: parent.width
                            horizontalAlignment: Text.AlignHCenter
                            wrapMode: Text.WordWrap
                            text: root.front.text || "PDF textbooks and sample-paper books, scanned or not"
                        }
                    }
                }
            }
            Row {
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: 8
                Repeater { model: root.adding ? root.buttons : []; Do {} }
            }
            Item { width: 1; height: 8 - parent.spacing }
            Column {
                id: jobs
                width: parent.width
                spacing: 12
                Words { text: "Other jobs"; font.pixelSize: 18; font.weight: Font.Bold; color: Press.ink }
                Row {
                    id: jobRow
                    width: parent.width
                    spacing: 12
                    // all as high as the one with the most lines
                    readonly property real most: Math.max(cutJob.wants, joinJob.wants, gatherJob.wants)
                    Job { id: cutJob; what: "splitChapterFile"; iconName: "cut"; title: "Cut one chapter into parts"; tip: "Ctrl+Shift+P"
                          words: "You have a chapter as a PDF and want its MCQs, exercises and answers apart." }
                    Job { id: joinJob; what: "joinParts"; iconName: "join"; title: "Join PDFs"; tip: "Ctrl+Shift+J"
                          words: "A book scanned in pieces becomes one PDF."; also: "joinSets"; alsoWords: "Join sets in a folder" }
                    Job { id: gatherJob; what: "byChapter"; iconName: "book"; title: "One chapter from many books"; tip: "Ctrl+5"
                          words: "“Goodwill” from every book you have split, in one place." }
                }
            }
        }

        // the books of a folder
        Loader {
            id: books
            anchors { fill: parent; leftMargin: 48; rightMargin: 48; topMargin: 40; bottomMargin: 32 }
            active: root.folder
            sourceComponent: WorkFolder { onMenuAsked: (row, item, x, y) => root.folderMenu(row, item, x, y) }
        }

        // being read: the book's first page, large
        Item {
            visible: root.reading
            anchors { fill: parent; margins: 24; bottomMargin: 16 }
            WorkThumb {
                id: first
                objectName: "workHomePage"
                anchors { left: parent.left; right: parent.right; top: parent.top; bottom: caption.top; bottomMargin: 14 }
                visible: root.reading && page > 0
                live: visible
                page: root.reading ? root.front.page || 0 : 0
            }
            Column {
                id: caption
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                spacing: 2
                TwoLines {
                    objectName: "workHomeName"
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    text: root.front.name || ""
                    whole: root.front.tip || ""
                    font.weight: Font.DemiBold
                    color: Press.ink
                }
                Words {
                    objectName: "workHomePages"
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    elide: Text.ElideRight
                    text: root.front.pages || ""
                    font.pixelSize: Press.small
                }
            }
        }

        // stopped, could not be split, seen before: what happened, and what he can do
        Row {
            visible: root.card
            anchors { fill: parent; margins: 48 }
            spacing: 28
            WorkThumb {
                id: small
                objectName: "workHomeSmall"
                visible: root.card && page > 0
                live: visible
                page: root.card ? root.front.page || 0 : 0
                width: middle.width < 860 ? 180 : 240
                height: width * 1.4
                alongX: 1
            }
            Item {
                width: Math.min(620, parent.width - (small.visible ? small.width + 28 : 0))
                height: parent.height
                Column {
                    id: said
                    width: parent.width
                    spacing: 10
                    Row {
                        width: parent.width
                        spacing: 10
                        WorkSign { id: sign; visible: st !== ""; y: 3; size: 20; st: root.front.sign || "" }
                        Words {
                            objectName: "workHomeHead"
                            width: parent.width - (sign.visible ? 30 : 0)
                            text: root.front.title || ""
                            wrapMode: Text.WordWrap
                            font.pixelSize: 18
                            font.weight: Font.Bold
                            color: Press.ink
                        }
                    }
                    TwoLines {
                        objectName: "workHomeBook"
                        width: parent.width
                        text: root.front.name || ""
                    whole: root.front.tip || ""
                        font.weight: Font.DemiBold
                        color: Press.ink
                    }
                    Flickable {              // a long reason is never cut: it scrolls
                        id: why
                        objectName: "workHomeWhy"
                        visible: whyText.text !== ""
                        width: parent.width
                        height: Math.min(contentHeight, Math.max(60, middle.height - 96 - 220))
                        contentWidth: width
                        contentHeight: whyText.implicitHeight
                        interactive: contentHeight > height
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: ScrollBar {
                            width: 11
                            padding: 3
                            background: null
                            policy: why.interactive ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
                            contentItem: Rectangle { implicitWidth: 5; radius: 2.5; color: Press.ink3 }
                        }
                        Words {
                            id: whyText
                            objectName: "workHomeWhyText"
                            width: parent.width - 14
                            text: root.front.text || ""
                            wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                            lineHeight: 1.2
                        }
                    }
                    Words {
                        objectName: "workHomeCardNote"
                        visible: text !== ""
                        width: parent.width
                        text: root.front.note || ""
                        wrapMode: Text.WordWrap
                        font.pixelSize: Press.small
                    }
                    Flow {
                        width: parent.width
                        topPadding: 8
                        spacing: 8
                        Repeater { model: root.card ? root.buttons : []; Do {} }
                    }
                }
            }
        }
    }

    // ---- the right column: where he left off
    Rectangle {
        id: aside
        objectName: "workLeft"
        anchors.right: parent.right
        visible: !root.reading && rows.count > 0
        width: visible ? (root.width < 1200 ? 300 : 360) : 0
        height: parent.height
        color: Press.panel
        Rectangle { width: 1; height: parent.height; color: Press.line }
        Flickable {
            id: flick
            anchors { fill: parent; leftMargin: 1; topMargin: 24; bottomMargin: 12 }
            contentHeight: offered.height
            interactive: contentHeight > height
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            Column {
                id: offered
                x: 16
                width: flick.width - 32
                Repeater {
                    id: rows
                    model: root.home.left
                    onCountChanged: {        // the book the arrows were on has gone: Enter and Del mean no other one
                        let there = false
                        for (let i = 0; i < count; i++) if (itemAt(i) && itemAt(i).key === root.mark) there = true
                        if (!there) root.mark = ""
                    }
                    Column {
                        id: row
                        required property int index
                        required property string key
                        required property string st
                        required property string title
                        required property string sub
                        required property bool folder
                        required property bool there
                        required property string tip
                        required property string head        // "In work" / "Finished", over the first of each
                        required property bool off           // it can be taken off the list
                        readonly property Item line: plate
                        width: offered.width
                        Words {
                            objectName: "workLeftHead_" + row.head
                            visible: row.head !== ""
                            x: 8
                            topPadding: row.index > 0 ? 16 : 0
                            bottomPadding: 6
                            text: row.head
                            font.pixelSize: Press.title
                            font.weight: Font.Bold
                            color: Press.ink
                        }
                        Rectangle {
                            id: plate
                            objectName: "workLeft_" + row.key
                            width: parent.width
                            height: names.height + 16
                            radius: Press.radius
                            color: root.mark === row.key ? Press.accentSoft : over.containsMouse ? Press.hover : "transparent"
                            Accessible.role: Accessible.Button
                            Accessible.name: row.title + ", " + row.sub
                            MouseArea {
                                id: over
                                anchors.fill: parent
                                hoverEnabled: true
                                acceptedButtons: Qt.LeftButton | Qt.RightButton
                                cursorShape: Qt.PointingHandCursor
                                onClicked: (m) => {
                                    if (m.button === Qt.RightButton) root.rowMenu(row, plate, m.x, m.y)
                                    else root.home.open(row.key)
                                }
                            }
                            WorkSign { x: 8; y: 10; st: row.st }
                            Column {
                                id: names
                                x: 32
                                y: 8
                                width: parent.width - x - (row.folder || row.off ? 44 : 8)
                                TwoLines { width: parent.width; text: row.title; whole: row.folder ? "" : row.tip; font.weight: Font.DemiBold; color: Press.ink }
                                Words { width: parent.width; text: row.sub; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight }
                            }
                            WorkButton {
                                objectName: "workLeftFolder_" + row.key
                                visible: row.folder
                                anchors { right: parent.right; rightMargin: 6; verticalCenter: parent.verticalCenter }
                                look: "quiet"
                                height: 32
                                width: 32
                                iconName: "folder"
                                opacity: row.there ? 1 : 0.4       // still pressable: then it says why
                                tip: row.there ? "Open the folder: " + row.tip : row.tip
                                onClicked: root.home.openFolder(row.key)
                            }
                            WorkButton {
                                objectName: "workLeftOff_" + row.key
                                visible: row.off
                                anchors { right: parent.right; rightMargin: 6; verticalCenter: parent.verticalCenter }
                                look: "quiet"
                                height: 32
                                width: 32
                                iconName: "x"
                                tip: "Take it off the list (Del). The PDF is not touched."
                                onClicked: root.home.takeOff(row.key)
                            }
                        }
                    }
                }
                Item { width: 1; height: 8 }
                WorkButton {
                    objectName: "workHistory"
                    look: "quiet"
                    height: 32
                    iconName: "history"
                    text: "All books split before"
                    keys: "Ctrl+4"
                    onClicked: root.ask("history")
                }
            }
        }
    }
}
