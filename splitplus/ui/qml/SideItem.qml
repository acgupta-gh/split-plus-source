import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// One place in the left panel (Tax+'s sidebar row): a glyph, its name, an
// optional small line under it, and a count badge. The place you are on is a
// pale pill with dark ink; a folded panel shows the glyph alone, the badge on
// its corner, the name in a tooltip.
AbstractButton {
    id: root
    property string glyph: ""
    property string name: ""
    property string sub: ""
    property int count: 0
    property bool strongBadge: false     // amber (needs him) or quiet (just a count)
    property bool active: false
    property bool folded: false
    property string tip: ""             // what the place's name means, in plain words (audit #5)

    implicitHeight: sub !== "" ? 40 : 34
    hoverEnabled: true
    focusPolicy: Qt.NoFocus
    Accessible.name: name + (count > 0 ? " " + count : "")
    Accessible.description: tip

    ToolTip.visible: hovered && (folded || nameLabel.truncated || tip !== "")
    ToolTip.delay: 400
    ToolTip.text: tip !== "" ? tip + (count > 0 ? " (" + count + " now)" : "")
                             : name + (count > 0 ? " · " + count : "") + (sub !== "" ? " — " + sub : "")

    background: Rectangle {
        radius: 8
        color: root.active ? Theme.sideHere : (root.hovered && root.enabled ? Theme.sideHover : "transparent")
    }

    contentItem: Item {
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: root.folded ? 0 : 10
            anchors.rightMargin: root.folded ? 0 : 8
            spacing: 10
            Icon {
                Layout.preferredWidth: root.folded ? root.width : 22
                glyph: root.glyph
                size: 15
                color: root.active ? Theme.sideHereInk : (root.enabled ? Theme.sideMute : Qt.darker(Theme.sideMute, 1.6))
            }
            ColumnLayout {
                visible: !root.folded
                Layout.fillWidth: true
                spacing: 0
                Label {
                    id: nameLabel
                    Layout.fillWidth: true
                    text: root.name
                    elide: Text.ElideRight
                    font.pixelSize: 14
                    font.weight: root.active ? Font.DemiBold : Font.Normal
                    color: root.active ? Theme.sideHereInk : Theme.sideInk
                    opacity: root.enabled ? 1 : 0.45
                }
                Label {
                    visible: root.sub !== ""
                    Layout.fillWidth: true
                    text: root.sub
                    elide: Text.ElideRight
                    font.pixelSize: 11
                    color: root.active ? Theme.sideHereMute : Theme.sideMute
                }
            }
            Rectangle {
                id: badge
                visible: root.count > 0 && !root.folded
                Layout.preferredHeight: 18
                Layout.preferredWidth: Math.max(18, badgeText.implicitWidth + 12)
                radius: 9
                color: root.strongBadge ? Theme.flag : (root.active ? "#260F2236" : "#24FFFFFF")
                Text {
                    id: badgeText
                    anchors.centerIn: parent
                    text: root.count
                    font.pixelSize: 11
                    font.weight: Font.DemiBold
                    color: root.strongBadge ? "white" : (root.active ? Theme.sideHereInk : Theme.sideInk)
                }
            }
        }
        Rectangle {   // folded: the count sits on the glyph's corner
            visible: root.folded && root.count > 0
            anchors { right: parent.right; top: parent.top; rightMargin: 4; topMargin: 1 }
            height: 16
            width: Math.max(16, foldedText.implicitWidth + 8)
            radius: 8
            color: root.strongBadge ? Theme.flag : "#40FFFFFF"
            Text {
                id: foldedText
                anchors.centerIn: parent
                text: root.count
                font.pixelSize: 10
                font.weight: Font.DemiBold
                color: "white"
            }
        }
    }
}
