import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// "Fixed for you": the safe fixes made without asking, each one viewable
// (before and after) and undoable.
Item {
    id: root
    objectName: "fixedView"

    ColumnLayout {
        anchors.fill: parent
        spacing: 10

        ViewHeader {
            Layout.fillWidth: true
            title: "Fixed for you"
            subtitle: !app.hasPlan ? (app.hasBook ? app.bookShort + ": fixes show up here once its pages are checked."
                                                  : "Pick a book on the left.")
                    : app.bookShort + (app.checkedText !== "" ? "  ·  " + app.checkedText : "") + "  ·  " + app.fixedCount + (app.fixedCount === 1 ? " fix" : " fixes") + " in place"
                      + (app.fixCount > app.fixedCount ? ", " + (app.fixCount - app.fixedCount) + " undone" : "")
                      + (app.fixCount > 0 ? ". Click one to see it before and after." : "")
            ActionButton {
                objectName: "showChecked"
                visible: app.selectedFix >= 0 && app.checkedLines.length > 0
                text: "What was checked"
                onClicked: app.closeFix()
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: app.fixCount === 0
            Panel {
                anchors.fill: parent
                visible: app.checkedLines.length > 0
                CheckedPanel { anchors.fill: parent; anchors.margins: 20 }
            }
            EmptyState {
                visible: app.checkedLines.length === 0
                anchors.centerIn: parent
                width: Math.min(parent.width - 48, 460)
                glyph: ""
                title: app.checkingPages ? "Pages are being checked…" : "Nothing needed fixing"
                body: app.hasPlan ? "Turned, blank and dark-edged pages are fixed here, and every fix can be undone."
                                  : ""
            }
        }

        RowLayout {
            visible: app.fixCount > 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Theme.gap

            Panel {
                objectName: "fixedPanel"
                Layout.fillHeight: true
                Layout.preferredWidth: Math.min(420, Math.max(340, root.width * 0.36))
                ListView {
                    id: fixedList
                    objectName: "fixedList"
                    anchors.fill: parent
                    anchors.margins: 6
                    clip: true
                    spacing: 2
                    model: app.fixes
                    cacheBuffer: 0      // rows made only in view: a book switch never cancels one half-made
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar {}
                    delegate: FixRow {
                        width: fixedList.width - 8
                        current: app.selectedFix === fixIndex
                        onClicked: app.selectFix(fixIndex)
                    }
                }
            }

            Panel {
                Layout.fillWidth: true
                Layout.fillHeight: true
                CheckedPanel {
                    anchors.fill: parent
                    anchors.margins: 20
                    visible: app.selectedFix < 0
                }
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 16
                    spacing: 10
                    visible: app.selectedFix >= 0
                    RowLayout {
                        Layout.fillWidth: true
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 0
                            Label {
                                Layout.fillWidth: true
                                elide: Text.ElideRight
                                text: app.fixLabel
                                font.family: Theme.displayFont
                                font.pixelSize: 18
                                font.weight: Font.DemiBold
                                color: Theme.text
                                font.strikeout: !app.fixApplied
                            }
                            Label {
                                Layout.fillWidth: true
                                elide: Text.ElideRight
                                text: app.fixApplied ? app.fixReason : "Undone: the page stays as scanned."
                                font.pixelSize: 13
                                color: Theme.subtext
                            }
                        }
                        ActionButton {
                            objectName: "fixUndoButton"
                            glyph: app.fixApplied ? "" : ""
                            text: app.fixApplied ? "Undo this fix" : "Redo this fix"
                            onClicked: app.toggleSelectedFix()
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
                                    page: app.currentPage
                                    asScanned: true
                                }
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.preferredWidth: 1
                            Label {
                                text: app.fixKind === "clean" ? "Cleaned when exported" : "In the exported file"
                                font.pixelSize: 13
                                color: Theme.subtext
                            }
                            Item {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                PagePicture {
                                    anchors.fill: parent
                                    bookKey: app.bookKey
                                    page: app.currentPage
                                    turn: app.pageRotation
                                    leftOut: app.pageLeftOut
                                    selectable: false
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
