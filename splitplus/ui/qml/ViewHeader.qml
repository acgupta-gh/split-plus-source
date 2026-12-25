import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The top of each screen: its name large, one line under it, and room on the right.
RowLayout {
    id: root
    property string title: ""
    property string subtitle: ""
    property int subtitleLines: 1        // 2: a line too long for the room left goes on below instead of being cut
    property string note: ""             // a small amber note beside the title (e.g. the stand-in finder)
    default property alias extra: right.data

    spacing: 12
    ColumnLayout {
        Layout.fillWidth: true
        spacing: 0
        RowLayout {
            spacing: 10
            Label {
                objectName: "viewTitle"
                text: root.title
                font.family: Theme.displayFont
                font.pixelSize: 22
                font.weight: Font.DemiBold
                color: Theme.text
                elide: Text.ElideRight
                Layout.fillWidth: true            // shrinks (and elides) only when short of room
                Layout.maximumWidth: implicitWidth
            }
            Label {
                visible: root.note !== ""
                text: root.note
                font.pixelSize: 12
                color: Theme.check
            }
        }
        Label {
            objectName: "viewSubtitle"
            visible: root.subtitle !== ""
            wrapMode: root.subtitleLines > 1 ? Text.WordWrap : Text.NoWrap
            maximumLineCount: root.subtitleLines
            Layout.fillWidth: true
            text: root.subtitle
            elide: Text.ElideRight
            font.pixelSize: 13
            color: Theme.subtext
        }
    }
    RowLayout {
        id: right
        spacing: 8
    }
}
