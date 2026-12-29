import QtQuick
import QtQuick.Controls

// The one button of the new screens. look: "" framed, "main" the one filled button of a screen,
// "quiet" no frame. keys: the key that does the same, shown beside the words. wide: words at the
// left, key at the right, and long words wrap (the answers to a question).
AbstractButton {
    id: root
    property string look: ""
    property string iconName: ""
    property bool iconAfter: false
    property string keys: ""
    property string tip: ""
    property bool wide: false
    property bool on: false
    property bool compact: false             // 28 px high, 13 px words
    readonly property color inkNow: look === "main" ? Press.accentInk : Press.ink
    hoverEnabled: true
    focusPolicy: Qt.NoFocus
    opacity: enabled ? 1 : 0.45
    leftPadding: text === "" ? 0 : compact || look === "quiet" ? 8 : 12
    rightPadding: leftPadding
    topPadding: wide ? 6 : 0
    bottomPadding: topPadding
    implicitHeight: wide ? Math.max(40, words.implicitHeight + 12) : compact ? 28 : look === "main" ? 36 : 32
    implicitWidth: text === "" ? implicitHeight : line.implicitWidth + leftPadding + rightPadding
    Accessible.name: text !== "" ? text : tip
    HoverHandler { cursorShape: root.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }

    background: Rectangle {
        radius: Press.radius
        color: root.look === "main" ? (root.hovered && root.enabled ? Qt.lighter(Press.accent, 1.12) : Press.accent)
               : root.on ? Press.accentSoft
               : root.hovered && root.enabled ? Press.hover
               : root.look === "quiet" ? "transparent" : Press.raised
        border.color: root.look === "" ? Press.line : "transparent"
    }
    contentItem: Item {
        implicitWidth: line.implicitWidth
        implicitHeight: words.implicitHeight
        Row {
            id: line
            anchors.verticalCenter: parent.verticalCenter
            anchors.horizontalCenter: root.wide ? undefined : parent.horizontalCenter
            spacing: root.compact ? 4 : 7
            layoutDirection: root.iconAfter ? Qt.RightToLeft : Qt.LeftToRight
            WorkIcon {
                visible: root.iconName !== ""
                name: root.iconName
                size: root.compact ? 16 : 18
                stroke: root.iconName === "more" ? 3 : 1.7
                color: root.inkNow
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                id: words
                visible: root.text !== ""
                width: root.wide ? root.availableWidth - (keyWords.visible ? keyWords.implicitWidth + 10 : 0)
                                   - (root.iconName !== "" ? 25 : 0) : implicitWidth
                text: root.text
                wrapMode: root.wide ? Text.WordWrap : Text.NoWrap
                font.family: Press.font
                font.pixelSize: root.compact ? Press.small : Press.body
                font.weight: root.look === "quiet" && !root.on ? Font.Medium : Font.DemiBold
                color: root.inkNow
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                visible: root.keys !== "" && !root.wide
                text: root.keys
                font.family: Press.font
                font.pixelSize: Press.small
                color: root.inkNow
                opacity: 0.72
                anchors.verticalCenter: parent.verticalCenter
            }
        }
        Text {
            id: keyWords
            visible: root.keys !== "" && root.wide
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            text: root.keys
            font.family: Press.font
            font.pixelSize: Press.small
            color: root.inkNow
            opacity: 0.72
        }
    }
    ToolTip.visible: hovered && tip !== ""
    ToolTip.delay: 600
    ToolTip.text: tip
}
