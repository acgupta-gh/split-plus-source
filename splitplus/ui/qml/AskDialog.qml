import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A small centred message with up to four plainly-labelled buttons.
// An empty acceptText, rejectText, otherText or secondText hides that button; the
// third and fourth (otherText, secondText) close the dialog and send other() / second(). `body` (optional)
// replaces the text with any item, for the few dialogs that need a field.
Dialog {
    id: root
    property string text: ""
    property string acceptText: "OK"
    property string rejectText: "Cancel"
    property string otherText: ""
    property string secondText: ""
    signal other()
    signal second()
    property bool acceptEnabled: true
    default property alias body: extra.data

    modal: true
    anchors.centerIn: Overlay.overlay
    width: Math.min(520, (Overlay.overlay ? Overlay.overlay.width : 800) - 80)
    padding: 24
    topPadding: 14

    header: Label {
        text: root.title
        font.family: Theme.displayFont
        font.pixelSize: 19
        font.weight: Font.DemiBold
        padding: 24
        bottomPadding: 0
        color: Theme.text
    }
    background: Rectangle { radius: 12; color: Theme.card; border.color: Theme.line }

    contentItem: ColumnLayout {
        spacing: 12
        Label {
            visible: root.text !== ""
            Layout.fillWidth: true
            text: root.text
            wrapMode: Text.WrapAtWordBoundaryOrAnywhere     // a long folder path wraps inside the box
            font.pixelSize: 14
            lineHeight: 1.15
            color: Theme.text
        }
        ColumnLayout {
            id: extra
            Layout.fillWidth: true
            visible: children.length > 0
            spacing: 8
        }
    }

    footer: Item {
        implicitHeight: 68
        RowLayout {
            anchors { fill: parent; leftMargin: 24; rightMargin: 24; bottomMargin: 18; topMargin: 4 }
            spacing: 10
            Item { Layout.fillWidth: true }
            ActionButton {
                objectName: "askSecond"
                visible: root.secondText !== ""
                text: root.secondText
                onClicked: { root.close(); root.second() }
            }
            ActionButton {
                objectName: "askOther"
                visible: root.otherText !== ""
                text: root.otherText
                onClicked: { root.close(); root.other() }
            }
            ActionButton {
                visible: root.rejectText !== ""
                text: root.rejectText
                onClicked: root.reject()
            }
            AccentButton {
                visible: root.acceptText !== ""
                enabled: root.acceptEnabled
                text: root.acceptText
                onClicked: root.accept()
            }
        }
    }
}
