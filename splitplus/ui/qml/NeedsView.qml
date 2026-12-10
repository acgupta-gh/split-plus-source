import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// "Needs you": only the real doubts of the selected book, one list, each
// opened beside it with its one-click answer.
Item {
    id: root
    objectName: "needsView"

    // Right-click on a doubt (or the Menu key / Shift+F10 on the open one): the doubt is
    // opened first, so its answers act on it and on no other. A chapter start in doubt has
    // the chapter's answers; a page, a part or a possible start has its own two.
    function openNeedMenu(i, atRow, at, x, y) {
        app.selectNeed(i)
        const menu = app.needKind === "section" ? sectionNeedMenu : otherNeedMenu
        if (at) {
            menu.popup(at, x, y)
            return
        }
        if (atRow) {
            needsList.positionViewAtIndex(i, ListView.Contain)
            const it = needsList.itemAtIndex(i)
            if (it) {
                menu.popup(it, 40, it.height - 6)
                return
            }
        }
        menu.popup()
    }

    AppMenu {
        id: sectionNeedMenu
        objectName: "sectionNeedMenu"
        MenuEntry { objectName: "needMenuLooksRight"; text: "Looks right"; keys: "Ctrl+Enter"; onTriggered: app.markLooksRight() }
        MenuEntry {
            objectName: "needMenuNotAStart"
            text: "Not a start: join with the one before"
            enabled: app.canJoinBefore
            onTriggered: app.mergeWithPrevious()
        }
        MenuLine {}
        MenuEntry { text: "Start a page earlier"; keys: "Ctrl+Left"; onTriggered: app.nudgeStart(-1) }
        MenuEntry { text: "Start a page later"; keys: "Ctrl+Right"; onTriggered: app.nudgeStart(1) }
        MenuLine {}
        MenuEntry { objectName: "needMenuInChapters"; text: "Show in Chapters"; keys: "Ctrl+1"; onTriggered: app.goToPlace(0) }
        MenuEntry { text: "Review one at a time"; keys: "F9"; onTriggered: app.startReview() }
        MenuEntry {
            text: app.undoText !== "" ? app.undoText : "Undo"
            keys: "Ctrl+Z"
            enabled: app.undoText !== ""
            onTriggered: app.undoEdit()
        }
    }
    AppMenu {
        id: otherNeedMenu
        objectName: "otherNeedMenu"
        MenuEntry {
            objectName: "needMenuTake"
            text: app.needAction !== "" ? app.needAction : "Take the suggestion"
            enabled: app.needAction !== ""
            onTriggered: app.acceptDoubtHere()
        }
        MenuEntry {
            objectName: "needMenuLeave"
            text: app.needKind === "part" ? "Not a separate part"
                  : app.needKind === "suggestion" ? "Dismiss" : "Leave as it is"
            onTriggered: app.dismissDoubtHere()
        }
        MenuLine {}
        MenuEntry {
            objectName: "needMenuAllPages"
            text: "Show in All pages"
            enabled: app.needPage > 0
            onTriggered: app.showInAllPages(app.needPage)
        }
        MenuEntry { text: "Review one at a time"; keys: "F9"; onTriggered: app.startReview() }
        MenuEntry {
            text: app.undoText !== "" ? app.undoText : "Undo"
            keys: "Ctrl+Z"
            enabled: app.undoText !== ""
            onTriggered: app.undoEdit()
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 10

        ViewHeader {
            Layout.fillWidth: true
            title: "Needs you"
            subtitle: !app.hasBook ? "Pick a book on the left."
                    : !app.hasPlan ? app.bookShort + ": doubts show up here once its chapters are found."
                    : app.bookShort + "  ·  " + (app.needsCount === 0 ? "nothing to decide"
                    : app.needsCount + (app.needsCount === 1 ? " thing" : " things") + " only you can decide")
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: app.needsCount === 0
            EmptyState {
                anchors.centerIn: parent
                width: Math.min(parent.width - 48, 460)
                glyph: app.hasPlan ? "" : ""
                tint: app.hasPlan && !app.checkingPages ? Theme.sure : Theme.faint
                title: !app.hasPlan ? "Nothing to check yet"
                     : app.checkingPages ? "Nothing needs you so far" : "Nothing needs you"
                body: !app.hasPlan ? "" : app.checkingPages ? "Pages are still being checked in the background."
                                                            : "This book is ready to export."
            }
        }

        RowLayout {
            visible: app.needsCount > 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Theme.gap

            Panel {
                objectName: "needsPanel"
                Layout.fillHeight: true
                Layout.preferredWidth: Math.min(400, Math.max(320, root.width * 0.34))
                ListView {
                    id: needsList
                    objectName: "needsList"
                    anchors.fill: parent
                    anchors.margins: 6
                    clip: true
                    spacing: 4
                    model: app.needs
                    cacheBuffer: 0      // rows made only in view: a book switch never cancels one half-made
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar {}
                    delegate: NeedRow {
                        objectName: "needRow_" + needIndex
                        width: needsList.width - 8
                        current: app.selectedNeed === needIndex
                        onClicked: app.selectNeed(needIndex)
                        onMenuAsked: function(at, x, y) { root.openNeedMenu(needIndex, false, at, x, y) }
                    }
                }
            }

            // a chapter start in doubt: the same first/last page view as the plan
            SectionDetail {
                visible: app.needKind === "section"
                Layout.fillWidth: true
                Layout.fillHeight: true
            }

            // a page in doubt: as scanned, and as it would be with the suggestion;
            // a part in doubt (where it starts): the page it starts on;
            // a possible start (a contents entry or bookmark with no start): its page
            Panel {
                objectName: "pageDoubtDetail"
                visible: app.needKind === "page" || app.needKind === "part" || app.needKind === "suggestion"
                Layout.fillWidth: true
                Layout.fillHeight: true
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 16
                    spacing: 10
                    RowLayout {
                        Layout.fillWidth: true
                        Label {
                            text: app.needTitle
                            font.family: Theme.displayFont
                            font.pixelSize: 18
                            font.weight: Font.DemiBold
                            color: Theme.text
                        }
                        Label {
                            Layout.fillWidth: true
                            text: app.needWhere
                            elide: Text.ElideRight
                            font.pixelSize: 13
                            color: Theme.subtext
                        }
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: pw.implicitHeight + 16
                        radius: 6
                        color: Theme.checkSoft
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 12
                            anchors.rightMargin: 12
                            Icon { glyph: ""; size: 14; color: Theme.check }
                            Label {
                                id: pw
                                Layout.fillWidth: true
                                text: app.needWhy
                                wrapMode: Text.WordWrap
                                font.pixelSize: 13
                                color: Theme.check
                            }
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        spacing: 16
                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.preferredWidth: 1
                            Label { text: "As scanned"; font.pixelSize: 13; color: Theme.subtext }
                            Item {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                PagePicture {
                                    anchors.fill: parent
                                    bookKey: app.bookKey
                                    page: app.needPage
                                    asScanned: true
                                }
                            }
                        }
                        ColumnLayout {
                            visible: app.needTurn !== 0
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.preferredWidth: 1
                            Label { text: "If turned " + app.needTurn + "°"; font.pixelSize: 13; color: Theme.subtext }
                            Item {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                PagePicture {
                                    anchors.fill: parent
                                    bookKey: app.bookKey
                                    page: app.needPage
                                    turn: app.needTurn
                                    selectable: false
                                }
                            }
                        }
                    }
                    RowLayout {
                        spacing: 10
                        AccentButton {
                            objectName: "takeSuggestionButton"
                            visible: app.needAction !== ""
                            text: app.needAction
                            onClicked: app.acceptDoubtHere()
                        }
                        ActionButton {
                            objectName: "leaveAsIsButton"
                            text: app.needKind === "part" ? "Not a separate part"
                                  : app.needKind === "suggestion" ? "Dismiss"
                                  : (app.needAction !== "" ? "Leave as it is" : "OK")
                            onClicked: app.dismissDoubtHere()
                        }
                        // 2.5 C2: a page in doubt can be turned any way here, not only the suggested one
                        ActionButton {
                            objectName: "needTurnLeft"
                            visible: app.needKind === "page"
                            text: "Turn left"
                            onClicked: app.turnPage(270)
                        }
                        ActionButton {
                            objectName: "needTurnRight"
                            visible: app.needKind === "page"
                            text: "Turn right"
                            onClicked: app.turnPage(90)
                        }
                        ActionButton {
                            objectName: "needTurn180"
                            visible: app.needKind === "page"
                            text: "Upside down"
                            onClicked: app.turnPage(180)
                        }
                        ActionButton {
                            objectName: "needUndo"
                            text: "Undo (Ctrl+Z)"
                            enabled: app.undoText !== ""
                            ToolTip.visible: hovered && enabled
                            ToolTip.text: app.undoText
                            onClicked: app.undoEdit()
                        }
                    }
                }
            }
        }
    }
}
