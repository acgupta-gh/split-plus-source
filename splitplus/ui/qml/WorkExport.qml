import QtQuick
import QtQuick.Controls

// The export check and the writing: what will be written, where, under which names, and what is still
// open in the book, on one screen before anything is written. It decides nothing: every word and
// number comes from app.exportCheck (exportvm.py), which takes them from the exporter's own code.
Rectangle {
    id: root
    objectName: "workExport"
    color: Press.bg

    property bool keysOn: false              // this screen is in front and no box is open over it
    readonly property bool typing: false     // no text box here: the keys are always the screen's
    signal ask(string what)                  // "chooseFolder", "output": what only the window can do
    signal menuAsked(string where, int row, var item, real x, real y)

    readonly property var check: app.exportCheck
    readonly property var head: check.head || ({})
    readonly property var layouts: check.layouts || []
    readonly property var where: check.where || ({})
    readonly property var main: check.main || ({})
    readonly property var progress: check.progress || ({})
    readonly property bool writing: check.stage === "writing"
    readonly property bool picking: check.picking === true && !writing     // only the parts he picks
    property bool showsPick: true            // ... with the ticks at the right, or what is open in the book
    readonly property var pickAs: check.pickAs || []
    readonly property bool narrow: width < 1180
    readonly property int side: narrow ? 24 : 32
    readonly property int fourRows: 104      // the names never get less room than this: the left side scrolls first

    // ---- a press or a key that was meant for the screen before this one is no answer here
    property real arrivedAt: 0
    property real writingAt: 0
    function arrive() { arrivedAt = Date.now() }
    Component.onCompleted: arrive()
    onKeysOnChanged: if (keysOn) arrive()
    onVisibleChanged: if (visible) { arrive(); left.contentY = 0; names.scroll("home") }
    onPickingChanged: { showsPick = true; ticks.reset() }
    onWritingChanged: { if (writing) writingAt = Date.now(); else arrive() }

    // ---- what the buttons and keys do
    function go() {
        if (writing) return
        if (main.on === false && (main.why || "") !== "") app.message(main.why)      // grey, but it says why
        else check.go()
    }
    function stop() {
        // "Stop" comes up beside the place where Export was pressed: the second half of a double click is no answer
        if (Date.now() - writingAt > 600) check.stop()
    }
    function back() { check.close() }        // while writing: the writing goes on
    function copyPath() {
        spare.text = path.selectedText !== path.text ? path.selectedText : where.path      // cut in the middle: copy it whole
        spare.selectAll()
        spare.copy()
        spare.text = ""
    }
    TextEdit { id: spare; visible: false }

    // The keys of this screen (PLAN3 1j). True = taken. WorkView asks this before its own keys.
    function handle(ev, ctrl, shift, alt) {
        if (alt || !keysOn) return false
        const k = ev.key, held = ev.isAutoRepeat
        if (k === Qt.Key_Return || k === Qt.Key_Enter || (ctrl && !shift && k === Qt.Key_E)) {
            if (!held && Date.now() - arrivedAt > 350) go()
            return true
        }
        if (k === Qt.Key_Menu || (k === Qt.Key_F10 && shift)) {
            menuAsked("where", -1, whereRow, 26, whereRow.height + 4)
            return true
        }
        if (ctrl && !shift && k === Qt.Key_C && path.selectedText !== "") { copyPath(); return true }
        if (ctrl) return false
        if (k === Qt.Key_Escape) { if (!held) back(); return true }
        if (k === Qt.Key_PageUp || k === Qt.Key_PageDown) {
            if (shift) lines.scroll(k === Qt.Key_PageUp ? -1 : 1)
            else names.scroll(k === Qt.Key_PageUp ? "pageUp" : "pageDown")
            return true
        }
        if (k === Qt.Key_Home || k === Qt.Key_End) { names.scroll(k === Qt.Key_Home ? "home" : "end"); return true }
        if (picking && showsPick && (k === Qt.Key_Up || k === Qt.Key_Down)) { ticks.step(k === Qt.Key_Up ? -1 : 1, 0); return true }
        if (picking && showsPick && (k === Qt.Key_Left || k === Qt.Key_Right)) { ticks.step(0, k === Qt.Key_Left ? -1 : 1); return true }
        if (picking && showsPick && k === Qt.Key_Space) { if (!held) ticks.toggle(); return true }
        if (picking && k === Qt.Key_K) { if (!held) root.check.pickSaveAs(root.pickAs[0].on ? "kind" : "part"); return true }
        if (picking && k === Qt.Key_Tab) { if (!held) showsPick = !showsPick; return true }
        if (k === Qt.Key_Up || k === Qt.Key_Down) { if (!held && !writing) cards.step(k === Qt.Key_Up ? -1 : 1); return true }
        if (k === Qt.Key_Left || k === Qt.Key_Right) {
            if (!held && picking) saveAs.step(k === Qt.Key_Left ? -1 : 1)
            else if (!held && !writing && folders.visible) folders.step(k === Qt.Key_Left ? -1 : 1)
            return true
        }
        if (ev.text === "1" || ev.text === "2" || ev.text === "3") { if (!held && !writing) cards.pick(parseInt(ev.text) - 1); return true }
        return false
    }

    component Label: Text {
        topPadding: 16
        bottomPadding: 6
        font.family: Press.font
        font.pixelSize: Press.small
        font.weight: Font.DemiBold
        color: Press.ink2
    }
    component Quiet: Text {
        width: parent ? parent.width : 0
        font.family: Press.font
        font.pixelSize: Press.body
        color: Press.ink2
    }

    MouseArea {                              // anywhere where nothing else is
        anchors.fill: parent
        acceptedButtons: Qt.RightButton
        onClicked: (e) => root.menuAsked("", -1, root, e.x, e.y)
    }

    // ================================================================ left: what, where, names
    Flickable {
        id: left
        objectName: "workExportLeft"
        anchors { left: parent.left; top: parent.top; bottom: parent.bottom; right: right.left }
        contentHeight: Math.max(height, page.needed)
        interactive: contentHeight > height
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {
            width: 11
            padding: 3
            policy: left.contentHeight > left.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
            background: null
            contentItem: Rectangle { implicitWidth: 5; radius: 2.5; color: Press.ink3 }
        }
        Item {
            id: page
            readonly property real needed: 24 + top.height + root.fourRows + 12 + foot.height + 16
            x: root.side
            width: left.width - 2 * root.side
            height: left.contentHeight

            Column {
                id: top
                y: 24
                width: parent.width
                Text {
                    objectName: "workExportTitle"
                    width: parent.width
                    text: root.head.title || ""
                    wrapMode: Text.WordWrap
                    font.family: Press.font
                    font.pixelSize: 20
                    font.weight: Font.Bold
                    lineHeight: 26
                    lineHeightMode: Text.FixedHeight
                    color: Press.ink
                }
                Quiet {
                    id: book
                    text: root.head.sub || ""
                    elide: Text.ElideRight
                    HoverHandler { id: overBook }
                    ToolTip.visible: overBook.hovered && book.truncated
                    ToolTip.delay: 600
                    ToolTip.text: book.text
                }
                Repeater {
                    model: (root.head.notes || []).length
                    Quiet { required property int index; text: (root.head.notes || [])[index] || ""; wrapMode: Text.WordWrap; topPadding: 4 }
                }

                Label { text: "What to write" }
                WorkPick {
                    id: cards
                    width: parent.width
                    choices: root.check.choices
                    enabled: !root.writing
                    onPicked: (id) => root.check.pick(id)
                }

                Label { text: "Folders for the parts"; visible: folders.visible }
                WorkSegments {
                    id: folders
                    visible: count > 0
                    width: parent.width
                    options: root.layouts
                    enabled: !root.writing
                    onPicked: (id) => root.check.layout(id)
                }

                Label { text: "Save them as"; visible: saveAs.visible }
                WorkSegments {
                    id: saveAs
                    objectName: "workPickAs"
                    visible: count > 0
                    width: parent.width
                    options: root.pickAs
                    enabled: !root.writing
                    onPicked: (id) => root.check.pickSaveAs(id)
                }

                Label { text: "Where" }
                Item {
                    id: whereRow
                    objectName: "workWhere"
                    width: parent.width
                    height: 30
                    MouseArea {
                        id: overWhere
                        anchors.fill: parent
                        hoverEnabled: true
                        acceptedButtons: Qt.RightButton
                        onClicked: (e) => root.menuAsked("where", -1, whereRow, e.x, e.y)
                    }
                    WorkIcon { id: folderIcon; name: "folder"; anchors.verticalCenter: parent.verticalCenter }
                    TextMetrics {
                        id: cut
                        text: root.where.path || ""
                        font: path.font
                        elide: Text.ElideMiddle
                        elideWidth: Math.max(60, whereButtons.x - path.x - 14)
                    }
                    TextEdit {               // it can be marked and copied (Ctrl+C), but never takes the keys
                        id: path
                        objectName: "workWherePath"
                        x: 26
                        anchors.verticalCenter: parent.verticalCenter
                        text: cut.elidedText
                        readOnly: true
                        activeFocusOnPress: false
                        selectByMouse: true
                        persistentSelection: true
                        selectionColor: Press.accent
                        selectedTextColor: Press.accentInk
                        textFormat: TextEdit.PlainText
                        font.family: Press.font
                        font.pixelSize: Press.body
                        font.weight: Font.DemiBold
                        color: root.where.reachable === false ? Press.unread : Press.ink
                        HoverHandler { id: overPath; cursorShape: Qt.IBeamCursor }
                        ToolTip.visible: overPath.hovered && text !== root.where.path
                        ToolTip.delay: 600
                        ToolTip.text: root.where.path || ""
                    }
                    Row {
                        id: whereButtons
                        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                        spacing: 6
                        enabled: !root.writing
                        WorkButton { objectName: "workBesideBook"; compact: true; visible: root.where.chosen === true; text: "Beside the book"; onClicked: root.check.besideBook() }
                        WorkButton { objectName: "workAnotherFolder"; compact: true; text: "Another folder"; onClicked: root.ask("chooseFolder") }
                    }
                }
                Quiet {
                    objectName: "workWhereNote"
                    visible: text !== ""
                    text: (root.where.note || "") !== "" ? root.where.note
                          : root.where.reachable === false ? "The folder cannot be reached: " + (root.where.path || "") : ""
                    wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                    color: root.where.reachable === false ? Press.unread : Press.ink2
                    topPadding: 2
                }
                Label { text: "Names" }
            }
            WorkFiles {
                id: names
                objectName: "workExportNames"
                y: top.y + top.height
                width: parent.width
                height: Math.floor((foot.y - 12 - y) / 26) * 26      // whole rows: no name is cut across
                rows: root.check.files
                onMenuAsked: (row, item, x, y) => root.menuAsked("files", row, item, x, y)
            }
            Item {
                id: foot
                width: parent.width
                height: Math.max(28, footText.implicitHeight)
                anchors { bottom: parent.bottom; bottomMargin: 16 }
                Quiet {
                    id: footText
                    objectName: "workExportFoot"
                    width: gear.x - 12
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.check.foot || ""
                    wrapMode: Text.WordWrap
                }
                WorkButton {
                    id: gear
                    objectName: "workOutputSettings"
                    anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                    enabled: !root.writing
                    compact: true
                    look: "quiet"
                    iconName: "gear"
                    text: "Output settings"
                    onClicked: root.ask("output")
                }
            }
        }
    }

    // ================================================================ right: before you export
    Rectangle {
        id: right
        objectName: "workExportRight"
        anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
        width: root.picking && root.showsPick ? (root.narrow ? 520 : 600) : root.narrow ? 400 : 480
        color: Press.panel
        MouseArea { anchors.fill: parent; acceptedButtons: Qt.RightButton; onClicked: (e) => root.menuAsked("", -1, right, e.x, e.y) }
        Rectangle { width: 1; height: parent.height; color: Press.line }

        WorkSegments {                       // the ticks, or what is open in the book
            id: sides
            objectName: "workPickSides"
            visible: root.picking
            x: 24
            y: 20
            width: parent.width - 48
            options: [{id: "ticks", text: "Pick parts and chapters", on: root.showsPick}, {id: "lines", text: "Before you export", on: !root.showsPick}]
            onPicked: (id) => root.showsPick = id === "ticks"
        }
        WorkPickParts {
            id: ticks
            visible: root.picking && root.showsPick
            check: root.check
            anchors { left: parent.left; right: parent.right; top: h2.bottom; bottom: buttons.top; leftMargin: 20; rightMargin: 12; topMargin: 8; bottomMargin: 12 }
            onMenuAsked: (row, item, x, y) => root.menuAsked("pick", row, item, x, y)
        }
        Text {
            id: h2
            opacity: root.picking ? 0 : 1
            x: 24
            y: 24
            text: "Before you export"
            font.family: Press.font
            font.pixelSize: Press.title
            font.weight: Font.Bold
            color: Press.ink
        }
        WorkLines {
            id: lines
            visible: !(root.picking && root.showsPick)
            objectName: "workExportLines"
            anchors { left: parent.left; right: parent.right; top: h2.bottom; bottom: buttons.top; leftMargin: 24; rightMargin: 24; topMargin: 8; bottomMargin: 12 }
            lines: root.check.lines
            onPressed: (key) => root.check.line(key)
            onMenuAsked: (row, item, x, y) => root.menuAsked("line", row, item, x, y)
        }

        // the foot never moves, and "Back to checking" stays where it is while the files are written
        Column {
            id: buttons
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 24 }
            spacing: 8
            Item {
                width: parent.width
                height: 46
                WorkButton {
                    id: export_
                    objectName: "workExportMain"
                    visible: !root.writing
                    anchors.fill: parent
                    wide: true
                    look: root.main.on === false ? "" : "main"
                    enabled: root.main.on !== false
                    text: root.main.text || ""
                    keys: root.main.keys || "Enter"
                    onClicked: root.go()
                }
                MouseArea {                  // grey: a press says why, as Enter does
                    objectName: "workExportWhy"
                    anchors.fill: parent
                    visible: export_.visible && !export_.enabled
                    hoverEnabled: true
                    onClicked: root.go()
                    ToolTip.visible: containsMouse && (root.main.why || "") !== ""
                    ToolTip.delay: 600
                    ToolTip.text: root.main.why || ""
                }
                Item {
                    objectName: "workExportWriting"
                    visible: root.writing
                    anchors.fill: parent
                    WorkBarLine {
                        width: parent.width
                        f: root.progress.f || 0
                    }
                    Text {
                        id: doing
                        objectName: "workExportDoing"
                        anchors { left: parent.left; right: stopButton.left; rightMargin: 10; verticalCenter: stopButton.verticalCenter }
                        text: root.progress.stopping === true ? "Stopping…" : (root.progress.text || "") + (root.progress.left ? ", " + root.progress.left : "")
                        elide: Text.ElideRight
                        font.family: Press.font
                        font.pixelSize: Press.body
                        color: Press.ink
                        HoverHandler { id: overDoing }
                        ToolTip.visible: overDoing.hovered && ToolTip.text !== ""
                        ToolTip.delay: 600
                        ToolTip.text: doing.truncated ? doing.text : root.progress.tip || ""
                    }
                    WorkButton {
                        id: stopButton
                        objectName: "workExportStop"
                        anchors { right: parent.right; bottom: parent.bottom }
                        enabled: root.progress.stopping !== true
                        text: "Stop"
                        onClicked: root.stop()
                    }
                }
            }
            WorkButton {
                objectName: "workExportBack"
                width: parent.width
                height: 44
                wide: true
                text: "Back to checking"
                keys: "Esc"
                onClicked: root.back()
            }
        }
    }

    // the file being written stays in sight, unless he scrolled away himself (WorkFiles knows)
    Connections {
        target: root.check
        function onMoved() { if (root.writing && root.progress.row >= 0) names.follow(root.progress.row) }
    }
}
