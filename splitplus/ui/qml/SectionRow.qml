import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// One row of the plan: thumbnail, title, page range, count, badge. A chapter
// whose parts are known (MCQs, exercises, answers...: title, kind, pages) has
// an arrow that opens them underneath.
ItemDelegate {
    id: root
    required property int index
    required property string title
    required property string subtitle
    required property string rangeText
    required property string countText
    required property string certainty
    required property int thumb
    required property bool included
    required property int subCount
    required property var subsections
    required property string partHeader    // "Part A: ..." above the first chapter of a Part, else ""
    property bool current: false
    property bool open: false

    readonly property int headH: partHeader !== "" ? 30 : 0
    height: headH + 60 + (open ? subBox.implicitHeight + 6 : 0)
    padding: 0
    hoverEnabled: true

    background: Item {
        Rectangle {  // below the Part header, if there is one
            anchors { fill: parent; topMargin: root.headH }
            radius: 8
            color: root.current ? Theme.accentSoft : (root.hovered ? Theme.hover : "transparent")
            Rectangle {  // accent bar on the open chapter (Tax+'s "you are here")
                visible: root.current
                width: 3; height: 26; radius: 2
                color: Theme.accent
                x: 2; y: 17
            }
        }
    }

    contentItem: Item {
        // the Part's name, small and upper-case like the left panel's headings; it is not a chapter
        // (not a row of the list, not a file), and a click on it does nothing
        Item {
            objectName: "partHeader"
            visible: root.partHeader !== ""
            anchors { left: parent.left; right: parent.right; top: parent.top }
            height: root.headH
            MouseArea { anchors.fill: parent }
            Label {
                anchors { left: parent.left; leftMargin: 8; right: parent.right; bottom: parent.bottom; bottomMargin: 4 }
                text: root.partHeader
                elide: Text.ElideRight
                font.pixelSize: 11
                font.letterSpacing: 1.1
                font.capitalization: Font.AllUppercase
                font.weight: Font.DemiBold
                color: Theme.subtext
            }
        }
        RowLayout {
            id: mainRow
            anchors { left: parent.left; right: parent.right; top: parent.top; topMargin: root.headH }
            height: 60
            spacing: 12
            Item { Layout.preferredWidth: 6 }
            Rectangle {
                Layout.preferredWidth: 34
                Layout.preferredHeight: 46
                color: "white"
                border.color: Theme.line
                radius: 3
                opacity: root.included ? 1 : 0.45
                Image {
                    anchors.fill: parent
                    anchors.margins: 1
                    source: "image://pages/" + app.bookKey + "/" + root.thumb
                    sourceSize.height: 110
                    asynchronous: true
                    fillMode: Image.PreserveAspectFit
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 1
                Label {
                    Layout.fillWidth: true
                    text: root.title
                    elide: Text.ElideRight
                    font.pixelSize: 14
                    font.weight: Font.DemiBold
                    font.strikeout: !root.included
                    color: root.included ? Theme.text : Theme.faint
                }
                Label {
                    Layout.fillWidth: true
                    text: root.subtitle
                    elide: Text.ElideRight
                    font.pixelSize: 12
                    color: Theme.subtext
                }
            }
            ToolButton {
                visible: root.subCount > 0
                Layout.preferredWidth: 28
                Layout.preferredHeight: 28
                focusPolicy: Qt.NoFocus
                contentItem: Icon { glyph: root.open ? "" : ""; size: 11; color: Theme.subtext }
                background: Rectangle { radius: 4; color: parent.hovered ? Theme.press : "transparent" }
                ToolTip.visible: hovered
                ToolTip.text: root.open ? "Hide its parts" : "Show its " + root.subCount + " parts"
                onClicked: root.open = !root.open
            }
            ColumnLayout {
                Layout.preferredWidth: 92
                spacing: 1
                Label {
                    text: root.rangeText
                    font.pixelSize: 13
                    color: Theme.text
                }
                Label {
                    text: root.countText
                    font.pixelSize: 12
                    color: Theme.subtext
                }
            }
            Badge {
                // only a doubt is marked: a column of green "sure" pills on every
                // row was noise (his "screen too busy", 8 Dec 2026); the space stays
                objectName: "rowBadge"
                kind: root.certainty
                opacity: root.certainty === "check" ? 1 : 0
                Layout.rightMargin: 10
            }
        }
        Column {
            id: subBox
            visible: root.open
            anchors { left: parent.left; right: parent.right; top: mainRow.bottom; leftMargin: 58; rightMargin: 12 }
            spacing: 2
            Repeater {
                model: root.open ? root.subsections : []
                delegate: RowLayout {
                    required property var modelData
                    width: subBox.width
                    Rectangle { width: 5; height: 5; radius: 3; color: modelData.check ? Theme.check : Theme.faint }
                    Label {
                        Layout.fillWidth: true
                        text: modelData.title
                        elide: Text.ElideRight
                        font.pixelSize: 13
                        color: Theme.text
                    }
                    Label {
                        text: modelData.kind
                        font.pixelSize: 12
                        color: modelData.check ? Theme.check : Theme.faint
                    }
                    Label {
                        Layout.preferredWidth: 78
                        horizontalAlignment: Text.AlignRight
                        text: modelData.rangeText
                        font.pixelSize: 12
                        color: Theme.subtext
                    }
                }
            }
        }
    }
}
