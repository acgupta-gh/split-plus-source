import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Add a folder: the scan runs on a worker (progress and Stop), then every PDF
// found is listed by class and type, with books already in the list or split
// before marked and left unticked. He ticks what to add.
Dialog {
    id: root
    objectName: "folderScanDialog"
    readonly property var scan: app.folderScan
    readonly property bool scanning: scan.state === "scanning"

    modal: true
    closePolicy: Popup.CloseOnEscape
    anchors.centerIn: Overlay.overlay
    width: Math.min(760, (Overlay.overlay ? Overlay.overlay.width : 900) - 80)
    height: scanning ? 220 : Math.min(620, (Overlay.overlay ? Overlay.overlay.height : 700) - 60)
    padding: 0
    onRejected: { if (scanning) scan.cancel(); scan.close() }

    background: Rectangle { radius: 12; color: Theme.card; border.color: Theme.line }

    header: ColumnLayout {
        spacing: 2
        Label {
            Layout.topMargin: 20
            Layout.leftMargin: 24
            Layout.rightMargin: 24
            Layout.fillWidth: true
            text: root.scanning ? "Looking through the folder…"
                 : root.scan.count === 0 ? "No PDF books in this folder" : "Choose the books to add"
            font.family: Theme.displayFont
            font.pixelSize: 19
            font.weight: Font.DemiBold
            color: Theme.text
        }
        Label {
            Layout.leftMargin: 24
            Layout.rightMargin: 24
            Layout.fillWidth: true
            text: root.scan.folder
            elide: Text.ElideMiddle
            font.pixelSize: 13
            color: Theme.subtext
        }
    }

    contentItem: Item {
        // scanning: progress and Stop
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 24
            visible: root.scanning
            spacing: 10
            ProgressBar {
                objectName: "folderScanProgress"
                Layout.fillWidth: true
                from: 0; to: 1
                value: root.scan.progress
                indeterminate: root.scan.progress <= 0
            }
            Label {
                Layout.fillWidth: true
                text: root.scan.text
                elide: Text.ElideMiddle
                font.pixelSize: 13
                color: Theme.subtext
            }
        }

        // done: a summary and the checklist
        ColumnLayout {
            anchors.fill: parent
            anchors.leftMargin: 16
            anchors.rightMargin: 16
            anchors.topMargin: 10
            visible: !root.scanning
            spacing: 8
            Label {
                Layout.fillWidth: true
                Layout.leftMargin: 8
                text: root.scan.summary
                wrapMode: Text.WordWrap
                font.pixelSize: 13
                color: Theme.subtext
            }
            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: 8
                color: Theme.sunken
                border.color: Theme.lineSoft
                ListView {
                    id: list
                    objectName: "folderScanList"
                    anchors.fill: parent
                    anchors.margins: 6
                    clip: true
                    model: root.scan.model
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar {}
                    section.property: "group"
                    section.delegate: Label {
                        required property string section
                        width: list.width
                        topPadding: 10
                        bottomPadding: 4
                        leftPadding: 10
                        text: section.toUpperCase()
                        font.pixelSize: 11
                        font.letterSpacing: 0.9
                        font.weight: Font.DemiBold
                        color: Theme.faint
                    }
                    delegate: ItemDelegate {
                        id: row
                        required property int index
                        required property string title
                        required property string name
                        required property string detail
                        required property string note
                        required property bool warn
                        required property var model
                        readonly property bool ticked: model.checked
                        readonly property bool usable: model.enabled
                        width: list.width - 8
                        height: 50
                        hoverEnabled: true
                        enabled: row.usable
                        background: Rectangle { radius: 6; color: row.hovered ? Theme.hover : "transparent" }
                        onClicked: root.scan.toggle(row.index)
                        contentItem: RowLayout {
                            spacing: 10
                            CheckBox {
                                checked: row.ticked
                                enabled: row.usable
                                focusPolicy: Qt.NoFocus
                                onToggled: root.scan.toggle(row.index)
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 0
                                Label {
                                    Layout.fillWidth: true
                                    text: row.title
                                    elide: Text.ElideRight
                                    font.pixelSize: 14
                                    font.weight: Font.DemiBold
                                    color: row.usable ? Theme.text : Theme.faint
                                }
                                Label {
                                    Layout.fillWidth: true
                                    text: row.detail
                                    elide: Text.ElideMiddle
                                    font.pixelSize: 12
                                    color: Theme.subtext
                                }
                            }
                            Rectangle {
                                visible: row.note !== ""
                                Layout.rightMargin: 6
                                implicitWidth: noteText.implicitWidth + 16
                                implicitHeight: 22
                                radius: 11
                                color: row.warn ? Theme.checkSoft : Theme.accentSoft
                                Label {
                                    id: noteText
                                    anchors.centerIn: parent
                                    text: row.note
                                    font.pixelSize: 12
                                    font.weight: Font.DemiBold
                                    color: row.warn ? Theme.check : Theme.accent
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    footer: Item {
        implicitHeight: 68
        RowLayout {
            anchors { fill: parent; leftMargin: 24; rightMargin: 24; bottomMargin: 16; topMargin: 12 }
            spacing: 10
            ActionButton {
                visible: !root.scanning && root.scan.count > 1
                flat: true
                text: root.scan.chosenCount > 0 ? "Untick all" : "Tick all"
                onClicked: root.scan.setAll(root.scan.chosenCount === 0)
            }
            Item { Layout.fillWidth: true }
            ActionButton {
                objectName: "folderScanCancel"
                text: root.scanning ? "Stop" : "Cancel"
                onClicked: root.reject()
            }
            AccentButton {
                objectName: "folderScanAdd"
                visible: !root.scanning
                enabled: root.scan.chosenCount > 0
                text: root.scan.chosenCount === 1 ? "Add 1 book" : "Add " + root.scan.chosenCount + " books"
                onClicked: { root.scan.addChosen(); root.close() }
            }
        }
    }
}
