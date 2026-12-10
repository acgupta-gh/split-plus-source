import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Fast review (2.1): the whole window, one doubt at a time, the page large.
// Enter = the suggested answer, Delete = not a start / leave it, Left / Right =
// the start a page earlier / later, Up / Down = previous / next doubt, Esc = close.
Rectangle {
    id: root
    objectName: "reviewView"
    visible: app.reviewing
    color: Theme.bg
    focus: visible
    onVisibleChanged: if (visible) forceActiveFocus()

    Keys.onPressed: function(ev) {
        switch (ev.key) {
        case Qt.Key_Return: case Qt.Key_Enter: app.reviewAccept(); break
        case Qt.Key_Delete: case Qt.Key_Backspace: app.reviewReject(); break
        case Qt.Key_Left: app.reviewMove(-1); break
        case Qt.Key_Right: app.reviewMove(1); break
        case Qt.Key_Up: case Qt.Key_PageUp: app.reviewStep(-1); break
        case Qt.Key_Down: case Qt.Key_PageDown: case Qt.Key_Tab: app.reviewStep(1); break
        case Qt.Key_Escape: app.endReview(); break
        default: return
        }
        ev.accepted = true
    }
    MouseArea { anchors.fill: parent; onClicked: root.forceActiveFocus() }   // keys stay here

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 18
        spacing: 10

        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            Label {
                text: app.reviewPosition
                font.pixelSize: 13
                color: Theme.subtext
            }
            Label {
                Layout.fillWidth: true
                text: app.needTitle + (app.needWhere !== "" ? "  ·  " + app.needWhere : "")
                elide: Text.ElideRight
                font.family: Theme.displayFont
                font.pixelSize: 19
                font.weight: Font.DemiBold
                color: Theme.text
            }
            ActionButton { objectName: "reviewClose"; text: "Close (Esc)"; onClicked: app.endReview() }
        }
        Label {
            Layout.fillWidth: true
            visible: app.needWhy !== ""
            text: app.needWhy
            wrapMode: Text.WordWrap
            font.pixelSize: 14
            color: Theme.check
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 16
            // the page before: is this really where something new begins?
            ColumnLayout {
                visible: app.reviewCanMove && app.needPage > 1
                Layout.fillHeight: true
                Layout.preferredWidth: 1
                Label { text: "Page " + (app.needPage - 1) + " (before)"; font.pixelSize: 13; color: Theme.subtext }
                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    PagePicture { anchors.fill: parent; bookKey: app.bookKey; page: app.needPage - 1; selectable: false }
                }
            }
            ColumnLayout {
                Layout.fillHeight: true
                Layout.preferredWidth: 2.2
                Label { text: "Page " + app.needPage; font.pixelSize: 13; font.weight: Font.DemiBold; color: Theme.text }
                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    PagePicture {
                        objectName: "reviewPage"
                        anchors.fill: parent
                        bookKey: app.bookKey
                        page: app.needPage
                        // a sideways-page question previews the suggested turn (Enter takes it);
                        // anything else shows the page as it will be exported
                        turn: app.needTurn !== 0 ? app.needTurn : (app.pageTurns[String(app.needPage)] || 0)
                        selectable: false
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            AccentButton {
                objectName: "reviewAccept"
                visible: app.reviewAcceptText !== ""
                text: app.reviewAcceptText + "  (Enter)"
                onClicked: app.reviewAccept()
            }
            ActionButton {
                objectName: "reviewReject"
                visible: app.reviewRejectText !== ""
                text: app.reviewRejectText + "  (Delete)"
                onClicked: app.reviewReject()
            }
            ActionButton {
                visible: app.reviewCanMove
                text: "← Page earlier"
                onClicked: app.reviewMove(-1)
            }
            ActionButton {
                visible: app.reviewCanMove
                text: "Page later →"
                onClicked: app.reviewMove(1)
            }
            Item { Layout.fillWidth: true }
            // 2.5 A2: back / next / undo as buttons, not keys only
            ActionButton {
                objectName: "reviewUndo"
                text: "Undo  (Ctrl+Z)"
                enabled: app.undoText !== ""
                ToolTip.visible: hovered && enabled
                ToolTip.text: app.undoText
                onClicked: { app.undoEdit(); root.forceActiveFocus() }
            }
            ActionButton {
                objectName: "reviewPrevious"
                text: "↑ Previous"
                enabled: app.reviewIndex > 0
                onClicked: { app.reviewStep(-1); root.forceActiveFocus() }
            }
            ActionButton {
                objectName: "reviewNext"
                text: "Next ↓"
                enabled: app.reviewIndex < app.reviewRows - 1
                onClicked: { app.reviewStep(1); root.forceActiveFocus() }
            }
        }
    }
}
