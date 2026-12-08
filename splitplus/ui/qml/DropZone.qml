import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The start screen: one big, friendly place to drop books (or click to pick them).
Rectangle {
    id: root
    signal clicked()
    signal folderClicked()
    // The newest splits, under the buttons ("Open book" adds it back; the list then shows it).
    readonly property bool recentShown: app.history.recent.count > 0
    radius: 12
    color: mouse.containsMouse ? Theme.accentSoft : Theme.card
    border.color: mouse.containsMouse ? Theme.accent : Theme.fieldEdge
    border.width: 2

    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: root.clicked()
    }

    ColumnLayout {
        anchors.centerIn: parent
        width: Math.min(parent.width - 64, 580)
        spacing: 12

        Rectangle {
            Layout.alignment: Qt.AlignHCenter
            visible: !(root.recentShown && root.height < 600)   // room for the recent list on his screen
            width: 84; height: 84; radius: 20
            color: Theme.accentSoft
            Icon { anchors.centerIn: parent; glyph: ""; size: 40; color: Theme.accent }
        }
        Label {
            Layout.alignment: Qt.AlignHCenter
            Layout.fillWidth: true
            Layout.topMargin: 6
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            text: "Drop PDF books here"
            font.family: Theme.displayFont
            font.pixelSize: 26
            font.weight: Font.DemiBold
            color: Theme.text
        }
        Label {
            Layout.alignment: Qt.AlignHCenter
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            text: "Textbooks become one PDF per chapter; sample-paper books one per paper and marking scheme. Scanned books work too."
            font.pixelSize: 15
            color: Theme.subtext
        }
        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 8
            spacing: 10
            AccentButton {
                objectName: "dropAddBooks"
                glyph: ""
                text: "Add books"
                implicitHeight: 38
                onClicked: root.clicked()
            }
            ActionButton {
                objectName: "dropAddFolder"
                glyph: ""
                text: "Add a whole folder"
                implicitHeight: 38
                onClicked: root.folderClicked()
            }
        }
        Label {
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 4
            text: "Ctrl+O adds books, Ctrl+Shift+O a folder. Books you have split before are recognised."
            font.pixelSize: 13
            color: Theme.faint
        }

        // ---- the newest splits (hidden while the history is empty)
        Item {
            objectName: "recentSplits"
            visible: root.recentShown
            Layout.fillWidth: true
            Layout.topMargin: 10
            implicitHeight: recentColumn.implicitHeight
            MouseArea { anchors.fill: parent; cursorShape: Qt.ArrowCursor }   // a click here is not "Add books"
            ColumnLayout {
                id: recentColumn
                anchors.left: parent.left
                anchors.right: parent.right
                spacing: 0
                Label {
                    Layout.bottomMargin: 4
                    text: "Recent splits"
                    font.pixelSize: 13
                    font.weight: Font.DemiBold
                    color: Theme.subtext
                }
                Repeater {
                    objectName: "recentList"
                    model: app.history.recent
                    delegate: Rectangle {
                        id: rrow
                        required property int index      // the split's place in the history
                        required property string title
                        required property string dateText
                        required property string filesText
                        required property bool exists
                        Layout.fillWidth: true
                        implicitHeight: 32
                        radius: 6
                        color: rhover.hovered ? Theme.hover : "transparent"
                        HoverHandler { id: rhover }
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 6
                            spacing: 8
                            Icon { glyph: ""; size: 12; color: Theme.sure }
                            Label {
                                Layout.fillWidth: true
                                text: rrow.title
                                elide: Text.ElideRight
                                font.pixelSize: 13
                                color: Theme.text
                            }
                            Label {
                                text: rrow.dateText + "  ·  " + rrow.filesText
                                font.pixelSize: 12
                                color: Theme.faint
                            }
                            ActionButton {
                                flat: true
                                implicitHeight: 28
                                text: rrow.exists ? "Open folder" : "Folder gone"
                                enabled: rrow.exists
                                onClicked: app.history.openFolder(rrow.index)
                            }
                            ActionButton {
                                flat: true
                                implicitHeight: 28
                                text: "Open book"
                                onClicked: app.history.openBook(rrow.index)
                            }
                        }
                    }
                }
            }
        }
    }
}
