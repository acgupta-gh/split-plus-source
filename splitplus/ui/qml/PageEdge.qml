import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// One end of a section (its first or last page): the page number, a big
// picture (a click makes it the page the Pages tab acts on), then
// "Earlier / Later" to move that end by a page.
ColumnLayout {
    id: root
    property string caption: "First page"
    property int page: 1
    property int bookKey: 0
    property string earlierText: "Earlier"
    property string laterText: "Later"
    signal earlier()
    signal later()

    spacing: 8

    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        Label {
            text: root.caption
            font.pixelSize: 13
            color: Theme.subtext
        }
        Label {
            text: "Page " + root.page
            font.family: Theme.displayFont
            font.pixelSize: 18
            font.weight: Font.DemiBold
            color: Theme.text
        }
    }
    Item {
        Layout.fillWidth: true
        Layout.fillHeight: true
        PagePicture {
            anchors.fill: parent
            bookKey: root.bookKey
            page: root.page
        }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        ActionButton {
            Layout.fillWidth: true
            glyph: ""
            text: root.earlierText
            onClicked: root.earlier()
        }
        ActionButton {
            Layout.fillWidth: true
            glyph: ""
            text: root.laterText
            onClicked: root.later()
        }
    }
}
