import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// "History": every book split on this PC, newest first (or by name), with its folder.
// The same history is how a book added again is recognised.
// A row's "index" points at its split whatever the search and sort show.
Item {
    id: root
    objectName: "historyView"
    signal goTo(int v)          // "Open the book again" sends 0 (Chapters)
    signal splitChapterFile(var folder)   // "Split a chapter file of it…": the picker opens in its folder

    readonly property bool filtered: app.history.filterText.trim() !== ""

    function openAgain(i) {
        if (app.history.openBook(i)) root.goTo(0)
    }
    function askForget(i, title) {
        forgetDialog.rec = i
        forgetDialog.bookTitle = title
        forgetDialog.open()
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 10

        ViewHeader {
            Layout.fillWidth: true
            title: "History"
            subtitle: app.history.count === 0 ? "Books split on this PC"
                    : root.filtered ? app.history.shownCount + " of " + app.history.count
                                      + (app.history.count === 1 ? " split" : " splits")
                    : app.history.count + (app.history.count === 1 ? " split" : " splits") + " on this PC, "
                      + (app.history.sortByName ? "by name" : "newest first")
        }

        // ---- search and sort
        RowLayout {
            Layout.fillWidth: true
            visible: app.history.count > 0
            spacing: 8
            TextField {
                id: searchField
                objectName: "historySearch"
                Layout.preferredWidth: 340
                Layout.maximumWidth: 340
                implicitHeight: 32
                selectByMouse: true
                leftPadding: 32
                placeholderText: "Search by book, class or folder"
                placeholderTextColor: Theme.faint
                color: Theme.text
                font.pixelSize: 13
                text: app.history.filterText
                background: Rectangle {
                    radius: 6
                    color: Theme.field
                    border.color: searchField.activeFocus ? Theme.accent : Theme.fieldEdge
                    border.width: 1
                }
                onTextChanged: app.history.setFilter(text)
                Keys.onEscapePressed: text = ""
                Icon {
                    anchors.left: parent.left
                    anchors.leftMargin: 10
                    anchors.verticalCenter: parent.verticalCenter
                    glyph: ""
                    size: 13
                    color: Theme.faint
                }
            }
            ActionButton {
                objectName: "historyClearSearch"
                visible: searchField.text !== ""
                flat: true
                glyph: ""
                text: "Clear"
                onClicked: searchField.text = ""
            }
            Item { Layout.fillWidth: true }
            Label { text: "Sort"; font.pixelSize: 13; color: Theme.subtext }
            Rectangle {
                implicitWidth: sortRow.implicitWidth + 4
                implicitHeight: 32
                radius: 7
                color: Theme.sunken
                border.color: Theme.line
                Row {
                    id: sortRow
                    anchors.centerIn: parent
                    spacing: 2
                    component SortButton: Button {
                        id: sortButton
                        property bool byName: false
                        readonly property bool on: app.history.sortByName === byName
                        implicitHeight: 28
                        leftPadding: 12; rightPadding: 12
                        hoverEnabled: true
                        font.pixelSize: 13
                        onClicked: app.history.setSortByName(byName)
                        background: Rectangle {
                            radius: 5
                            color: sortButton.on ? Theme.card : sortButton.hovered ? Theme.hover : "transparent"
                            border.color: sortButton.on ? Theme.fieldEdge : "transparent"
                        }
                        contentItem: Text {
                            text: sortButton.text
                            font: sortButton.font
                            color: sortButton.on ? Theme.text : Theme.subtext
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                    SortButton { objectName: "historySortNewest"; text: "Newest first"; byName: false }
                    SortButton { objectName: "historySortName"; text: "By name"; byName: true }
                }
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: app.history.count === 0
            EmptyState {
                anchors.centerIn: parent
                width: Math.min(parent.width - 48, 460)
                glyph: ""
                title: "No books split yet"
                body: "Each book you export is listed here, so the same book added again is recognised."
            }
        }

        // ---- a search that finds nothing
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: app.history.count > 0 && app.history.shownCount === 0
            EmptyState {
                objectName: "historyNoMatch"
                anchors.centerIn: parent
                width: Math.min(parent.width - 48, 460)
                glyph: ""
                title: "No splits match “" + app.history.filterText.trim() + "”"
                body: "Try fewer words, or part of the book's name."
                ActionButton {
                    Layout.alignment: Qt.AlignHCenter
                    Layout.topMargin: 6
                    text: "Clear the search"
                    onClicked: searchField.text = ""
                }
            }
        }

        Panel {
            visible: app.history.shownCount > 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            ListView {
                id: historyList
                objectName: "historyList"
                anchors.fill: parent
                anchors.margins: 8
                clip: true
                spacing: 2
                model: app.history.model
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                delegate: ItemDelegate {
                    id: row
                    required property int index        // the split's place in the history, not the row's
                    required property string name
                    required property string title
                    required property string group
                    required property string dateText
                    required property string filesText
                    required property string folder
                    required property bool exists
                    width: historyList.width - 8
                    height: 56
                    hoverEnabled: true
                    background: Rectangle { radius: 8; color: row.hovered ? Theme.hover : "transparent" }
                    // a click on the row opens the book again (the same as the button and the menu; audit 2.9, T6)
                    onClicked: root.openAgain(row.index)
                    // right-click anywhere on the row: the same menu as "…" (2.5 C4; left clicks pass)
                    MouseArea {
                        objectName: "historyRowRight"
                        anchors.fill: parent
                        acceptedButtons: Qt.RightButton
                        onClicked: function(ev) {
                            rowMenu.rec = row.index
                            rowMenu.bookTitle = row.title
                            rowMenu.popup(row, ev.x, ev.y)
                        }
                    }
                    contentItem: RowLayout {
                        spacing: 14
                        Rectangle {
                            Layout.leftMargin: 4
                            width: 30; height: 30; radius: 15
                            color: Theme.sureSoft
                            Icon { anchors.centerIn: parent; glyph: ""; size: 13; color: Theme.sure }
                        }
                        ColumnLayout {
                            Layout.fillWidth: false
                            Layout.preferredWidth: Math.max(200, row.width * 0.28)
                            Layout.maximumWidth: Layout.preferredWidth
                            spacing: 0
                            Label {
                                Layout.fillWidth: true
                                text: row.title
                                elide: Text.ElideRight
                                font.pixelSize: 14
                                font.weight: Font.DemiBold
                                color: Theme.text
                            }
                            Label {
                                Layout.fillWidth: true
                                text: (row.group !== "Other books" ? row.group + "  ·  " : "") + row.name
                                elide: Text.ElideRight
                                font.pixelSize: 12
                                color: Theme.subtext
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: false
                            Layout.preferredWidth: 100
                            Layout.maximumWidth: 100
                            spacing: 0
                            Label { text: row.dateText; font.pixelSize: 13; color: Theme.text }
                            Label { text: row.filesText; font.pixelSize: 12; color: Theme.subtext }
                        }
                        Label {
                            Layout.fillWidth: true
                            text: row.folder
                            elide: Text.ElideMiddle
                            font.pixelSize: 13
                            color: row.exists ? Theme.subtext : Theme.faint
                        }
                        ActionButton {
                            objectName: "historyOpenBook"
                            flat: true
                            glyph: "\uE8A7"
                            text: "Open book"
                            ToolTip.visible: hovered
                            ToolTip.text: "Open this book in Split+ again"
                            onClicked: root.openAgain(row.index)
                        }
                        ActionButton {
                            flat: true
                            glyph: ""
                            text: row.exists ? "Open folder" : "Folder gone"
                            enabled: row.exists
                            onClicked: app.history.openFolder(row.index)
                        }
                        ActionButton {
                            id: moreButton
                            objectName: "historyMore"
                            Layout.rightMargin: 6
                            flat: true
                            glyph: ""
                            implicitWidth: 34
                            ToolTip.visible: hovered
                            ToolTip.text: "More for this book"
                            onClicked: {
                                rowMenu.rec = row.index
                                rowMenu.bookTitle = row.title
                                rowMenu.popup(moreButton, 0, moreButton.height)
                            }
                        }
                    }
                }
            }
        }
    }

    AppMenu {
        id: rowMenu
        objectName: "historyRowMenu"
        property int rec: -1
        property string bookTitle: ""
        MenuEntry {
            text: "Open the book again"
            onTriggered: root.openAgain(rowMenu.rec)
        }
        MenuEntry {
            text: "Open folder"
            onTriggered: app.history.openFolder(rowMenu.rec)
        }
        MenuEntry {
            text: "Split a chapter file of it…"
            onTriggered: root.splitChapterFile(app.history.folderUrl(rowMenu.rec))
        }
        MenuLine {}
        MenuEntry {
            text: "Remove from history…"
            onTriggered: root.askForget(rowMenu.rec, rowMenu.bookTitle)
        }
    }

    AskDialog {
        id: forgetDialog
        objectName: "forgetDialog"
        property int rec: -1
        property string bookTitle: ""
        title: "Remove from history?"
        text: "“" + bookTitle + "” will be taken off this list. Its chapter files and the book "
              + "stay where they are; nothing on disk is deleted.\n\nIf this was its only split, Split+ "
              + "will no longer recognise the book as already split."
        acceptText: "Remove"
        rejectText: "Cancel"
        onAccepted: app.history.forget(rec)
    }
}
