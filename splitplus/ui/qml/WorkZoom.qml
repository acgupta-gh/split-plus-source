import QtQuick
import QtQuick.Controls
import QtQuick.Window

// One page over the whole screen, as large as he likes (31 Dec 2026): Z, the wheel on the large page, the
// right-click menus. The wheel makes it larger or smaller about the pointer, a drag moves it. Where he is
// placing a part, a press puts the line there, as on the page behind it. Esc, Z or Enter goes back: nothing is
// answered from here. The picture is WorkThumb's: the page as it will be exported.
Popup {
    id: root
    objectName: "workZoom"
    property int page: 0
    property int own: 0                      // the page it was opened on
    property var line: null                  // () => the line of the screen behind: {page, y, line, lineMoves, lineText, turn}
    property var place: null                 // (page, y): a press there
    property bool asBook: false
    property bool names: false               // the words of a line can be taken as the name (T)
    readonly property bool taking: names && page === own && app.takeName.on
    onClosed: if (app.takeName.on && !app.takeName.reading) app.takeName.set(false)
    property string small: ""                // the picture already drawn behind it, until its own is there
    property int smallAsk: 0
    property int bookKey: 0
    readonly property var at: visible && line && page === own ? line() : ({})
    readonly property bool lines: at.line === true && at.page === page
    readonly property bool places: lines && at.lineMoves === true && place !== null
    signal undoAsked(bool again)

    property real w: 800                     // how wide the paper is drawn
    readonly property real h: Math.round(w / pic.aspect)
    readonly property real least: Math.max(200, Math.min(view.width - 24, (view.height - 24) * pic.aspect))      // the whole page
    readonly property real most: Math.max(least, 5000 / Screen.devicePixelRatio * Math.min(1, pic.aspect))
    readonly property int bookNow: app.bookKey
    onBookNowChanged: if (visible && bookNow !== bookKey) close()

    // o: {line, place, asBook, small, smallAsk}; fx, fy = the place on the page to begin at (-1 = its top)
    function show(p, o, fx, fy) {
        if (p < 1 || p > app.pageCount) return
        small = o.small || ""; smallAsk = o.smallAsk || 0
        line = o.line || null; place = o.place || null; asBook = o.asBook === true; names = o.names === true
        page = own = p
        bookKey = app.bookKey
        open()
        w = Math.max(least, Math.min(most, view.width - 24))
        view.contentX = Math.max(0, Math.min(view.contentWidth - view.width, fx < 0 ? (view.contentWidth - view.width) / 2 : fx * w + pic.x - view.width / 2))
        view.contentY = Math.max(0, Math.min(view.contentHeight - view.height, fy < 0 ? 0 : fy * h + pic.y - view.height / 2))
    }
    function zoom(by, px, py) {              // about a point of the view
        const fx = (view.contentX + px - pic.x) / w, fy = (view.contentY + py - pic.y) / h
        const to = Math.max(least, Math.min(most, w * by))
        if (Math.abs(to - w) < 0.5) return
        w = to
        view.contentX = Math.max(0, Math.min(view.contentWidth - view.width, fx * w + pic.x - px))
        view.contentY = Math.max(0, Math.min(view.contentHeight - view.height, fy * h + pic.y - py))
    }
    function scroll(dx, dy) {
        view.contentX = Math.max(0, Math.min(view.contentWidth - view.width, view.contentX + dx))
        view.contentY = Math.max(0, Math.min(view.contentHeight - view.height, view.contentY + dy))
    }
    function go(p) {
        if (p < 1 || p > app.pageCount || p === page) return
        small = ""
        page = p
        view.contentY = 0
    }

    parent: Overlay.overlay
    x: 12
    y: 12
    width: (parent ? parent.width : 1100) - 24
    height: (parent ? parent.height : 640) - 24
    padding: 0
    topInset: 0; bottomInset: 0; leftInset: 0; rightInset: 0
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    enter: null
    exit: null
    Overlay.modal: Rectangle { color: Qt.rgba(10 / 255, 14 / 255, 16 / 255, 0.5) }
    background: Rectangle { radius: 10; color: Press.bg; border.color: Press.line }
    onOpened: keys.forceActiveFocus()

    contentItem: FocusScope {
        id: keys
        focus: true
        Keys.onPressed: (ev) => {
            const k = ev.key, held = ev.isAutoRepeat, ctrl = !!(ev.modifiers & Qt.ControlModifier)
            ev.accepted = true
            if (ctrl && (k === Qt.Key_Z || k === Qt.Key_Y)) { if (!held) root.undoAsked(k === Qt.Key_Y || !!(ev.modifiers & Qt.ShiftModifier)); return }
            if (k === Qt.Key_Z || k === Qt.Key_Escape || k === Qt.Key_Return || k === Qt.Key_Enter) { if (!held) root.close(); return }
            if (k === Qt.Key_T) { if (!held && root.names && root.page === root.own) app.takeName.set(!app.takeName.on); return }
            if (k === Qt.Key_Plus || k === Qt.Key_Equal) root.zoom(1.25, view.width / 2, view.height / 2)
            else if (k === Qt.Key_Minus) root.zoom(0.8, view.width / 2, view.height / 2)
            else if (k === Qt.Key_0) root.zoom(0.01, view.width / 2, view.height / 2)
            else if (k === Qt.Key_Left || k === Qt.Key_Right) root.go(root.page + (k === Qt.Key_Left ? -1 : 1))
            else if (k === Qt.Key_Up || k === Qt.Key_Down) root.scroll(0, k === Qt.Key_Up ? -80 : 80)
            else if (k === Qt.Key_PageUp || k === Qt.Key_PageDown) root.scroll(0, (k === Qt.Key_PageUp ? -0.9 : 0.9) * view.height)
            else if (k === Qt.Key_Home || k === Qt.Key_End) root.scroll(0, k === Qt.Key_Home ? -view.contentHeight : view.contentHeight)
        }
        Item {
            id: head
            width: parent.width
            height: 44
            Text {
                id: title
                objectName: "workZoomTitle"
                x: 16
                anchors.verticalCenter: parent.verticalCenter
                text: "Page " + root.page
                font.family: Press.font; font.pixelSize: Press.body; font.weight: Font.Bold
                color: Press.ink
            }
            Text {
                objectName: "workZoomSaid"
                anchors { left: title.right; leftMargin: 12; right: tools.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
                text: root.taking ? (app.takeName.reading ? "Reading the words…" : "Press the heading: its words go into the name box.")
                                  : root.places ? "Press where it begins. Wheel: larger or smaller. Drag: move the page."
                                  : "Wheel: larger or smaller. Drag: move the page. Left, Right: another page."
                elide: Text.ElideRight
                font.family: Press.font; font.pixelSize: Press.small
                color: Press.ink2
            }
            Row {
                id: tools
                anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                spacing: 6
                WorkButton { objectName: "workZoomName"; compact: true; visible: root.names && root.page === root.own; on: root.taking; text: "Take the name"; keys: "T"; onClicked: app.takeName.set(!app.takeName.on) }
                WorkButton { objectName: "workZoomLess"; compact: true; text: "Smaller"; keys: "-"; enabled: root.w > root.least + 1; onClicked: root.zoom(0.8, view.width / 2, view.height / 2) }
                WorkButton { objectName: "workZoomMore"; compact: true; text: "Larger"; keys: "+"; enabled: root.w < root.most - 1; onClicked: root.zoom(1.25, view.width / 2, view.height / 2) }
                WorkButton { objectName: "workZoomWhole"; compact: true; text: "Whole page"; keys: "0"; enabled: root.w > root.least + 1; onClicked: root.zoom(0.01, 0, 0) }
                WorkButton { objectName: "workZoomBack"; compact: true; look: "main"; text: "Back"; keys: "Esc"; onClicked: root.close() }
            }
        }
        Rectangle { y: 44; width: parent.width; height: 1; color: Press.line }
        Flickable {
            id: view
            objectName: "workZoomView"
            anchors { fill: parent; topMargin: 45; margins: 1 }
            clip: true
            contentWidth: Math.max(width, root.w + 24)
            contentHeight: Math.max(height, root.h + 24)
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: view.contentHeight > view.height + 1 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
            ScrollBar.horizontal: ScrollBar { policy: view.contentWidth > view.width + 1 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
            WorkThumb {
                id: pic
                objectName: "workZoomPage"
                x: Math.round((view.contentWidth - width) / 2)
                y: Math.round((view.contentHeight - height) / 2)
                width: Math.round(root.w)
                height: root.h
                page: root.page
                turn: root.at.turn === undefined ? -1 : root.at.turn
                asBook: root.asBook
                maps: root.asBook ? ({}) : ({turns: app.pageTurns, cleans: app.pageCleans, sources: app.pageSources, tilts: app.pageTilts})
                live: root.visible
                small: root.small
                smallAsk: root.smallAsk
                Rectangle {
                    visible: root.lines
                    width: parent.width
                    height: Math.round((root.at.y || 0) * parent.height)
                    color: "#26000000"
                }
                Rectangle {
                    objectName: "workZoomLine"
                    visible: root.lines
                    x: -6
                    y: Math.round((root.at.y || 0) * parent.height) - 1
                    width: parent.width + 12
                    height: 3
                    radius: 2
                    color: Press.cut
                }
                MouseArea {
                    objectName: "workZoomPaper"
                    anchors.fill: parent
                    cursorShape: root.taking ? Qt.IBeamCursor : root.places ? Qt.CrossCursor : Qt.OpenHandCursor
                    onClicked: (ev) => { if (root.taking) app.takeName.take(pic.address, ev.y / height); else if (root.places) root.place(root.page, ev.y / height < 0.02 ? 0 : Math.min(0.98, ev.y / height)) }
                }
            }
        }
        MouseArea {                          // the wheel alone: a press goes through it, to the page
            anchors.fill: view
            acceptedButtons: Qt.NoButton
            onWheel: (ev) => { root.zoom(Math.pow(1.2, ev.angleDelta.y / 120), ev.x, ev.y); ev.accepted = true }
        }
    }
}
