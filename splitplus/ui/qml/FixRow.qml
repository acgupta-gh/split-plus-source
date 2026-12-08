import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// One safe fix under "Fixed for you": a small picture of the page, what was
// done and why, and Undo (or Redo once undone).
ItemDelegate {
    id: root
    required property int fixIndex
    required property int page
    required property string kind
    required property int rotate
    required property string label
    required property string reason
    required property bool applied
    property bool current: false

    height: 58
    padding: 0
    hoverEnabled: true
    background: Rectangle {
        radius: 8
        color: root.current ? Theme.accentSoft : (root.hovered ? Theme.hover : "transparent")
    }
    contentItem: RowLayout {
        spacing: 12
        Item { Layout.preferredWidth: 2 }
        Rectangle {
            Layout.preferredWidth: 32
            Layout.preferredHeight: 44
            color: "white"
            border.color: Theme.line
            radius: 3
            opacity: root.applied ? 1 : 0.5
            Image {
                anchors.fill: parent
                anchors.margins: 1
                source: "image://pages/" + app.bookKey + "/" + root.page
                        + (root.applied && root.rotate ? "?rot=" + root.rotate : "")
                sourceSize.height: 100
                asynchronous: true
                fillMode: Image.PreserveAspectFit
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 1
            Label {
                text: root.label
                font.pixelSize: 14
                font.weight: Font.DemiBold
                elide: Text.ElideRight
                Layout.fillWidth: true
                color: root.applied ? Theme.text : Theme.faint
                font.strikeout: !root.applied
            }
            Label {
                text: root.applied ? root.reason : "Undone: the page stays as scanned."
                font.pixelSize: 12
                elide: Text.ElideRight
                Layout.fillWidth: true
                color: Theme.subtext
            }
        }
        ActionButton {
            Layout.rightMargin: 6
            flat: true
            implicitHeight: 28
            glyph: root.applied ? "" : ""
            text: root.applied ? "Undo" : "Redo"
            onClicked: app.undoFix(root.fixIndex)
        }
    }
}
