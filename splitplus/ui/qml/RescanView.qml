import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

// "Rescan list": pages worth scanning again, from the page checks (missing,
// repeated or out-of-order pages by their printed numbers; cut off, blurry,
// faint, half-scanned, shadowed). Each row: PDF page, the number printed on it,
// the problem. "Export list" saves it as a .csv (Excel) or .txt to take to the
// scanner. Rows come from Backend._rescan_rows (the quality report).
Item {
    id: root
    objectName: "rescanView"

    ColumnLayout {
        anchors.fill: parent
        spacing: 10

        ViewHeader {
            Layout.fillWidth: true
            title: "Rescan list"
            subtitle: app.hasBook ? app.bookShort + "  ·  " + (app.rescanCount === 0
                                    ? (app.checkingPages ? "page checks are still running" : "no pages listed")
                                    : app.rescanCount + (app.rescanCount === 1 ? " page" : " pages") + " to scan again")
                                  : "Pick a book on the left."
            ActionButton {
                objectName: "exportRescanButton"
                visible: app.rescanCount > 0
                glyph: ""
                text: "Export list…"
                onClicked: rescanDialog.open()
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: app.rescanCount === 0
            EmptyState {
                anchors.centerIn: parent
                width: Math.min(parent.width - 48, 500)
                glyph: ""
                title: app.checkingPages ? "Pages are still being checked" : "No pages to scan again"
                body: app.checkingPages
                      ? "Missing, repeated or out-of-order pages and weak scans will be listed here when the checks finish."
                      : "Missing, repeated or out-of-order pages (from the printed page numbers), and scans that are "
                        + "cut off, blurry, too faint, half-scanned or shadowed, are listed here with the page "
                        + "number to put back on the scanner. This book has none."
            }
        }

        Panel {
            visible: app.rescanCount > 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 8
                spacing: 4
                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: 12
                    Layout.rightMargin: 12
                    spacing: 12
                    Label { Layout.preferredWidth: 80; text: "PDF page"; font.pixelSize: 12; color: Theme.subtext }
                    Label { Layout.preferredWidth: 100; text: "Printed page"; font.pixelSize: 12; color: Theme.subtext }
                    Label { Layout.fillWidth: true; text: "Problem"; font.pixelSize: 12; color: Theme.subtext }
                }
                ListView {
                    id: rescanList
                    objectName: "rescanList"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 2
                    model: app.rescan
                    cacheBuffer: 0      // rows made only in view: a book switch never cancels one half-made
                    ScrollBar.vertical: ScrollBar {}
                    delegate: ItemDelegate {
                        required property int page
                        required property string printed
                        required property string why
                        required property string where      // "Part 2, page 14" for a book joined from parts
                        width: rescanList.width - 8
                        height: 44
                        hoverEnabled: true
                        background: Rectangle { radius: 6; color: parent.hovered ? Theme.hover : "transparent" }
                        onClicked: app.selectPage(page)
                        // right-click: where this page is (2.5 C7); left clicks pass
                        MouseArea {
                            objectName: "rescanRowRight"
                            anchors.fill: parent
                            acceptedButtons: Qt.RightButton
                            onClicked: function(ev) {
                                app.selectPage(page)
                                rescanMenu.page = page
                                rescanMenu.popup(parent, ev.x, ev.y)
                            }
                        }
                        contentItem: RowLayout {
                            spacing: 12
                            Label {
                                Layout.preferredWidth: 80
                                text: page
                                font.pixelSize: 14
                                font.weight: Font.DemiBold
                                color: Theme.text
                            }
                            Label {
                                Layout.preferredWidth: 100
                                text: printed !== "" ? printed : "–"
                                font.pixelSize: 13
                                color: printed !== "" ? Theme.text : Theme.faint
                            }
                            Label {
                                visible: where !== ""
                                Layout.preferredWidth: 130
                                text: where
                                font.pixelSize: 13
                                color: Theme.accent
                            }
                            Label {
                                Layout.fillWidth: true
                                text: why
                                elide: Text.ElideRight
                                font.pixelSize: 13
                                color: Theme.subtext
                            }
                        }
                    }
                }
            }
        }
    }

    FileDialog {
        id: rescanDialog
        title: "Save the rescan list"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "csv"
        currentFolder: app.rescanFolder
        currentFile: app.rescanFolder + "/" + app.rescanFileName
        nameFilters: ["Spreadsheet (*.csv)", "Text file (*.txt)"]
        onAccepted: app.exportRescanList(selectedFile)
    }

    AppMenu {
        id: rescanMenu
        objectName: "rescanMenu"
        property int page: 0
        MenuEntry { text: "Page " + rescanMenu.page; enabled: false }
        MenuLine {}
        MenuEntry { objectName: "rescanMenuAllPages"; text: "Show in All pages"; onTriggered: app.showInAllPages(rescanMenu.page) }
        MenuEntry { objectName: "rescanMenuChapter"; text: "Show its chapter"; onTriggered: app.showInChapters(rescanMenu.page) }
    }
}
