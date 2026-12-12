import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The chapter table: every chapter the contents page lists, and the PDF page it
// starts on, typed here. The page of the row he is on is shown beside the list.
// Use these pages = one Undo step; Cancel / Esc changes nothing (asks first when
// something was typed). All logic is app.chapterTable's.
Dialog {
    id: root
    objectName: "chapterTableDialog"
    readonly property var t: app.chapterTable

    modal: true
    closePolicy: Popup.NoAutoClose          // Esc asks when something was typed
    anchors.centerIn: Overlay.overlay
    width: Math.min(1120, (Overlay.overlay ? Overlay.overlay.width : 1200) - 60)
    height: Math.min(680, (Overlay.overlay ? Overlay.overlay.height : 700) - 40)
    padding: 20
    topPadding: 8
    bottomPadding: 6

    function askClose() { if (t.dirty) dropDialog.open(); else t.close() }
    function goTo(i) {
        if (i < 0 || i >= list.count) return
        list.positionViewAtIndex(i, ListView.Contain)
        const it = list.itemAtIndex(i)
        if (it) it.takeKeys()
    }
    function goToCurrent() { goTo(t.current) }
    onOpened: goToCurrent()

    Connections {
        target: root.t
        function onOpenChanged() { if (root.t.isOpen) root.open(); else root.close() }
    }
    Shortcut { sequence: "Escape"; enabled: root.visible && !dropDialog.visible; onActivated: root.askClose() }

    topInset: 0; bottomInset: 0; leftInset: 0; rightInset: 0      // the style draws 32 px past each side: off this window
    background: Rectangle { radius: 12; color: Theme.card; border.color: Theme.line }

    header: ColumnLayout {
        spacing: 2
        Label {
            Layout.topMargin: 16
            Layout.leftMargin: 20
            text: "Where does each chapter start?"
            font.family: Theme.displayFont
            font.pixelSize: 19
            font.weight: Font.DemiBold
            color: Theme.text
        }
        Label {
            Layout.leftMargin: 20
            Layout.rightMargin: 20
            Layout.fillWidth: true
            text: (root.t.fromContents ? "These chapters are from the book's own contents page. " : "")
                  + "Type the PDF page each one starts on (1 to " + root.t.pageCount
                  + "). Enter goes to the next row. A row with no page is not cut."
            wrapMode: Text.WordWrap
            font.pixelSize: 13
            color: Theme.subtext
        }
    }

    contentItem: RowLayout {
        spacing: 14
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 4
            RowLayout {
                Layout.fillWidth: true
                Layout.leftMargin: 6
                Layout.rightMargin: 18
                spacing: 6
                Label { Layout.preferredWidth: 46; text: "No."; font.pixelSize: 12; color: Theme.subtext }
                Label { Layout.fillWidth: true; text: "Name"; font.pixelSize: 12; color: Theme.subtext }
                Label { Layout.preferredWidth: 96; visible: root.t.fromContents; text: "Contents page"; font.pixelSize: 12; color: Theme.subtext }
                Label { Layout.preferredWidth: 64; text: "Starts on"; font.pixelSize: 12; color: Theme.subtext }
                Item { Layout.preferredWidth: 190 }
            }
            ListView {
                id: list
                objectName: "chapterTableList"
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                cacheBuffer: 0
                spacing: 1
                model: root.t.rows
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    id: row
                    objectName: "chapterTableRow" + index
                    required property int index
                    required property string number
                    required property string name
                    required property string printed
                    required property string page
                    required property string note
                    required property bool bad
                    required property bool guess
                    function takeKeys() { pageBox.forceActiveFocus(); pageBox.selectAll() }
                    width: list.width - 12
                    height: 38
                    radius: 6
                    color: root.t.current === index ? Theme.accentSoft : "transparent"
                    MouseArea {
                        anchors.fill: parent
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        onClicked: function(ev) {
                            root.t.select(row.index)
                            if (ev.button === Qt.RightButton) {
                                rowMenu.row = row.index
                                rowMenu.hasPage = row.page !== ""
                                rowMenu.isGuess = row.guess
                                rowMenu.popup(row, ev.x, ev.y)
                            } else row.takeKeys()
                        }
                    }
                    RowLayout {
                        anchors { fill: parent; leftMargin: 6; rightMargin: 6 }
                        spacing: 6
                        TextField {
                            objectName: "chapterTableNumber" + row.index
                            Layout.preferredWidth: 46
                            text: row.number
                            selectByMouse: true
                            font.pixelSize: 13
                            onActiveFocusChanged: if (activeFocus) root.t.select(row.index)
                            onTextEdited: root.t.setNumber(row.index, text)
                        }
                        TextField {
                            objectName: "chapterTableName" + row.index
                            Layout.fillWidth: true
                            text: row.name
                            selectByMouse: true
                            font.pixelSize: 13
                            onActiveFocusChanged: if (activeFocus) root.t.select(row.index)
                            onTextEdited: root.t.setName(row.index, text)
                        }
                        Label {
                            Layout.preferredWidth: 96
                            visible: root.t.fromContents
                            text: row.printed
                            elide: Text.ElideRight
                            font.pixelSize: 13
                            color: Theme.subtext
                        }
                        TextField {
                            id: pageBox
                            objectName: "chapterTablePage" + row.index
                            Layout.preferredWidth: 64
                            text: row.page
                            horizontalAlignment: Text.AlignRight
                            selectByMouse: true
                            background: Rectangle {
                                radius: 5
                                color: Theme.field
                                border.width: pageBox.activeFocus ? 2 : 1
                                border.color: row.bad ? Theme.bad : pageBox.activeFocus ? Theme.accent : Theme.fieldEdge
                            }
                            font.pixelSize: 14
                            font.weight: Font.DemiBold
                            color: row.bad ? Theme.bad : row.guess ? Theme.check : Theme.text
                            onActiveFocusChanged: if (activeFocus) root.t.select(row.index)
                            onTextEdited: root.t.setPage(row.index, text)
                            Keys.onReturnPressed: { const i = row.index; root.t.confirm(i); root.goTo(i + 1) }
                            Keys.onEnterPressed: { const i = row.index; root.t.confirm(i); root.goTo(i + 1) }
                            Keys.onDownPressed: root.goTo(row.index + 1)
                            Keys.onUpPressed: root.goTo(row.index - 1)
                        }
                        Label {
                            objectName: "chapterTableNote" + row.index
                            Layout.preferredWidth: 190
                            text: row.note
                            wrapMode: Text.WordWrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                            font.pixelSize: 12
                            color: row.bad ? Theme.bad : row.page === "" ? Theme.subtext : Theme.check
                        }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                ActionButton {
                    objectName: "chapterTableFill"
                    text: "Fill the empty ones"
                    visible: root.t.fromContents
                    enabled: root.t.canFill
                    ToolTip.visible: hovered
                    ToolTip.delay: 500
                    ToolTip.text: "Works them out from the lengths on the contents page. Check each one."
                    onClicked: root.t.fillEmpty()
                }
                ActionButton {
                    objectName: "chapterTableAdd"
                    text: "Add a row"
                    onClicked: { root.t.addRow(root.t.current); Qt.callLater(root.goToCurrent) }
                }
                ActionButton {
                    objectName: "chapterTableRemove"
                    text: "Remove this row"
                    enabled: root.t.current >= 0
                    onClicked: root.t.removeRow(root.t.current)
                }
                Item { Layout.fillWidth: true }
            }
        }
        ColumnLayout {
            Layout.preferredWidth: 300
            Layout.maximumWidth: 300
            Layout.fillHeight: true
            spacing: 6
            PagePicture {
                objectName: "chapterTablePicture"
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: root.t.shownPage > 0
                bookKey: app.bookKey
                page: root.t.shownPage
                selectable: false
            }
            Label {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: root.t.shownPage === 0
                text: "Type a page to see it here."
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                font.pixelSize: 13
                color: Theme.subtext
            }
            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                visible: root.t.shownPage > 0
                spacing: 8
                ActionButton { objectName: "chapterTableEarlier"; text: "Page before"; onClicked: root.t.nudge(root.t.current, -1) }
                Label { text: "Page " + root.t.shownPage; font.pixelSize: 13; color: Theme.text }
                ActionButton { objectName: "chapterTableLater"; text: "Page after"; onClicked: root.t.nudge(root.t.current, 1) }
            }
        }
    }

    footer: Item {
        implicitHeight: 62
        RowLayout {
            anchors { fill: parent; leftMargin: 20; rightMargin: 20; bottomMargin: 14; topMargin: 4 }
            spacing: 10
            Label {
                objectName: "chapterTableProblem"
                Layout.fillWidth: true
                text: root.t.problem !== "" ? root.t.problem
                      : "Anything else that was cut joins the chapter it is in. Ctrl+Z puts it all back."
                elide: Text.ElideRight
                font.pixelSize: 13
                color: root.t.problem !== "" ? Theme.bad : Theme.subtext
            }
            ActionButton { objectName: "chapterTableCancel"; text: "Cancel"; onClicked: root.askClose() }
            AccentButton {
                objectName: "chapterTableUse"
                text: "Use these pages"
                enabled: root.t.canUse
                onClicked: root.t.use()
            }
        }
    }

    AppMenu {
        id: rowMenu
        objectName: "chapterTableMenu"
        property int row: -1
        property bool hasPage: false
        property bool isGuess: false
        MenuEntry { objectName: "chapterTableMenuRight"; text: "This page is right"; enabled: rowMenu.isGuess; onTriggered: root.t.confirm(rowMenu.row) }
        MenuEntry { objectName: "chapterTableMenuEarlier"; text: "A page earlier"; enabled: rowMenu.hasPage; onTriggered: root.t.nudge(rowMenu.row, -1) }
        MenuEntry { objectName: "chapterTableMenuLater"; text: "A page later"; enabled: rowMenu.hasPage; onTriggered: root.t.nudge(rowMenu.row, 1) }
        MenuEntry { objectName: "chapterTableMenuClear"; text: "Clear the page (not cut here)"; enabled: rowMenu.hasPage; onTriggered: root.t.setPage(rowMenu.row, "") }
        MenuLine {}
        MenuEntry { objectName: "chapterTableMenuAdd"; text: "Add a row below"; onTriggered: root.t.addRow(rowMenu.row) }
        MenuEntry { objectName: "chapterTableMenuRemove"; text: "Remove this row"; onTriggered: root.t.removeRow(rowMenu.row) }
    }

    AskDialog {
        id: dropDialog
        objectName: "chapterTableDrop"
        title: "Throw away what you typed?"
        text: "The pages you typed in the table have not been used. The chapters stay as they were."
        acceptText: "Throw away"
        rejectText: "Keep typing"
        onAccepted: root.t.close()
    }
}
