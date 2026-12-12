import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The way through a book, in one line over the chapter list: 1 Check (the questions that
// wait for him), 2 Make (chapters, or chapters and their parts), 3 Export. It computes
// nothing: every count is the one the left panel and the ribbon show, and "Make" IS the
// Output tab's "Parts as files" (one setting, two places). Step 1 never blocks step 3:
// Export itself asks when questions are still open.
Rectangle {
    id: root
    objectName: "stepBar"
    signal go(int view)
    signal outputSettings()

    readonly property string noun: app.modeLabel === "Chapters" ? "Chapters" : "Papers"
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
    // one of the two answers of step 2
    component Choice: AbstractButton {
        id: choice
        property bool on: false
        property string tip: ""
        hoverEnabled: true
        focusPolicy: Qt.NoFocus
        implicitHeight: 24
        implicitWidth: choiceText.implicitWidth + 20
        opacity: enabled ? 1 : 0.5
        Accessible.role: Accessible.RadioButton
        Accessible.name: text
        Accessible.checked: on
        background: Rectangle {
            radius: 5
            color: choice.on ? Theme.accent : choice.hovered && choice.enabled ? Theme.hover : "transparent"
        }
        contentItem: Text {
            id: choiceText
            text: choice.text
            font.pixelSize: 13
            font.weight: choice.on ? Font.DemiBold : Font.Normal
            color: choice.on ? Theme.accentInk : Theme.text
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
        ToolTip.visible: hovered && tip !== ""
        ToolTip.delay: 500
        ToolTip.text: tip
    }

    // ---- the three steps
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
                    text: app.needsCount + (app.needsCount === 1 ? " question" : " questions")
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
                    ToolTip.text: app.questionsText + "\nClick to answer them (Ctrl+2). You can also export without."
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
                                                 : "Fixed for you: " + app.fixedCount
                    tip: "See what was checked and fixed, and undo any of it (Ctrl+3)"
                    onClicked: root.go(2)
                }
                Note {
                    objectName: "stepRescanLink"
                    visible: app.rescanCount > 0
                    door: true
                    text: "Rescan: " + app.rescanCount
                    tip: "Pages worth scanning again (Ctrl+4)"
                    onClicked: root.go(3)
                }
                Note {
                    visible: app.isChapterFile
                    text: "a chapter file: no page checks"
                }
            }
        }

        Item { Layout.fillWidth: true; Layout.maximumWidth: 60 }
        Gap {}
        Item { Layout.fillWidth: true; Layout.maximumWidth: 60 }

        Mark { number: 2 }
        ColumnLayout {
            spacing: 2
            Layout.alignment: Qt.AlignVCenter
            RowLayout {
                spacing: 8
                StepName { text: "Make" }
                Rectangle {
                    visible: !app.isChapterFile
                    implicitWidth: choices.implicitWidth + 4
                    implicitHeight: 28
                    radius: 6
                    color: Theme.sunken
                    border.color: Theme.line
                    Row {
                        id: choices
                        anchors.centerIn: parent
                        spacing: 2
                        Choice {
                            objectName: "makeChapters"
                            text: root.noun
                            on: !app.subsectionFiles || !app.canMakeParts
                            tip: app.canMakeParts ? "One PDF for each chapter.\nThe choice stays for every book until you change it."
                                 : "Papers are saved whole. One file or two for a paper and its marking scheme: Output tab, Names."
                            onClicked: if (app.subsectionFiles && app.canMakeParts) app.setSubsectionFiles(false)
                        }
                        Choice {
                            objectName: "makeParts"
                            visible: app.canMakeParts      // papers are saved whole: nothing to choose
                            text: root.noun + " + parts"
                            on: app.subsectionFiles && app.canMakeParts
                            tip: "Each chapter's parts (theory, MCQs, exercises…) are saved as PDFs of their own too, "
                                 + "in a folder named like the chapter. Parts Split+ is not sure of are added to the "
                                 + "questions in step 1.\nThe same as \"Parts as files\" on the Output tab; it stays "
                                 + "for every book until you change it."
                            onClicked: if (!app.subsectionFiles) app.setSubsectionFiles(true)
                        }
                    }
                }
                ActionButton {
                    objectName: "makeDrawParts"
                    visible: app.isChapterFile
                    implicitHeight: 28
                    text: "Draw its parts…"
                    onClicked: app.partsEditor.openFor(0)
                }
            }
            Note {
                objectName: "stepMakeNote"
                Layout.maximumWidth: 300
                text: app.makeText
                tip: truncated ? text : ""
            }
        }

        Item { Layout.fillWidth: true; Layout.maximumWidth: 60 }
        Gap {}
        Item { Layout.fillWidth: true; Layout.maximumWidth: 60 }

        Mark {
            objectName: "step3Mark"
            number: 3
            done: app.bookExportDone
        }
        ColumnLayout {
            spacing: 2
            Layout.alignment: Qt.AlignVCenter
            AccentButton {
                objectName: "stepExport"
                implicitHeight: 28
                font.pixelSize: 13
                text: app.exporting ? "Exporting " + Math.round(app.exportProgress * 100) + "%" : app.exportLabel
                enabled: app.exportEnabled
                focusPolicy: Qt.NoFocus
                ToolTip.visible: hovered && enabled
                ToolTip.delay: 500
                ToolTip.text: "Writes " + app.planSummary + " to " + app.exportTarget + "  (Ctrl+E)"
                onClicked: app.requestExport()
            }
            Note {
                objectName: "stepExportNote"
                Layout.maximumWidth: 200
                door: app.exportWhyNot === "" || app.exporting
                text: app.exportWhyNot !== "" && !app.exporting ? app.exportWhyNot
                      : (app.bookExportDone ? "Exported, " : "")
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
            text: "Answer the questions"
            keys: "Ctrl+2"
            enabled: root.asking
            onTriggered: root.go(1)
        }
        MenuEntry { text: "Review one at a time"; keys: "F9"; enabled: root.asking; onTriggered: app.startReview() }
        MenuEntry { text: "What was checked and fixed"; keys: "Ctrl+3"; onTriggered: root.go(2) }
        MenuEntry { text: "Rescan list"; keys: "Ctrl+4"; enabled: app.rescanCount > 0; onTriggered: root.go(3) }
        MenuLine {}
        MenuEntry {
            objectName: "stepMenuChapters"
            text: "Make " + root.noun.toLowerCase() + " only"
            enabled: app.canMakeParts && app.subsectionFiles
            onTriggered: app.setSubsectionFiles(false)
        }
        MenuEntry {
            objectName: "stepMenuParts"
            text: "Make " + root.noun.toLowerCase() + " and their parts"
            enabled: app.canMakeParts && !app.subsectionFiles
            onTriggered: app.setSubsectionFiles(true)
        }
        MenuLine {}
        MenuEntry {
            objectName: "stepMenuExport"
            text: app.exportLabel
            keys: "Ctrl+E"
            enabled: app.exportEnabled
            onTriggered: app.requestExport()
        }
        MenuEntry { objectName: "stepMenuOutput"; text: "Folder, names and size…"; onTriggered: root.outputSettings() }
        MenuEntry { text: "Open output folder"; onTriggered: app.openOutputFolder() }
    }
}
