import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// One doubt in "Needs you": a section whose start is unsure, a part inside a
// chapter (MCQs, exercises...) that may not start where it was read, or a page the
// checks could not decide on. A click opens it beside the list.
ItemDelegate {
    id: root
    required property int needIndex
    required property string kind          // "section", "part", "page" or "suggestion"
    required property int itemIndex
    required property int sectionIndex
    required property int page
    required property string title
    required property string why
    required property string rangeText
    required property string actionText
    property bool current: false
    signal menuAsked(var at, real x, real y)          // right-click on the row, where

    padding: 0
    hoverEnabled: true
    implicitHeight: col.implicitHeight + 22
    background: Rectangle {
        radius: 8
        color: root.current ? Theme.checkSoft : (root.hovered ? Theme.hover : "transparent")
        border.color: root.current ? Theme.check : "transparent"
        border.width: root.current ? 1 : 0
    }
    contentItem: Item {
        MouseArea {
            id: rowClick
            anchors.fill: parent
            acceptedButtons: Qt.RightButton
            onClicked: function(ev) { root.menuAsked(rowClick, ev.x, ev.y) }
        }
        RowLayout {
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 11 }
            spacing: 10
            Rectangle {
                Layout.alignment: Qt.AlignTop
                Layout.topMargin: 1
                width: 22; height: 22; radius: 11
                color: Theme.checkSoft
                border.color: Theme.check
                Icon {
                    anchors.centerIn: parent
                    glyph: root.kind === "page" ? "" : ""
                    size: 11
                    color: Theme.check
                }
            }
            ColumnLayout {
                id: col
                Layout.fillWidth: true
                spacing: 2
                RowLayout {
                    Layout.fillWidth: true
                    Label {
                        text: root.title
                        font.pixelSize: 14
                        font.weight: Font.DemiBold
                        color: Theme.text
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }
                    Label {
                        text: root.rangeText
                        font.pixelSize: 12
                        color: Theme.subtext
                        elide: Text.ElideRight
                        Layout.maximumWidth: 150
                    }
                }
                Label {
                    Layout.fillWidth: true
                    text: root.why
                    wrapMode: Text.WordWrap
                    maximumLineCount: 3
                    elide: Text.ElideRight
                    font.pixelSize: 13
                    color: Theme.subtext
                }
            }
        }
    }
}
