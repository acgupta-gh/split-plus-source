import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// "What Split+ checked": one line per page check, what was found and, where pages were left
// alone, why (splitplus/quality/summary.py). Nothing here changes a page.
Flickable {
    id: root
    objectName: "checkedPanel"
    clip: true
    contentHeight: col.implicitHeight
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar {}

    ColumnLayout {
        id: col
        width: root.width - 12
        spacing: 12
        Label {
            text: "What Split+ checked"
            font.family: Theme.displayFont
            font.pixelSize: 18
            font.weight: Font.DemiBold
            color: Theme.text
        }
        Repeater {
            model: app.checkedLines
            delegate: RowLayout {
                id: line
                required property var modelData
                readonly property string tone: modelData.tone
                Layout.fillWidth: true
                spacing: 12
                Icon {
                    Layout.alignment: Qt.AlignTop
                    Layout.topMargin: 2
                    glyph: line.tone === "look" ? "\uE7BA" : line.tone === "left" ? "\uE946" : "\uE73E"
                    size: 15
                    color: line.tone === "look" ? Theme.check : line.tone === "left" ? Theme.accent
                           : line.tone === "done" ? Theme.sure : Theme.faint
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    Label {
                        Layout.fillWidth: true
                        text: line.modelData.title
                        elide: Text.ElideRight
                        font.pixelSize: 14
                        font.weight: Font.DemiBold
                        color: Theme.text
                    }
                    Label {
                        objectName: "checkedText"
                        Layout.fillWidth: true
                        text: line.modelData.text
                        textFormat: Text.PlainText
                        wrapMode: Text.WordWrap
                        font.pixelSize: 13
                        color: Theme.subtext
                    }
                }
            }
        }
    }
}
