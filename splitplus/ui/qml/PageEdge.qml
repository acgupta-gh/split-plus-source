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
    signal wholePage()
    // a part's edge (PartDetail); the defaults change nothing for a chapter's
    property bool editable: true
    property string note: ""          // why it cannot be moved, under the picture
    property bool footer: false       // keep the line under the picture, so two pictures stay level
    // where the page is cut: a fraction of its height from the top (-1 = not cut), and which
    // side of it is not this part's; other...: a second cut, on the opposite side
    property real cutY: -1
    property string cutSide: "above"
    property string cutText: ""
    property real otherY: -1
    property string otherText: ""
    property string cutShort: ""       // used instead where the page is too narrow for the words
    property string otherShort: ""

    spacing: 8

    // the neighbour's share of the page, greyed; clicks go through to the picture
    component Veil: Item {
        id: veil
        property real at: -1
        property bool above: true
        property string words: ""
        property string shortWords: ""
        readonly property real share: at < 0 ? 0 : (above ? at : 1 - at)
        visible: at >= 0
        width: parent ? parent.width : 0
        height: parent ? parent.height : 0
        Rectangle {
            id: shade
            y: veil.above ? 0 : veil.height * veil.at
            width: veil.width
            height: veil.height * veil.share
            color: Theme.sideMute
            opacity: 0.55
        }
        Rectangle {
            objectName: "cutLine"
            y: veil.height * veil.at - 1
            width: veil.width
            height: 2
            color: Theme.accent
        }
        Rectangle {
            visible: veil.words !== "" && shade.height >= height + 4
            anchors.horizontalCenter: parent.horizontalCenter
            y: shade.y + (shade.height - height) / 2
            width: Math.min(veil.width - 8, says.implicitWidth + 14)
            height: 20
            radius: 10
            color: Theme.card
            TextMetrics { id: full; font: says.font; text: veil.words }
            Label {
                id: says
                anchors.centerIn: parent
                width: Math.min(implicitWidth, parent.width - 10)
                text: veil.shortWords !== "" && full.width > veil.width - 18 ? veil.shortWords : veil.words
                elide: Text.ElideRight
                font.pixelSize: 11
                color: Theme.text
            }
        }
    }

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
            enabled: root.editable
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
            id: picture
            objectName: root.fieldName ? root.fieldName + "Picture" : ""
            anchors.fill: parent
            bookKey: root.bookKey
            page: root.page
            showCleaned: root.cutY >= 0 || root.otherY >= 0     // cuts are measured on the page as exported
        }
        Veil {
            objectName: root.fieldName + "Veil"
            parent: picture.paper
            at: root.cutY
            above: root.cutSide === "above"
            words: root.cutText
            shortWords: root.cutShort
        }
        Veil {
            objectName: root.fieldName + "Veil2"
            parent: picture.paper
            at: root.otherY
            above: root.cutSide !== "above"
            words: root.otherText
            shortWords: root.otherShort
        }
    }
    Item {
        visible: root.footer
        Layout.fillWidth: true
        Layout.preferredHeight: 22
        ActionButton {
            id: whole
            objectName: root.fieldName + "Whole"
            anchors.centerIn: parent
            visible: root.editable && root.cutY >= 0
            flat: true
            implicitHeight: 22
            font.pixelSize: 12
            text: "Take the whole page"
            ToolTip.visible: hovered
            ToolTip.delay: 500
            ToolTip.text: root.cutSide === "above" ? "This part then begins at the top of this page."
                                                   : "This part then ends at the foot of this page."
            onClicked: root.wholePage()
        }
        Label {
            objectName: root.fieldName + "Note"
            anchors.centerIn: parent
            width: Math.min(implicitWidth, parent.width)
            visible: !whole.visible && root.note !== ""
            text: root.note
            elide: Text.ElideRight
            font.pixelSize: 12
            color: Theme.faint
        }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        ActionButton {
            Layout.fillWidth: true
            glyph: "\uE72B"
            enabled: root.editable
            text: root.earlierText
            onClicked: root.earlier()
        }
        ActionButton {
            Layout.fillWidth: true
            glyph: "\uE72A"
            enabled: root.editable
            text: root.laterText
            onClicked: root.later()
        }
    }
}
