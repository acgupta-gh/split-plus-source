import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Review (2.9): the one screen that goes through every chapter of the book.
// Left: the chapters (amber = a question is open), the parts under the one in front.
// Middle: its pages large, one under the other; beside its first page, the page before.
// Click where a part begins: the line goes to the white space between printed lines.
// Right: the picked part's name (keys 1-9) and what can be done with the lines.
// Top: its number and name, and the open question. Bottom: its first page, Next.
// Keys: Enter = yes / keep the picked guess / next chapter, Delete = remove the line / no,
// Left / Right = the chapter starts a page earlier / later, Up / Down = the part before /
// after, Shift+Up / Shift+Down = the picked line to the white space above / below, F2 = name the
// part (Shift+F2 = the chapter), Ctrl+Up / Ctrl+Down = the chapter before / after, F8 = the next question,
// Ctrl+R / Ctrl+Shift+R / Ctrl+U turn the page, Ctrl+Z undoes, Esc = done (keeps all).
Rectangle {
    id: root
    objectName: "reviewView"
    readonly property var ed: app.partsEditor
    visible: ed.isOpen
    color: Theme.bg
    focus: visible
    onVisibleChanged: if (visible) { forceActiveFocus(); fromTheTop() }

    property int hoverPage: 0        // the page under the pointer (0 = none)
    // the page a turn key acts on: the one asked about, else the one under the pointer, else
    // the picked line's, else the one in view
    function turnTarget() {
        if (ed.questionKind === "page") return ed.questionPage
        if (hoverPage > 0) return hoverPage
        if (ed.selectedPage > 0) return ed.selectedPage
        const i = pageList.indexAt(10, pageList.contentY + 10)
        return i >= 0 ? ed.firstPage + i : ed.firstPage
    }
    function turn(degrees) { ed.turnPage(turnTarget(), degrees); forceActiveFocus() }
    function fromTheTop() { hoverPage = 0; Qt.callLater(pageList.positionViewAtBeginning) }
    // right-click menus: what was clicked is picked first, so the items act on it
    function openPageMenu(page, y, px, py) {
        pageMenu.page = page
        pageMenu.at = y
        forceActiveFocus()
        pageMenu.popup(root, px, py)
    }
    function openLineMenu(k, guess, px, py) {
        forceActiveFocus()
        ed.select(k)
        lineMenu.guess = guess
        lineMenu.popup(root, px, py)
    }
    function openChapterMenu(px, py) { forceActiveFocus(); chapterMenu.popup(root, px, py) }
    function nameIt() { if (ed.selectedKey !== -2) { nameField.forceActiveFocus(); nameField.selectAll() } }
    function renameIt() { titleField.forceActiveFocus(); titleField.selectAll() }

    Connections {
        target: root.ed
        function onAskFirst(kind, text) { askDialog.kind = kind; askDialog.text = text; askDialog.open() }
        function onChapterShown() { root.fromTheTop() }
        function onShowPage(page) {
            Qt.callLater(function() {
                const i = page - root.ed.firstPage
                if (i >= 0 && i < pageList.count) pageList.positionViewAtIndex(i, ListView.Beginning)
            })
        }
        function onChanged() {
            if (!root.ed.isOpen) return
            if (root.ed.chapterIndex >= 0) chapterList.positionViewAtIndex(root.ed.chapterIndex, ListView.Contain)
            if (root.ed.selectedPage <= 0) return
            const i = root.ed.selectedPage - root.ed.firstPage
            if (i >= 0 && i < pageList.count && !nameField.activeFocus) {
                const it = pageList.itemAtIndex(i)
                const top = it ? it.y - pageList.contentY : -1
                if (!it || top < -it.height * 0.5 || top > pageList.height * 0.5)
                    pageList.positionViewAtIndex(i, ListView.Contain)
            }
        }
    }

    Keys.onPressed: function(ev) {
        if (ev.modifiers & Qt.ControlModifier) {
            switch (ev.key) {
            case Qt.Key_Z: if (ev.modifiers & Qt.ShiftModifier) app.redoEdit(); else app.undoEdit(); break
            case Qt.Key_Y: app.redoEdit(); break
            case Qt.Key_R: root.turn(ev.modifiers & Qt.ShiftModifier ? 270 : 90); break
            case Qt.Key_U: root.turn(180); break
            case Qt.Key_Up: ed.stepChapter(-1); break
            case Qt.Key_Down: ed.stepChapter(1); break
            default: return
            }
            ev.accepted = true
            return
        }
        if (ev.key >= Qt.Key_1 && ev.key <= Qt.Key_9) {
            if (ed.canPart) ed.pickName(ev.key - Qt.Key_0)
            ev.accepted = true
            return
        }
        switch (ev.key) {
        case Qt.Key_Up: if (ev.modifiers & Qt.ShiftModifier) ed.nudgeLine(-1); else ed.step(-1); break
        case Qt.Key_Down: if (ev.modifiers & Qt.ShiftModifier) ed.nudgeLine(1); else ed.step(1); break
        case Qt.Key_Tab: ed.step(1); break
        case Qt.Key_Left: ed.moveStart(-1); break
        case Qt.Key_Right: ed.moveStart(1); break
        case Qt.Key_Return: case Qt.Key_Enter: if (!ev.isAutoRepeat) ed.enter(); break
        case Qt.Key_Delete: case Qt.Key_Backspace: if (!ev.isAutoRepeat) ed.drop(); break
        case Qt.Key_F2: if (ed.selectedKey !== -2 && !(ev.modifiers & Qt.ShiftModifier)) root.nameIt(); else root.renameIt(); break
        case Qt.Key_F8: ed.nextQuestion(); break
        case Qt.Key_PageDown: pageList.flick(0, -2400); break
        case Qt.Key_PageUp: pageList.flick(0, 2400); break
        case Qt.Key_Escape: ed.close(); break
        default: return
        }
        ev.accepted = true
    }
    MouseArea { anchors.fill: parent; onClicked: root.forceActiveFocus() }   // keys stay here

    // a one-line box in the app's look; Esc puts back what was there, Enter or leaving saves
    component Field: TextField {
        id: field
        property string saved: ""
        signal save()
        text: saved
        onSavedChanged: text = saved
        font.pixelSize: 14
        color: Theme.text
        selectByMouse: true
        background: Rectangle {
            radius: 4
            color: Theme.field
            border.color: field.activeFocus ? Theme.accent : Theme.fieldEdge
        }
        onAccepted: root.forceActiveFocus()
        Keys.onEscapePressed: { text = saved; root.forceActiveFocus() }
        onActiveFocusChanged: {
            if (activeFocus || text === saved || !enabled) return
            save()
            text = saved              // a name that was refused: the old one again
        }
    }
    component Small: ActionButton { font.pixelSize: 12; implicitHeight: 26; focusPolicy: Qt.NoFocus }
    component Rule: Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.lineSoft }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 14
        spacing: 8

        // ---- which chapter: its number and name can be put right here
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Label {
                objectName: "reviewPosition"
                text: root.ed.positionText !== "" ? "Review  ·  " + root.ed.positionText : "Review"
                font.family: Theme.displayFont
                font.pixelSize: 19
                font.weight: Font.DemiBold
                color: Theme.text
            }
            Field {
                id: numberField
                objectName: "reviewNumber"
                visible: root.ed.canPart
                Layout.preferredWidth: 46
                horizontalAlignment: Text.AlignHCenter
                saved: root.ed.sectionNumber
                placeholderText: "no."
                ToolTip.visible: hovered
                ToolTip.text: "Chapter number"
                onSave: root.ed.renameChapter(titleField.text, text)
            }
            Field {
                id: titleField
                objectName: "reviewTitle"
                Layout.fillWidth: true
                saved: root.ed.sectionTitle
                placeholderText: "no name"
                onSave: root.ed.renameChapter(text, numberField.text)
            }
            Label {
                text: root.ed.rangeText + (root.ed.included ? "" : "  ·  not exported")
                font.pixelSize: 13
                color: Theme.subtext
            }
            ActionButton {
                objectName: "partsUndo"
                text: "Undo (Ctrl+Z)"
                enabled: app.undoText !== ""
                ToolTip.visible: hovered && enabled
                ToolTip.text: app.undoText
                onClicked: { app.undoEdit(); root.forceActiveFocus() }
            }
            ActionButton {
                id: moreButton
                objectName: "reviewMore"
                text: "More \u25be"
                focusPolicy: Qt.NoFocus
                ToolTip.visible: hovered
                ToolTip.text: "Turn a page, move the start, keep or remove part lines, your part names"
                onClicked: { root.forceActiveFocus(); moreMenu.popup(moreButton, 0, moreButton.height) }
            }
            ActionButton {
                objectName: "partsCancel"
                text: "Cancel"
                ToolTip.visible: hovered
                ToolTip.text: root.ed.changeCount > 0 ? "Close and throw away every change made since Review opened (asks first)" : "Close"
                onClicked: { root.forceActiveFocus(); root.ed.cancel() }
            }
            ActionButton {
                objectName: "partsDone"
                text: "Done, keep changes (Esc)"
                onClicked: { root.forceActiveFocus(); root.ed.close() }
            }
        }

        // ---- the open question about it, or what a click does (always the same height)
        Rectangle {
            id: questionBar
            objectName: "reviewQuestionBar"
            readonly property bool asking: root.ed.questionText !== ""
            Layout.fillWidth: true
            implicitHeight: 42
            radius: 6
            color: asking ? Theme.checkSoft : Theme.card
            border.color: asking ? Theme.check : Theme.line
            Label {
                visible: !questionBar.asking
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 12
                verticalAlignment: Text.AlignVCenter
                text: root.ed.canPart ? "No question here. To cut the chapter into parts, click where a part begins, then press 1-9 to name it."
                                      : "No question here. This one is saved whole: only chapters are cut into parts."
                elide: Text.ElideRight
                font.pixelSize: 13
                color: Theme.subtext
            }
            RowLayout {
                visible: questionBar.asking
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 8
                spacing: 8
                Label {
                    objectName: "reviewQuestion"
                    text: (root.ed.questionPos !== "" ? root.ed.questionPos + "  ·  " : "")
                          + "Page " + root.ed.questionPage + ":  " + root.ed.questionText
                    font.pixelSize: 14
                    font.weight: Font.DemiBold
                    color: Theme.text
                }
                Label {
                    id: whyLabel
                    Layout.fillWidth: true
                    text: root.ed.questionWhy
                    elide: Text.ElideRight
                    font.pixelSize: 13
                    color: Theme.check
                    HoverHandler { id: whyOver }
                    ToolTip.visible: whyOver.hovered && whyLabel.truncated
                    ToolTip.text: text
                }
                AccentButton {
                    objectName: "reviewAccept"
                    visible: root.ed.yesText !== ""
                    implicitHeight: 28
                    font.pixelSize: 13
                    focusPolicy: Qt.NoFocus
                    text: root.ed.yesText + (root.ed.enterText === "yes" ? "  (Enter)" : "")
                    onClicked: { root.forceActiveFocus(); root.ed.answer(true) }
                }
                ActionButton {
                    objectName: "reviewReject"
                    visible: root.ed.noText !== ""
                    implicitHeight: 28
                    focusPolicy: Qt.NoFocus
                    text: root.ed.noText + (root.ed.enterText === "no" ? "  (Enter)" : root.ed.selectedKey === -2 ? "  (Delete)" : "")
                    onClicked: { root.forceActiveFocus(); root.ed.answer(false) }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 12

            // ---- left: every chapter, the parts under the one in front
            Rectangle {
                Layout.preferredWidth: 290
                Layout.fillHeight: true
                radius: Theme.radius
                color: Theme.card
                border.color: Theme.line
                ListView {
                    id: chapterList
                    objectName: "reviewChapters"
                    anchors.fill: parent
                    anchors.margins: 6
                    clip: true
                    model: root.ed.chapters
                    cacheBuffer: 0
                    spacing: 1
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                    delegate: Column {
                        id: chapterItem
                        required property int si
                        required property string label
                        required property string rangeText
                        required property string mark
                        required property bool current
                        objectName: "reviewChapter" + si
                        width: chapterList.width
                        Rectangle {
                            width: parent.width
                            height: 28
                            radius: 6
                            color: chapterItem.current ? Theme.accentSoft : (chMouse.containsMouse ? Theme.hover : "transparent")
                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 8
                                anchors.rightMargin: 10
                                spacing: 6
                                Rectangle {        // amber = a question; green = he has been through it
                                    implicitWidth: 8
                                    implicitHeight: 8
                                    radius: 4
                                    color: chapterItem.mark === "ask" ? Theme.check : chapterItem.mark === "seen" ? Theme.sure : "transparent"
                                }
                                Label {
                                    Layout.fillWidth: true
                                    text: chapterItem.label
                                    elide: Text.ElideRight
                                    font.pixelSize: 13
                                    font.weight: chapterItem.current ? Font.DemiBold : Font.Normal
                                    font.strikeout: chapterItem.mark === "out"
                                    color: chapterItem.mark === "out" ? Theme.faint : Theme.text
                                }
                                Label { text: chapterItem.rangeText; font.pixelSize: 12; color: Theme.subtext }
                            }
                            MouseArea {
                                id: chMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                acceptedButtons: Qt.LeftButton | Qt.RightButton
                                ToolTip.visible: containsMouse
                                ToolTip.delay: 600
                                ToolTip.text: chapterItem.label + (chapterItem.mark === "ask" ? "\nA question is open here" : "")
                                onClicked: function(ev) {
                                    // map first: going to a chapter makes the rows anew (this one goes)
                                    const p = mapToItem(root, ev.x, ev.y), right = ev.button === Qt.RightButton
                                    const view = root, to = chapterItem.si
                                    view.forceActiveFocus()
                                    view.ed.goTo(to)
                                    if (right) view.openChapterMenu(p.x, p.y)
                                }
                            }
                        }
                        Repeater {
                            model: chapterItem.current && root.ed.canPart ? root.ed.parts : null
                            delegate: Rectangle {
                                id: partRow
                                required property int n
                                required property int key
                                required property string name
                                required property string said
                                required property string rangeText
                                required property bool selected
                                required property bool guess
                                required property bool off
                                objectName: "partRow" + key
                                x: 14
                                width: chapterItem.width - 14
                                height: 25
                                radius: 5
                                color: selected ? Theme.accentSoft : (rowMouse.containsMouse ? Theme.hover : "transparent")
                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: 8
                                    anchors.rightMargin: 10
                                    spacing: 6
                                    Label {
                                        text: partRow.off ? "Not cut" : partRow.guess ? "Guess" : "Part " + partRow.n
                                        font.pixelSize: 12
                                        font.weight: Font.DemiBold
                                        color: partRow.guess ? Theme.check : Theme.text
                                    }
                                    Label {
                                        id: partName
                                        Layout.fillWidth: true
                                        text: partRow.name === "" ? "no name" : partRow.name + (partRow.said !== "" ? "  ·  “" + partRow.said + "”" : "")
                                        elide: Text.ElideRight
                                        ToolTip.visible: rowMouse.containsMouse && truncated
                                        ToolTip.text: partName.text
                                        font.pixelSize: 12
                                        font.italic: partRow.name === "" || partRow.guess
                                        color: partRow.name === "" ? Theme.faint : (partRow.guess ? Theme.subtext : Theme.text)
                                    }
                                    Label { text: partRow.rangeText; font.pixelSize: 11; color: Theme.subtext }
                                }
                                MouseArea {
                                    id: rowMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    onClicked: function(ev) {
                                        const p = mapToItem(root, ev.x, ev.y), k = partRow.key, g = partRow.guess, view = root
                                        view.forceActiveFocus()
                                        if (ev.button === Qt.RightButton && k >= 0) view.openLineMenu(k, g, p.x, p.y)
                                        else view.ed.select(k)
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // ---- middle: the chapter's pages, large
            ListView {
                id: pageList
                objectName: "partsPages"
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 14
                model: root.ed.pages
                cacheBuffer: 0
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                delegate: Item {
                    id: pageItem
                    required property int index
                    required property int page
                    required property var lines
                    required property real fromY
                    required property real toY
                    required property bool out
                    readonly property int pageNo: page
                    readonly property alias overlay: overlay
                    readonly property bool asked: root.ed.questionPage === page && root.ed.questionKind === "page"
                    width: pageList.width - 14
                    height: Math.max(320, pageList.height - 10)

                    Label {
                        id: pageLabel
                        x: overlay.x + overlay.width - width      // (the top line's label is on the left)
                        text: "Page " + pageItem.page + (pageItem.index === 0 && root.ed.positionText !== "" ? "  ·  starts here" : "")
                              + (pageItem.out ? "  ·  left out" : "")
                              + (pageItem.asked && root.ed.questionTurn ? "  ·  shown turned, not turned yet" : "")
                        font.pixelSize: 12
                        color: pageItem.asked ? Theme.check : Theme.subtext
                    }
                    // the page before, small: is this really where something new begins?
                    Item {
                        id: before
                        objectName: "reviewPageBefore" + pageItem.page
                        readonly property real room: pic.x + pic.paper.x - 14
                        visible: pageItem.index === 0 && pageItem.page > 1 && room > 90
                        anchors.left: parent.left
                        anchors.top: pageLabel.bottom
                        anchors.topMargin: 2
                        width: Math.max(0, Math.min(230, room))
                        height: Math.min(pageItem.height * 0.6, width / 0.7 + 20)
                        Label { text: "Page " + (pageItem.page - 1) + ", the one before"; font.pixelSize: 12; color: Theme.subtext }
                        PagePicture {
                            anchors.fill: parent
                            anchors.topMargin: 18
                            bookKey: app.bookKey
                            page: before.visible ? pageItem.page - 1 : 0
                            selectable: false
                            opacity: 0.75
                        }
                    }
                    PagePicture {
                        id: pic
                        objectName: "partsPage" + pageItem.page
                        anchors.top: pageLabel.bottom
                        anchors.topMargin: 2
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        bookKey: app.bookKey
                        page: pageItem.page
                        turn: pageItem.asked && root.ed.questionTurn ? root.ed.questionTurn : (app.pageTurns[String(pageItem.page)] || 0)
                        leftOut: pageItem.out
                        selectable: false
                        showCleaned: true
                    }
                    // drawn over the page's own rectangle
                    Item {
                        id: overlay
                        objectName: "partsOverlay" + page
                        x: pic.x + pic.paper.x
                        y: pic.y + pic.paper.y
                        width: pic.paper.width
                        height: pic.paper.height

                        Rectangle {   // above the chapter's start: another chapter
                            visible: pageItem.fromY > 0
                            width: parent.width
                            height: Math.max(0, pageItem.fromY) * parent.height
                            color: Theme.bg
                            opacity: 0.7
                        }
                        Rectangle {   // below its end
                            visible: pageItem.toY < 1
                            y: pageItem.toY * parent.height
                            width: parent.width
                            height: (1 - pageItem.toY) * parent.height
                            color: Theme.bg
                            opacity: 0.7
                        }
                        MouseArea {
                            objectName: "partsClick" + page
                            anchors.fill: parent
                            cursorShape: root.ed.canPart ? Qt.CrossCursor : Qt.ArrowCursor
                            hoverEnabled: true
                            acceptedButtons: Qt.LeftButton | Qt.RightButton
                            onEntered: root.hoverPage = pageItem.page
                            onExited: if (root.hoverPage === pageItem.page) root.hoverPage = 0
                            onClicked: function(ev) {
                                root.forceActiveFocus()
                                if (ev.button === Qt.RightButton) {
                                    const p = mapToItem(root, ev.x, ev.y)
                                    root.openPageMenu(pageItem.page, ev.y / height, p.x, p.y)
                                    return
                                }
                                root.ed.place(pageItem.page, ev.y / height)
                            }
                        }
                        // the chapter's own top: Part 1 begins here
                        PartLine {
                            visible: pageItem.fromY >= 0
                            y: Math.max(0, pageItem.fromY) * parent.height - height / 2
                            width: parent.width
                            label: root.ed.canPart ? "Part 1 begins" : "Starts here"
                            fixed: true
                            picked: root.ed.selectedKey === -1
                            onPick: { root.forceActiveFocus(); root.ed.select(-1) }
                        }
                        Repeater {
                            model: root.ed.canPart || root.ed.questionKind === "part" ? pageItem.lines : []
                            delegate: PartLine {
                                required property var modelData
                                objectName: "editorLine_" + pageItem.page + "_" + modelData.k
                                y: modelData.y * overlay.height - height / 2
                                width: overlay.width
                                label: modelData.label
                                guess: modelData.guess
                                picked: modelData.selected
                                maxY: overlay.height - height / 2
                                // focus first: the line is made anew once the editor acts on it
                                onPick: { root.forceActiveFocus(); root.ed.select(modelData.k) }
                                // map first: picking the line makes it anew (this one goes)
                                onMenu: function(mx, my) {
                                    const p = mapToItem(root, mx, my)
                                    root.openLineMenu(modelData.k, modelData.guess, p.x, p.y)
                                }
                                onDropped: function(cy) {
                                    // where the line was let go: which page, how far down
                                    const pt = overlay.mapToItem(pageList.contentItem, 0, cy)
                                    let idx = pageList.indexAt(10, pt.y)
                                    if (idx < 0) idx = pageItem.index
                                    const it = pageList.itemAtIndex(idx)
                                    if (!it) return
                                    const q = pageList.contentItem.mapToItem(it.overlay, 0, pt.y)
                                    root.forceActiveFocus()
                                    root.ed.move(modelData.k, it.pageNo, Math.max(0, Math.min(1, q.y / it.overlay.height)))
                                }
                            }
                        }
                    }
                }
            }

            // ---- right: the picked part's name, and the lines as a whole
            Rectangle {
                objectName: "reviewTools"
                visible: root.ed.canPart
                Layout.preferredWidth: 212
                Layout.fillHeight: true
                radius: Theme.radius
                color: Theme.card
                border.color: Theme.line
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 10
                    spacing: 6
                    Label {
                        text: root.ed.selectedKey === -2 ? "Pick a part to name it" : "Name this part (F2)"
                        font.pixelSize: 13
                        font.weight: Font.DemiBold
                        color: Theme.text
                    }
                    // typing offers the one list of names; a near-miss is saved as the list name (18 Dec 2026)
                    NameBox {
                        id: nameField
                        objectName: "partNameField"
                        Layout.fillWidth: true
                        enabled: root.ed.selectedKey !== -2
                        vm: root.ed
                        saved: root.ed.selectedName
                        placeholderText: "no name"
                        onSave: function(name) { root.ed.rename(name) }
                        onDone: root.forceActiveFocus()
                    }
                    // the list's first names, one click each (keys 1-9), one to a row: whole at 1266x689
                    GridLayout {
                        objectName: "partNameGrid"
                        Layout.fillWidth: true
                        columns: 1
                        columnSpacing: 4
                        rowSpacing: 4
                        Repeater {
                            model: root.ed.names.slice(0, 9)
                            delegate: Small {
                                id: nameChip
                                required property int index
                                required property string modelData
                                objectName: "partName" + (index + 1)
                                Layout.fillWidth: true
                                implicitHeight: 24
                                implicitWidth: 40                     // the grid gives the width; a long name ends in "…"
                                leftPadding: 6
                                rightPadding: 6
                                contentItem: Label {
                                    text: nameChip.text
                                    elide: Text.ElideRight
                                    horizontalAlignment: Text.AlignLeft
                                    verticalAlignment: Text.AlignVCenter
                                    font: nameChip.font
                                    color: nameChip.enabled ? Theme.text : Theme.subtext
                                }
                                text: (index + 1) + "  " + modelData
                                enabled: root.ed.selectedKey !== -2
                                focusPolicy: Qt.NoFocus
                                ToolTip.visible: hovered
                                ToolTip.text: modelData + "  (key " + (index + 1) + ")"
                                onClicked: { root.ed.pickName(index + 1); root.forceActiveFocus() }
                            }
                        }
                    }
                    Label {
                        Layout.fillWidth: true
                        text: root.ed.wholeFile ? "More has the rest: keep or remove lines, turn the page, your list of names."
                                                : "More has the rest: parts for the whole book (name each kind once), keep or remove lines, turn the page, your list of names."
                        wrapMode: Text.WordWrap
                        font.pixelSize: 12
                        color: Theme.subtext
                    }
                    Item { Layout.fillHeight: true }
                }
            }
        }

        // ---- bottom: its first page, and on to the next
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            // used on chapter after chapter, so in sight (also Left / Right, and in More)
            ActionButton {
                objectName: "reviewEarlier"
                enabled: !root.ed.wholeFile && root.ed.firstPage > 1
                text: "← Starts a page earlier"
                focusPolicy: Qt.NoFocus
                onClicked: { root.forceActiveFocus(); root.ed.moveStart(-1) }
            }
            ActionButton {
                objectName: "reviewLater"
                enabled: !root.ed.wholeFile
                text: "Starts a page later →"
                focusPolicy: Qt.NoFocus
                onClicked: { root.forceActiveFocus(); root.ed.moveStart(1) }
            }
            Label {
                objectName: "reviewFolder"
                Layout.fillWidth: true
                leftPadding: 6
                text: !root.ed.canPart ? ""
                      : root.ed.wholeFile ? "Parts are saved in a new folder “" + root.ed.folderText + "” beside this file. The file itself is never changed."
                      : root.ed.asFiles ? root.ed.goesTo : ""
                elide: Text.ElideRight
                font.pixelSize: 12
                color: Theme.subtext
            }
            ActionButton {
                objectName: "reviewPrevious"
                visible: root.ed.chapterCount > 1
                enabled: root.ed.chapterIndex > 0
                text: "↑ Previous"
                focusPolicy: Qt.NoFocus
                onClicked: { root.forceActiveFocus(); root.ed.stepChapter(-1) }
            }
            AccentButton {
                objectName: "reviewNext"
                implicitHeight: 32
                focusPolicy: Qt.NoFocus
                text: (root.ed.isLast ? "Finish" : "Next chapter ↓") + (root.ed.enterText === "next" ? "  (Enter)" : "")
                onClicked: { root.forceActiveFocus(); root.ed.next() }
            }
        }
    }

    // ---- More: everything he uses now and then. The keys work as before; the entries do the same
    // as the old buttons (their names are kept: reviewEarlier, partsNoParts ...). Asking ones still ask.
    AppMenu {
        id: moreMenu
        objectName: "reviewMoreMenu"
        onClosed: root.forceActiveFocus()
        MenuEntry { objectName: "needTurnRight"; text: "Turn page right"; keys: "Ctrl+R"; onTriggered: root.turn(90) }
        MenuEntry { objectName: "needTurnLeft"; text: "Turn page left"; keys: "Ctrl+Shift+R"; onTriggered: root.turn(270) }
        MenuEntry { objectName: "needTurn180"; text: "Turn page upside down"; keys: "Ctrl+U"; onTriggered: root.turn(180) }
        MenuLine {}
        MenuEntry {
            objectName: "reviewMoreEarlier"
            text: "Chapter starts a page earlier"
            keys: "Left"
            enabled: !root.ed.wholeFile && root.ed.firstPage > 1
            onTriggered: root.ed.moveStart(-1)
        }
        MenuEntry {
            objectName: "reviewMoreLater"
            text: "Chapter starts a page later"
            keys: "Right"
            enabled: !root.ed.wholeFile
            onTriggered: root.ed.moveStart(1)
        }
        MenuEntry {
            objectName: "reviewNextQuestion"
            text: "Next question"
            keys: "F8"
            visible: root.ed.elsewhere > 0 || root.ed.questionCount > 1
            height: visible ? implicitHeight : 0
            onTriggered: root.ed.nextQuestion()
        }
        MenuLine { visible: root.ed.canPart }
        MenuEntry {
            objectName: "partsKeepGuess"
            text: "Keep this guess"
            keys: "Enter"
            visible: root.ed.canPart && root.ed.selectedIsGuess
            height: visible ? implicitHeight : 0
            onTriggered: root.ed.keep()
        }
        MenuEntry {
            objectName: "partsRemoveLine"
            text: "Remove this line"
            keys: "Del"
            visible: root.ed.canPart && root.ed.selectedKey >= 0
            height: visible ? implicitHeight : 0
            onTriggered: root.ed.remove()
        }
        MenuEntry {
            objectName: "partsKeepAll"
            text: "Keep all guesses"
            visible: root.ed.canPart && root.ed.guessCount > 0
            height: visible ? implicitHeight : 0
            onTriggered: root.ed.keepAll()
        }
        MenuEntry {
            objectName: "partsNoParts"
            text: root.ed.keptWhole ? "Allow parts in this chapter" : "Keep whole, no parts"
            visible: root.ed.canPart && !root.ed.wholeFile
            height: visible ? implicitHeight : 0
            onTriggered: root.ed.toggleWhole()
        }
        MenuEntry {
            objectName: "reviewMenuPartsPlan"
            text: "Parts for the whole book\u2026"
            visible: root.ed.canPart && !root.ed.wholeFile
            height: visible ? implicitHeight : 0
            onTriggered: app.partsPlan.open()
        }
        MenuEntry {
            objectName: "partNamesEdit"
            text: "Names and file names\u2026"
            visible: root.ed.canPart
            height: visible ? implicitHeight : 0
            onTriggered: namesPopup.open()
        }
        MenuLine {}
        MenuEntry {
            text: app.undoText !== "" ? app.undoText : "Undo"
            keys: "Ctrl+Z"
            enabled: app.undoText !== ""
            onTriggered: app.undoEdit()
        }
        RedoEntry {}
    }
    // ---- right-click menus (2.5 B2) ------------------------------------------------
    AppMenu {
        id: pageMenu
        objectName: "partsPageMenu"
        property int page: 0
        property real at: 0
        onClosed: root.forceActiveFocus()
        MenuEntry { text: "Page " + pageMenu.page; enabled: false }
        MenuLine {}
        MenuEntry {
            objectName: "partsMenuPlace"
            text: "A part begins here"
            keys: "Click"
            enabled: root.ed.canPart
            onTriggered: root.ed.place(pageMenu.page, pageMenu.at)
        }
        MenuEntry {
            objectName: "reviewMenuStart"
            text: "This chapter starts on this page"
            enabled: !root.ed.wholeFile && pageMenu.page !== root.ed.firstPage
            onTriggered: root.ed.startAt(pageMenu.page)
        }
        MenuEntry {
            objectName: "reviewMenuNewChapter"
            text: "A new chapter starts on this page"
            enabled: !root.ed.wholeFile && pageMenu.page > root.ed.firstPage
            onTriggered: root.ed.splitAt(pageMenu.page)
        }
        MenuLine {}
        MenuEntry { objectName: "partsMenuTurnRight"; text: "Turn right"; keys: "Ctrl+R"; onTriggered: root.ed.turnPage(pageMenu.page, 90) }
        MenuEntry { objectName: "partsMenuTurnLeft"; text: "Turn left"; keys: "Ctrl+Shift+R"; onTriggered: root.ed.turnPage(pageMenu.page, 270) }
        MenuEntry { objectName: "partsMenuTurn180"; text: "Turn upside down"; keys: "Ctrl+U"; onTriggered: root.ed.turnPage(pageMenu.page, 180) }
        MenuEntry { objectName: "reviewMenuLeaveOut"; text: "Leave page out"; onTriggered: root.ed.leavePageOut(pageMenu.page, true) }
        MenuEntry { objectName: "reviewMenuKeepPage"; text: "Keep page"; onTriggered: root.ed.leavePageOut(pageMenu.page, false) }
        MenuLine {}
        MenuEntry {
            objectName: "partsMenuAllPages"
            text: "Show in All pages (keeps changes)"
            onTriggered: { const p = pageMenu.page; root.ed.close(); app.showInAllPages(p) }
        }
        MenuEntry {
            text: app.undoText !== "" ? app.undoText : "Undo"
            keys: "Ctrl+Z"
            enabled: app.undoText !== ""
            onTriggered: app.undoEdit()
        }
        RedoEntry {}
    }
    AppMenu {
        id: lineMenu
        objectName: "partsLineMenu"
        property bool guess: false
        onClosed: root.forceActiveFocus()
        MenuEntry {
            objectName: "partsMenuKeep"
            visible: lineMenu.guess
            height: visible ? implicitHeight : 0
            text: "Keep this guess"
            keys: "Enter"
            onTriggered: root.ed.keep()
        }
        MenuEntry { objectName: "partsMenuName"; text: "Name it…"; keys: "F2"; onTriggered: root.nameIt() }
        MenuEntry { objectName: "partsMenuUp"; text: "Move up to the next white space"; keys: "Shift+Up"; onTriggered: root.ed.nudgeLine(-1) }
        MenuEntry { objectName: "partsMenuDown"; text: "Move down to the next white space"; keys: "Shift+Down"; onTriggered: root.ed.nudgeLine(1) }
        MenuEntry { objectName: "partsMenuRemove"; text: "Remove"; keys: "Del"; onTriggered: root.ed.remove() }
        MenuLine {}
        MenuEntry {
            text: app.undoText !== "" ? app.undoText : "Undo"
            keys: "Ctrl+Z"
            enabled: app.undoText !== ""
            onTriggered: app.undoEdit()
        }
        RedoEntry {}
    }
    AppMenu {
        id: chapterMenu
        objectName: "reviewChapterMenu"
        onClosed: if (!titleField.activeFocus) root.forceActiveFocus()
        MenuEntry { text: root.ed.sectionTitle !== "" ? root.ed.sectionTitle : "This chapter"; enabled: false }
        MenuLine {}
        MenuEntry { objectName: "reviewMenuRename"; text: "Rename"; keys: root.ed.selectedKey === -2 ? "F2" : "Shift+F2"; onTriggered: Qt.callLater(root.renameIt) }
        MenuEntry { objectName: "reviewMenuEarlier"; text: "Starts a page earlier"; keys: "Left"; enabled: !root.ed.wholeFile; onTriggered: root.ed.moveStart(-1) }
        MenuEntry { text: "Starts a page later"; keys: "Right"; enabled: !root.ed.wholeFile; onTriggered: root.ed.moveStart(1) }
        MenuEntry {
            objectName: "reviewMenuJoin"
            text: "Join with the one before"
            enabled: root.ed.chapterIndex > 0
            onTriggered: root.ed.joinWithPrevious()
        }
        MenuEntry {
            objectName: "reviewMenuInclude"
            text: root.ed.included ? "Leave out of export" : "Export this one"
            enabled: !root.ed.wholeFile
            onTriggered: root.ed.toggleIncluded()
        }
        MenuLine {}
        MenuEntry {
            text: app.undoText !== "" ? app.undoText : "Undo"
            keys: "Ctrl+Z"
            enabled: app.undoText !== ""
            onTriggered: app.undoEdit()
        }
        RedoEntry {}
    }

    // Cancel with changes: asked first
    AskDialog {
        id: askDialog
        objectName: "partsAskDialog"
        property string kind: ""
        title: "Throw away your changes?"
        acceptText: "Throw them away"
        rejectText: "Keep going"
        onAccepted: root.ed.throwAway()
        onClosed: if (root.visible) root.forceActiveFocus()
    }

    // his own list of part names: one a line, the first nine on keys 1-9
    Popup {
        id: namesPopup
        objectName: "partNamesPopup"
        anchors.centerIn: parent
        width: 420
        modal: true
        padding: 14
        onOpened: { namesArea.text = root.ed.namesText; namingCombo.currentIndex = root.ed.namingIndex; namesArea.forceActiveFocus() }
        onClosed: root.forceActiveFocus()
        background: Rectangle { radius: Theme.radius; color: Theme.card; border.color: Theme.line }
        ColumnLayout {
            anchors.fill: parent
            spacing: 8
            Label {
                Layout.fillWidth: true
                text: "Your part names, one a line. The first nine are on keys 1-9."
                wrapMode: Text.WordWrap
                font.pixelSize: 13
                color: Theme.text
            }
            ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: 200
                TextArea {
                    id: namesArea
                    objectName: "partNamesArea"
                    font.pixelSize: 13
                    color: Theme.text
                    selectByMouse: true
                    background: Rectangle { radius: 4; color: Theme.field; border.color: Theme.fieldEdge }
                }
            }
            Label { text: "Part files are named like this:"; font.pixelSize: 13; color: Theme.text }
            ComboBox {
                id: namingCombo
                objectName: "partNamingCombo"
                Layout.fillWidth: true
                model: root.ed.namingOptions
                font.pixelSize: 13
                background: Rectangle {
                    implicitHeight: 32
                    radius: 6
                    color: Theme.field
                    border.color: namingCombo.activeFocus ? Theme.accent : Theme.fieldEdge
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                ActionButton { text: "Cancel"; onClicked: namesPopup.close() }
                AccentButton {
                    objectName: "partNamesSave"
                    text: "Save"
                    onClicked: { root.ed.setNames(namesArea.text); root.ed.setNaming(namingCombo.currentIndex); namesPopup.close() }
                }
            }
        }
    }
}
