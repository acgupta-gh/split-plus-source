import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// "By chapter": the same chapter from several split books. Tick books on the
// left, match their chapters by title, confirm once per subject (remembered),
// then copy them into chapter folders or join each into one PDF.
// Every decision is in app.byChapter; this file only lays it out.
Item {
    id: root
    objectName: "chaptersView"
    readonly property var vm: app.byChapter
    readonly property bool busy: vm.busyNow
    // "Match chapters" needs a subject: say so instead of doing nothing (audit 2.9, T2)
    readonly property bool subjectTyped: subjectField.text.trim() !== ""
    readonly property bool needSubject: vm.chosenCount > 0 && !subjectTyped
    // "" = whole chapters; "MCQs" = only that kind of part is copied and joined
    readonly property string kind: vm.gatherKind
    // a window of 1100: the buttons under the list drop their pictures, or the last one is cut off
    readonly property bool tight: width < 920
    signal chooseRoot()
    signal addSplitFolder()

    // pill: green sure / amber check / blue saved
    component Pill: Rectangle {
        property string kind: "check"
        property alias text: pillText.text
        implicitWidth: pillText.implicitWidth + 16
        implicitHeight: 22
        radius: 11
        color: kind === "sure" ? Theme.sureSoft : kind === "saved" ? Theme.accentSoft : Theme.checkSoft
        Label {
            id: pillText
            anchors.centerIn: parent
            font.pixelSize: 12
            font.weight: Font.DemiBold
            color: parent.kind === "sure" ? Theme.sure : parent.kind === "saved" ? Theme.accent : Theme.check
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 10

        ViewHeader {
            Layout.fillWidth: true
            title: "By chapter"
            subtitle: "One chapter from several books: chapter folders, or one PDF per chapter"
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 12

            // ---- the split books ----------------------------------------------------
            Panel {
                Layout.preferredWidth: Math.min(340, Math.max(260, root.width * 0.3))
                Layout.fillHeight: true
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 10
                    spacing: 6
                    RowLayout {
                        Layout.fillWidth: true
                        Label {
                            Layout.fillWidth: true
                            text: "Split books" + (root.vm.chosenCount > 0 ? "  ·  " + root.vm.chosenCount + " ticked" : "")
                            font.pixelSize: 14
                            font.weight: Font.DemiBold
                            color: Theme.text
                        }
                        ActionButton {
                            objectName: "chaptersAddFolder"
                            flat: true
                            glyph: ""
                            text: "Folder…"
                            enabled: !root.busy
                            ToolTip.visible: hovered
                            ToolTip.text: "Add a split book folder that is not in History"
                            onClicked: root.addSplitFolder()
                        }
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: root.vm.bookCount === 0 && !root.busy
                        text: "Books you split are listed here. Split a few books of one class first, then tick them."
                        wrapMode: Text.WordWrap
                        font.pixelSize: 13
                        color: Theme.subtext
                    }
                    ListView {
                        id: bookList
                        objectName: "chaptersBookList"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        spacing: 1
                        model: root.vm.books
                        cacheBuffer: 0
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: ScrollBar {}
                        delegate: ItemDelegate {
                            id: brow
                            required property int index
                            required property string title
                            required property string group
                            required property string detail
                            required property string note
                            required property bool warn
                            required property var model
                            readonly property bool ticked: model.checked
                            readonly property bool usable: model.enabled
                            width: bookList.width - 8
                            height: brow.note !== "" ? 64 : 48
                            hoverEnabled: true
                            enabled: brow.usable && !root.busy
                            background: Rectangle { radius: 6; color: brow.hovered ? Theme.hover : "transparent" }
                            onClicked: root.vm.toggleBook(brow.index)
                            contentItem: RowLayout {
                                spacing: 8
                                CheckBox {
                                    checked: brow.ticked
                                    enabled: brow.usable && !root.busy
                                    focusPolicy: Qt.NoFocus
                                    onToggled: root.vm.toggleBook(brow.index)
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 0
                                    Label {
                                        Layout.fillWidth: true
                                        text: brow.title
                                        elide: Text.ElideRight
                                        font.pixelSize: 13
                                        font.weight: Font.DemiBold
                                        color: brow.usable ? Theme.text : Theme.faint
                                    }
                                    Label {
                                        Layout.fillWidth: true
                                        text: (brow.group !== "" ? brow.group + "  ·  " : "") + brow.detail
                                        elide: Text.ElideRight
                                        font.pixelSize: 12
                                        color: Theme.subtext
                                    }
                                    Label {
                                        Layout.fillWidth: true
                                        visible: brow.note !== ""
                                        text: brow.note
                                        elide: Text.ElideRight
                                        font.pixelSize: 12
                                        color: brow.warn ? Theme.check : Theme.subtext
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // ---- the chapters ---------------------------------------------------------
            Panel {
                Layout.fillWidth: true
                Layout.fillHeight: true
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 10
                    spacing: 8

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Label { text: "Subject"; font.pixelSize: 13; color: Theme.subtext }
                        TextBox {
                            id: subjectField
                            objectName: "chaptersSubject"
                            Layout.preferredWidth: 150
                            text: root.vm.subject
                            enabled: !root.busy
                            selectByMouse: true
                            placeholderText: "e.g. 11A"
                            onEditingFinished: root.vm.setSubject(text)
                        }
                        AccentButton {
                            objectName: "chaptersMatch"
                            glyph: ""
                            text: root.vm.groupCount > 0 ? "Match again" : "Match chapters"
                            enabled: !root.busy && root.vm.chosenCount > 0 && root.subjectTyped
                            onClicked: { root.vm.setSubject(subjectField.text); root.vm.match() }
                        }
                        Label {
                            Layout.fillWidth: true
                            objectName: "chaptersHint"
                            text: root.needSubject ? "Type a subject first (for example 11A): chapters are matched within one subject."
                                  : root.vm.subjectNote !== "" ? root.vm.subjectNote
                                  : root.vm.stale ? "The books or subject changed: press Match again."
                                  : root.vm.status
                            elide: Text.ElideRight
                            font.pixelSize: 13
                            color: root.needSubject || root.vm.subjectNote !== "" || root.vm.stale ? Theme.check : Theme.subtext
                            ToolTip.visible: statusHover.hovered && truncated
                            ToolTip.text: text
                            HoverHandler { id: statusHover }
                        }
                    }

                    // progress while reading, matching, copying or joining
                    RowLayout {
                        Layout.fillWidth: true
                        visible: root.busy
                        spacing: 10
                        ProgressBar {
                            objectName: "chaptersProgress"
                            Layout.fillWidth: true
                            from: 0; to: 1
                            value: root.vm.progress
                            indeterminate: root.vm.progress <= 0
                        }
                        Label {
                            Layout.maximumWidth: 360
                            text: root.vm.text
                            elide: Text.ElideMiddle
                            font.pixelSize: 13
                            color: Theme.subtext
                        }
                        ActionButton {
                            objectName: "chaptersCancel"
                            visible: root.vm.job === "copying" || root.vm.job === "joining"
                            text: "Stop"
                            onClicked: root.vm.cancel()
                        }
                    }

                    Item {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        visible: root.vm.groupCount === 0
                        EmptyState {
                            anchors.centerIn: parent
                            width: Math.min(parent.width - 48, 460)
                            glyph: ""
                            title: "No chapters matched yet"
                            body: "Tick split books of one class on the left and press Match chapters. "
                                  + "Matches that are clearly the same chapter come ticked; you check the rest once, "
                                  + "and Split+ remembers them for that subject."
                        }
                    }

                    ListView {
                        id: groupList
                        objectName: "chaptersGroupList"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        visible: root.vm.groupCount > 0
                        clip: true
                        spacing: 4
                        model: root.vm.groups
                        cacheBuffer: 0
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: ScrollBar {}
                        delegate: Rectangle {
                            id: grow
                            required property int index
                            required property string name
                            required property int place
                            required property string kind
                            required property string stateText
                            required property var members
                            required property var model
                            required property bool canJoin
                            required property int bookCount
                            required property string kindText
                            required property int kindCount
                            readonly property bool ticked: model.checked
                            width: groupList.width - 10
                            height: gcol.implicitHeight + 14
                            radius: 8
                            color: Theme.card
                            border.color: grow.ticked ? Theme.accent : Theme.lineSoft
                            ColumnLayout {
                                id: gcol
                                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 7 }
                                spacing: 2
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 8
                                    CheckBox {
                                        objectName: "chaptersGroupTick"
                                        checked: grow.ticked
                                        enabled: !root.busy
                                        focusPolicy: Qt.NoFocus
                                        ToolTip.visible: hovered
                                        ToolTip.text: "Tick to save this match"
                                        onToggled: root.vm.toggleGroup(grow.index)
                                    }
                                    Label {
                                        visible: grow.place > 0
                                        text: (grow.place < 10 ? "0" : "") + grow.place
                                        font.family: Theme.monoFont
                                        font.pixelSize: 13
                                        color: Theme.faint
                                    }
                                    TextBox {
                                        id: nameField
                                        Layout.fillWidth: true
                                        text: grow.name
                                        enabled: !root.busy
                                        selectByMouse: true
                                        font.pixelSize: 14
                                        font.weight: Font.DemiBold
                                        ToolTip.visible: hovered && !activeFocus
                                        ToolTip.text: "The chapter's name: its folder and file are named after it"
                                        onEditingFinished: root.vm.renameGroup(grow.index, text)
                                    }
                                    Pill { kind: grow.kind; text: grow.stateText }
                                    ActionButton {
                                        objectName: "chaptersJoinOne"
                                        flat: true
                                        glyph: ""
                                        text: "One PDF"
                                        visible: grow.canJoin
                                        enabled: !root.busy
                                        ToolTip.visible: hovered
                                        ToolTip.text: root.kind === ""
                                                      ? "Join this chapter from all " + grow.bookCount
                                                        + " books into one PDF (each book a bookmark)"
                                                      : "Join only the " + root.kind + " of this chapter into one PDF "
                                                        + "(each book a bookmark)"
                                        onClicked: root.vm.joinOne(grow.index)
                                    }
                                }
                                Label {
                                    objectName: "chaptersKindText"
                                    Layout.fillWidth: true
                                    Layout.leftMargin: 38
                                    visible: grow.kindText !== ""
                                    text: grow.kindText
                                    elide: Text.ElideRight
                                    font.pixelSize: 13
                                    font.weight: Font.DemiBold
                                    color: grow.kindCount < grow.bookCount ? Theme.check : Theme.sure
                                }
                                Repeater {
                                    model: grow.members
                                    delegate: RowLayout {
                                        id: mrow
                                        required property var modelData
                                        required property int index
                                        Layout.fillWidth: true
                                        Layout.leftMargin: 30
                                        spacing: 6
                                        CheckBox {
                                            checked: mrow.modelData.on
                                            enabled: !root.busy
                                            focusPolicy: Qt.NoFocus
                                            scale: 0.85
                                            ToolTip.visible: hovered
                                            ToolTip.text: "Untick: this book's chapter is not this chapter"
                                            onToggled: root.vm.toggleMember(grow.index, mrow.index)
                                        }
                                        Label {
                                            Layout.fillWidth: true
                                            text: mrow.modelData.label
                                            elide: Text.ElideRight
                                            font.pixelSize: 13
                                            font.strikeout: !mrow.modelData.on
                                            color: mrow.modelData.on ? Theme.text : Theme.faint
                                            ToolTip.visible: memberHover.hovered
                                            ToolTip.text: mrow.modelData.full
                                            HoverHandler { id: memberHover }
                                        }
                                        Label {
                                            text: mrow.modelData.gap !== "" && mrow.modelData.on ? mrow.modelData.gap
                                                                                                 : mrow.modelData.reason
                                            elide: Text.ElideRight
                                            Layout.maximumWidth: 220
                                            font.pixelSize: 12
                                            color: mrow.modelData.gap !== "" && mrow.modelData.on ? Theme.check : Theme.subtext
                                        }
                                        ActionButton {
                                            flat: true
                                            text: "Move…"
                                            enabled: !root.busy
                                            ToolTip.visible: hovered
                                            ToolTip.text: "Put this book's chapter under another chapter"
                                            onClicked: { moveMenu.gi = grow.index; moveMenu.mj = mrow.index; moveMenu.popup() }
                                        }
                                    }
                                }
                            }
                            // right-click a chapter or one book's line under it (2.5 C7); left clicks pass
                            MouseArea {
                                objectName: "chaptersRowRight"
                                anchors.fill: parent
                                acceptedButtons: Qt.RightButton
                                onClicked: function(ev) {
                                    const p = mapToItem(gcol, ev.x, ev.y)
                                    const c = gcol.childAt(p.x, p.y)
                                    rowMenu.gi = grow.index
                                    rowMenu.mj = (c && c.modelData !== undefined) ? c.index : -1
                                    rowMenu.on = rowMenu.mj >= 0 ? !!c.modelData.on : grow.ticked
                                    rowMenu.canJoin = grow.canJoin
                                    rowMenu.nameBox = nameField
                                    rowMenu.popup(grow, ev.x, ev.y)
                                }
                            }
                        }
                    }

                    // ---- actions --------------------------------------------------------------
                    Rectangle { Layout.fillWidth: true; height: 1; color: Theme.lineSoft; visible: root.vm.groupCount > 0 }
                    RowLayout {
                        Layout.fillWidth: true
                        visible: root.vm.groupCount > 0
                        spacing: root.tight ? 5 : 8
                        ActionButton {
                            flat: true
                            text: root.vm.tickedCount > 0 ? "Untick all" : "Tick all"
                            enabled: !root.busy
                            onClicked: root.vm.tickAll(root.vm.tickedCount === 0)
                        }
                        AccentButton {
                            objectName: "chaptersSave"
                            glyph: ""
                            text: "Save ticked (" + root.vm.tickedCount + ")"
                            enabled: !root.busy && root.vm.tickedCount > 0 && !root.vm.stale
                            onClicked: root.vm.saveTicked()
                        }
                        Item { Layout.fillWidth: true }
                        ActionButton {
                            objectName: "chaptersCopy"
                            glyph: root.tight ? "" : ""
                            text: "Copy to chapter folders"
                            enabled: !root.busy && root.vm.savedCount > 0 && !root.vm.stale
                            ToolTip.visible: hovered
                            ToolTip.text: root.kind === ""
                                          ? "Copies each saved chapter into <folder>\\<subject>\\<chapter>\\. "
                                            + "Nothing there is replaced."
                                          : "Copies only the " + root.kind + " files of each saved chapter into "
                                            + "<folder>\\<subject>\\<chapter>\\" + root.kind + "\\."
                            onClicked: root.vm.copyFolders()
                        }
                        ActionButton {
                            objectName: "chaptersJoinAll"
                            glyph: root.tight ? "" : ""
                            text: "One PDF per chapter"
                            enabled: !root.busy && root.vm.savedCount > 0 && !root.vm.stale
                            onClicked: root.vm.joinAll()
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        visible: root.vm.groupCount > 0
                        spacing: 6
                        Label { text: "What to gather"; font.pixelSize: 13; color: Theme.subtext }
                        ComboBox {
                            id: gatherBox
                            objectName: "chaptersGather"
                            Layout.preferredWidth: 160
                            implicitHeight: 30
                            font.pixelSize: 13
                            enabled: !root.busy
                            model: root.vm.gatherChoices
                            background: Rectangle {
                                radius: 6
                                color: gatherBox.hovered && gatherBox.enabled ? Theme.hover : Theme.field
                                border.color: gatherBox.activeFocus || gatherBox.popup.visible ? Theme.accent : Theme.fieldEdge
                            }
                            popup.width: Math.max(width, 230)
                            ToolTip.visible: hovered && !popup.visible
                            ToolTip.delay: 500
                            ToolTip.text: "Whole chapters, or one kind of part: only the kinds the ticked books "
                                          + "were exported with (Export chapters + parts) are listed"
                            onActivated: function(i) { root.vm.setGather(i) }
                            Component.onCompleted: currentIndex = root.vm.gatherIndex
                            Connections {
                                target: root.vm
                                // after the list itself has changed, which moves the box to its first line
                                function onGatherChanged() { Qt.callLater(function() { gatherBox.currentIndex = root.vm.gatherIndex }) }
                            }
                        }
                        Label {
                            Layout.fillWidth: true
                            Layout.leftMargin: 8
                            text: root.vm.root !== "" ? "Chapter folders go to: " + root.vm.root
                                                      : "You choose where chapter folders go the first time."
                            elide: Text.ElideMiddle
                            font.pixelSize: 12
                            color: Theme.subtext
                        }
                        ActionButton {
                            objectName: "chaptersChangeRoot"
                            flat: true
                            text: root.vm.root !== "" ? "Change…" : "Choose…"
                            enabled: !root.busy
                            onClicked: root.chooseRoot()
                        }
                    }
                }
            }
        }
    }

    AppMenu {
        id: rowMenu
        objectName: "chaptersRowMenu"
        property int gi: -1
        property int mj: -1          // a book's line under the chapter; -1 = the chapter itself
        property bool on: false
        property bool canJoin: false
        property var nameBox: null
        MenuEntry {
            objectName: "chaptersMenuRename"
            text: "Rename this chapter"
            enabled: !root.busy
            onTriggered: if (rowMenu.nameBox) { rowMenu.nameBox.forceActiveFocus(); rowMenu.nameBox.selectAll() }
        }
        MenuEntry {
            objectName: "chaptersMenuTick"
            visible: rowMenu.mj < 0
            height: visible ? implicitHeight : 0
            text: rowMenu.on ? "Untick: do not save this match" : "Tick: save this match"
            enabled: !root.busy
            onTriggered: root.vm.toggleGroup(rowMenu.gi)
        }
        MenuEntry {
            objectName: "chaptersMenuOnePdf"
            visible: rowMenu.mj < 0 && rowMenu.canJoin
            height: visible ? implicitHeight : 0
            text: root.kind === "" ? "One PDF of this chapter" : "One PDF of this chapter's " + root.kind
            enabled: !root.busy
            onTriggered: root.vm.joinOne(rowMenu.gi)
        }
        MenuEntry {
            objectName: "chaptersMenuMember"
            visible: rowMenu.mj >= 0
            height: visible ? implicitHeight : 0
            text: rowMenu.on ? "Untick: not this chapter" : "Tick: this chapter after all"
            enabled: !root.busy
            onTriggered: root.vm.toggleMember(rowMenu.gi, rowMenu.mj)
        }
        MenuEntry {
            objectName: "chaptersMenuMove"
            visible: rowMenu.mj >= 0
            height: visible ? implicitHeight : 0
            text: "Move to another chapter…"
            enabled: !root.busy
            onTriggered: { moveMenu.gi = rowMenu.gi; moveMenu.mj = rowMenu.mj; moveMenu.popup() }
        }
    }
    AppMenu {
        id: moveMenu
        property int gi: -1
        property int mj: -1
        MenuEntry {
            text: "A chapter of its own"
            onTriggered: root.vm.moveMember(moveMenu.gi, moveMenu.mj, -1)
        }
        MenuLine {}
        Instantiator {
            model: root.vm.groups
            delegate: MenuEntry {
                required property int index
                required property string name
                text: name
                enabled: index !== moveMenu.gi
                onTriggered: root.vm.moveMember(moveMenu.gi, moveMenu.mj, index)
            }
            onObjectAdded: function(i, obj) { moveMenu.insertItem(i + 2, obj) }
            onObjectRemoved: function(i, obj) { moveMenu.removeItem(obj) }
        }
    }
}
