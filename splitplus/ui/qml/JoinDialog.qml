import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Join parts: a book scanned in several files. Lists the parts in order (move
// up / down, take one out), shows the check of each join (a page scanned
// twice where two parts meet, which he can keep or leave out), then either
// joins them and finds the chapters, or only saves the one joined PDF beside
// the parts. His part files are only read. All logic is app.joinParts'.
Dialog {
    id: root
    objectName: "joinDialog"
    readonly property var jp: app.joinParts

    modal: true
    closePolicy: jp.working ? Popup.NoAutoClose : Popup.CloseOnEscape
    anchors.centerIn: Overlay.overlay
    width: Math.min(640, (Overlay.overlay ? Overlay.overlay.width : 800) - 80)
    padding: 24
    topPadding: 10
    onClosed: jp.close()

    Connections {
        target: root.jp
        function onReady() { if (!root.visible) root.open() }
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
            text: "Join parts into one book"
            font.family: Theme.displayFont
            font.pixelSize: 19
            font.weight: Font.DemiBold
            color: Theme.text
        }
        Label {
            Layout.leftMargin: 24
            Layout.rightMargin: 24
            Layout.fillWidth: true
            text: root.jp.joinedName !== "" ? "Joined book: " + root.jp.joinedName + (root.jp.totalText !== "" ? " · " + root.jp.totalText : "")
                                            : ""
            elide: Text.ElideMiddle
            font.pixelSize: 13
            color: Theme.subtext
        }
    }

    contentItem: ColumnLayout {
        spacing: 10
        Label {
            Layout.fillWidth: true
            text: "In reading order. Your part files are not changed."
            font.pixelSize: 13
            color: Theme.subtext
        }
        ListView {
            id: partList
            objectName: "joinPartList"
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(220, Math.max(1, count) * 44)
            clip: true
            cacheBuffer: 0
            model: root.jp.parts
            interactive: contentHeight > height
            ScrollBar.vertical: ScrollBar {}
            delegate: Rectangle {
                required property int index
                required property string name
                required property string pagesText
                required property string note
                width: partList.width - 4
                height: 42
                radius: 6
                color: index % 2 ? "transparent" : Theme.hover
                RowLayout {
                    anchors { fill: parent; leftMargin: 10; rightMargin: 4 }
                    spacing: 8
                    Label {
                        text: "Part " + (index + 1)
                        Layout.preferredWidth: 52
                        font.pixelSize: 13
                        font.weight: Font.DemiBold
                        color: Theme.accent
                    }
                    Label {
                        Layout.fillWidth: true
                        text: name + (note !== "" ? "  — " + note : "")
                        elide: Text.ElideMiddle
                        font.pixelSize: 13
                        color: note !== "" ? Theme.bad : Theme.text
                    }
                    Label { text: pagesText; font.pixelSize: 12; color: Theme.subtext }
                    ToolButton {
                        text: "▲"; enabled: index > 0 && !root.jp.busy
                        ToolTip.visible: hovered; ToolTip.text: "Move up"
                        onClicked: root.jp.move(index, -1)
                    }
                    ToolButton {
                        text: "▼"; enabled: index < partList.count - 1 && !root.jp.busy
                        ToolTip.visible: hovered; ToolTip.text: "Move down"
                        onClicked: root.jp.move(index, 1)
                    }
                    ToolButton {
                        text: "✕"; enabled: !root.jp.busy
                        ToolTip.visible: hovered; ToolTip.text: "Take out of the list (the file is not touched)"
                        onClicked: root.jp.remove(index)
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
            text: "Leave the repeated page out of the joined book"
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
                enabled: root.jp.canJoin
                ToolTip.visible: hovered
                ToolTip.text: "Saves the joined book beside the parts. Nothing is split."
                onClicked: root.jp.joinOnly()
            }
            AccentButton {
                objectName: "joinSplitButton"
                text: "Join and find chapters"
                enabled: root.jp.canJoin
                onClicked: root.jp.joinAndSplit()
            }
        }
    }
}
