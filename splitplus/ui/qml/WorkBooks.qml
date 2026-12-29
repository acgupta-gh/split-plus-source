import QtQuick
import QtQuick.Controls
import QtQml.Models

// The book list: every book with its state, and under it what can be done with the books. It opens under the
// book button. `lines` are the bar's own entries ({id, text, keys, on}; id "" = a line between groups). It does
// nothing itself: picked(id) goes to WorkView's act, so a press here and a key are the same thing.
// Also here: the two questions "Take this book off the list?" and "Find the chapters again?".
Popup {
    id: root
    objectName: "workBooks"
    property var lines: []
    readonly property var usable: lines.filter((l) => (l.id || "") !== "" && !l.id.startsWith("book:"))
    readonly property int bookCount: feed.count
    property int at: 0                       // where the arrows are: the books first, then the entries
    property real openedAt: 0
    readonly property bool busy: visible || removeBox.visible || againBox.visible
    signal picked(string id)                 // "book:<entryIndex>", or the id of an entry
    signal rowDone(string id)                // an entry of a row's own menu: app.workHome.bookMenuDo(id)
    signal takeOff(int entryIndex)           // x or Del on a row: app.askRemoveBook(entryIndex)

    // New lines only when they differ: lines made again under the pointer would swallow a press.
    function take(l) { if (JSON.stringify(l) !== JSON.stringify(lines)) lines = l }

    // Under the button, inside the window; the book in front is marked and in sight.
    function openUnder(button) {
        const p = button.mapToItem(Overlay.overlay, 0, button.height + 4)
        x = Math.max(8, Math.min(p.x, parent.width - width - 8))
        y = Math.max(8, Math.min(p.y, parent.height - height - 8))
        at = 0
        for (let i = 0; i < bookCount; i++) if (feed.objectAt(i).entryIndex === app.selectedBook) at = i
        open()
    }
    function askRemove(uid, text) { removeBox.uid = uid; removeBox.text = text; removeBox.open() }
    function askAgain(uid, text) { againBox.uid = uid; againBox.text = text; againBox.open() }

    parent: Overlay.overlay
    width: 460
    height: Math.min(implicitHeight, parent ? parent.height - 80 : 600)
    padding: 5
    topPadding: 5; bottomPadding: 5; leftPadding: 5; rightPadding: 5
    topInset: 0; bottomInset: 0; leftInset: 0; rightInset: 0
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    enter: null
    exit: null
    background: Rectangle { radius: Press.radius; color: Press.raised; border.color: Press.line }
    onOpened: { openedAt = Date.now(); see(); keysHere.forceActiveFocus() }
    onBookCountChanged: at = Math.max(0, Math.min(at, bookCount + usable.length - 1))

    // ---- what is chosen. It closes first, so what comes next may open a box or take the keys
    property string choice: ""
    function pick(id) { choice = id; close() }
    onClosed: { const id = choice; choice = ""; if (id !== "") Qt.callLater(root.picked, id) }

    readonly property int rowHigh: 44
    readonly property int headHigh: 26
    readonly property int heads: {
        let n = 0, was = null
        for (let i = 0; i < feed.count; i++) {
            const b = feed.objectAt(i)
            if (b && b.group !== was) { n++; was = b.group }
        }
        return n
    }
    Instantiator {
        id: feed
        model: app.books
        delegate: QtObject {
            required property int entryIndex
            required property string group
        }
    }
    function see() { if (visible && at < bookCount) { list.forceLayout(); list.positionViewAtIndex(at, ListView.Contain) } }
    function step(by) {
        at = Math.max(0, Math.min(bookCount + usable.length - 1, at + by))
        see()
    }
    function press() {
        if (at < bookCount) pick("book:" + feed.objectAt(at).entryIndex)
        else if (usable[at - bookCount].on !== false) pick(usable[at - bookCount].id)
    }
    function menuOf(index, item, x, y) {
        at = index
        rowMenu.show(app.workHome.bookMenu(feed.objectAt(index).entryIndex), item, x, y)
    }
    function off(index) {
        const i = feed.objectAt(index).entryIndex
        if (app.bookActions(i).remove) root.takeOff(i)
    }

    WorkMenu {
        id: rowMenu
        objectName: "workBookMenu"
        onPicked: (id) => {
            if (id === "open") root.press()
            else { if (id === "again") root.close(); root.rowDone(id) }
        }
    }

    contentItem: FocusScope {
        id: keysHere
        focus: true
        implicitHeight: (root.bookCount > 0 ? root.bookCount * root.rowHigh + root.heads * root.headHigh + rule.height : 0) + entries.implicitHeight
        Keys.onPressed: (ev) => {
            const k = ev.key, held = ev.isAutoRepeat
            if (k === Qt.Key_Escape) return
            ev.accepted = true
            if (k === Qt.Key_Up) root.step(-1)
            else if (k === Qt.Key_Down) root.step(1)
            else if (k === Qt.Key_Home) root.step(-9999)
            else if (k === Qt.Key_End) root.step(9999)
            else if (held) return
            else if (k === Qt.Key_Return || k === Qt.Key_Enter) { if (Date.now() - root.openedAt > 300) root.press() }
            else if (k === Qt.Key_Delete) { if (root.at < root.bookCount) root.off(root.at) }
            else if ((k === Qt.Key_Menu || (k === Qt.Key_F10 && (ev.modifiers & Qt.ShiftModifier))) && root.at < root.bookCount) {
                const row = list.itemAtIndex(root.at)
                root.menuOf(root.at, row || list, 40, root.rowHigh)
            }
        }

        ListView {
            id: list
            objectName: "workBookList"
            width: parent.width
            height: root.bookCount > 0 ? Math.min(root.bookCount * root.rowHigh + root.heads * root.headHigh,
                                                  parent.height - entries.height - rule.height) : 0
            clip: true
            cacheBuffer: 0
            model: app.books
            onHeightChanged: Qt.callLater(root.see)      // its height comes after it opens, and changes with the window
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {
                width: 11
                padding: 3
                background: null
                policy: list.contentHeight > list.height + 1 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
                contentItem: Rectangle { implicitWidth: 5; radius: 2.5; color: Press.ink3 }
            }
            section.property: "group"
            section.delegate: Text {
                required property string section
                width: list.width
                height: root.headHigh
                leftPadding: 10
                verticalAlignment: Text.AlignVCenter
                text: section
                elide: Text.ElideRight
                font.family: Press.font
                font.pixelSize: Press.small
                color: Press.ink3
            }
            delegate: Rectangle {
                id: row
                required property int index
                required property int entryIndex
                required property string name
                required property string title
                required property string pagesText
                required property string state
                required property string stateText
                required property double progress
                readonly property bool here: entryIndex === app.selectedBook
                readonly property bool marked: index === root.at
                readonly property bool working: (state === "analysing" || state === "checking" || state === "exporting") && progress > 0
                objectName: "workBookRow_" + entryIndex
                width: list.width - (list.contentHeight > list.height + 1 ? 11 : 0)
                height: root.rowHigh
                radius: 4
                color: here ? Press.accentSoft : marked ? Press.hover : "transparent"
                border.width: here && marked ? 1 : 0
                border.color: Press.accent
                Accessible.role: Accessible.Button
                Accessible.name: title + ", " + stateText
                MouseArea {
                    id: over
                    anchors.fill: parent
                    hoverEnabled: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    cursorShape: Qt.PointingHandCursor
                    onPositionChanged: root.at = row.index       // only when the mouse really moves
                    onClicked: (m) => {
                        if (m.button === Qt.RightButton) root.menuOf(row.index, row, m.x, m.y)
                        else root.pick("book:" + row.entryIndex)
                    }
                    ToolTip.visible: containsMouse && !rowMenu.visible
                    ToolTip.delay: 600
                    ToolTip.text: row.name + "\n" + row.stateText + (row.pagesText !== "" ? "  ·  " + row.pagesText : "")
                }
                WorkSign {
                    x: 10
                    y: 5
                    st: row.state === "needs" || row.state === "held" ? "check" : row.state === "failed" ? "unread"
                        : row.state === "exported" ? "seen" : "new"
                }
                Text {
                    x: 34
                    y: 3
                    width: right.x - x - 10
                    text: row.title
                    elide: Text.ElideRight
                    font.family: Press.font
                    font.pixelSize: Press.body
                    font.weight: Font.DemiBold
                    color: Press.ink
                }
                Text {
                    x: 34
                    y: 23
                    width: right.x - x - 10
                    text: row.here ? row.stateText + (row.pagesText !== "" ? "  ·  " + row.pagesText : "") : row.pagesText
                    elide: Text.ElideRight
                    font.family: Press.font
                    font.pixelSize: Press.small
                    color: Press.ink2
                }
                Text {
                    id: right
                    objectName: "workBookSays_" + row.entryIndex
                    anchors { right: parent.right; rightMargin: 36; verticalCenter: parent.verticalCenter }
                    text: row.here ? "open now" : row.stateText
                    font.family: Press.font
                    font.pixelSize: Press.small
                    color: Press.ink2
                }
                WorkButton {
                    objectName: "workBookOff_" + row.entryIndex
                    visible: row.marked && app.bookActions(row.entryIndex).remove
                    anchors { right: parent.right; rightMargin: 4; verticalCenter: parent.verticalCenter }
                    look: "quiet"
                    compact: true
                    width: 28
                    iconName: "x"
                    tip: "Take it off the list (Del)"
                    onClicked: root.off(row.index)
                }
                Rectangle {
                    objectName: "workBookProgress_" + row.entryIndex
                    visible: row.working
                    anchors { left: parent.left; bottom: parent.bottom }
                    width: Math.round(parent.width * Math.min(1, row.progress))
                    height: 2
                    color: Press.accent
                }
            }
        }
        Item {
            id: rule
            anchors.top: list.bottom
            width: parent.width
            height: root.bookCount > 0 ? 11 : 0
            Rectangle { visible: parent.height > 0; anchors.centerIn: parent; width: parent.width; height: 1; color: Press.line }
        }
        Column {
            id: entries
            anchors.top: rule.bottom
            width: parent.width
            Repeater {
                model: {                     // the bar's entries without the books' own lines, and no rule on top
                    const l = root.lines.filter((e) => !(e.id || "").startsWith("book:"))
                    while (l.length && !l[0].id) l.shift()
                    return l
                }
                Rectangle {
                    id: entry
                    required property var modelData
                    readonly property bool rule: (modelData.id || "") === ""
                    readonly property bool can: !rule && modelData.on !== false
                    readonly property int place: rule ? -1 : root.bookCount + root.usable.findIndex((u) => u.id === modelData.id)
                    objectName: rule ? "" : "workBooksEntry_" + modelData.id
                    width: entries.width
                    height: rule ? 9 : 30
                    radius: 4
                    color: !rule && place === root.at ? Press.accentSoft : "transparent"
                    Accessible.role: Accessible.MenuItem
                    Accessible.name: modelData.text || ""
                    Rectangle { visible: entry.rule; anchors.centerIn: parent; width: parent.width; height: 1; color: Press.line }
                    Text {
                        visible: !entry.rule
                        x: 10
                        width: parent.width - 20 - (entryKeys.text !== "" ? entryKeys.implicitWidth + 12 : 0)
                        anchors.verticalCenter: parent.verticalCenter
                        text: entry.modelData.text || ""
                        elide: Text.ElideRight
                        font.family: Press.font
                        font.pixelSize: Press.body
                        color: Press.ink
                        opacity: entry.can ? 1 : 0.45
                    }
                    Text {
                        id: entryKeys
                        anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
                        text: entry.modelData.keys || ""
                        font.family: Press.font
                        font.pixelSize: Press.small
                        color: Press.ink2
                        opacity: entry.can ? 1 : 0.45
                    }
                    MouseArea {
                        anchors.fill: parent
                        enabled: !entry.rule
                        hoverEnabled: true
                        cursorShape: entry.can ? Qt.PointingHandCursor : Qt.ArrowCursor
                        onPositionChanged: root.at = entry.place
                        onClicked: { root.at = entry.place; if (entry.can) root.pick(entry.modelData.id) }
                    }
                }
            }
        }
    }

    // ---- the two questions: Enter is the answer that loses nothing
    property WorkAsk removeAsk: WorkAsk {
        id: removeBox
        objectName: "workRemoveBox"
        property int uid: -1
        heading: "Take this book off the list?"
        main: "Keep it"
        second: "Take it off the list"
        onSecondPressed: app.confirmRemoveBook(uid)
    }
    property WorkAsk againAsk: WorkAsk {
        id: againBox
        objectName: "workAgainBox"
        property int uid: -1
        heading: "Find the chapters again?"
        main: "Keep my changes"
        second: "Find them again"
        onSecondPressed: app.confirmReanalyse(uid)
    }
}
