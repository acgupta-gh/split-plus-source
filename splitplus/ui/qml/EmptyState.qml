import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A calm "nothing here yet" in the middle of a screen: a picture, one line, one explanation.
ColumnLayout {
    id: root
    property string glyph: ""
    property string title: ""
    property string body: ""
    property color tint: Theme.faint
    default property alias extra: more.data

    spacing: 8
    Rectangle {
        Layout.alignment: Qt.AlignHCenter
        width: 56; height: 56; radius: 28
        color: Theme.sunken
        border.color: Theme.lineSoft
        Icon { anchors.centerIn: parent; glyph: root.glyph; size: 24; color: root.tint }
    }
    Label {
        objectName: "emptyTitle"
        Layout.fillWidth: true
        Layout.topMargin: 4
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        text: root.title
        font.family: Theme.displayFont
        font.pixelSize: 18
        font.weight: Font.DemiBold
        color: Theme.text
    }
    Label {
        visible: root.body !== ""
        Layout.fillWidth: true
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        text: root.body
        font.pixelSize: 14
        color: Theme.subtext
    }
    RowLayout {
        id: more
        Layout.alignment: Qt.AlignHCenter
        Layout.topMargin: 6
        spacing: 10
    }
}
