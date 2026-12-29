import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

// Join PDF files into one: a book scanned in several files, or any PDFs to be made
// one. Lists the files in order (move up / down, take one out: buttons and a
// right-click menu), shows the check of each join (a page scanned twice where two
// files meet, which he can keep or leave out), then either joins them and finds the
// chapters, or only saves the one joined PDF under the name and in the folder he
// chooses (2.7). His files are only read; nothing is written over an existing file.
// All logic is app.joinParts'.
Dialog {
    id: root
    objectName: "joinDialog"
    readonly property var jp: app.joinParts
    property bool here: true                 // its screens are the ones in front (the other ones have a box of their own)

    modal: true
    closePolicy: jp.working ? Popup.NoAutoClose : Popup.CloseOnEscape
    anchors.centerIn: Overlay.overlay
    width: Math.min(660, (Overlay.overlay ? Overlay.overlay.width : 800) - 80)
    padding: 24
    topPadding: 10
    onClosed: jp.close()

    Connections {
        target: root.jp
        function onReady() { if (!root.visible && root.here) root.open() }
        // joined (or saved): done; it failed: stay open, the message says why
        function onFinished(ok) { if (ok && root.visible) root.close() }
    }

    background: Rectangle { radius: 12; color: Theme.card; border.color: Theme.line }

    header: ColumnLayout {
        spacing: 2
        Label {
            Layout.topMargin: 20
            Layout.leftMargin: 24
            Layout.rightMargin: 24
            text: "Join PDF files into one"
            font.family: Theme.displayFont
            font.pixelSize: 19
            font.weight: Font.DemiBold
            color: Theme.text
        }
        Label {
            Layout.leftMargin: 24
            Layout.rightMargin: 24
            Layout.fillWidth: true
            text: root.jp.totalText
            visible: text !== ""
            font.pixelSize: 13
            color: Theme.subtext
        }
    }

    contentItem: ColumnLayout {
        spacing: 10
        Label {
            Layout.fillWidth: true
            text: "In reading order. Your files are not changed."
            font.pixelSize: 13
            color: Theme.subtext
        }
        ListView {
            id: partList
            objectName: "joinPartList"
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(176, Math.max(1, count) * 44)
            clip: true
            cacheBuffer: 0
            model: root.jp.parts
            interactive: contentHeight > height
            ScrollBar.vertical: ScrollBar {}
            delegate: Rectangle {
                id: row
                required property int index
                required property string name
                required property string pagesText
                required property string note
                width: partList.width - 4
                height: 42
                radius: 6
                color: index % 2 ? "transparent" : Theme.hover
                MouseArea {     // right-click: what the row's buttons do
                    anchors.fill: parent
                    acceptedButtons: Qt.RightButton
                    onClicked: function(ev) {
                        fileMenu.row = row.index
                        fileMenu.popup(row, ev.x, ev.y)
                    }
                }
                RowLayout {
                    anchors { fill: parent; leftMargin: 10; rightMargin: 4 }
                    spacing: 8
                    Label {
                        text: "File " + (row.index + 1)
                        Layout.preferredWidth: 46
                        font.pixelSize: 13
                        font.weight: Font.DemiBold
                        color: Theme.accent
                    }
                    Label {
                        Layout.fillWidth: true
                        text: row.name + (row.note !== "" ? "  — " + row.note : "")
                        elide: Text.ElideMiddle
                        font.pixelSize: 13
                        color: row.note !== "" ? Theme.bad : Theme.text
                    }
                    Label { text: row.pagesText; font.pixelSize: 12; color: Theme.subtext }
                    ToolButton {
                        text: "▲"; enabled: row.index > 0 && !root.jp.busy
                        ToolTip.visible: hovered; ToolTip.text: "Move up"
                        onClicked: root.jp.move(row.index, -1)
                    }
                    ToolButton {
                        text: "▼"; enabled: row.index < partList.count - 1 && !root.jp.busy
                        ToolTip.visible: hovered; ToolTip.text: "Move down"
                        onClicked: root.jp.move(row.index, 1)
                    }
                    ToolButton {
                        text: "✕"; enabled: !root.jp.busy
                        ToolTip.visible: hovered; ToolTip.text: "Take out of the list (the file is not touched)"
                        onClicked: root.jp.remove(row.index)
                    }
                }
            }
        }
        Label {
            objectName: "joinSeamText"
            Layout.fillWidth: true
            visible: text !== ""
            text: root.jp.seamText
            wrapMode: Text.WordWrap
            font.pixelSize: 13
            color: root.jp.hasRepeats ? Theme.text : Theme.subtext
        }
        CheckBox {
            objectName: "joinDropRepeats"
            visible: root.jp.hasRepeats && !root.jp.checking
            checked: root.jp.dropRepeats
            text: "Leave the repeated page out of the joined PDF"
            onToggled: root.jp.setDropRepeats(checked)
        }
        Label {
            Layout.fillWidth: true
            visible: text !== ""
            text: root.jp.checking ? "" : root.jp.problem
            wrapMode: Text.WordWrap
            font.pixelSize: 13
            color: Theme.bad
        }

        // "Join only" saves one PDF: its name and folder (2.7)
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line; visible: root.jp.partCount >= 2 }
        GridLayout {
            Layout.fillWidth: true
            visible: root.jp.partCount >= 2
            columns: 3
            columnSpacing: 8
            rowSpacing: 6
            Label { text: "Save as"; font.pixelSize: 13; color: Theme.subtext }
            TextBox {
                id: nameField
                objectName: "joinNameField"
                Layout.fillWidth: true
                text: root.jp.saveName
                enabled: !root.jp.busy
                selectByMouse: true
                placeholderText: "Name of the joined PDF"
                onTextEdited: root.jp.setSaveName(text)
                ToolTip.visible: hovered
                ToolTip.text: "The joined PDF's name. If a file of that name is there already, "
                              + "a new name is used: nothing is written over."
            }
            Label { text: ".pdf"; font.pixelSize: 13; color: Theme.subtext }
            Label { text: "Save in"; font.pixelSize: 13; color: Theme.subtext }
            Label {
                objectName: "joinFolderText"
                Layout.fillWidth: true
                text: root.jp.saveFolderText
                elide: Text.ElideMiddle
                font.pixelSize: 13
                color: Theme.text
            }
            RowLayout {
                spacing: 6
                ActionButton {
                    objectName: "joinChangeFolder"
                    text: "Change…"
                    enabled: !root.jp.busy
                    onClicked: saveFolderDialog.open()
                }
                ActionButton {
                    objectName: "joinBesideFirst"
                    text: "Beside the first file"
                    visible: root.jp.saveFolder !== ""
                    enabled: !root.jp.busy
                    onClicked: root.jp.saveBeside()
                }
            }
        }
        Label {
            objectName: "joinNameProblem"
            Layout.fillWidth: true
            visible: text !== ""
            text: root.jp.nameProblem
            wrapMode: Text.WordWrap
            font.pixelSize: 13
            color: Theme.bad
        }

        ProgressBar {
            Layout.fillWidth: true
            visible: root.jp.working
            from: 0; to: 1
            value: root.jp.progress
        }
        Label {
            visible: root.jp.working
            text: root.jp.stage
            font.pixelSize: 13
            color: Theme.subtext
        }
    }

    footer: Item {
        implicitHeight: 68
        RowLayout {
            anchors { fill: parent; leftMargin: 24; rightMargin: 24; bottomMargin: 18; topMargin: 4 }
            spacing: 10
            Item { Layout.fillWidth: true }
            ActionButton {    // while joining it stops the join (2.5 C1)
                objectName: "joinCancelButton"
                text: root.jp.working ? "Stop" : "Cancel"
                enabled: !root.jp.working || root.jp.canStop
                onClicked: root.jp.working ? root.jp.stop() : root.close()
            }
            ActionButton {
                objectName: "joinOnlyButton"
                text: "Join only (save one PDF)"
                enabled: root.jp.canSave
                ToolTip.visible: hovered
                ToolTip.text: "Saves the joined PDF under the name and in the folder above. Nothing is split."
                onClicked: root.jp.joinOnly()
            }
            AccentButton {
                objectName: "joinSplitButton"
                text: "Join and find chapters"
                enabled: root.jp.canJoin
                ToolTip.visible: hovered
                ToolTip.text: "Joins them into one book and finds its chapters, like any book. "
                              + "Its chapter files go beside the first file."
                onClicked: root.jp.joinAndSplit()
            }
        }
    }

    AppMenu {
        id: fileMenu
        objectName: "joinFileMenu"
        property int row: -1
        MenuEntry {
            text: "Move up"
            enabled: fileMenu.row > 0 && !root.jp.busy
            onTriggered: root.jp.move(fileMenu.row, -1)
        }
        MenuEntry {
            text: "Move down"
            enabled: fileMenu.row >= 0 && fileMenu.row < partList.count - 1 && !root.jp.busy
            onTriggered: root.jp.move(fileMenu.row, 1)
        }
        MenuLine {}
        MenuEntry {
            text: "Take out of the list (the file is not touched)"
            enabled: fileMenu.row >= 0 && !root.jp.busy
            onTriggered: root.jp.remove(fileMenu.row)
        }
    }

    FolderDialog {
        id: saveFolderDialog
        title: "Where should the joined PDF be saved?"
        currentFolder: app.lastAddFolder
        onAccepted: root.jp.setSaveFolder(selectedFolder)
    }
}
