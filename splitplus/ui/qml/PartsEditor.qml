import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The parts editor (2.4): one chapter, its pages large, one under the other.
// Click where a part begins: the line goes to the white space between printed
// lines (never on print). Drag a line to move it. Keys: Up / Down pick the part
// before / after, 1-9 name it from his list, F2 types a name, Enter keeps a
// dashed guess, Delete removes a line, Ctrl+Z undoes, Esc closes keeping the changes.
// 2.5: Cancel throws the changes away (asked first); right-click on a page or a line;
// Ctrl+R / Ctrl+Shift+R / Ctrl+U turn the page under the pointer (or the picked line's).
Rectangle {
    id: root
    objectName: "partsEditor"
    readonly property var ed: app.partsEditor
    visible: ed.isOpen
    color: Theme.bg
    focus: visible
    onVisibleChanged: if (visible) { forceActiveFocus(); pageList.positionViewAtBeginning() }

    property int hoverPage: 0        // the page under the pointer (0 = none)
    // the page a turn key acts on: under the pointer, else the picked line's, else the one in view
    function turnTarget() {
        if (hoverPage > 0) return hoverPage
        if (ed.selectedPage > 0) return ed.selectedPage
        const i = pageList.indexAt(10, pageList.contentY + 10)
        return i >= 0 ? ed.firstPage + i : ed.firstPage
    }
    function turn(degrees) { ed.turnPage(turnTarget(), degrees); forceActiveFocus() }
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
    function nameIt() { if (ed.selectedKey !== -2) { nameField.forceActiveFocus(); nameField.selectAll() } }

    Connections {
        target: root.ed
        function onAskFirst(kind, text) { askDialog.kind = kind; askDialog.text = text; askDialog.open() }
    }

    Connections {
        target: root.ed
        function onChanged() {
            if (!root.ed.isOpen || root.ed.selectedPage <= 0) return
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
            if (ev.key === Qt.Key_Z) { app.undoEdit(); ev.accepted = true }
            else if (ev.key === Qt.Key_R) { root.turn(ev.modifiers & Qt.ShiftModifier ? 270 : 90); ev.accepted = true }
            else if (ev.key === Qt.Key_U) { root.turn(180); ev.accepted = true }
            return
        }
        if (ev.key >= Qt.Key_1 && ev.key <= Qt.Key_9) {
            ed.pickName(ev.key - Qt.Key_0)
            ev.accepted = true
            return
        }
        switch (ev.key) {
        case Qt.Key_Up: ed.step(-1); break
        case Qt.Key_Down: case Qt.Key_Tab: ed.step(1); break
        case Qt.Key_Return: case Qt.Key_Enter: ed.keep(); break
        case Qt.Key_Delete: case Qt.Key_Backspace: ed.remove(); break
        case Qt.Key_F2: root.nameIt(); break
        case Qt.Key_PageDown: pageList.flick(0, -2400); break
        case Qt.Key_PageUp: pageList.flick(0, 2400); break
        case Qt.Key_Escape: ed.close(); break
        default: return
        }
        ev.accepted = true
    }
    MouseArea { anchors.fill: parent; onClicked: root.forceActiveFocus() }   // keys stay here

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 14
        spacing: 8

        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            Label {
                Layout.fillWidth: true
                text: "Parts of “" + ed.chapterTitle + "”  ·  " + ed.rangeText
                elide: Text.ElideRight
                font.family: Theme.displayFont
                font.pixelSize: 19
                font.weight: Font.DemiBold
                color: Theme.text
            }
            ActionButton {
                objectName: "partsUndo"
                text: "Undo (Ctrl+Z)"
                enabled: app.undoText !== ""
                onClicked: { app.undoEdit(); root.forceActiveFocus() }
            }
            ActionButton {
                objectName: "partsCancel"
                text: "Cancel"
                ToolTip.visible: hovered
                ToolTip.text: ed.changeCount > 0 ? "Close and throw away your changes (asks first)" : "Close"
                onClicked: { root.forceActiveFocus(); ed.cancel() }
            }
            AccentButton { objectName: "partsDone"; text: "Done, keep changes (Esc)"; onClicked: ed.close() }
        }
        Label {
            Layout.fillWidth: true
            text: "Click a page where a part begins: the line goes to the white space between printed lines. "
                  + "Drag a line to move it. Dashed lines are the app's guesses: Enter keeps one, Delete removes. "
                  + "Right-click for more."
            wrapMode: Text.WordWrap
            font.pixelSize: 13
            color: Theme.subtext
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 14

            // ---- left: the parts in order, the picked one's name, his names, file names
            Rectangle {
                Layout.preferredWidth: 268
                Layout.fillHeight: true
                radius: Theme.radius
                color: Theme.card
                border.color: Theme.line
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 12
                    spacing: 8
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        Label { text: "Parts"; font.pixelSize: 13; font.weight: Font.DemiBold; color: Theme.text }
                        Label {
                            // the guesses are listed under the parts (10 Dec 2026): say so, in no extra height
                            objectName: "partsGuessHint"
                            Layout.fillWidth: true
                            visible: root.ed.guessesListed > 0
                            text: "· " + root.ed.guessesListed + (root.ed.guessesListed === 1 ? " guess" : " guesses")
                                  + " below: click to see"
                            elide: Text.ElideRight
                            font.pixelSize: 12
                            color: Theme.check
                        }
                    }
                    ListView {
                        id: partsList
                        objectName: "partsList"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.minimumHeight: 80
                        clip: true
                        model: ed.parts
                        cacheBuffer: 0
                        spacing: 2
                        delegate: Rectangle {
                            required property int n
                            required property int key
                            required property string name
                            required property string rangeText
                            required property bool selected
                            required property bool guess
                            width: partsList.width
                            height: 30
                            radius: 6
                            color: selected ? Theme.accentSoft : (rowMouse.containsMouse ? Theme.hover : "transparent")
                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 8
                                anchors.rightMargin: 8
                                spacing: 6
                                Label {
                                    text: guess ? "Guess" : "Part " + n
                                    font.pixelSize: 13
                                    font.weight: Font.DemiBold
                                    color: guess ? Theme.check : Theme.text
                                }
                                Label {
                                    Layout.fillWidth: true
                                    text: name !== "" ? name : "no name"
                                    elide: Text.ElideRight
                                    font.pixelSize: 13
                                    font.italic: name === "" || guess
                                    color: name === "" ? Theme.faint : (guess ? Theme.subtext : Theme.text)
                                }
                                Label { text: rangeText; font.pixelSize: 12; color: Theme.subtext }
                            }
                            MouseArea {
                                id: rowMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                onClicked: { root.ed.select(key); root.forceActiveFocus() }
                            }
                        }
                    }
                    // 2.5 B4: every key's action as a button too
                    Flow {
                        Layout.fillWidth: true
                        spacing: 4
                        ActionButton {
                            objectName: "partsKeepGuess"
                            visible: root.ed.selectedIsGuess
                            text: "Keep this guess (Enter)"
                            font.pixelSize: 12
                            implicitHeight: 26
                            onClicked: { root.forceActiveFocus(); root.ed.keep() }
                        }
                        ActionButton {
                            objectName: "partsRemoveLine"
                            visible: root.ed.selectedKey >= 0
                            text: "Remove (Del)"
                            font.pixelSize: 12
                            implicitHeight: 26
                            onClicked: { root.forceActiveFocus(); root.ed.remove() }
                        }
                        ActionButton {
                            objectName: "partsKeepAll"
                            text: "Keep all guesses"
                            enabled: root.ed.guessCount > 0
                            font.pixelSize: 12
                            implicitHeight: 26
                            onClicked: { root.forceActiveFocus(); root.ed.keepAll() }
                        }
                        ActionButton {
                            objectName: "partsRemoveAll"
                            text: "Remove all lines"
                            enabled: root.ed.lineCount > 0
                            font.pixelSize: 12
                            implicitHeight: 26
                            onClicked: { root.forceActiveFocus(); root.ed.removeAll(false) }
                        }
                        ActionButton {
                            objectName: "partsNoParts"
                            text: "No parts (whole chapter)"
                            font.pixelSize: 12
                            implicitHeight: 26
                            onClicked: { root.forceActiveFocus(); root.ed.noParts(false) }
                        }
                    }
                    Label {
                        Layout.fillWidth: true
                        text: ed.wholeFile ? "Parts are saved in a new folder “" + ed.folderText + "” beside this file. The file itself is never changed."
                              : ed.asFiles ? "Saved as files in the folder “" + ed.folderText + "” beside the chapter file."
                                         : "Place a line to cut this chapter into part files."
                        wrapMode: Text.WordWrap
                        font.pixelSize: 12
                        color: Theme.subtext
                    }
                    Rectangle { Layout.fillWidth: true; height: 1; color: Theme.lineSoft }
                    Label {
                        text: ed.selectedKey === -2 ? "Pick a part to name it" : "Name of the picked part (F2)"
                        font.pixelSize: 12
                        color: Theme.subtext
                    }
                    TextField {
                        id: nameField
                        objectName: "partNameField"
                        Layout.fillWidth: true
                        enabled: ed.selectedKey !== -2
                        text: ed.selectedName
                        placeholderText: "no name: “Part 2”"
                        font.pixelSize: 14
                        color: Theme.text
                        selectByMouse: true
                        background: Rectangle {
                            radius: 4
                            color: Theme.field
                            border.color: nameField.activeFocus ? Theme.accent : Theme.fieldEdge
                        }
                        onAccepted: { root.ed.rename(text); root.forceActiveFocus() }
                        Keys.onEscapePressed: { text = root.ed.selectedName; root.forceActiveFocus() }
                        onActiveFocusChanged: if (!activeFocus && text !== root.ed.selectedName && enabled) root.ed.rename(text)
                    }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 4
                        Repeater {
                            model: ed.names.slice(0, 9)
                            delegate: ActionButton {
                                required property int index
                                required property string modelData
                                objectName: "partName" + (index + 1)
                                text: (index + 1) + "  " + modelData
                                font.pixelSize: 12
                                implicitHeight: 26
                                enabled: root.ed.selectedKey !== -2
                                onClicked: { root.ed.pickName(index + 1); root.forceActiveFocus() }
                            }
                        }
                        ActionButton {
                            objectName: "partNamesEdit"
                            text: "Edit list…"
                            flat: true
                            font.pixelSize: 12
                            implicitHeight: 26
                            onClicked: namesPopup.open()
                        }
                    }
                    Rectangle { Layout.fillWidth: true; height: 1; color: Theme.lineSoft }
                    Label { text: "File names"; font.pixelSize: 12; color: Theme.subtext }
                    ComboBox {
                        objectName: "partNamingCombo"
                        Layout.fillWidth: true
                        model: ed.namingOptions
                        currentIndex: ed.namingIndex
                        font.pixelSize: 13
                        background: Rectangle {
                            implicitHeight: 32
                            radius: 6
                            color: Theme.field
                            border.color: parent.activeFocus ? Theme.accent : Theme.fieldEdge
                        }
                        onActivated: function(i) { root.ed.setNaming(i); root.forceActiveFocus() }
                    }
                }
            }

            // ---- the chapter's pages, large
            ListView {
                id: pageList
                objectName: "partsPages"
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 14
                model: ed.pages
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
                    readonly property int pageNo: page
                    readonly property alias overlay: overlay
                    width: pageList.width - 14
                    height: Math.max(320, pageList.height - 10)

                    Label {
                        id: pageLabel
                        text: "Page " + page
                        font.pixelSize: 12
                        color: Theme.subtext
                    }
                    PagePicture {
                        id: pic
                        objectName: "partsPage" + page
                        anchors.top: pageLabel.bottom
                        anchors.topMargin: 2
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        bookKey: app.bookKey
                        page: pageItem.page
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
                            cursorShape: Qt.CrossCursor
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
                            label: "Part 1 begins"
                            fixed: true
                            picked: root.ed.selectedKey === -1
                            onPick: { root.forceActiveFocus(); root.ed.select(-1) }
                        }
                        Repeater {
                            model: pageItem.lines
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
        }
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
            onTriggered: root.ed.place(pageMenu.page, pageMenu.at)
        }
        MenuLine {}
        MenuEntry { objectName: "partsMenuTurnRight"; text: "Turn right"; keys: "Ctrl+R"; onTriggered: root.ed.turnPage(pageMenu.page, 90) }
        MenuEntry { objectName: "partsMenuTurnLeft"; text: "Turn left"; keys: "Ctrl+Shift+R"; onTriggered: root.ed.turnPage(pageMenu.page, 270) }
        MenuEntry { objectName: "partsMenuTurn180"; text: "Turn upside down"; keys: "Ctrl+U"; onTriggered: root.ed.turnPage(pageMenu.page, 180) }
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
        MenuEntry { objectName: "partsMenuRemove"; text: "Remove"; keys: "Del"; onTriggered: root.ed.remove() }
        MenuLine {}
        MenuEntry {
            text: app.undoText !== "" ? app.undoText : "Undo"
            keys: "Ctrl+Z"
            enabled: app.undoText !== ""
            onTriggered: app.undoEdit()
        }
    }

    // Cancel with changes / Remove all / No parts with his lines: asked first
    AskDialog {
        id: askDialog
        objectName: "partsAskDialog"
        property string kind: ""
        title: kind === "cancel" ? "Throw away your changes?" : kind === "noParts" ? "No parts?" : "Remove all lines?"
        acceptText: kind === "cancel" ? "Throw them away" : kind === "noParts" ? "No parts" : "Remove all"
        rejectText: "Keep editing"
        onAccepted: {
            if (kind === "cancel") root.ed.throwAway()
            else if (kind === "noParts") root.ed.noParts(true)
            else root.ed.removeAll(true)
        }
        onClosed: if (root.visible) root.forceActiveFocus()
    }

    // his own list of part names: one a line, the first nine on keys 1-9
    Popup {
        id: namesPopup
        objectName: "partNamesPopup"
        anchors.centerIn: parent
        width: 340
        modal: true
        padding: 14
        onOpened: { namesArea.text = root.ed.namesText; namesArea.forceActiveFocus() }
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
                Layout.preferredHeight: 230
                TextArea {
                    id: namesArea
                    objectName: "partNamesArea"
                    font.pixelSize: 13
                    color: Theme.text
                    selectByMouse: true
                    background: Rectangle { radius: 4; color: Theme.field; border.color: Theme.fieldEdge }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                ActionButton { text: "Cancel"; onClicked: namesPopup.close() }
                AccentButton {
                    objectName: "partNamesSave"
                    text: "Save"
                    onClicked: { root.ed.setNames(namesArea.text); namesPopup.close() }
                }
            }
        }
    }
}
