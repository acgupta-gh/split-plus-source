import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// ONE notice bar over the chapter list (2.10, "B: one notice bar"). It used to be up to five
// banners stacked one above the other, so the list jumped down and up as they came and went.
// Now there is one bar of fixed height that shows one notice at a time, the most important
// first: a problem, then "chapters do not add up", then the join suggestion, then "learned",
// then the parts line. Several at once: "1 of 3" and < > buttons (or right-click, Next notice).
// Each notice keeps its own words, colour and buttons. With none, the bar takes no room.
Rectangle {
    id: bar
    objectName: "noticeBar"

    // what is there now, in order of importance
    readonly property var kinds: {
        const l = []
        if (app.problem !== "")
            l.push("problem")
        if (app.mismatchText !== "")
            l.push("mismatch")
        if (app.joinSuggestion !== "")
            l.push("join")
        if (app.learnedText !== "")
            l.push("learned")
        if (app.bookPartsText !== "")
            l.push("parts")
        return l
    }
    readonly property int count: kinds.length
    property int index: 0
    readonly property int at: Math.min(index, Math.max(0, count - 1))
    readonly property string kind: kinds.length > 0 ? (kinds[Math.min(index, kinds.length - 1)] || "") : ""

    // a notice that comes or goes puts the most important one in front again (a problem that
    // turns up must not hide behind the notice he happened to be reading)
    // (compared as words: the list itself is made anew on every refresh, even when the same)
    readonly property string kindKey: kinds.join(",")
    onKindKeyChanged: index = 0
    function next() { if (count > 1) index = (at + 1) % count }
    function previous() { if (count > 1) index = (at - 1 + count) % count }

    visible: count > 0
    Layout.fillWidth: true
    implicitHeight: 44
    radius: 6
    color: kind === "problem" ? Theme.badSoft
           : kind === "mismatch" ? Theme.checkSoft
           : kind === "parts" ? "transparent" : Theme.accentSoft

    TapHandler {
        acceptedButtons: Qt.RightButton
        onTapped: function(ep) { noticeMenu.popup(bar, ep.position.x, ep.position.y) }
    }

    AppMenu {
        id: noticeMenu
        objectName: "noticeMenu"
        MenuEntry {
            objectName: "noticeMenuJoin"
            text: "Join them…"
            visible: bar.kind === "join"
            height: visible ? implicitHeight : 0
            onTriggered: app.acceptJoinSuggestion()
        }
        MenuEntry {
            objectName: "noticeMenuNotParts"
            text: "Not parts"
            visible: bar.kind === "join"
            height: visible ? implicitHeight : 0
            onTriggered: app.dismissJoinSuggestion()
        }
        MenuEntry {
            objectName: "noticeMenuTable"
            text: "Type the start pages…"
            visible: bar.kind === "mismatch"
            height: visible ? implicitHeight : 0
            onTriggered: app.chapterTable.open()
        }
        MenuEntry {
            objectName: "noticeMenuUndoLearned"
            text: "Undo learned"
            visible: bar.kind === "learned"
            height: visible ? implicitHeight : 0
            onTriggered: app.undoLearned()
        }
        MenuEntry {
            objectName: "noticeMenuNext"
            text: "Next notice"
            enabled: bar.count > 1
            onTriggered: bar.next()
        }
        MenuEntry {
            objectName: "noticeMenuPrevious"
            text: "Previous notice"
            enabled: bar.count > 1
            onTriggered: bar.previous()
        }
    }

    // "1 of 3" and the two arrows, only when there is more than one notice
    RowLayout {
        id: pager
        objectName: "noticePager"
        visible: bar.count > 1
        anchors { right: parent.right; rightMargin: 6; verticalCenter: parent.verticalCenter }
        spacing: 2
        Label {
            objectName: "noticeCounter"
            text: (bar.at + 1) + " of " + bar.count
            font.pixelSize: 12
            color: Theme.subtext
            Layout.rightMargin: 4
        }
        ActionButton {
            objectName: "noticePrevious"
            flat: true
            text: "<"
            implicitWidth: 32
            leftPadding: 4
            rightPadding: 4
            ToolTip.visible: hovered
            ToolTip.text: "Previous notice"
            onClicked: bar.previous()
        }
        ActionButton {
            objectName: "noticeNext"
            flat: true
            text: ">"
            implicitWidth: 32
            leftPadding: 4
            rightPadding: 4
            ToolTip.visible: hovered
            ToolTip.text: "Next notice"
            onClicked: bar.next()
        }
    }

    // the notice itself, left of the pager
    Item {
        id: body
        anchors { left: parent.left; top: parent.top; bottom: parent.bottom
                  right: pager.visible ? pager.left : parent.right }

        // join suggestion: two buttons
        RowLayout {
            objectName: "joinSuggestBar"
            visible: bar.kind === "join"
            anchors { fill: parent; leftMargin: 12; rightMargin: 6 }
            spacing: 8
            Icon { glyph: "\ue71b"; size: 14; color: Theme.accent }
            Label {
                Layout.fillWidth: true
                text: app.joinSuggestion
                elide: Text.ElideMiddle
                font.pixelSize: 13
                color: Theme.accent
            }
            ActionButton {
                objectName: "joinSuggestButton"
                flat: true
                text: "Join them…"
                onClicked: app.acceptJoinSuggestion()
            }
            ActionButton {
                objectName: "joinSuggestNo"
                flat: true
                text: "Not parts"
                onClicked: app.dismissJoinSuggestion()
            }
        }

        // the parts line: words only
        Label {
            objectName: "partsNotice"
            visible: bar.kind === "parts"
            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 2 }
            text: app.bookPartsText
            elide: Text.ElideMiddle
            font.pixelSize: 12
            color: Theme.subtext
        }

        // the chapters do not add up: one button
        RowLayout {
            objectName: "mismatchBar"
            visible: bar.kind === "mismatch"
            anchors { fill: parent; leftMargin: 12; rightMargin: 6 }
            spacing: 8
            Label {
                objectName: "mismatchLabel"
                Layout.fillWidth: true
                text: "The chapters do not add up. " + app.mismatchText
                elide: Text.ElideRight
                font.pixelSize: 13
                color: Theme.check
                ToolTip.visible: mismatchHover.hovered && truncated
                ToolTip.text: app.mismatchText
                HoverHandler { id: mismatchHover }
            }
            ActionButton {
                objectName: "mismatchTableButton"
                text: "Type the start pages…"
                onClicked: app.chapterTable.open()
            }
        }

        // learned from his earlier fixes: Undo learned
        RowLayout {
            objectName: "learnedBar"
            visible: bar.kind === "learned"
            anchors { fill: parent; leftMargin: 12; rightMargin: 6 }
            spacing: 8
            Icon { glyph: "\ue82f"; size: 14; color: Theme.accent }
            Label {
                Layout.fillWidth: true
                text: app.learnedText
                elide: Text.ElideRight
                font.pixelSize: 13
                color: Theme.accent
            }
            ActionButton {
                objectName: "undoLearnedButton"
                flat: true
                text: "Undo learned"
                onClicked: app.undoLearned()
            }
        }

        // a problem with the plan: words only, up to two lines
        Label {
            objectName: "problemNotice"
            visible: bar.kind === "problem"
            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 12 }
            text: app.problem
            wrapMode: Text.WordWrap
            maximumLineCount: 2
            elide: Text.ElideRight
            font.pixelSize: 13
            color: Theme.bad
            ToolTip.visible: problemHover.hovered && truncated
            ToolTip.text: app.problem
            HoverHandler { id: problemHover }
        }
    }
}
