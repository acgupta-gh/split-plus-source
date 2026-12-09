import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// One end of a section (its first or last page): "Starts on page [141]" with
// the number typed straight in (Enter moves that end there), a big picture
// (a click makes it the page the Pages tab acts on), then a page earlier /
// later. The neighbour's edge moves with it; the backend says what changed.
ColumnLayout {
    id: root
    property string caption: "Starts on page"
    property int page: 1
    property int bookKey: 0
    property string earlierText: "1 page earlier"
    property string laterText: "1 page later"
    property string fieldName: ""
    signal earlier()
    signal later()
    signal moveTo(int page)

    spacing: 8

    onPageChanged: field.text = String(root.page)

    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        Label {
            text: root.caption
            font.pixelSize: 13
            color: Theme.subtext
        }
        TextField {
            id: field
            objectName: root.fieldName
            Layout.preferredWidth: 64
            text: String(root.page)
            horizontalAlignment: TextInput.AlignHCenter
            font.family: Theme.displayFont
            font.pixelSize: 18
            font.weight: Font.DemiBold
            color: Theme.text
            selectByMouse: true
            inputMethodHints: Qt.ImhDigitsOnly
            validator: IntValidator { bottom: 1; top: 99999 }
            topPadding: 2; bottomPadding: 2; leftPadding: 4; rightPadding: 4
            background: Rectangle {
                radius: 4
                color: field.activeFocus ? Theme.field : (field.hovered ? Theme.hover : "transparent")
                border.color: field.activeFocus ? Theme.accent : Theme.line
            }
            ToolTip.visible: hovered && !activeFocus
            ToolTip.delay: 500
            ToolTip.text: "Type a page number and press Enter to move it there"
            onAccepted: {
                var n = parseInt(text)
                if (!isNaN(n) && n !== root.page)
                    root.moveTo(n)
                text = String(root.page)      // refused: the old number comes back
                focus = false
            }
            Keys.onEscapePressed: { text = String(root.page); focus = false }
            onActiveFocusChanged: if (!activeFocus) text = String(root.page)
        }
    }
    Item {
        Layout.fillWidth: true
        Layout.fillHeight: true
        PagePicture {
            objectName: root.fieldName ? root.fieldName + "Picture" : ""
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
            glyph: "\uE72B"
            text: root.earlierText
            onClicked: root.earlier()
        }
        ActionButton {
            Layout.fillWidth: true
            glyph: "\uE72A"
            text: root.laterText
            onClicked: root.later()
        }
    }
}
