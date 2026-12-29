import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

// Join sets in a folder (2.7): every set of files named as parts of one another
// (_P1 / _P2, Part 1, Vol 1) is listed, ticked, with the name of its joined PDF
// (changeable). A set whose joined PDF is there already comes unticked and says so.
// One run joins the ticked sets one after another and ends with one summary. Stop
// saves nothing half-made; sets already saved stay. His files are only read and
// nothing is written over an existing file. All logic is app.joinSets'.
Dialog {
    id: root
    objectName: "joinSetsDialog"
    readonly property var js: app.joinSets
    property bool here: true                 // its screens are the ones in front (the other ones have a box of their own)

    modal: true
    closePolicy: js.working ? Popup.NoAutoClose : Popup.CloseOnEscape
    anchors.centerIn: Overlay.overlay
    width: Math.min(760, (Overlay.overlay ? Overlay.overlay.width : 900) - 80)
    height: Math.min(600, (Overlay.overlay ? Overlay.overlay.height : 700) - 50)
    padding: 24
    topPadding: 10
    bottomPadding: 6
    onClosed: js.close()

    Connections {
        target: root.js
        function onReady() { if (!root.visible && root.here) root.open() }
    }

    background: Rectangle { radius: 12; color: Theme.card; border.color: Theme.line }

    header: ColumnLayout {
        spacing: 2
        Label {
            Layout.topMargin: 20
            Layout.leftMargin: 24
            Layout.rightMargin: 24
            text: root.js.looking ? "Looking for sets of files…"
                  : root.js.setCount === 0 ? "Join sets in a folder"
                  : root.js.setCount === 1 ? "1 set of files to join" : root.js.setCount + " sets of files to join"
            font.family: Theme.displayFont
            font.pixelSize: 19
            font.weight: Font.DemiBold
            color: Theme.text
        }
        Label {
            Layout.leftMargin: 24
            Layout.rightMargin: 24
            Layout.fillWidth: true
            text: root.js.folder
            elide: Text.ElideMiddle
            font.pixelSize: 13
            color: Theme.subtext
        }
    }

    contentItem: ColumnLayout {
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            CheckBox {
                objectName: "joinSetsSubfolders"
                text: "Include the folders inside it"
                checked: root.js.subfolders
                enabled: !root.js.working
                onToggled: root.js.setSubfolders(checked)
            }
            Item { Layout.fillWidth: true }
            ActionButton {
                objectName: "joinSetsTickAll"
                text: "Tick all"
                visible: root.js.setCount > 1
                enabled: !root.js.busy && root.js.tickedCount < root.js.setCount
                onClicked: root.js.tickAll(true)
            }
            ActionButton {
                objectName: "joinSetsUntickAll"
                text: "Untick all"
                visible: root.js.setCount > 1
                enabled: !root.js.busy && root.js.tickedCount > 0
                onClicked: root.js.tickAll(false)
            }
        }
        Label {
            Layout.fillWidth: true
            visible: text !== ""
            text: root.js.emptyText
            wrapMode: Text.WordWrap
            font.pixelSize: 13
            color: Theme.subtext
        }
        BusyIndicator { visible: root.js.looking; running: visible; Layout.alignment: Qt.AlignHCenter }

        ListView {
            id: setList
            objectName: "joinSetsList"
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: root.js.setCount > 0 && !root.js.looking
            clip: true
            cacheBuffer: 0
            spacing: 2
            model: root.js.sets
            ScrollBar.vertical: ScrollBar {}
            delegate: Rectangle {
                id: row
                objectName: "joinSetRow" + index
                required property int index
                required property string name
                required property string filesText
                required property string folderText
                required property bool ticked
                required property string note
                required property string status
                width: setList.width - 12
                height: 62
                radius: 6
                color: index % 2 ? "transparent" : Theme.hover
                MouseArea {     // right-click: what the row's controls do (on the name box: the box's own)
                    anchors.fill: parent
                    acceptedButtons: Qt.RightButton
                    onClicked: function(ev) {
                        setMenu.row = row.index
                        setMenu.isTicked = row.ticked
                        setMenu.popup(row, ev.x, ev.y)
                    }
                }
                RowLayout {
                    anchors { fill: parent; leftMargin: 4; rightMargin: 8 }
                    spacing: 6
                    CheckBox {
                        objectName: "joinSetTick" + row.index
                        checked: row.ticked
                        enabled: !root.js.busy
                        onToggled: root.js.setTicked(row.index, checked)
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            TextBox {
                                objectName: "joinSetName" + row.index
                                Layout.fillWidth: true
                                text: row.name
                                enabled: !root.js.busy
                                selectByMouse: true
                                font.pixelSize: 13
                                onTextEdited: root.js.setName(row.index, text)
                            }
                            Label { text: ".pdf"; font.pixelSize: 13; color: Theme.subtext }
                            Label {
                                Layout.preferredWidth: 150
                                text: row.status
                                visible: text !== ""
                                horizontalAlignment: Text.AlignRight
                                font.pixelSize: 12
                                font.weight: Font.DemiBold
                                color: row.status === "saved" ? Theme.sure
                                       : row.status.startsWith("not") ? Theme.bad : Theme.subtext
                            }
                        }
                        Label {
                            Layout.fillWidth: true
                            text: row.note !== "" ? row.note
                                  : row.filesText + (root.js.subfolders ? "  ·  " + row.folderText : "")
                            elide: Text.ElideMiddle
                            font.pixelSize: 12
                            color: row.note !== "" ? Theme.check : Theme.subtext
                            ToolTip.visible: tipArea.containsMouse
                            ToolTip.text: row.filesText + "\n" + row.folderText
                            MouseArea { id: tipArea; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.NoButton }
                        }
                    }
                }
            }
        }

        CheckBox {
            objectName: "joinSetsDropRepeats"
            visible: root.js.setCount > 0
            checked: root.js.dropRepeats
            enabled: !root.js.busy
            text: "Leave out a page scanned twice where two files meet (the summary lists each one)"
            onToggled: root.js.setDropRepeats(checked)
        }
        RowLayout {
            Layout.fillWidth: true
            visible: root.js.setCount > 0
            spacing: 8
            Label { text: "Save in"; font.pixelSize: 13; color: Theme.subtext }
            Label {
                objectName: "joinSetsFolderText"
                Layout.fillWidth: true
                text: root.js.saveFolderText
                elide: Text.ElideMiddle
                font.pixelSize: 13
                color: Theme.text
            }
            ActionButton {
                objectName: "joinSetsChangeFolder"
                text: "One folder for all…"
                enabled: !root.js.busy
                onClicked: setsFolderDialog.open()
            }
            ActionButton {
                objectName: "joinSetsBeside"
                text: "Beside each set"
                visible: root.js.saveFolder !== ""
                enabled: !root.js.busy
                onClicked: root.js.saveBeside()
            }
        }
        Label {
            objectName: "joinSetsProblem"
            Layout.fillWidth: true
            visible: text !== "" && !root.js.busy
            text: root.js.problem
            wrapMode: Text.WordWrap
            font.pixelSize: 13
            color: Theme.bad
        }
        ProgressBar {
            Layout.fillWidth: true
            visible: root.js.working
            from: 0; to: 1
            value: root.js.progress
        }
        Label {
            Layout.fillWidth: true
            visible: root.js.working
            text: root.js.stage
            elide: Text.ElideRight
            font.pixelSize: 13
            color: Theme.subtext
        }
        ScrollView {     // the summary of the last run
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(110, summary.implicitHeight + 4)
            visible: root.js.summaryText !== "" && !root.js.working
            TextArea {
                id: summary
                objectName: "joinSetsSummary"
                readOnly: true
                selectByMouse: true
                wrapMode: Text.WordWrap
                text: root.js.summaryText
                font.pixelSize: 13
                color: Theme.text
                background: Rectangle { radius: 6; color: Theme.hover }
            }
        }
    }

    footer: Item {
        implicitHeight: 64
        RowLayout {
            anchors { fill: parent; leftMargin: 24; rightMargin: 24; bottomMargin: 16; topMargin: 4 }
            spacing: 10
            Item { Layout.fillWidth: true }
            ActionButton {
                objectName: "joinSetsCancel"
                text: root.js.working ? "Stop" : root.js.summaryText !== "" ? "Close" : "Cancel"
                enabled: !root.js.working || root.js.canStop
                ToolTip.visible: hovered && root.js.working
                ToolTip.text: "The set being joined is not saved; sets already saved stay."
                onClicked: root.js.working ? root.js.stop() : root.close()
            }
            AccentButton {
                objectName: "joinSetsJoin"
                text: root.js.tickedCount === 0 ? "Join sets" : root.js.tickedCount === 1 ? "Join 1 set"
                      : "Join " + root.js.tickedCount + " sets"
                enabled: root.js.canJoin
                onClicked: root.js.join()
            }
        }
    }

    AppMenu {
        id: setMenu
        objectName: "joinSetMenu"
        property int row: -1
        property bool isTicked: false
        MenuEntry {
            text: setMenu.isTicked ? "Untick (do not join this set)" : "Tick (join this set)"
            enabled: setMenu.row >= 0 && !root.js.busy
            onTriggered: root.js.setTicked(setMenu.row, !setMenu.isTicked)
        }
        MenuLine {}
        MenuEntry {
            text: "Open its folder"
            enabled: setMenu.row >= 0
            onTriggered: root.js.openSetFolder(setMenu.row)
        }
    }

    FolderDialog {
        id: setsFolderDialog
        title: "One folder for all the joined PDFs"
        currentFolder: app.lastAddFolder
        onAccepted: root.js.setSaveFolder(selectedFolder)
    }
}
