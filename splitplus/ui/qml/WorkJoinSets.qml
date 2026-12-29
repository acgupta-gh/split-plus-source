import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

// Every set of files in a folder that belong together by name (_P1 and _P2, Part 1 and Part 2), each
// with a tick and the name of its joined PDF. One run joins the ticked ones, one after another, and ends
// with one summary. It opens itself (app.joinSets: ready). All rules and refusals are app.joinSets' own.
WorkSheet {
    id: root
    objectName: "workJoinSets"
    property var js: app.joinSets
    property bool here: true                 // its screens are the ones in front (the other ones have a box of their own)
    property int at: 0                       // the row the keys act on
    property bool touched: false             // he has set something up: a press beside the box no longer closes it
    readonly property int count: js.setCount
    readonly property bool done: !js.busy && js.summaryText !== ""
    readonly property bool none: count === 0 && !js.looking
    readonly property string joinText: js.tickedCount === 0 ? "Join sets" : js.tickedCount === 1 ? "Join 1 set"
                                       : "Join " + js.tickedCount + " sets"

    heading: "Join sets in a folder"
    text: js.folder
    most: 820
    closable: !js.working
    closeBeside: !touched || done
    steady: js.busy
    main: js.working ? "" : done || none ? "Close" : joinText
    mainOn: done || none || js.canJoin
    onMainPressed: if (done || none) close(); else start()
    onClosed: js.close()

    Connections {
        target: root.js
        function onReady() {
            root.at = 0
            root.touched = false
            if (!root.visible && root.here) root.open()
        }
    }

    function start() { settle(); js.join() }
    function pick(i) {
        at = Math.max(0, Math.min(count - 1, i))
        list.positionViewAtIndex(at, ListView.Contain)
    }
    function ticked(i) { const r = list.itemAtIndex(i); return r ? r.ticked : false }
    function setTick(i, on) {
        if (js.busy || i < 0 || i >= count) return
        touched = true
        js.setTicked(i, on)
    }
    function tickAll(on) { if (count > 1 && !js.busy) { settle(); touched = true; js.tickAll(on) } }
    function rowMenu(i, item, x, y) {
        settle()
        pick(i)
        menu.row = i
        menu.on = item.ticked
        menu.show([{id: "tick", text: item.ticked ? "Untick (do not join this set)" : "Tick (join this set)", keys: "Space", on: !js.busy},
                   {id: "", text: ""},
                   {id: "open", text: "Open its folder"}], item, x, y)
    }
    function inside() { if (!js.working) { settle(); at = 0; js.setSubfolders(!js.subfolders) } }
    function repeats() { if (count > 0 && !js.busy) js.setDropRepeats(!js.dropRepeats) }
    function change() { if (count > 0 && !js.busy) { settle(); folder.open() } }
    function beside() { if (js.saveFolder !== "" && !js.busy) js.saveBeside() }

    keys: function(ev) {
        const k = ev.key, held = ev.modifiers & ~Qt.KeypadModifier, row = list.itemAtIndex(at)
        if (k === Qt.Key_Menu || (k === Qt.Key_F10 && held === Qt.ShiftModifier)) {
            if (row) rowMenu(at, row, 60, row.height)
        } else if (held === Qt.ControlModifier && k === Qt.Key_A) {
            if (!ev.isAutoRepeat) tickAll(js.tickedCount < count)
        } else if (held !== 0) return false
        else if (k === Qt.Key_Up) pick(at - 1)
        else if (k === Qt.Key_Down) pick(at + 1)
        else if (k === Qt.Key_PageUp) pick(at - 4)
        else if (k === Qt.Key_PageDown) pick(at + 4)
        else if (k === Qt.Key_Home) pick(0)
        else if (k === Qt.Key_End) pick(count - 1)
        else if (ev.isAutoRepeat) return false
        else if (k === Qt.Key_Space) { pick(at); setTick(at, !ticked(at)) }
        else if (k === Qt.Key_F2) { pick(at); if (row && !js.busy) list.itemAtIndex(at).edit() }
        else if (k === Qt.Key_I) inside()
        else if (k === Qt.Key_R) repeats()
        else if (k === Qt.Key_F) change()
        else if (k === Qt.Key_B) beside()
        else return false
        return true
    }

    // ---- what was found
    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        WorkSheet.Tick {
            objectName: "workSetsInside"
            Layout.fillWidth: true
            enabled: !root.js.working
            text: "Include the folders inside it"
            keys: "I"
            on: root.js.subfolders
            onClicked: root.inside()
        }
        WorkButton {
            objectName: "workSetsTickAll"
            visible: root.count > 1
            enabled: !root.js.busy && root.js.tickedCount < root.count
            compact: true
            text: "Tick all"
            keys: enabled ? "Ctrl+A" : ""
            onClicked: root.tickAll(true)
        }
        WorkButton {
            objectName: "workSetsUntickAll"
            visible: root.count > 1
            enabled: !root.js.busy && root.js.tickedCount > 0
            compact: true
            text: "Untick all"
            onClicked: root.tickAll(false)
        }
    }
    WorkSheet.Say {
        objectName: "workSetsCount"
        Layout.fillWidth: true
        text: root.js.looking ? "Looking for sets of files…" : root.count === 0 ? root.js.emptyText
              : root.count === 1 ? "1 set of files to join" : root.count + " sets of files to join"
        font.weight: root.none ? Font.Normal : Font.DemiBold
        color: Press.ink
    }
    ListView {
        id: list
        objectName: "workSetsList"
        readonly property int rowHeight: 64
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.preferredHeight: root.count * rowHeight
        Layout.maximumHeight: root.count * rowHeight
        Layout.minimumHeight: Math.min(root.count, 2) * rowHeight
        visible: root.count > 0 && !root.js.looking
        clip: true
        cacheBuffer: 0
        currentIndex: -1
        boundsBehavior: Flickable.StopAtBounds
        model: root.js.sets
        ScrollBar.vertical: WorkSheet.Lane {}
        delegate: Rectangle {
            id: row
            objectName: "workSetRow_" + index
            required property int index
            required property string name
            required property string filesText
            required property string folderText
            required property bool ticked
            required property string note
            required property string status
            readonly property string filesNow: filesText + (root.js.subfolders ? "  ·  " + folderText : "")
            function edit() { box.edit() }
            width: list.width - 14
            height: list.rowHeight
            radius: Press.radius
            color: index === root.at ? Press.accentSoft : over.hovered ? Press.hover : "transparent"
            HoverHandler { id: over }
            MouseArea {
                anchors.fill: parent
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                onPressed: { root.settle(); root.pick(row.index) }
                onClicked: (ev) => { if (ev.button === Qt.RightButton) root.rowMenu(row.index, row, ev.x, ev.y) }
            }
            WorkSheet.Tick {
                objectName: "workSetTick_" + row.index
                x: 6
                y: 5
                width: 28
                height: 28
                enabled: !root.js.busy
                on: row.ticked
                Accessible.name: "Join set " + (row.index + 1)
                onClicked: { root.settle(); root.pick(row.index); root.setTick(row.index, !row.ticked) }
            }
            WorkSheet.Say {                  // the refusals say "Set 2: ..."
                id: number
                x: 38
                width: 48
                height: 38
                verticalAlignment: Text.AlignVCenter
                text: "Set " + (row.index + 1)
                font.weight: Font.DemiBold
            }
            RowLayout {
                anchors { left: number.right; right: parent.right; rightMargin: 10 }
                y: 4
                height: 30
                spacing: 6
                WorkBox {
                    id: box
                    objectName: "workSetName_" + row.index
                    // What he types counts at once; Esc gives back `was`, the name as he found it. The tick
                    // set again to what it is makes the row hold his words too: app.joinSets keeps a
                    // name without telling its rows, and a row scrolled away and back showed the old one.
                    property string was: ""
                    function follow() { if (!activeFocus) was = row.name }
                    function put(name) {
                        root.touched = true
                        root.js.setName(row.index, name)
                        root.js.setTicked(row.index, row.ticked)
                    }
                    Layout.fillWidth: true
                    saved: was
                    about: "" + row.index
                    enabled: !root.js.busy
                    opacity: enabled ? 1 : 0.6
                    placeholderText: "Name of the joined PDF"
                    Accessible.name: "Name of the joined PDF of set " + (row.index + 1)
                    Component.onCompleted: follow()
                    onActiveFocusChanged: { if (activeFocus) root.at = row.index; follow() }
                    onTextEdited: put(text)
                    onDone: { if (text !== row.name) put(text); root.settle() }
                    Connections { target: row; function onNameChanged() { box.follow() } }
                }
                WorkSheet.Say { text: ".pdf" }
                WorkSign { visible: row.status === "saved"; st: "seen" }
                WorkSign { visible: row.status.startsWith("not"); st: "unread" }
                WorkSheet.Say {
                    objectName: "workSetStatus_" + row.index
                    visible: text !== ""
                    text: row.status
                    font.weight: Font.DemiBold
                    color: row.status.startsWith("not") ? Press.unread : Press.ink2
                }
            }
            RowLayout {
                anchors { left: number.right; right: parent.right; rightMargin: 10 }
                y: 37
                height: 20
                spacing: 6
                WorkSheet.Say {
                    id: files
                    Layout.fillWidth: true
                    Layout.minimumWidth: 150
                    text: row.filesNow
                    wrapMode: Text.NoWrap
                    elide: Text.ElideMiddle
                    HoverHandler { id: overFiles }
                    ToolTip.visible: overFiles.hovered
                    ToolTip.delay: 600
                    ToolTip.text: row.filesText + "\n" + row.folderText
                }
                WorkSign { visible: row.note !== ""; st: "check" }
                WorkSheet.Say {
                    id: note
                    visible: row.note !== ""
                    Layout.maximumWidth: 380
                    text: row.note
                    wrapMode: Text.NoWrap
                    elide: Text.ElideMiddle
                    color: Press.check
                    HoverHandler { id: overNote }
                    ToolTip.visible: overNote.hovered && note.truncated
                    ToolTip.delay: 600
                    ToolTip.text: row.note
                }
            }
        }
    }
    WorkSheet.Say {
        objectName: "workSetsProblem"
        Layout.fillWidth: true
        visible: text !== "" && !root.js.busy
        text: root.js.problem
        color: Press.unread
    }

    // ---- how, and where to
    WorkSheet.Tick {
        objectName: "workSetsRepeats"
        Layout.fillWidth: true
        visible: root.count > 0
        enabled: !root.js.busy
        text: "Leave out a page scanned twice where two files meet (the summary lists each one)"
        keys: "R"
        on: root.js.dropRepeats
        onClicked: root.repeats()
    }
    RowLayout {
        Layout.fillWidth: true
        visible: root.count > 0
        spacing: 8
        WorkSheet.Say { text: "Save in" }
        WorkSheet.Say {
            objectName: "workSetsFolder"
            Layout.fillWidth: true
            text: root.js.saveFolderText
            color: Press.ink
        }
        WorkButton {
            objectName: "workSetsBeside"
            visible: root.js.saveFolder !== ""
            enabled: !root.js.busy
            compact: true
            text: "Beside each set"
            keys: "B"
            onClicked: root.beside()
        }
        WorkButton {
            objectName: "workSetsChange"
            enabled: !root.js.busy
            compact: true
            text: "One folder for all…"
            keys: "F"
            onClicked: root.change()
        }
    }

    // ---- while it runs, and what came of it
    ColumnLayout {
        Layout.fillWidth: true
        visible: root.js.working
        spacing: 6
        WorkSheet.Say {
            objectName: "workSetsStage"
            Layout.fillWidth: true
            text: root.js.stage
            wrapMode: Text.NoWrap
            elide: Text.ElideRight
            font.weight: Font.DemiBold
            color: Press.ink
        }
        WorkSheet.Bar { objectName: "workSetsBar"; Layout.fillWidth: true; value: root.js.progress }
    }
    Rectangle {
        Layout.fillWidth: true
        visible: root.done
        implicitHeight: summary.implicitHeight + 16
        radius: Press.radius
        color: Press.sunk
        WorkSheet.Words {
            id: summary
            objectName: "workSetsSummary"
            anchors { fill: parent; margins: 8 }
            most: 110
            text: root.js.summaryText
            color: Press.ink
        }
    }
    Item { Layout.fillHeight: true; Layout.preferredHeight: 0; visible: root.lowest > 0 }

    foot: [
        WorkButton {
            objectName: "workSetsStop"
            visible: root.js.working
            enabled: root.js.canStop
            height: 36
            text: "Stop"
            tip: "The set being joined is not saved; sets already saved stay."
            onClicked: root.js.stop()
        },
        WorkButton {
            objectName: "workSetsCancel"
            visible: !root.js.working && !root.done && !root.none
            height: 36
            text: "Cancel"
            keys: "Esc"
            onClicked: root.close()
        },
        WorkButton {                         // sets still ticked after a run: once more
            objectName: "workSetsAgain"
            visible: root.done && root.js.canJoin
            height: 36
            text: root.joinText
            onClicked: if (root.awake()) root.start()
        }
    ]

    WorkMenu {
        id: menu
        objectName: "workSetsMenu"
        property int row: -1
        property bool on: false
        onPicked: (id) => { if (id === "open") root.js.openSetFolder(row); else root.setTick(row, !on) }
    }
    FolderDialog {
        id: folder
        title: "One folder for all the joined PDFs"
        currentFolder: app.lastAddFolder
        onAccepted: { root.touched = true; root.js.setSaveFolder(selectedFolder) }
    }
}
