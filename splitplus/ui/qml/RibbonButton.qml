import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A ribbon control: LARGE (picture over its name, for a group's main command)
// or small (picture beside its name, stacked two or three high). `keyTip` is
// the letter shown when Alt is pressed; `shortcut` is named in the tooltip.
// `accent`: the one filled command (Export). `compact`: the ribbon is short of
// room, so a small button shows its picture only (PDFrig's fold; the name stays
// in the tooltip and for screen readers).
AbstractButton {
    id: root
    property string glyph: ""
    property bool large: false
    property bool accent: false
    property bool compact: false
    property bool flip: false
    property string keyTip: ""
    property string shortcut: ""
    property string hint: ""
    signal ran()

    function activate() { if (enabled && visible) { if (checkable) toggle(); clicked() } }

    hoverEnabled: true
    focusPolicy: Qt.NoFocus
    implicitHeight: large ? 66 : 22
    implicitWidth: large ? Math.max(56, Math.min(96, bigLabel.implicitWidth + 16))
                         : (compact ? 28 : smallRow.implicitWidth + 14)
    Accessible.name: text
    opacity: enabled ? 1 : 0.42

    ToolTip.visible: hovered
    ToolTip.delay: 500
    ToolTip.text: text + (shortcut !== "" ? "  (" + shortcut + ")" : "") + (hint !== "" ? "\n" + hint : "")

    onClicked: ran()

    background: Rectangle {
        radius: 5
        color: root.accent ? (root.down ? Theme.accentPress : root.hovered ? Theme.accentHover : Theme.accent)
             : root.checked ? Theme.accentSoft
             : root.down ? Theme.press : root.hovered && root.enabled ? Theme.hover : "transparent"
        border.width: root.checked && !root.accent ? 1 : 0
        border.color: Theme.accent
    }

    contentItem: Item {
        // large: picture over the words
        Column {
            visible: root.large
            anchors.centerIn: parent
            spacing: 4
            Icon {
                anchors.horizontalCenter: parent.horizontalCenter
                glyph: root.glyph
                size: 22
                color: root.accent ? Theme.accentInk : Theme.accent
                transform: Scale { origin.x: 11; xScale: root.flip ? -1 : 1 }
            }
            Text {
                id: bigLabel
                anchors.horizontalCenter: parent.horizontalCenter
                width: Math.min(implicitWidth, 88)
                text: root.text
                font.pixelSize: 12
                font.weight: root.accent ? Font.DemiBold : Font.Normal
                color: root.accent ? Theme.accentInk : Theme.text
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                maximumLineCount: 2
                lineHeight: 0.9
                elide: Text.ElideRight
            }
        }
        // small: picture beside the words
        Row {
            id: smallRow
            visible: !root.large
            anchors.verticalCenter: parent.verticalCenter
            anchors.left: parent.left
            anchors.leftMargin: root.compact ? 7 : 6
            spacing: 6
            Icon {
                anchors.verticalCenter: parent.verticalCenter
                glyph: root.glyph
                size: 14
                color: root.accent ? Theme.accentInk : Theme.accent
                transform: Scale { origin.x: 7; xScale: root.flip ? -1 : 1 }
            }
            Text {
                visible: !root.compact
                anchors.verticalCenter: parent.verticalCenter
                text: root.text
                font.pixelSize: 13
                color: root.accent ? Theme.accentInk : Theme.text
            }
        }
    }

    KeyTip {
        tip: root.keyTip
        visible: !!keyTips && keyTips.level === 2 && root.keyTip !== "" && root.visible
        x: root.large ? (root.width - width) / 2 : 2
        y: root.large ? root.height - height + 6 : root.height - height + 6
    }
}
