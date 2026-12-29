import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

// Several PDF files made one: the files in reading order, whether a page is scanned twice where two
// meet, and the two ways on: one book whose chapters are found, or one saved PDF. It opens and closes
// itself (app.joinParts: ready, finished). All rules and refusals are app.joinParts' own.
WorkSheet {
    id: root
    objectName: "workJoin"
    property var jp: app.joinParts
    property bool here: true                 // its screens are the ones in front (the other ones have a box of their own)
    property int at: 0                       // the row the keys act on
    property bool touched: false             // he has set something up: a press beside the box no longer closes it
    readonly property int count: jp.partCount

    heading: "Join PDF files into one"
    text: "In reading order. Your files are not changed."
    most: 720
    closable: !jp.working
    closeBeside: !touched
    steady: jp.busy
    main: jp.working ? "" : "Join and find chapters"
    mainOn: jp.canJoin
    mainTip: "Joins them into one book and finds its chapters, like any book. Its chapter files go beside the first file."
    onMainPressed: jp.joinAndSplit()
    onClosed: jp.close()

    Connections {
        target: root.jp
        function onReady() {
            if (root.visible || !root.here) return
            root.at = 0
            root.touched = false
            root.open()
        }
        function onFinished(ok) { if (ok && root.visible) root.close() }      // failed: it stays, the message says why
        function onChanged() { name.follow() }
    }

    function pick(i) {
        at = Math.max(0, Math.min(count - 1, i))
        list.positionViewAtIndex(at, ListView.Contain)
    }
    function move(i, step) {
        if (jp.busy || i < 0 || i >= count || i + step < 0 || i + step >= count) return
        touched = true
        jp.move(i, step)
        pick(i + step)
    }
    function takeOut(i) {
        if (jp.busy || i < 0 || i >= count) return
        touched = true
        jp.remove(i)
        pick(at > i ? at - 1 : at)
    }
    function rowMenu(i, item, x, y) {
        settle()
        pick(i)
        menu.row = i
        menu.show([{id: "up", text: "Move up", keys: "Alt+Up", on: i > 0 && !jp.busy},
                   {id: "down", text: "Move down", keys: "Alt+Down", on: i < count - 1 && !jp.busy},
                   {id: "", text: ""},
                   {id: "out", text: "Take out of the list (the file is not touched)", keys: "Del", on: !jp.busy}], item, x, y)
    }
    function repeats() { if (tick.visible && tick.enabled) jp.setDropRepeats(!jp.dropRepeats) }
    function change() { if (save.visible && !jp.working) { settle(); folder.open() } }
    function beside() { if (besideFirst.visible && !jp.working) jp.saveBeside() }
    function only() { if (jp.canSave && awake()) { settle(); jp.joinOnly() } }

    keys: function(ev) {
        const k = ev.key, held = ev.modifiers & ~Qt.KeypadModifier
        if (k === Qt.Key_Menu || (k === Qt.Key_F10 && held === Qt.ShiftModifier)) {
            const row = list.itemAtIndex(at)
            if (row) rowMenu(at, row, 60, row.height)
        } else if (held === Qt.AltModifier && (k === Qt.Key_Up || k === Qt.Key_Down)) {
            if (!ev.isAutoRepeat) move(at, k === Qt.Key_Up ? -1 : 1)
        } else if (held === Qt.ControlModifier && (k === Qt.Key_Return || k === Qt.Key_Enter)) {
            if (!ev.isAutoRepeat) only()
        } else if (held !== 0) return false
        else if (k === Qt.Key_Up) pick(at - 1)
        else if (k === Qt.Key_Down) pick(at + 1)
        else if (k === Qt.Key_PageUp) pick(at - 5)
        else if (k === Qt.Key_PageDown) pick(at + 5)
        else if (k === Qt.Key_Home) pick(0)
        else if (k === Qt.Key_End) pick(count - 1)
        else if (ev.isAutoRepeat) return false
        else if (k === Qt.Key_Delete) takeOut(at)
        else if (k === Qt.Key_F2) { if (save.visible && name.enabled) name.edit() }
        else if (k === Qt.Key_R) repeats()
        else if (k === Qt.Key_F) change()
        else if (k === Qt.Key_B) beside()
        else return false
        return true
    }

    // ---- the files
    ListView {
        id: list
        objectName: "workJoinList"
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.preferredHeight: count * 38
        Layout.maximumHeight: count * 38
        Layout.minimumHeight: Math.min(count, 3) * 38
        clip: true
        cacheBuffer: 0
        currentIndex: -1
        boundsBehavior: Flickable.StopAtBounds
        model: root.jp.parts
        ScrollBar.vertical: WorkSheet.Lane {}
        delegate: Rectangle {
            id: row
            objectName: "workJoinRow_" + index
            required property int index
            required property string name
            required property string pagesText
            required property string note
            width: list.width - 14
            height: 38
            radius: Press.radius
            color: index === root.at ? Press.accentSoft : over.hovered ? Press.hover : "transparent"
            HoverHandler { id: over }
            MouseArea {
                anchors.fill: parent
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                onPressed: { root.settle(); root.pick(row.index) }
                onClicked: (ev) => { if (ev.button === Qt.RightButton) root.rowMenu(row.index, row, ev.x, ev.y) }
            }
            RowLayout {
                anchors { fill: parent; leftMargin: 10; rightMargin: 4 }
                spacing: 8
                WorkSheet.Say { text: "File " + (row.index + 1); Layout.preferredWidth: 50; font.weight: Font.DemiBold }
                Text {
                    id: file
                    Layout.fillWidth: true
                    Layout.minimumWidth: 120
                    text: row.name
                    elide: Text.ElideMiddle              // the part number stands at the end of a name
                    font.family: Press.font
                    font.pixelSize: Press.body
                    color: Press.ink
                    HoverHandler { id: overFile }
                    ToolTip.visible: overFile.hovered && file.truncated
                    ToolTip.delay: 600
                    ToolTip.text: row.name
                }
                WorkSign { visible: row.note !== ""; st: "unread" }
                WorkSheet.Say {
                    id: why
                    visible: row.note !== ""
                    Layout.maximumWidth: 260
                    text: row.note
                    wrapMode: Text.NoWrap
                    elide: Text.ElideRight
                    color: Press.unread
                }
                WorkSheet.Say { visible: text !== ""; text: row.pagesText }
                Row {
                    WorkButton {
                        objectName: "workJoinUp_" + row.index
                        look: "quiet"; compact: true; iconName: "up"; tip: "Move up"
                        enabled: row.index > 0 && !root.jp.busy
                        onClicked: root.move(row.index, -1)
                    }
                    WorkButton {
                        objectName: "workJoinDown_" + row.index
                        look: "quiet"; compact: true; iconName: "down"; tip: "Move down"
                        enabled: row.index < root.count - 1 && !root.jp.busy
                        onClicked: root.move(row.index, 1)
                    }
                    WorkButton {
                        objectName: "workJoinOut_" + row.index
                        look: "quiet"; compact: true; iconName: "x"; tip: "Take out of the list (the file is not touched)"
                        enabled: !root.jp.busy
                        onClicked: root.takeOut(row.index)
                    }
                }
            }
        }
    }
    WorkSheet.Words {
        objectName: "workJoinProblem"
        Layout.fillWidth: true
        visible: text !== ""
        text: root.jp.checking ? "" : root.jp.problem
        color: Press.unread
    }

    // ---- where they meet; while they are joined, how far it is
    ColumnLayout {
        Layout.fillWidth: true
        spacing: 6
        WorkSheet.Say {
            objectName: "workJoinTotal"
            Layout.fillWidth: true
            visible: text !== ""
            text: root.jp.working ? root.jp.stage : root.jp.checking ? "Looking at where the files meet…" : root.jp.totalText
            font.weight: Font.DemiBold
            color: Press.ink
        }
        WorkSheet.Bar {
            objectName: "workJoinBar"
            Layout.fillWidth: true
            visible: root.jp.working
            value: root.jp.progress
        }
        WorkSheet.Words {
            objectName: "workJoinSeams"
            Layout.fillWidth: true
            visible: text !== ""
            text: root.jp.busy ? "" : root.jp.seamText
            color: root.jp.hasRepeats ? Press.ink : Press.ink2
        }
        WorkSheet.Tick {
            id: tick
            objectName: "workJoinRepeats"
            Layout.fillWidth: true
            visible: root.jp.hasRepeats && !root.jp.busy
            text: "Leave the repeated page out of the joined PDF"
            keys: "R"
            on: root.jp.dropRepeats
            onClicked: root.repeats()
        }
    }

    // ---- the name and the folder of the one PDF
    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Press.line; visible: save.visible }
    GridLayout {
        id: save
        Layout.fillWidth: true
        visible: root.count >= 2
        columns: 3
        columnSpacing: 8
        rowSpacing: 6
        WorkSheet.Say { text: "Save as"; Layout.preferredWidth: 50 }
        WorkBox {
            id: name
            objectName: "workJoinName"
            // What he types counts at once (a button never takes the keys, so nothing would tell the box to
            // keep it first), and Esc still gives back `was`: the name as it stood when he came here.
            property string was: ""
            function follow() { if (!activeFocus) was = root.jp.saveName }
            Layout.fillWidth: true
            saved: was
            enabled: !root.jp.working
            opacity: enabled ? 1 : 0.6
            placeholderText: "Name of the joined PDF"
            Accessible.name: "Name of the joined PDF"
            Component.onCompleted: follow()
            onActiveFocusChanged: follow()
            onTextEdited: { root.touched = true; root.jp.setSaveName(text) }
            onDone: { if (text !== root.jp.saveName) root.jp.setSaveName(text); root.settle() }
            HoverHandler { id: overName }
            ToolTip.visible: overName.hovered && !activeFocus
            ToolTip.delay: 600
            ToolTip.text: "The joined PDF's name. If a file of that name is there already, a new name is used: nothing is written over."
        }
        WorkSheet.Say { text: ".pdf" }
        Item { visible: problem.visible }
        WorkSheet.Say {
            id: problem
            objectName: "workJoinNameProblem"
            Layout.fillWidth: true
            Layout.columnSpan: 2
            visible: text !== ""
            text: root.jp.nameProblem
            color: Press.unread
        }
        WorkSheet.Say { text: "Save in" }
        WorkSheet.Say {
            objectName: "workJoinFolder"
            Layout.fillWidth: true
            text: root.jp.saveFolderText
            color: Press.ink
        }
        Row {
            spacing: 6
            WorkButton {
                id: besideFirst
                objectName: "workJoinBeside"
                visible: root.jp.saveFolder !== ""
                enabled: !root.jp.working
                compact: true
                text: "Beside the first file"
                keys: "B"
                onClicked: root.beside()
            }
            WorkButton {
                objectName: "workJoinChange"
                enabled: !root.jp.working
                compact: true
                text: "Change…"
                keys: "F"
                onClicked: root.change()
            }
        }
    }
    Item { Layout.fillHeight: true; Layout.preferredHeight: 0; visible: root.lowest > 0 }

    foot: [
        WorkButton {
            objectName: "workJoinStop"
            visible: root.jp.working
            enabled: root.jp.canStop
            height: 36
            text: "Stop"
            onClicked: root.jp.stop()
        },
        WorkButton {
            objectName: "workJoinCancel"
            visible: !root.jp.working
            height: 36
            text: "Cancel"
            keys: "Esc"
            onClicked: root.close()
        },
        WorkButton {
            objectName: "workJoinOnly"
            visible: !root.jp.working
            enabled: root.jp.canSave
            height: 36
            text: "Join only (save one PDF)"
            keys: "Ctrl+Enter"
            tip: "Saves the joined PDF under the name and in the folder above. Nothing is split."
            onClicked: root.only()
        }
    ]

    WorkMenu {
        id: menu
        objectName: "workJoinMenu"
        property int row: -1
        onPicked: (id) => { if (id === "out") root.takeOut(row); else root.move(row, id === "up" ? -1 : 1) }
    }
    FolderDialog {
        id: folder
        title: "Where should the joined PDF be saved?"
        currentFolder: app.lastAddFolder
        onAccepted: { root.touched = true; root.jp.setSaveFolder(selectedFolder) }
    }
}
