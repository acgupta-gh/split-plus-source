import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// "Needs you": only the real doubts of the selected book. Look-alikes are one question
// ("Does a chapter start on each of these pages?"), each page shown with Yes and No, and one
// button answers them all. A click on a page shows it large (Review).
Item {
    id: root
    objectName: "needsView"

    // Right-click on a doubt (or the Menu key / Shift+F10 on the open one): the doubt is
    // opened first, so its answers act on it and on no other. A chapter start in doubt has
    // the chapter's answers; a page, a part or a possible start has its own two.
    // A click right after an answer is the second half of a double click: the next card has
    // slid under the pointer, and it was not the one meant.
    property double answeredAt: 0
    function once(answer) {
        const now = Date.now()
        if (now - answeredAt < 400) return
        answeredAt = now
        answer()
    }

    function openNeedMenu(i, atRow, at, x, y) {
        app.selectNeed(i)
        const menu = app.needKind === "section" ? sectionNeedMenu : otherNeedMenu
        if (at) {
            menu.popup(at, x, y)
            return
        }
        if (atRow) {
            const it = cardOf(i)
            if (it) {
                menu.popup(it, 40, Math.min(it.height - 6, 200))
                return
            }
        }
        menu.popup()
    }

    AppMenu {
        id: sectionNeedMenu
        objectName: "sectionNeedMenu"
        MenuEntry { objectName: "needMenuLooksRight"; text: "Yes, it starts here"; keys: "Ctrl+Enter"; onTriggered: app.markLooksRight() }
        MenuEntry {
            objectName: "needMenuNotAStart"
            text: "No, join it to the one before"
            enabled: app.canJoinBefore
            onTriggered: app.mergeWithPrevious()
        }
        MenuEntry {
            objectName: "needMenuOther"
            visible: app.needOther > 0
            height: visible ? implicitHeight : 0
            text: "It starts on p. " + app.needOther
            onTriggered: app.startElsewhere(app.selectedNeed)
        }
        MenuLine {}
        MenuEntry { text: "Start a page earlier"; keys: "Ctrl+Left"; onTriggered: app.nudgeStart(-1) }
        MenuEntry { text: "Start a page later"; keys: "Ctrl+Right"; onTriggered: app.nudgeStart(1) }
        MenuLine {}
        MenuEntry { objectName: "needMenuInChapters"; text: "Show in Chapters"; keys: "Ctrl+1"; onTriggered: app.goToPlace(0) }
        MenuEntry { text: words.review; keys: "F9"; onTriggered: app.startReview() }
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
            text: app.reviewAcceptText !== "" ? app.reviewAcceptText : "Nothing to change"
            enabled: app.needAction !== ""
            onTriggered: app.acceptDoubtHere()
        }
        MenuEntry {
            objectName: "needMenuLeave"
            text: app.reviewRejectText
            onTriggered: app.dismissDoubtHere()
        }
        MenuEntry {
            objectName: "needMenuLeft"
            visible: app.needKind === "page"
            height: visible ? implicitHeight : 0
            text: "Turn left"
            keys: "Ctrl+Shift+R"
            onTriggered: app.reviewTurn(270)
        }
        MenuEntry {
            objectName: "needMenuRight"
            visible: app.needKind === "page"
            height: visible ? implicitHeight : 0
            text: "Turn right"
            keys: "Ctrl+R"
            onTriggered: app.reviewTurn(90)
        }
        MenuEntry {
            objectName: "needMenuStraighten"
            visible: app.needKind === "page" && app.needWhy.startsWith("Page is tilted")
            height: visible ? implicitHeight : 0
            text: "Straighten by hand…"
            onTriggered: app.straightenOpen(app.needPage)
        }
        MenuLine {}
        MenuEntry {
            objectName: "needMenuAllPages"
            text: "Show in All pages"
            enabled: app.needPage > 0
            onTriggered: app.showInAllPages(app.needPage)
        }
        MenuEntry { text: words.review; keys: "F9"; onTriggered: app.startReview() }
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
            title: words.needs
            subtitle: !app.hasBook ? "Pick a book on the left."
                    : !app.hasPlan ? app.bookShort + ": doubts show up here once its chapters are found."
                    : app.bookShort + "  ·  " + (app.needsCount === 0 ? "nothing to decide"
                    : app.needsCount + " to decide. Click a page to see it large.")
            ActionButton {
                objectName: "needsBack"
                visible: app.hasPlan && app.needsCount > 0
                text: "Back to chapters"
                ToolTip.visible: hovered
                ToolTip.text: "The rest can wait: make and export are over the chapter list (Ctrl+1)"
                onClicked: app.goToPlace(0)
            }
            ActionButton {
                objectName: "needUndo"
                visible: app.hasPlan
                text: "Undo"
                enabled: app.undoText !== ""
                ToolTip.visible: hovered && enabled
                ToolTip.text: app.undoText + " (Ctrl+Z)"
                onClicked: app.undoEdit()
            }
            ActionButton {
                objectName: "needReview"
                visible: app.needsCount > 0
                text: words.review
                ToolTip.visible: hovered
                ToolTip.text: "Each page large, answered with the keys (F9)"
                onClicked: app.startReview()
            }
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
                     : app.checkingPages ? "No questions so far" : "No questions"
                body: !app.hasPlan ? "" : app.checkingPages ? "Pages are still being checked in the background."
                                                            : "This book is ready to export."
                // the way on from step 1: the bar with 2 Make and 3 Export is over the chapter list
                AccentButton {
                    objectName: "needsNextStep"
                    visible: app.hasPlan
                    text: "Next: export"
                    onClicked: app.goToPlace(0)
                }
            }
        }

        // the questions, look-alikes together: one question, its pages as cards, one button for all
        Flickable {
            id: scroller
            objectName: "needsPanel"
            visible: app.needsCount > 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentHeight: groupsCol.implicitHeight + 8
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            readonly property int columns: Math.max(2, Math.floor((width - 12) / 300))
            readonly property real cardWidth: Math.floor((width - 14 - (columns - 1) * 10) / columns)

            Column {
                id: groupsCol
                objectName: "needsList"
                width: parent.width - 14
                spacing: 18
                Repeater {
                    id: groupsRep
                    model: app.needGroups
                    delegate: Column {
                        id: grp
                        required property string modelData
                        readonly property var w: app.needWords[modelData] || ({})
                        readonly property int n: w.count || 0
                        readonly property alias cards: cardsRep
                        objectName: "needGroup_" + modelData
                        width: groupsCol.width
                        spacing: 8
                        visible: n > 0
                        RowLayout {
                            width: parent.width
                            spacing: 12
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 1
                                Label {
                                    objectName: "needQuestion"
                                    Layout.fillWidth: true
                                    text: (grp.w.question || "") + (grp.n > 1 ? "  (" + grp.n + ")" : "")
                                    elide: Text.ElideRight
                                    font.pixelSize: 16
                                    font.weight: Font.DemiBold
                                    color: Theme.text
                                }
                                Label {
                                    Layout.fillWidth: true
                                    text: grp.w.help || ""
                                    elide: Text.ElideRight
                                    font.pixelSize: 13
                                    color: Theme.subtext
                                }
                            }
                            AccentButton {
                                objectName: "needAnswerAll"
                                visible: grp.n > 1 && (grp.w.allYes || "") !== ""
                                text: grp.w.all || ""
                                onClicked: root.once(() => app.answerGroup(grp.modelData))
                            }
                            ActionButton {        // "No to all", "Leave all": a plain button, not the main answer
                                objectName: "needLeaveAll"
                                visible: grp.n > 1 && (grp.w.allYes || "") === "" && (grp.w.all || "") !== ""
                                text: grp.w.all || ""
                                onClicked: root.once(() => app.answerGroup(grp.modelData))
                            }
                        }
                        Flow {
                            width: parent.width
                            spacing: 10
                            Repeater {
                                id: cardsRep
                                model: app.needCards(grp.modelData)
                                delegate: NeedCard {
                                    objectName: "needCard_" + needIndex
                                    width: scroller.cardWidth
                                    yesText: grp.w.yes || ""
                                    noText: grp.w.no || ""
                                    wholePage: grp.modelData === "turn" || grp.modelData === "look" || grp.modelData === "way"
                                    askTurn: grp.modelData === "way"
                                    once: root.once
                                    problem: grp.modelData === "problem"
                                    onMenuAsked: function(at, x, y) { root.openNeedMenu(needIndex, false, at, x, y) }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // the card of question i, scrolled into view
    function cardOf(i) {
        for (let g = 0; g < groupsRep.count; g++) {
            const cards = groupsRep.itemAt(g).cards
            for (let k = 0; k < cards.count; k++) {
                const c = cards.itemAt(k)
                if (c && c.needIndex === i) {
                    const y = c.mapToItem(groupsCol, 0, 0).y
                    if (y < scroller.contentY || y + c.height > scroller.contentY + scroller.height)
                        scroller.contentY = Math.max(0, Math.min(y - 50, scroller.contentHeight - scroller.height))
                    return c
                }
            }
        }
        return null
    }
}
