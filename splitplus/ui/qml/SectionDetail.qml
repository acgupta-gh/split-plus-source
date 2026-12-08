import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The opened section: its first and last page side by side, the doubt (if
// any) with its one-click answer, and Earlier / Later for each end.
Panel {
    id: root

    // nothing opened yet
    ColumnLayout {
        anchors.centerIn: parent
        width: Math.min(parent.width - 48, 340)
        visible: app.selectedSection < 0
        spacing: 8
        Icon {
            Layout.alignment: Qt.AlignHCenter
            glyph: ""
            size: 34
            color: Theme.faint
        }
        Label {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            text: "Click a " + (app.modeLabel === "Chapters" ? "chapter" : "paper") + " to see its first and last page"
            font.pixelSize: 15
            font.weight: Font.DemiBold
            color: Theme.text
        }
        Label {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            text: "Move either end a page at a time if it is off. The Chapters tab and Ctrl+arrows do the same."
            font.pixelSize: 13
            color: Theme.subtext
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 10
        visible: app.selectedSection >= 0

        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0
                Label {
                    Layout.fillWidth: true
                    text: app.sectionTitle
                    font.family: Theme.displayFont
                    font.pixelSize: 18
                    font.weight: Font.DemiBold
                    color: Theme.text
                    elide: Text.ElideRight
                }
                Label {
                    text: app.sectionKindText + "  ·  " + app.sectionPages + " pages"
                          + (app.sectionIncluded ? "" : "  ·  left out of the export")
                    font.pixelSize: 13
                    color: app.sectionIncluded ? Theme.subtext : Theme.check
                }
            }
            ActionButton {
                flat: true
                glyph: app.sectionIncluded ? "" : ""
                text: app.sectionIncluded ? "Leave out" : "Export it"
                onClicked: app.toggleIncluded()
            }
        }

        Rectangle {  // the doubt, in his words, with the one-click answer
            Layout.fillWidth: true
            visible: app.sectionWhy !== ""
            implicitHeight: Math.max(why.implicitHeight + 16, 44)
            radius: 6
            color: Theme.checkSoft
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 6
                Icon { glyph: ""; size: 14; color: Theme.check }
                Label {
                    id: why
                    Layout.fillWidth: true
                    text: app.sectionWhy
                    wrapMode: Text.WordWrap
                    font.pixelSize: 13
                    color: Theme.check
                }
                ActionButton {
                    objectName: "looksRightButton"
                    glyph: ""
                    text: "Looks right"
                    onClicked: app.markLooksRight()
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 16
            PageEdge {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 1
                caption: "First page"
                page: app.firstPage
                bookKey: app.bookKey
                onEarlier: app.nudgeStart(-1)
                onLater: app.nudgeStart(1)
            }
            Rectangle { Layout.fillHeight: true; width: 1; color: Theme.lineSoft }
            PageEdge {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 1
                caption: "Last page"
                page: app.lastPage
                bookKey: app.bookKey
                onEarlier: app.nudgeEnd(-1)
                onLater: app.nudgeEnd(1)
            }
        }
    }
}
