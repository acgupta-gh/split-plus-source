import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The way through a book, in one line over the chapter list: 1 Check (the questions that
// wait for him, and Review: every chapter large), 2 Export (the chapters, or the chapters
// and their parts: two buttons). It computes nothing: every count is the one the left panel
// and the ribbon show. The blue button is the one Ctrl+E presses; which one is blue is the
// Output tab's "Parts as files" (one setting, two places) or part lines he drew.
// Step 1 never blocks step 2: Export itself asks when questions are still open.
Rectangle {
    id: root
    objectName: "stepBar"
    signal go(int view)
    signal outputSettings()

    readonly property bool asking: app.needsCount > 0

    implicitHeight: 62
    radius: 8
    color: Theme.card
    border.color: Theme.line

    // ---- its pieces
    // the step's number in a circle; a tick once there is nothing left to do in it
    component Mark: Rectangle {
        property int number: 1
        property bool done: false
        property color tint: Theme.accent
        implicitWidth: 26
        implicitHeight: 26
        radius: 13
        color: done ? Theme.sure : tint
        Text {
            visible: !parent.done
            anchors.centerIn: parent
            text: parent.number
            font.pixelSize: 14
            font.weight: Font.DemiBold
            color: Theme.accentInk
        }
        Icon { visible: parent.done; anchors.centerIn: parent; glyph: ""; size: 12; color: Theme.accentInk }
    }
    component StepName: Label {
        font.pixelSize: 14
        font.weight: Font.DemiBold
        color: Theme.text
    }
    // the small line under a step: plain words, or a door to another place (underlined on hover)
    component Note: Label {
        id: note
        property bool door: false
        property string tip: ""
        signal clicked()
        font.pixelSize: 12
        font.underline: door && noteMouse.containsMouse
        color: door && noteMouse.containsMouse ? Theme.accent : Theme.subtext
        elide: Text.ElideRight
        ToolTip.visible: noteMouse.containsMouse && tip !== ""
        ToolTip.delay: 500
        ToolTip.text: tip
        MouseArea {
            id: noteMouse
            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: note.door ? Qt.LeftButton : Qt.NoButton
            cursorShape: note.door ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: note.clicked()
        }
    }
    component Gap: Icon {
        glyph: ""
        size: 11
        color: Theme.faint
        Layout.alignment: Qt.AlignVCenter
    }
    // one of the two export buttons: blue = the one Ctrl+E presses
    component Go: AbstractButton {
        id: go
        property bool on: false
        property string tip: ""
        hoverEnabled: true
        focusPolicy: Qt.NoFocus
        implicitHeight: 30
        implicitWidth: goText.implicitWidth + 28
        background: Rectangle {
            radius: 6
            color: !go.enabled ? Theme.press
                   : go.on ? (go.down ? Theme.accentPress : go.hovered ? Theme.accentHover : Theme.accent)
                   : (go.down ? Theme.press : go.hovered ? Theme.hover : Theme.card)
            border.color: go.on || !go.enabled ? "transparent" : Theme.accent
        }
        contentItem: Text {
            id: goText
            text: go.text
            font.pixelSize: 13
            font.weight: Font.DemiBold
            color: !go.enabled ? Theme.faint : go.on ? Theme.accentInk : Theme.accent
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
        HoverHandler { id: over }            // a greyed button still says why
        ToolTip.visible: over.hovered && tip !== ""
        ToolTip.delay: 500
        ToolTip.text: tip
    }

    // ---- the two steps
    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 14
        anchors.rightMargin: 14
        spacing: 10

        Mark {
            objectName: "step1Mark"
            number: 1
            done: !root.asking && !app.checkingPages
            tint: root.asking ? Theme.check : Theme.faint
        }
        ColumnLayout {
            spacing: 2
            Layout.alignment: Qt.AlignVCenter
            RowLayout {
                spacing: 8
                StepName { text: "Check" }
                AbstractButton {
                    id: questions
                    objectName: "stepQuestions"
                    visible: root.asking
                    hoverEnabled: true
                    focusPolicy: Qt.NoFocus
                    implicitHeight: 24
                    implicitWidth: qRow.implicitWidth + 18
                    text: words.needs + ": " + app.needsCount
                    Accessible.name: text
                    background: Rectangle {
                        radius: 5
                        color: questions.hovered ? Theme.hover : Theme.checkSoft
                        border.color: Theme.check
                    }
                    contentItem: Item {
                        Row {
                            id: qRow
                            anchors.centerIn: parent
                            spacing: 6
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: questions.text
                                font.pixelSize: 13
                                font.weight: Font.DemiBold
                                color: Theme.check
                            }
                            Icon { anchors.verticalCenter: parent.verticalCenter; glyph: ""; size: 9; color: Theme.check }
                        }
                    }
                    ToolTip.visible: hovered
                    ToolTip.delay: 500
                    ToolTip.text: app.questionsText + "\nClick to open " + words.needs + " (Ctrl+3). You can also export without."
                    onClicked: root.go(1)
                }
                Label {
                    objectName: "stepNothing"
                    visible: !root.asking
                    text: app.checkingPages ? "nothing so far" : "nothing to answer"
                    font.pixelSize: 13
                    color: app.checkingPages ? Theme.subtext : Theme.sure
                }
            }
            RowLayout {
                spacing: 12
                Note {
                    objectName: "stepChecking"
                    visible: app.checkingPages
                    text: "Checking pages " + Math.round(app.qualityProgress * 100) + "%"
                    color: Theme.accent
                }
                Note {
                    objectName: "stepFixedLink"
                    visible: !app.checkingPages && (app.fixCount > 0 || app.checkedText !== "")
                    door: true
                    text: app.checkedText !== "" ? app.checkedText + ", " + app.fixedCount + " fixed"
                                                 : words.fixed + ": " + app.fixedCount
                    tip: "See what was checked and fixed, and undo any of it (Ctrl+6)"
                    onClicked: root.go(2)
                }
                Note {
                    objectName: "stepRescanLink"
                    visible: app.rescanCount > 0
                    door: true
                    text: words.rescan + ": " + app.rescanCount
                    tip: "Pages worth scanning again (Ctrl+7)"
                    onClicked: root.go(3)
                }
                Note {
                    visible: app.isChapterFile
                    text: "a chapter file: no page checks"
                }
            }
        }

        ActionButton {
            objectName: "stepReview"
            implicitHeight: 30
            Layout.alignment: Qt.AlignVCenter
            text: words.review + " (F9)"
            focusPolicy: Qt.NoFocus
            ToolTip.visible: hovered
            ToolTip.delay: 500
            ToolTip.text: "Go through the " + (app.modeLabel === "Chapters" ? "chapters" : "papers") + " one by one, the pages large: answer the questions,\nput a start or a name right, and click where each part begins."
            onClicked: app.partsEditor.openSelected()
            visible: !app.isChapterFile
        }

        Item { Layout.fillWidth: true; Layout.maximumWidth: 60 }
        Gap {}
        Item { Layout.fillWidth: true; Layout.maximumWidth: 60 }

        Mark {
            objectName: "step2Mark"
            number: 2
            done: app.bookExportDone
        }
        ColumnLayout {
            spacing: 2
            Layout.alignment: Qt.AlignVCenter
            RowLayout {
                spacing: 8
                ActionButton {
                    objectName: "makeDrawParts"
                    visible: app.isChapterFile
                    implicitHeight: 30
                    text: "Draw its parts…"
                    onClicked: app.partsEditor.openFor(0)
                }
                Label {
                    visible: app.exporting
                    text: app.exportStage === "Stopping…" ? "Stopping…" : "Exporting " + Math.round(app.exportProgress * 100) + "%"
                    font.pixelSize: 14
                    font.weight: Font.DemiBold
                    color: Theme.accent
                    Layout.preferredHeight: 30
                    verticalAlignment: Text.AlignVCenter
                }
                Go {
                    objectName: "stepExport"
                    visible: !app.exporting
                    on: !app.partsChosen
                    text: app.exportChaptersText
                    enabled: app.exportEnabled
                    tip: !enabled ? app.exportWhyNot
                         : app.isChapterFile ? "Writes " + app.planSummary + " to " + app.exportTarget + "  (Ctrl+E)"
                         : (app.canMakeParts ? "One PDF for each chapter, nothing else." : "Papers are saved whole. One file or two for a paper and its marking scheme: Output tab, Names.")
                           + "\nTo " + app.exportTarget + (on ? "  (Ctrl+E)" : "")
                    onClicked: app.exportAs(app.isChapterFile)
                }
                Go {
                    objectName: "stepExportParts"
                    visible: !app.exporting && app.canMakeParts      // papers are saved whole: nothing to choose
                    on: app.partsChosen
                    text: app.exportPartsText
                    enabled: app.exportEnabled && app.canExportParts
                    tip: app.exportPartsTip + (enabled ? "\nTo " + app.exportTarget + (on ? "  (Ctrl+E)" : "") : "")
                    onClicked: app.exportAs(true)
                }
            }
            Note {
                objectName: "stepExportNote"
                Layout.maximumWidth: 420
                door: app.exportWhyNot === "" || app.exporting
                text: app.exportWhyNot !== "" && !app.exporting ? app.exportWhyNot
                      : (app.exportedText !== "" ? app.exportedText + ", " : "")
                        + (app.outputFolder !== "" ? "to " + app.outputFolder : "to a folder beside the book")
                tip: app.exportWhyNot !== "" && !app.exporting ? app.exportWhyNot
                     : "This book goes to: " + app.exportTarget + "\nClick for the folder, names and size (Output tab)"
                onClicked: root.outputSettings()
            }
        }
        Item { Layout.fillWidth: true; Layout.horizontalStretchFactor: 3 }
    }

    // right-click anywhere on the bar: what its buttons do
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.RightButton
        onClicked: function(m) { stepMenu.popup(root, m.x, m.y) }
    }
    AppMenu {
        id: stepMenu
        objectName: "stepMenu"
        MenuEntry {
            objectName: "stepMenuAnswer"
            text: words.needs
            keys: "Ctrl+3"
            enabled: root.asking
            onTriggered: root.go(1)
        }
        MenuEntry { objectName: "stepMenuReview"; text: words.review; keys: "F9"; onTriggered: app.partsEditor.openSelected() }
        MenuEntry { text: "What was checked and fixed"; keys: "Ctrl+6"; onTriggered: root.go(2) }
        MenuEntry { text: words.rescan; keys: "Ctrl+7"; enabled: app.rescanCount > 0; onTriggered: root.go(3) }
        MenuLine {}
        MenuEntry {
            objectName: "stepMenuChapters"
            text: app.exportChaptersText
            keys: app.partsChosen ? "" : "Ctrl+E"
            enabled: app.exportEnabled
            onTriggered: app.exportAs(app.isChapterFile)
        }
        MenuEntry {
            objectName: "stepMenuParts"
            text: app.canMakeParts ? app.exportPartsText : "Export chapters + parts"
            keys: app.partsChosen ? "Ctrl+E" : ""
            enabled: app.exportEnabled && app.canExportParts
            onTriggered: app.exportAs(true)
        }
        MenuEntry { objectName: "stepMenuOutput"; text: "Folder, names and size…"; onTriggered: root.outputSettings() }
        MenuEntry { text: "Open output folder"; onTriggered: app.openOutputFolder() }
    }
}
