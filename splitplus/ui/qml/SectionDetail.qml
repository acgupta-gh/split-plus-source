import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The opened section: its first and last page side by side, the doubt (if
// any) with its one-click answer, and Earlier / Later for each end.
Panel {
    id: root

    property string shown: ""             // the book and chapter the two boxes show, and with what
    property string shownTitle: ""
    property string shownNumber: ""
    // a name being typed stays while the same chapter is in front (audit 2.16: the end of any book's part
    // search wiped it); a box he has not typed in shows what the plan holds now
    function refreshName() {
        const typed = (titleField.activeFocus && titleField.text !== shownTitle)
                      || (numberField.activeFocus && numberField.text !== shownNumber)
        if (!typed || shown !== app.bookUid + ":" + app.selectedSection)
            resetName()
    }
    function resetName() {
        shown = app.bookUid + ":" + app.selectedSection
        shownTitle = app.sectionTitle
        shownNumber = app.sectionNumber
        titleField.text = app.sectionTitle
        numberField.text = app.sectionNumber
        titleField.cursorPosition = 0      // a long name shows its start, not its end
    }
    function saveName() {
        if (app.selectedSection < 0)
            return
        if (titleField.text !== app.sectionTitle || numberField.text !== app.sectionNumber)
            app.renameSection(titleField.text, numberField.text)
        resetName()      // what the plan now holds (a refused name comes back as it was)
    }
    Component.onCompleted: resetName()
    Connections {
        target: app
        function onSelectedSectionChanged() { root.refreshName() }
        function onRenameRequested() {
            if (root.visible && app.selectedSection >= 0) {
                titleField.forceActiveFocus()
                titleField.selectAll()
            }
        }
    }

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
            text: "Move either end a page at a time if it is off. Right-click the chapter or Ctrl+arrows do the same."
            font.pixelSize: 13
            color: Theme.subtext
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 10
        visible: app.selectedSection >= 0

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                // the name, typed straight in: click it (or F2), type, Enter. Esc puts it back.
                TextField {
                    id: titleField
                    objectName: "sectionTitleField"
                    Layout.fillWidth: true
                    font.family: Theme.displayFont
                    font.pixelSize: 18
                    font.weight: Font.DemiBold
                    color: Theme.text
                    selectByMouse: true
                    placeholderText: "Type its name"
                    leftPadding: 4; rightPadding: 26; topPadding: 2; bottomPadding: 2
                    background: Rectangle {
                        radius: 4
                        color: titleField.activeFocus ? Theme.field : (titleField.hovered ? Theme.hover : "transparent")
                        border.color: titleField.activeFocus ? Theme.accent : (titleField.hovered ? Theme.line : "transparent")
                        Icon {   // a pencil: this name can be changed
                            anchors { right: parent.right; rightMargin: 6; verticalCenter: parent.verticalCenter }
                            glyph: ""
                            size: 13
                            color: Theme.faint
                            visible: !titleField.activeFocus
                        }
                    }
                    ToolTip.visible: hovered && !activeFocus
                    ToolTip.delay: 500
                    ToolTip.text: "Click to rename (F2). Enter keeps the new name; Esc puts the old one back."
                    onAccepted: { root.saveName(); focus = false }
                    Keys.onEscapePressed: { root.resetName(); focus = false }
                    onActiveFocusChanged: if (!activeFocus) root.saveName()
                }
                Flow {   // wraps on the smallest window (audit 2.9, T3): nothing is cut off
                    objectName: "sectionInfoRow"
                    Layout.fillWidth: true
                    spacing: 12
                    RowLayout {
                    spacing: 6
                    Label {
                        leftPadding: 4
                        text: app.sectionIsChapter ? "Chapter" : app.sectionKindText
                        font.pixelSize: 13
                        color: Theme.subtext
                    }
                    TextField {   // the chapter's number: it goes into the file name
                        id: numberField
                        objectName: "sectionNumberField"
                        visible: app.sectionIsChapter
                        Layout.preferredWidth: 46
                        horizontalAlignment: TextInput.AlignHCenter
                        font.pixelSize: 13
                        color: Theme.text
                        selectByMouse: true
                        placeholderText: "no."
                        validator: RegularExpressionValidator { regularExpression: /\d{0,3}/ }
                        topPadding: 1; bottomPadding: 1; leftPadding: 2; rightPadding: 2
                        background: Rectangle {
                            radius: 4
                            color: numberField.activeFocus ? Theme.field : "transparent"
                            border.color: numberField.activeFocus ? Theme.accent : Theme.line
                        }
                        ToolTip.visible: hovered && !activeFocus
                        ToolTip.delay: 500
                        ToolTip.text: "The chapter's number, used in the file name"
                        onAccepted: { root.saveName(); focus = false }
                        Keys.onEscapePressed: { root.resetName(); focus = false }
                        onActiveFocusChanged: if (!activeFocus) root.saveName()
                    }
                    Label {
                        text: "·  " + app.sectionPages + " pages"
                              + (app.sectionIncluded ? "" : "  ·  left out of the export")
                        font.pixelSize: 13
                        color: app.sectionIncluded ? Theme.subtext : Theme.check
                    }
                    }
                    RowLayout {
                    spacing: 6
                    ActionButton {
                        objectName: "joinBeforeButton"
                        flat: true
                        visible: app.canJoinBefore
                        glyph: ""
                        text: "Join with the one before"
                        ToolTip.visible: hovered
                        ToolTip.delay: 500
                        ToolTip.text: "This is not a new chapter: its pages go to the end of the one before."
                        onClicked: app.mergeWithPrevious()
                    }
                    ActionButton {
                        flat: true
                        glyph: app.sectionIncluded ? "" : ""
                        text: app.sectionIncluded ? "Leave out" : "Export it"
                        onClicked: app.toggleIncluded()
                    }
                    }
                }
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
                    text: app.sectionShort
                    HoverHandler { id: whyOver }
                    ToolTip.visible: whyOver.hovered && app.sectionWhy !== app.sectionShort
                    ToolTip.delay: 500
                    ToolTip.text: app.sectionWhy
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
                caption: "Starts on page"
                fieldName: "startPageField"
                page: app.firstPage
                bookKey: app.bookKey
                onEarlier: app.nudgeStart(-1)
                onLater: app.nudgeStart(1)
                onMoveTo: function(p) { app.moveStartTo(p) }
            }
            Rectangle { Layout.fillHeight: true; width: 1; color: Theme.lineSoft }
            PageEdge {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 1
                caption: "Ends on page"
                fieldName: "endPageField"
                page: app.lastPage
                bookKey: app.bookKey
                onEarlier: app.nudgeEnd(-1)
                onLater: app.nudgeEnd(1)
                onMoveTo: function(p) { app.moveEndTo(p) }
            }
        }
    }
}
