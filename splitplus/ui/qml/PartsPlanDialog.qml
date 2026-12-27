import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The parts plan for the whole book (18 Dec 2026): each kind of part found in the book is
// one row, named ONCE, ticked to be cut into files of its own or not, and ticked to be left out
// of the export (26 Dec 2026), and to have one file where it comes several times in a chapter
// (27 Dec 2026). A kind with two headings in a chapter has a row for each. Done uses it in
// every chapter, one Undo step; Cancel / Esc change nothing (they ask first when a row was
// changed). Chapters that differ are listed under their row. All logic is app.partsPlan's.
Dialog {
    id: root
    objectName: "partsPlanDialog"
    readonly property var t: app.partsPlan

    modal: true
    closePolicy: Popup.NoAutoClose          // Esc asks when a row was changed
    anchors.centerIn: Overlay.overlay
    width: Math.min(1060, (Overlay.overlay ? Overlay.overlay.width : 1100) - 60)
    height: Math.min(640, (Overlay.overlay ? Overlay.overlay.height : 700) - 40)
    padding: 20
    topPadding: 8
    bottomPadding: 6

    function askClose() { root.t.cancel(false) }

    Connections {
        target: root.t
        function onOpenChanged() { if (root.t.isOpen) root.open(); else root.close() }
        function onAskFirst(kind, text) {
            askDialog.kind = kind
            askDialog.text = text
            askDialog.title = kind === "review" ? "Use your changes first?" : "Throw away your changes?"
            askDialog.acceptText = kind === "review" ? "Use them, then Review" : "Throw away"
            askDialog.otherText = kind === "review" ? "Throw away, then Review" : ""
            askDialog.rejectText = kind === "review" ? "Stay here" : "Keep changing"
            askDialog.open()
        }
    }
    Shortcut { sequence: "Escape"; enabled: root.visible && !askDialog.visible; onActivated: root.askClose() }

    topInset: 0; bottomInset: 0; leftInset: 0; rightInset: 0      // the style draws 32 px past each side: off this window
    background: Rectangle { radius: 12; color: Theme.card; border.color: Theme.line }

    header: ColumnLayout {
        spacing: 2
        Label {
            Layout.topMargin: 16
            Layout.leftMargin: 20
            text: "Parts for the whole book"
            font.family: Theme.displayFont
            font.pixelSize: 19
            font.weight: Font.DemiBold
            color: Theme.text
        }
        Label {
            objectName: "partsPlanSummary"
            Layout.leftMargin: 20
            Layout.rightMargin: 20
            Layout.fillWidth: true
            text: root.t.summary + " Untick “Cut” to leave a kind at the end of the part before it (a bookmark only). Tick “One file” where a kind comes several times in a chapter: one file there. Tick “Leave out” to export no file of that kind."
            wrapMode: Text.WordWrap
            font.pixelSize: 13
            color: Theme.subtext
        }
    }

    contentItem: ColumnLayout {
        spacing: 4
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 8
            Layout.rightMargin: 20
            spacing: 10
            Label { Layout.preferredWidth: 220; text: "Name (in file names)"; font.pixelSize: 12; color: Theme.subtext }
            Label { Layout.preferredWidth: 110; text: "Found"; font.pixelSize: 12; color: Theme.subtext }
            Label { Layout.preferredWidth: 60; text: "Cut"; font.pixelSize: 12; color: Theme.subtext }
            Label { Layout.preferredWidth: 60; text: "One file"; font.pixelSize: 12; color: Theme.subtext }
            Label { Layout.preferredWidth: 66; text: "Leave out"; font.pixelSize: 12; color: Theme.subtext }
            Label { Layout.fillWidth: true; text: "Chapters that differ"; font.pixelSize: 12; color: Theme.subtext }
        }
        ListView {
            id: list
            objectName: "partsPlanList"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            cacheBuffer: 0
            spacing: 2
            model: root.t.rows
            ScrollBar.vertical: ScrollBar {}
            delegate: Rectangle {
                id: row
                objectName: "partsPlanRow" + index
                required property int index
                required property string key
                required property string name
                required property string printed
                required property string found
                required property bool cut
                required property int out
                required property string outText
                required property bool canLeave
                required property bool one
                required property bool canOne
                required property string oneText
                required property int differ
                required property string differText
                required property bool changed
                required property bool current
                required property bool canCut
                required property bool useHere
                width: list.width - 14
                height: printed !== "" ? 60 : 44
                radius: 6
                color: row.current ? Theme.accentSoft : "transparent"
                MouseArea {
                    anchors.fill: parent
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onClicked: function(ev) {
                        root.t.select(row.index)
                        if (ev.button === Qt.RightButton) {
                            rowMenu.row = row.index
                            rowMenu.cut = row.cut
                            rowMenu.canCut = row.canCut
                            rowMenu.differ = row.differ
                            rowMenu.changed = row.changed
                            rowMenu.useHere = row.useHere
                            rowMenu.out = row.out
                            rowMenu.canLeave = row.canLeave
                            rowMenu.one = row.one
                            rowMenu.canOne = row.canOne
                            rowMenu.popup(row, ev.x, ev.y)
                        }
                    }
                }
                RowLayout {
                    anchors { fill: parent; leftMargin: 8; rightMargin: 8 }
                    spacing: 10
                    ColumnLayout {
                        Layout.preferredWidth: 220
                        Layout.maximumWidth: 220
                        spacing: 1
                        NameBox {
                            objectName: "partsPlanName" + row.index
                            Layout.fillWidth: true
                            vm: root.t
                            saved: row.name
                            font.weight: row.changed ? Font.DemiBold : Font.Normal
                            onActiveFocusChanged: if (activeFocus) root.t.select(row.index)
                            onSave: function(name) { root.t.setName(row.index, name) }
                            onDone: list.forceActiveFocus()
                        }
                        Label {      // two parts of this kind in one chapter: which heading this row is
                            objectName: "partsPlanPrinted" + row.index
                            visible: row.printed !== ""
                            Layout.fillWidth: true
                            leftPadding: 4
                            text: row.printed
                            elide: Text.ElideRight
                            font.pixelSize: 11
                            color: Theme.subtext
                            ToolTip.visible: printedHover.hovered && truncated
                            ToolTip.text: row.printed
                            HoverHandler { id: printedHover }
                        }
                    }
                    Label {
                        objectName: "partsPlanFound" + row.index
                        Layout.preferredWidth: 110
                        text: row.found + (row.outText !== "" ? "\n" + row.outText : "")
                        font.pixelSize: row.outText !== "" ? 11 : 13
                        color: Theme.subtext
                    }
                    CheckBox {
                        objectName: "partsPlanCut" + row.index
                        Layout.preferredWidth: 60
                        checked: row.cut
                        enabled: row.canCut
                        ToolTip.visible: hovered
                        ToolTip.delay: 500
                        ToolTip.text: row.canCut ? (row.cut ? "Each one is a file of its own" : "Not a file of its own: its pages stay in the file of the part before it, with a bookmark")
                                                 : "This part opens each chapter: it is always the chapter's first part"
                        onToggled: root.t.setCut(row.index, checked)
                    }
                    CheckBox {
                        objectName: "partsPlanOne" + row.index
                        Layout.preferredWidth: 60
                        checked: row.one
                        enabled: row.canOne
                        ToolTip.visible: hovered
                        ToolTip.delay: 500
                        ToolTip.text: row.oneText
                        onToggled: root.t.setOne(row.index, checked)
                    }
                    CheckBox {      // half ticked = left out in some chapters only, and Done leaves it so
                        objectName: "partsPlanOut" + row.index
                        Layout.preferredWidth: 66
                        tristate: true
                        checkState: row.out
                        nextCheckState: function() { return checkState === Qt.Checked ? Qt.Unchecked : Qt.Checked }
                        enabled: row.canLeave
                        ToolTip.visible: hovered
                        ToolTip.delay: 500
                        ToolTip.text: !row.canLeave ? "It has no file of its own, so there is none to leave out"
                                      : checkState === Qt.Checked ? "Left out in every chapter: no files of its own. The chapters' own files still hold its pages"
                                      : checkState === Qt.PartiallyChecked ? "Left out in some chapters. Click to leave it out in every chapter"
                                      : "Tick to leave it out of the export in every chapter"
                        onClicked: root.t.setOut(row.index, checkState === Qt.Checked)     // toggled is not sent with nextCheckState
                    }
                    Label {
                        objectName: "partsPlanDiffer" + row.index
                        Layout.fillWidth: true
                        text: row.differText
                        wrapMode: Text.WordWrap
                        maximumLineCount: 2          // two lines, then "…" and the whole list on hover
                        elide: Text.ElideRight
                        font.pixelSize: 12
                        color: Theme.check
                        ToolTip.visible: differHover.hovered && truncated
                        ToolTip.text: row.differText
                        HoverHandler { id: differHover }
                    }
                    ActionButton {
                        objectName: "partsPlanUseHere" + row.index
                        visible: row.differ > 0
                        text: row.useHere ? "Leave them" : "Make them follow"
                        font.pixelSize: 12
                        implicitHeight: 28
                        ToolTip.visible: hovered
                        ToolTip.delay: 500
                        ToolTip.text: row.useHere ? "Those chapters keep what they have now"
                                                  : "Those chapters get this row's name and Cut too"
                        onClicked: root.t.setUseHere(row.index, !row.useHere)
                    }
                    ActionButton {
                        objectName: "partsPlanReview" + row.index
                        visible: row.differ > 0
                        text: "Review them"
                        font.pixelSize: 12
                        implicitHeight: 28
                        onClicked: root.t.review(row.index)
                    }
                }
            }
        }
        Label {
            visible: list.count === 0
            Layout.fillWidth: true
            text: root.t.summary
            horizontalAlignment: Text.AlignHCenter
            font.pixelSize: 13
            color: Theme.subtext
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 8
            Layout.rightMargin: 8
            spacing: 10
            Label {
                objectName: "partsPlanWholeText"
                Layout.fillWidth: true
                text: root.t.wholeText
                elide: Text.ElideRight
                font.pixelSize: 13
                color: Theme.text
            }
            ActionButton {
                objectName: "partsPlanWhole"
                text: "Chapters kept whole\u2026"
                onClicked: wholePopup.open()
            }
        }
    }

    // one tick a chapter: several at once, used with Done like the rows above
    Popup {
        id: wholePopup
        objectName: "wholePopup"
        parent: root.contentItem
        anchors.centerIn: parent
        width: 560
        height: Math.min(460, root.height - 40)
        modal: true
        padding: 16
        background: Rectangle { radius: 10; color: Theme.card; border.color: Theme.line }
        contentItem: ColumnLayout {
            spacing: 8
            Label {
                Layout.fillWidth: true
                text: "Tick a chapter to keep it as one file with no parts (an appendix, Project Work, past papers). Split+ ticks the ones it knows by name."
                wrapMode: Text.WordWrap
                font.pixelSize: 13
                color: Theme.subtext
            }
            ListView {
                id: wholeList
                objectName: "wholeList"
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                cacheBuffer: 0
                model: root.t.wholeRows
                ScrollBar.vertical: ScrollBar {}
                delegate: Item {
                    id: wholeRow
                    required property int index
                    required property string title
                    required property string rangeText
                    required property bool whole
                    width: wholeList.width - 14
                    height: 34
                    RowLayout {
                        anchors { fill: parent; leftMargin: 4; rightMargin: 8 }
                        CheckBox {
                            objectName: "wholeTick" + wholeRow.index
                            Layout.fillWidth: true
                            text: wholeRow.title
                            checked: wholeRow.whole
                            onToggled: root.t.setWhole(wholeRow.index, checked)
                        }
                        Label { text: wholeRow.rangeText; font.pixelSize: 12; color: Theme.subtext }
                    }
                    TapHandler {
                        acceptedButtons: Qt.RightButton
                        onTapped: { wholeMenu.row = wholeRow.index; wholeMenu.on = wholeRow.whole; wholeMenu.popup() }
                    }
                }
            }
            ActionButton { objectName: "wholeClose"; Layout.alignment: Qt.AlignRight; text: "Back"; onClicked: wholePopup.close() }
        }
        AppMenu {
            id: wholeMenu
            property int row: -1
            property bool on: false
            MenuEntry { text: wholeMenu.on ? "Allow parts in this chapter" : "Keep whole, no parts"; onTriggered: root.t.setWhole(wholeMenu.row, !wholeMenu.on) }
        }
    }

    footer: Item {
        implicitHeight: 62
        RowLayout {
            anchors { fill: parent; leftMargin: 20; rightMargin: 20; bottomMargin: 14; topMargin: 4 }
            spacing: 10
            Label {
                Layout.fillWidth: true
                text: "Review (F9) stays for a chapter that is different. Ctrl+Z puts the whole plan back."
                elide: Text.ElideRight
                font.pixelSize: 13
                color: Theme.subtext
            }
            ActionButton { objectName: "partsPlanCancel"; text: "Cancel"; onClicked: root.askClose() }
            AccentButton {
                objectName: "partsPlanDone"
                text: root.t.dirty ? "Use in every chapter" : "Done"
                onClicked: root.t.done()
            }
        }
    }

    AppMenu {
        id: rowMenu
        objectName: "partsPlanMenu"
        property int row: -1
        property bool cut: true
        property bool canCut: true
        property int differ: 0
        property bool changed: false
        property bool useHere: false
        property int out: 0
        property bool canLeave: false
        property bool one: false
        property bool canOne: false
        MenuEntry { objectName: "partsPlanMenuCut"; text: "Cut into files"; enabled: rowMenu.canCut && !rowMenu.cut; onTriggered: root.t.setCut(rowMenu.row, true) }
        MenuEntry { objectName: "partsPlanMenuNoCut"; text: "Do not cut (stays in the part before, a bookmark only)"; enabled: rowMenu.canCut && rowMenu.cut; onTriggered: root.t.setCut(rowMenu.row, false) }
        MenuEntry { objectName: "partsPlanMenuOne"; text: rowMenu.one ? "A file for each part of this kind" : "One file for this kind in each chapter"; enabled: rowMenu.canOne; onTriggered: root.t.setOne(rowMenu.row, !rowMenu.one) }
        MenuEntry { objectName: "partsPlanMenuOut"; text: rowMenu.out === Qt.Checked ? "Put back in the export in every chapter" : "Leave out of the export in every chapter"; enabled: rowMenu.canLeave; onTriggered: root.t.setOut(rowMenu.row, rowMenu.out !== Qt.Checked) }
        MenuLine {}
        MenuEntry { objectName: "partsPlanMenuUseHere"; text: rowMenu.useHere ? "Leave the chapters that differ as they are" : "Make the chapters that differ follow this row"; enabled: rowMenu.differ > 0; onTriggered: root.t.setUseHere(rowMenu.row, !rowMenu.useHere) }
        MenuEntry { objectName: "partsPlanMenuReview"; text: "Review the chapters that differ"; enabled: rowMenu.differ > 0; onTriggered: root.t.review(rowMenu.row) }
        MenuLine {}
        MenuEntry { objectName: "partsPlanMenuReset"; text: "Put this row back as it was"; enabled: rowMenu.changed; onTriggered: root.t.reset(rowMenu.row) }
    }

    AskDialog {
        id: askDialog
        objectName: "partsPlanAsk"
        property string kind: ""
        onAccepted: { if (kind === "review") root.t.reviewWith(root.t.current, "use"); else root.t.cancel(true) }
        onOther: root.t.reviewWith(root.t.current, "drop")
    }
}
