import QtQuick
import QtQuick.Controls

// Up to three starts side by side, looked at and passed with one press. Above each page its number,
// name and page, ready to type in; the page itself opens the chapter alone.
Item {
    id: root
    objectName: "workLook"
    signal menuAsked(string key, var item, real x, real y)
    signal ask(string what)                  // "table"
    signal done()                            // the keys go back to the screen

    readonly property var work: app.work
    readonly property var look: work ? work.look : ({})
    readonly property var cards: look.cards || []
    readonly property var maps: ({turns: app.pageTurns, cleans: app.pageCleans, sources: app.pageSources, tilts: app.pageTilts})
    readonly property int cardH: Math.max(200, height - 105)
    readonly property int cardW: Math.round(Math.min((width - 26 - 24) / 3, cardH * 0.75))

    // For the keys of the screen: opens a box of the marked card. what: "name" | "number" | "page".
    function edit(what) {
        const c = slots.itemAt(look.focus || 0)
        if (c)
            c.edit(what)
    }
    // What is being typed is kept, on its own chapter, before the cards change.
    function leaveBoxes() {
        for (let i = 0; i < 3; ++i)
            if (slots.itemAt(i))
                slots.itemAt(i).leave()
    }
    function pageTyped() {
        for (let i = 0; i < 3; ++i)
            if (slots.itemAt(i) && slots.itemAt(i).pageTyped)
                return true
        return false
    }
    readonly property bool drawn: { let all = true; for (let i = 0; i < slots.count; ++i) { const c = slots.itemAt(i); if (c && c.one !== null && !c.pic.seen) all = false } return all }
    function indexOf(key) { return cards.findIndex(c => c.key === key) }
    function leave(act) { leaveBoxes(); root.done(); act() }

    Row {
        id: row
        anchors.horizontalCenter: parent.horizontalCenter
        y: 8
        spacing: 12
        Repeater {
            id: slots
            model: 3
            Item {
                id: card
                required property int index
                readonly property var one: root.cards[index] || null
                readonly property string key: one ? one.key : ""
                readonly property bool marked: one !== null && index === root.look.focus
                readonly property alias pic: pic
                readonly property bool pageTyped: page.changed
                objectName: "workCard_" + index
                visible: one !== null
                width: root.cardW
                height: 36 + root.cardH

                function edit(what) {
                    const box = what === "number" ? number : what === "page" ? page : name
                    if (box.visible)
                        box.edit()
                }
                function leave() {
                    for (const box of [number, name, page])
                        if (box.activeFocus)
                            box.focus = false
                }
                function mark() { if (!marked) root.work.cardFocus(index) }
                function nudge(by) { root.leave(() => { mark(); root.work.cardNudge(index, by) }) }

                Row {
                    id: boxes
                    height: 30
                    spacing: 4
                    WorkBox {
                        id: number
                        objectName: "workCardNumber_" + card.index
                        visible: !!card.one && !!card.one.canNumber
                        width: 36
                        plain: true
                        about: card.key
                        saved: card.one ? card.one.num || "" : ""
                        placeholderText: "no."
                        horizontalAlignment: Text.AlignHCenter
                        leftPadding: 2
                        rightPadding: 2
                        Accessible.name: "Number"
                        ToolTip.text: "Number"
                        ToolTip.visible: hovered && !activeFocus
                        ToolTip.delay: 600
                        onActiveFocusChanged: if (activeFocus) card.mark()
                        onSave: function(about, text) { const i = root.indexOf(about); if (i >= 0) root.work.cardNumber(i, text); else root.work.keepOn(about, "number", text) }
                        onDone: root.done()
                        onUndoAsked: { root.done(); root.work.undo() }
                        onRedoAsked: { root.done(); root.work.redo() }
                    }
                    WorkBox {
                        id: name
                        objectName: "workCardName_" + card.index
                        width: card.width - (number.visible ? 40 : 0) - 48 - 56 - 12
                        plain: true
                        about: card.key
                        saved: card.one ? card.one.title || "" : ""
                        font.weight: Font.DemiBold
                        Accessible.name: "Name"
                        ToolTip.text: text
                        ToolTip.visible: hovered && !activeFocus && contentWidth > width - 14
                        ToolTip.delay: 600
                        onActiveFocusChanged: if (activeFocus) card.mark()
                        onSave: function(about, text) { const i = root.indexOf(about); if (i >= 0) root.work.cardRename(i, text); else root.work.keepOn(about, "name", text) }
                        onDone: root.done()
                        onUndoAsked: { root.done(); root.work.undo() }
                        onRedoAsked: { root.done(); root.work.redo() }
                    }
                    WorkBox {
                        id: page
                        objectName: "workCardPage_" + card.index
                        width: 48
                        plain: true
                        about: card.key
                        saved: card.one ? String(card.one.page) : ""
                        font.weight: Font.DemiBold
                        horizontalAlignment: Text.AlignHCenter
                        leftPadding: 2
                        rightPadding: 2
                        inputMethodHints: Qt.ImhDigitsOnly
                        Accessible.name: "Starts on page"
                        ToolTip.text: "Starts on page"
                        ToolTip.visible: hovered && !activeFocus
                        ToolTip.delay: 600
                        onActiveFocusChanged: if (activeFocus) card.mark()
                        onSave: function(about, text) { const i = root.indexOf(about); if (i >= 0) refused = root.work.cardPage(i, text) === false }
                        showsFirst: true
                        onDone: root.done()
                        onUndoAsked: { root.done(); root.work.undo() }
                        onRedoAsked: { root.done(); root.work.redo() }
                    }
                    WorkButton {
                        objectName: "workCardEarlier_" + card.index
                        compact: true
                        y: 1
                        iconName: "left"
                        tip: "Starts a page earlier (Ctrl+Left)"
                        onClicked: card.nudge(-1)
                    }
                    WorkButton {
                        objectName: "workCardLater_" + card.index
                        compact: true
                        y: 1
                        iconName: "right"
                        tip: "Starts a page later (Ctrl+Right)"
                        onClicked: card.nudge(1)
                    }
                }
                WorkThumb {
                    id: pic
                    y: 36
                    width: root.cardW
                    height: root.cardH
                    page: card.one ? card.one.page || 0 : 0
                    maps: root.maps
                    live: root.visible && root.width > 0 && root.height > 0 && card.one !== null
                    wait: card.index > 0 && slots.itemAt(card.index - 1) !== null && slots.itemAt(card.index - 1).pic.busy
                    leftOut: !!card.one && !!card.one.leftOut
                    ring: card.marked ? 2 : 0
                    blank: "There is no page to show here."
                    readonly property real cutAt: card.one ? card.one.y || 0 : 0

                    // a start part-way down: what belongs to the chapter before is greyed
                    Rectangle { visible: pic.cutAt > 0; width: parent.width; height: Math.round(pic.cutAt * parent.height); color: "#473c4448" }
                    Rectangle {
                        objectName: "workCardLine_" + card.index
                        visible: pic.cutAt > 0
                        x: -6
                        y: Math.round(pic.cutAt * parent.height) - 1
                        width: parent.width + 12
                        height: 2
                        color: Press.cut
                    }
                    Rectangle {
                        visible: pic.leftOut
                        anchors.centerIn: parent
                        width: outWords.implicitWidth + 24
                        height: 28
                        radius: 14
                        color: Press.raised
                        border.color: Press.line
                        Text { id: outWords; anchors.centerIn: parent; text: "Not saved"; font.family: Press.font; font.pixelSize: Press.small; font.weight: Font.DemiBold; color: Press.ink }
                    }
                    MouseArea {
                        id: opens
                        objectName: "workCardPaper_" + card.index
                        property string downKey: ""  // the chapter it showed when the button went down
                        anchors.fill: parent
                        hoverEnabled: true
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        cursorShape: Qt.PointingHandCursor
                        Accessible.role: Accessible.Button
                        Accessible.name: "Open " + (card.one ? card.one.title : "")
                        ToolTip.text: "Open it: the page before, its parts and every correction"
                        ToolTip.visible: containsMouse && !pressed
                        ToolTip.delay: 1200
                        onPressed: downKey = card.key
                        onDoubleClicked: {}
                        onClicked: function(ev) {
                            const key = downKey, right = ev.button === Qt.RightButton, x = ev.x, y = ev.y
                            root.leave(() => {
                                const i = root.indexOf(key)
                                if (i < 0)
                                    return
                                if (!right)
                                    return root.work.cardOpen(i)
                                root.work.cardFocus(i)
                                root.menuAsked(key, opens, x, y)
                            })
                        }
                    }
                }
            }
        }
    }

    // ---- the foot
    Item {
        x: 13
        width: parent.width - 26
        y: 8 + 36 + root.cardH + 9
        height: 40
        Row {
            id: ways
            spacing: 4
            anchors.verticalCenter: parent.verticalCenter
            WorkButton { objectName: "workLookTable"; look: "quiet"; iconName: "table"; text: "Show the table"; keys: "Tab"; onClicked: root.leave(() => root.ask("table")) }
            WorkButton { objectName: "workBack"; look: "quiet"; iconName: "left"; text: "Back"; keys: "PgUp"; enabled: !!root.look.canBack; onClicked: root.leave(() => root.work.lookBack()) }
        }
        Text {
            objectName: "workSaid"
            readonly property real from: ways.width + 12
            readonly property real room: parent.width - from - all.width - 12
            width: Math.min(implicitWidth, room)
            x: Math.max(from, Math.min((parent.width - width) / 2, from + room - width))
            anchors.verticalCenter: parent.verticalCenter
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            maximumLineCount: 2
            elide: Text.ElideRight
            text: root.look.said || ""
            font.family: Press.font
            font.pixelSize: Press.small
            color: Press.ink2
        }
        WorkButton {
            id: all
            objectName: "workAll"
            property double last: 0          // a double press must not pass three he has not seen
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            look: "main"
            text: !root.look.yes ? "" : root.drawn ? root.look.yes : root.cards.length > 1 ? "Drawing the pages…" : "Drawing the page…"
            keys: root.drawn ? "Enter" : ""
            visible: text !== ""
            onClicked: {
                if (Date.now() - last < 400 || !root.drawn)
                    return
                const shows = root.pageTyped()       // a page he typed is shown first: the next press passes them
                root.leave(() => { if (!shows) root.work.yes() })
                last = Date.now()
            }
        }
    }
}
