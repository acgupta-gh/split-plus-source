import QtQuick
import QtQuick.Controls

// The parts of one chapter side by side: the strip of the page where each begins, its name and its
// pages. One press passes them all; a press on a strip opens that part alone, and he comes back here.
Item {
    id: root
    objectName: "workPartsCheck"
    signal menuAsked(string key, var item, real x, real y)
    signal ask(string what)                  // "table"
    signal done()                            // the keys go back to the screen

    readonly property var work: app.work
    readonly property var look: work ? work.partsLook || ({}) : ({})
    readonly property var cards: look.cards || []
    readonly property var notes: look.notes || []
    readonly property var maps: ({turns: app.pageTurns, cleans: app.pageCleans, sources: app.pageSources, tilts: app.pageTilts})
    readonly property int cols: 3
    readonly property int rowsOf: Math.max(1, Math.ceil(cards.length / cols))
    readonly property int cardW: Math.floor((width - 26 - 24 - 12) / cols)
    readonly property int nameH: 32
    readonly property int stripH: Math.max(96, Math.min(230, Math.floor(flick.height / rowsOf) - nameH - 12))
    property int pool: 0                     // strips are kept, and grow in number only: a press never loses the one under it
    onCardsChanged: { if (cards.length > pool) pool = Math.ceil(cards.length / 6) * 6; Qt.callLater(bring) }
    Component.onCompleted: { pool = Math.max(6, Math.ceil(cards.length / 6) * 6); Qt.callLater(bring) }
    readonly property string chapter: look.key || ""
    onChapterChanged: flick.contentY = 0     // another chapter is read from its top
    readonly property bool more: flick.contentHeight - flick.height - flick.contentY > 6
    readonly property bool drawn: { let all = true; for (let i = 0; i < slots.count; ++i) { const c = slots.itemAt(i); if (c && c.inSight && !c.pic.seen) all = false } return all }

    function edit(what) {
        const c = slots.itemAt(look.focus || 0)
        if (c && c.one !== null && what === "name")
            c.edit()
    }
    function leaveBoxes() {
        for (let i = 0; i < slots.count; ++i)
            if (slots.itemAt(i))
                slots.itemAt(i).leave()
    }
    function leave(act) { leaveBoxes(); root.done(); act() }
    function indexOf(key) { return cards.findIndex(c => c.key === key) }
    // Enter never passes parts he has not seen: it shows the rest first.
    function scrollOn() {
        if (!more)
            return false
        flick.contentY = Math.min(flick.contentHeight - flick.height, flick.contentY + Math.max(60, flick.height - 40))
        return true
    }
    function bring() {                       // the marked one is in sight
        const c = slots.itemAt(look.focus || 0)
        if (!c || c.one === null)
            return
        if (c.y < flick.contentY)
            flick.contentY = c.y
        else if (c.y + c.height > flick.contentY + flick.height)
            flick.contentY = Math.max(0, c.y + c.height - flick.height)
    }

    component Words: Text {
        font.family: Press.font
        font.pixelSize: Press.small
        color: Press.ink2
        elide: Text.ElideRight
        textFormat: Text.PlainText
    }

    // ---- which chapter, and what differs from the others
    Column {
        id: head
        x: 13
        y: 8
        width: parent.width - 26
        spacing: 4
        Row {
            spacing: 10
            height: 26
            Words {
                id: title
                objectName: "workPartsTitle"
                anchors.verticalCenter: parent.verticalCenter
                width: Math.min(implicitWidth, head.width - howMany.implicitWidth - 20)
                text: (root.look.num ? root.look.num + "  " : "") + (root.look.title || "")
                font.pixelSize: Press.body + 3
                font.weight: Font.Bold
                color: Press.ink
            }
            Words { id: howMany; objectName: "workPartsCount"; anchors.baseline: title.baseline; text: root.look.count || "" }
        }
        Repeater {
            model: root.notes.length
            Rectangle {
                id: note
                required property int index
                readonly property bool last: index === root.notes.length - 1
                objectName: "workPartsTold_" + index
                width: head.width
                height: Math.max(30, words.implicitHeight + 10)
                radius: Press.radius
                color: Press.checkSoft
                border.color: Press.checkLine
                WorkSign { id: sign; st: "check"; x: 8; anchors.verticalCenter: parent.verticalCenter }
                Words {
                    id: words
                    x: 32
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width - 40 - (cut.visible ? cut.width + 12 : 0)
                    wrapMode: Text.WordWrap
                    maximumLineCount: 2
                    text: root.notes[note.index] || ""
                    color: Press.ink
                }
                WorkButton {
                    id: cut
                    objectName: "workPartsCut"
                    visible: note.last && !!root.look.cutText
                    anchors.right: parent.right
                    anchors.rightMargin: 4
                    anchors.verticalCenter: parent.verticalCenter
                    compact: true
                    implicitHeight: 24
                    text: root.look.cutText || ""
                    onClicked: root.leave(() => root.work.cutFound())
                }
            }
        }
    }

    // ---- the parts
    Flickable {
        id: flick
        objectName: "workPartsScroll"
        x: 13
        y: head.y + head.height + 6
        width: parent.width - 26
        height: Math.max(100, foot.y - y - 4)
        clip: true
        contentHeight: root.rowsOf * (root.nameH + root.stripH + 12)
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {
            width: 11
            padding: 3
            policy: flick.contentHeight > flick.height + 1 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
            background: null
            contentItem: Rectangle { implicitWidth: 5; radius: 2.5; color: Press.ink3 }
        }
        Repeater {
            id: slots
            model: root.pool
            Item {
                id: card
                required property int index
                readonly property var one: root.cards[index] || null
                readonly property string key: one ? one.key : ""
                readonly property bool marked: one !== null && index === root.look.focus
                readonly property alias pic: pic
                readonly property bool inSight: one !== null && y + height > flick.contentY && y < flick.contentY + flick.height
                objectName: "workPartCard_" + index
                visible: one !== null
                x: (index % root.cols) * (root.cardW + 12) + 2
                y: Math.floor(index / root.cols) * (root.nameH + root.stripH + 12) + 2
                width: root.cardW
                height: root.nameH + root.stripH
                function edit() { name.edit() }
                function leave() { if (name.activeFocus) name.focus = false }

                Item {
                    width: 18
                    height: 28
                    Loader {
                        anchors.centerIn: parent
                        active: card.one !== null && card.one.st !== "new"
                        sourceComponent: WorkSign { st: card.one ? card.one.st : "" }
                    }
                    Rectangle {
                        visible: card.one !== null && card.one.st === "new"
                        anchors.centerIn: parent
                        width: 8
                        height: 8
                        radius: 4
                        color: "transparent"
                        border.color: Press.ink3
                        border.width: 1.2
                    }
                }
                WorkBox {
                    id: name
                    objectName: "workPartName_" + card.index
                    x: 20
                    width: card.width - 20 - pages.width - 8
                    height: 28
                    plain: true
                    about: card.key
                    saved: card.one ? card.one.name || "" : ""
                    placeholderText: card.one ? card.one.title : ""
                    better: activeFocus && root.work && root.work.nameHint ? root.work.nameHint(text) || "" : ""
                    font.weight: Font.DemiBold
                    Accessible.name: "Part name"
                    ToolTip.text: card.one && card.one.said ? card.one.said : text
                    ToolTip.visible: hovered && !activeFocus && (contentWidth > width - 14 || !!(card.one && card.one.said))
                    ToolTip.delay: 600
                    onActiveFocusChanged: if (activeFocus && !card.marked) root.work.cardFocus(card.index)
                    onSave: function(about, text) { const i = root.indexOf(about); if (i >= 0) root.work.cardRename(i, text); else root.work.keepOn(about, "name", text) }
                    onDone: root.done()
                    onUndoAsked: { root.done(); root.work.undo() }
                    onRedoAsked: { root.done(); root.work.redo() }
                }
                Words {
                    id: pages
                    anchors.right: parent.right
                    height: 28
                    verticalAlignment: Text.AlignVCenter
                    text: !card.one ? "" : (card.one.tail ? card.one.tail + ", " : "") + card.one.pages
                    color: Press.ink
                }
                Rectangle {                  // the strip: a piece of the page, as wide as the page is
                    id: strip
                    objectName: "workPartStrip_" + card.index
                    y: root.nameH - 2
                    width: root.cardW
                    height: root.stripH
                    color: Press.paper
                    border.color: Press.line
                    clip: true
                    readonly property real paperH: pic.paper.height
                    readonly property real cutY: card.one ? (card.one.y || 0) * paperH : 0
                    // a little of what stands before the cut is seen above it
                    readonly property real from: Math.max(0, Math.min(cutY - Math.min(26, height * 0.2), paperH - height))
                    WorkThumb {
                        id: pic
                        y: -strip.from
                        width: root.cardW
                        height: Math.round(root.cardW * 2)
                        page: card.one ? card.one.page || 0 : 0
                        maps: root.maps
                        live: root.visible && root.width > 0 && card.one !== null
                        wait: card.index > 0 && !card.inSight
                        leftOut: !!card.one && card.one.st === "out"
                    }
                    Rectangle { visible: strip.cutY > 0; width: parent.width; height: Math.max(0, Math.round(strip.cutY - strip.from)); color: "#473c4448" }
                    Rectangle {
                        objectName: "workPartLine_" + card.index
                        visible: strip.cutY > 0
                        y: Math.round(strip.cutY - strip.from) - 1
                        width: parent.width
                        height: 2
                        color: Press.cut
                    }
                    Rectangle {              // far longer than in the other chapters
                        visible: !!(card.one && card.one.note)
                        anchors { left: parent.left; bottom: parent.bottom; margins: 5 }
                        width: Math.min(parent.width - 10, noteWords.implicitWidth + 16)
                        height: 22
                        radius: 11
                        color: Press.checkSoft
                        border.color: Press.checkLine
                        Words {
                            id: noteWords
                            objectName: "workPartNote_" + card.index
                            anchors.centerIn: parent
                            width: Math.min(implicitWidth, parent.width - 16)
                            text: card.one ? card.one.note || "" : ""
                            color: Press.ink
                        }
                    }
                    MouseArea {
                        id: opens
                        objectName: "workPartPaper_" + card.index
                        property string downKey: ""
                        anchors.fill: parent
                        hoverEnabled: true
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        cursorShape: Qt.PointingHandCursor
                        Accessible.role: Accessible.Button
                        Accessible.name: "Open " + (card.one ? card.one.title : "")
                        ToolTip.text: "Open it: the whole page and every correction. You come back here."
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
                Rectangle {
                    visible: card.marked || opens.containsMouse
                    x: strip.x - 2
                    y: strip.y - 2
                    width: strip.width + 4
                    height: strip.height + 4
                    color: "transparent"
                    border.width: 2
                    border.color: card.marked ? Press.accent : Press.line
                }
            }
        }
    }

    // ---- the foot
    Item {
        id: foot
        x: 13
        y: parent.height - height - 8
        width: parent.width - 26
        height: 40
        Row {
            id: ways
            spacing: 4
            anchors.verticalCenter: parent.verticalCenter
            WorkButton { objectName: "workPartsBack"; look: "quiet"; iconName: "left"; text: "Back"; keys: "PgUp"; enabled: !!root.look.canBack; onClicked: root.leave(() => root.work.lookBack()) }
            WorkButton { objectName: "workPartsNew"; look: "quiet"; text: "Mark a new part"; keys: "P"; onClicked: root.leave(() => root.work.newPart()) }
            WorkButton { objectName: "workPartsSkip"; look: "quiet"; text: "Skip this check"; tip: "Do not check the parts of this book"; onClicked: root.leave(() => root.work.skipParts()) }
        }
        Words {
            objectName: "workPartsSaid"
            anchors { left: ways.right; right: all.left; leftMargin: 12; rightMargin: 12; verticalCenter: parent.verticalCenter }
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            maximumLineCount: 2
            text: root.look.said || ""
        }
        WorkButton {
            id: all
            objectName: "workPartsAll"
            property double last: 0          // a double press must not pass a chapter he has not seen
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            look: "main"
            text: !root.look.yes ? "" : !root.drawn ? "Drawing the parts…" : root.more ? "Show the rest" : root.look.yes
            keys: root.drawn ? "Enter" : ""
            visible: text !== ""
            onClicked: {
                if (Date.now() - last < 400 || !root.drawn)
                    return
                last = Date.now()
                root.leave(() => { if (!root.scrollOn()) root.work.yes() })
            }
        }
    }
}
