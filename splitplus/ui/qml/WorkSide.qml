import QtQuick
import QtQuick.Controls

// The right panel of the new screen: the question in front with its answers (always in sight), the
// corrections (name, number, start, leave out, split), the nine part names, and the chapter's parts.
// Everything shown comes from app.work.front; what does not fit scrolls under the answers.
Rectangle {
    id: root
    readonly property var taker: app.takeName || ({on: false, reading: false})     // (takename.py)
    objectName: "workSide"
    implicitWidth: 276
    color: Press.panel
    signal menuAsked(string key, var item, real x, real y)
    signal done()

    readonly property var f: app.work.front
    readonly property var b: f.boxes
    readonly property bool placing: f.kind === "new"
    readonly property bool onPage: f.kind === "page"
    readonly property bool frontPages: b.canOut && !b.show && !onPage && !placing
    readonly property int inner: width - 1 - 28
    readonly property bool tight: height < 620       // the smallest window: closer lines, so the parts stay in sight

    // ---- focus: a box gives the keys back to the screen
    function giveBack() {
        const at = root.Window.activeFocusItem
        if (at && at.isTextBox === true)
            at.focus = false                 // else a screen that is a focus scope hands it back to the box
        let p = root.parent
        while (p && p.objectName !== "workView")
            p = p.parent;
        (p || root).forceActiveFocus()
        root.done()
    }
    // words half typed are kept, on what they were typed on, before anything else is done
    function settle() {
        const at = root.Window.activeFocusItem
        if (at && at.isTextBox === true)
            giveBack()
    }
    // F2, Shift+F2, a digit: "name" | "number" | "page"; first = a digit already pressed
    function edit(what, first) {
        const box = what === "number" ? numberBox : what === "page" ? startBox : nameBox
        if (!box.visible)
            return false
        reveal(box)
        box.edit()
        if (first !== undefined && first !== "") {
            box.text = first
            box.cursorPosition = box.text.length
        }
        return true
    }
    function reveal(item) {
        const y = item.mapToItem(low.contentItem, 0, 0).y
        if (y < low.contentY)
            low.contentY = Math.max(0, y - 24)
        else if (y + item.height > low.contentY + low.height)
            low.contentY = Math.min(low.contentHeight - low.height, y + item.height + 8 - low.height)
    }

    // ---- presses
    property double answered: 0
    // the second half of a double click must not answer the next question unseen
    property bool drawn: true                // the page in front is on the screen: nothing is answered unseen
    function once(what) {
        const at = root.Window.activeFocusItem
        const shows = !!at && at.isTextBox === true && at.showsFirst && at.changed
        if (Date.now() - answered < 400 || !drawn)
            return
        settle()
        if (!shows)                          // a page he typed is shown (or refused) first: the next press answers
            what()
        answered = Date.now()                // (after it: on a large book the answer itself takes time)
    }
    function act(what) { settle(); what() }
    function pickName(n) {                   // the name he presses wins over what he was typing
        if (nameBox.activeFocus) { nameBox.take(); giveBack() }
        app.work.nameKey(n)
    }
    function keep(what, on, text) {
        const w = app.work
        if (on === f.key)
            return what === "name" ? w.rename(text) : what === "number" ? w.renumber(text) : w.typePage(text)
        else if (what !== "page")            // he is elsewhere by now: it belongs to what he typed it on
            w.keepOn(on, what, text)
    }

    // ---- pieces
    component Small: Text {
        width: root.inner
        wrapMode: Text.WordWrap
        font.family: Press.font
        font.pixelSize: Press.small
        color: Press.ink2
    }
    component Label: Small { font.weight: Font.DemiBold }
    component Box: WorkBox {
        about: root.f.key
        onDone: root.giveBack()
        // the keys go back first: the box may be another chapter's after it, and the next key must not go into its name
        onUndoAsked: { root.giveBack(); app.work.undo() }
        onRedoAsked: { root.giveBack(); app.work.redo() }
        ToolTip.visible: hovered && !activeFocus && contentWidth > width - leftPadding - rightPadding
        ToolTip.delay: 600
        ToolTip.text: text
    }
    component Lane: ScrollBar {
        id: lane
        width: 11
        padding: 3
        background: null
        contentItem: Rectangle { implicitWidth: 5; radius: 2.5; color: Press.ink3 }
    }
    component Names: Grid {
        id: names
        property string pre: "workNameKey_"
        columns: 2
        Repeater {
            model: 9
            AbstractButton {
                id: chip
                required property int index
                readonly property var n: root.f.names[index] || null
                objectName: n ? names.pre + n.n : ""
                visible: n !== null
                width: index % 2 ? root.inner - 128 : 128
                height: root.tight ? 22 : 24
                hoverEnabled: true
                focusPolicy: Qt.NoFocus
                text: n ? n.text : ""
                Accessible.name: text
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                background: Rectangle {
                    radius: 4
                    color: chip.n && chip.n.on ? Press.accentSoft : chip.hovered ? Press.hover : "transparent"
                }
                contentItem: Item {
                    Text {
                        x: 5
                        anchors.verticalCenter: parent.verticalCenter
                        text: chip.n ? chip.n.n : ""
                        font.family: Press.font
                        font.pixelSize: Press.small
                        color: Press.ink2
                    }
                    Text {
                        id: chipText
                        x: 17
                        width: chip.width - 19
                        anchors.verticalCenter: parent.verticalCenter
                        text: chip.text
                        elide: Text.ElideRight
                        font.family: Press.font
                        font.pixelSize: Press.small
                        font.weight: chip.n && chip.n.on ? Font.Bold : Font.Medium
                        color: Press.ink
                    }
                }
                padding: 0
                ToolTip.visible: hovered && chipText.truncated
                ToolTip.delay: 600
                ToolTip.text: text
                onClicked: root.pickName(n.n)
            }
        }
    }

    // ---- the question and its answers
    Column {
        id: ask
        x: 15
        y: 12
        width: root.inner
        spacing: 6

        Item {
            visible: root.f.sign !== "" || root.f.left !== ""
            width: parent.width
            height: 24
            WorkSign {
                objectName: "workSign"
                visible: root.f.sign !== ""
                st: root.f.sign
                words: true
                pill: true
            }
            Small {
                objectName: "workLeft"
                width: implicitWidth
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                wrapMode: Text.NoWrap
                text: root.f.left
            }
        }
        Text {
            id: heading
            objectName: "workHeading"
            width: parent.width
            text: root.f.heading
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            maximumLineCount: 4
            elide: Text.ElideRight
            lineHeight: 21
            lineHeightMode: Text.FixedHeight
            font.family: Press.font
            font.pixelSize: Press.title
            font.weight: Font.Bold
            color: Press.ink
            HoverHandler { id: overHeading }
            ToolTip.visible: overHeading.hovered && truncated
            ToolTip.delay: 600
            ToolTip.text: text
        }
        Small {
            id: why
            objectName: "workWhy"
            visible: text !== ""
            text: root.f.why
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            maximumLineCount: 5
            elide: Text.ElideRight
            HoverHandler { id: overWhy }
            ToolTip.visible: overWhy.hovered && truncated
            ToolTip.delay: 600
            ToolTip.text: text
        }
        Small {
            objectName: "workUnread"
            visible: text !== ""
            text: root.f.sign === "unread" || root.f.kind === "end" ? root.f.unreadNote || "" : ""
            textFormat: Text.PlainText
            maximumLineCount: 3
            elide: Text.ElideRight
            color: Press.unread
        }
        Label {                              // placing a part: pressing a name makes it
            visible: newNames.visible
            text: "Then name it: it begins on page " + root.f.page + (root.f.y > 0 ? ", part-way down" : "")
        }
        Names {
            id: newNames
            visible: root.placing && root.f.names.length > 0
        }
        WorkButton {
            objectName: "workYes"
            visible: root.f.yes !== ""
            width: parent.width
            wide: true
            look: "main"
            text: root.drawn ? root.f.yes : "Drawing the page…"
            keys: root.drawn ? root.f.yesKey : ""
            onClicked: root.once(() => app.work.yes())
        }
        WorkButton {
            objectName: "workNo"
            visible: root.f.no !== ""
            width: parent.width
            wide: true
            text: root.f.no
            keys: root.f.noKey
            onClicked: root.once(() => app.work.no())
        }
        Repeater {                           // further answers: "It starts on page 5"
            model: 4
            WorkButton {
                required property int index
                readonly property var way: root.onPage ? null : root.f.extra[index] || null
                objectName: way ? "workExtra_" + way.id : ""
                visible: way !== null && way.text !== root.f.yes
                width: ask.width
                wide: true
                text: way ? way.text : ""
                keys: way ? way.keys || "" : ""
                onClicked: { const id = way.id; root.once(() => app.work.extra(id)) }
            }
        }
    }

    // ---- what can be corrected, then the parts
    Rectangle {
        visible: fix.visible || pane.visible
        x: 15
        y: low.y
        width: root.inner
        height: 1
        color: Press.line
    }
    Flickable {
        id: low
        objectName: "workLow"
        anchors.top: ask.bottom
        anchors.topMargin: root.tight ? 8 : 10
        anchors.bottom: parent.bottom
        x: 1
        width: parent.width - 1
        clip: true
        contentHeight: pane.y + (pane.visible ? pane.height : 0)
        boundsBehavior: Flickable.StopAtBounds
        interactive: contentHeight > height
        ScrollBar.vertical: Lane { policy: low.interactive ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }

        Column {
            id: fix
            x: 14
            width: root.inner
            topPadding: root.tight ? 5 : 10
            bottomPadding: topPadding
            spacing: root.tight ? 4 : 6
            visible: root.onPage || root.b.show || root.b.canStart || root.b.canOut || root.b.canSplit || root.b.note !== ""

            // a page: turn it another way, or leave it out
            Label { visible: root.onPage; text: "Another way" }
            Flow {
                visible: root.onPage
                width: parent.width
                spacing: 4
                Repeater {
                    model: 6
                    WorkButton {
                        required property int index
                        readonly property var way: root.onPage ? root.f.extra[index] || null : null
                        objectName: way ? "workExtra_" + way.id : ""
                        visible: way !== null
                        compact: true
                        text: way ? way.text : ""
                        keys: way ? way.keys || "" : ""
                        iconName: !way ? "" : way.id === "left" || way.id === "right" || way.id === "over" ? "turn"
                                  : way.id === "out" || way.id === "leave" ? "out" : ""
                        onClicked: { const id = way.id; root.once(() => app.work.extra(id)) }
                    }
                }
            }

            Item {
                visible: nameBox.visible
                width: parent.width
                height: nameWords.implicitHeight           // (no taller for the button: a small window has no room to spare)
                Label { id: nameWords; text: root.b.title || "Name" }
                WorkButton {
                    objectName: "workTakeName"
                    anchors { right: parent.right; bottom: parent.bottom; bottomMargin: -1 }
                    height: 24
                    compact: true
                    look: "quiet"
                    on: root.taker.on
                    text: "From the page"
                    keys: "T"
                    tip: "Press this, then the heading on the page: its words go into the box (T)"
                    onClicked: { root.settle(); app.takeName.set(!root.taker.on) }
                }
            }
            Box {
                id: nameBox
                objectName: "workName"
                visible: root.b.show
                width: parent.width
                saved: root.b.name
                Accessible.name: root.b.title || "Name"
                onSave: (on, text) => root.keep("name", on, text)
                better: offers.near && offers.visible ? offers.names[offers.pick] || "" : ""
                onTextEdited: offers.look()
                onActiveFocusChanged: if (!activeFocus) offers.close()
                Keys.onDownPressed: offers.move(1)
                Keys.onUpPressed: offers.move(-1)

                // a part's name: the names of the list that fit what he types. The down arrow takes one
                Popup {
                    id: offers
                    objectName: "workNameList"
                    property var names: []
                    property int pick: -1
                    property string typed: ""
                    property bool near: false        // picked for him: "Asserson Reasoning" means Assertion-Reason
                    function look() {
                        typed = nameBox.text
                        names = root.b.kind === "part" && typed.trim() !== "" ? app.work.nameChoices(typed) : []
                        pick = names.length > 0 && typed !== nameBox.saved ? names.indexOf(app.work.nameHint(typed)) : -1
                        near = pick >= 0
                        if (names.length > 0) open(); else close()
                    }
                    function move(by) {
                        if (!visible)
                            return
                        near = false
                        pick = Math.max(-1, Math.min(names.length - 1, pick + by))
                        nameBox.text = pick < 0 ? typed : names[pick]
                    }
                    y: nameBox.height + 2
                    width: nameBox.width
                    topPadding: 3; bottomPadding: 3; leftPadding: 3; rightPadding: 3     // (each side: the style sets its own)
                    topInset: 0; bottomInset: 0; leftInset: 0; rightInset: 0
                    focus: false
                    closePolicy: Popup.CloseOnPressOutsideParent
                    background: Rectangle { radius: Press.radius; color: Press.raised; border.color: Press.line }
                    contentItem: Column {
                        Repeater {
                            model: Math.min(8, offers.names.length)
                            Rectangle {
                                id: offer
                                required property int index
                                objectName: "workNameOffer_" + index
                                width: offers.width - 6
                                height: 26
                                radius: 4
                                color: index === offers.pick ? Press.accentSoft : offerMouse.containsMouse ? Press.hover : "transparent"
                                Text {
                                    x: 7
                                    width: parent.width - 14
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: (offers.names[offer.index] || "") + (offers.near && offer.index === offers.pick ? "   (Enter)" : "")
                                    elide: Text.ElideRight
                                    font.family: Press.font
                                    font.pixelSize: Press.small
                                    color: Press.ink
                                }
                                MouseArea {
                                    id: offerMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: { nameBox.text = offers.names[offer.index]; root.giveBack() }
                                }
                            }
                        }
                    }
                }
            }
            Names { visible: !root.placing && root.f.names.length > 0 }

            Row {
                visible: root.b.canNumber || root.b.canStart
                spacing: 6
                Column {
                    visible: root.b.canNumber
                    spacing: 4
                    Label { width: implicitWidth; text: "No." }
                    Box {
                        id: numberBox
                        objectName: "workNumber"
                        visible: root.b.canNumber
                        width: 36
                        leftPadding: 2
                        rightPadding: 2
                        horizontalAlignment: TextInput.AlignHCenter
                        saved: root.b.number
                        Accessible.name: "Number"
                        onSave: (on, text) => root.keep("number", on, text)
                    }
                }
                Column {
                    visible: root.b.canStart
                    spacing: 4
                    Label { width: implicitWidth; text: root.b.startLabel }
                    Row {
                        spacing: 4
                        Box {
                            id: startBox
                            objectName: "workStart"
                            visible: root.b.canStart
                            width: 48
                            leftPadding: 2
                            rightPadding: 2
                            horizontalAlignment: TextInput.AlignHCenter
                            font.weight: Font.DemiBold
                            saved: String(root.b.start)
                            Accessible.name: root.b.startLabel
                            showsFirst: true
                            onSave: (on, text) => { if (root.keep("page", on, text) === false) refused = true }
                        }
                        WorkButton {
                            objectName: "workEarlier"
                            anchors.verticalCenter: parent.verticalCenter
                            compact: true
                            iconName: "left"
                            text: "Earlier"
                            tip: "One page earlier (Left arrow)"
                            onClicked: root.act(() => app.work.step(-1))
                        }
                        WorkButton {
                            objectName: "workLater"
                            anchors.verticalCenter: parent.verticalCenter
                            compact: true
                            iconName: "right"
                            iconAfter: true
                            text: "Later"
                            tip: "One page later (Right arrow)"
                            onClicked: root.act(() => app.work.step(1))
                        }
                    }
                }
            }

            Flow {
                visible: root.b.canOut || root.b.canSplit || workMore.visible || everywhere.visible
                width: parent.width
                spacing: 4
                WorkButton {
                    objectName: "workOut"
                    visible: root.b.canOut
                    compact: true
                    iconName: root.b.out ? "add" : "out"
                    text: root.onPage ? (root.b.out ? "Keep the page" : "Leave the page out")
                          : root.frontPages ? (root.b.out ? "Save them too" : "Leave them out")
                          : root.b.out ? "Put it back" : "Leave out"
                    keys: "L"
                    tip: root.onPage || root.b.out ? "" : "It gets no file of its own"
                    onClicked: root.act(() => root.onPage ? app.work.leavePage() : app.work.leaveOut())
                }
                WorkButton {
                    objectName: "workSplit"
                    visible: root.b.canSplit
                    compact: true
                    iconName: "cut"
                    text: "Split"
                    keys: "C"
                    tip: "A new one begins inside it"
                    onClicked: root.act(() => app.work.newChapter())
                }
                WorkButton {
                    id: everywhere
                    objectName: "workEverywhere"
                    visible: root.b.kind === "part" && root.b.show && !root.placing
                    compact: true
                    text: "In every chapter"
                    keys: "W"
                    tip: "Names, files and leaving out for this kind of part in the whole book"
                    onClicked: root.act(() => app.kindWanted(app.work.front.page, app.work.front.y))
                }
                WorkButton {
                    id: workMore
                    objectName: "workMore"
                    visible: !root.placing && root.f.key !== ""
                             && (root.b.canOut || root.b.canSplit || root.onPage) && !everywhere.visible
                    compact: true
                    iconName: "more"
                    tip: "More"
                    onClicked: root.act(() => root.menuAsked(root.f.key, workMore, 0, workMore.height + 4))
                }
            }
            Small { objectName: "workNote"; visible: text !== ""; text: root.b.note; textFormat: Text.PlainText }
        }

        // ---- the parts of the chapter
        Item {
            id: pane
            objectName: "workParts"
            visible: root.f.partsHead !== ""
            y: fix.visible ? fix.height : 0
            width: low.width
            readonly property real full: list.y + column.height + 6
            height: Math.max(low.height - y, Math.min(full, 108))
            Rectangle { width: parent.width; height: 1; color: Press.line; visible: fix.visible }
            Label {
                objectName: "workPartsHead"
                x: 14
                anchors.verticalCenter: add.verticalCenter
                width: low.width - add.width - 26
                wrapMode: Text.NoWrap
                elide: Text.ElideRight
                text: root.f.partsHead
            }
            WorkButton {
                id: add
                objectName: "workAddPart"
                visible: root.f.canAddPart
                anchors.right: parent.right
                anchors.rightMargin: 12
                y: 6
                compact: true
                look: "quiet"
                iconName: "add"
                text: "Add"
                keys: "P"
                tip: "Another part begins in this chapter"
                onClicked: root.act(() => app.work.newPart())
            }
            Flickable {
                id: list
                objectName: "workPartsFlick"
                y: 36
                width: parent.width
                height: parent.height - y
                clip: true
                contentHeight: column.height + 6
                boundsBehavior: Flickable.StopAtBounds
                interactive: contentHeight > height
                ScrollBar.vertical: Lane { policy: list.interactive ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
                Column {
                    id: column
                    width: list.width
                    Small {
                        objectName: "workPartsNote"
                        visible: text !== ""
                        x: 14
                        color: Press.ink3
                        text: root.f.parts.length === 0 ? root.f.partsNote : ""
                    }
                    Repeater {
                        id: lines
                        model: root.pool
                        Item {
                            id: row
                            required property int index
                            readonly property var p: root.f.parts[index] || null
                            objectName: p ? "workPart_" + p.key : ""
                            visible: p !== null
                            width: column.width
                            height: p ? Math.max(24, partName.implicitHeight + 6) : 0
                            Rectangle {
                                anchors.fill: parent
                                color: row.p && row.p.on ? Press.accentSoft : over.containsMouse ? Press.hover : "transparent"
                            }
                            WorkSign { x: 12; y: 4; st: row.p ? (row.p.out ? "out" : row.p.st) : "" }
                            Text {
                                id: partName
                                objectName: "workPartName"
                                x: 36
                                y: 3
                                width: row.width - x - partPage.implicitWidth - 24
                                text: !row.p ? "" : row.p.name + (row.p.tail ? " " + row.p.tail : "")
                                textFormat: Text.PlainText
                                wrapMode: Text.Wrap
                                maximumLineCount: 2
                                elide: Text.ElideRight
                                lineHeight: 18
                                lineHeightMode: Text.FixedHeight
                                font.family: Press.font
                                font.pixelSize: Press.body
                                font.weight: row.p && row.p.on ? Font.DemiBold : Font.Normal
                                color: row.p && row.p.out ? Press.ink3 : Press.ink
                            }
                            Text {
                                id: partPage
                                anchors.right: parent.right
                                anchors.rightMargin: 16
                                y: 3
                                text: row.p ? row.p.page : ""
                                font.family: Press.font
                                font.pixelSize: Press.body
                                color: Press.ink2
                            }
                            MouseArea {
                                id: over
                                anchors.fill: parent
                                hoverEnabled: true
                                acceptedButtons: Qt.LeftButton | Qt.RightButton
                                cursorShape: Qt.PointingHandCursor
                                Accessible.role: Accessible.ListItem
                                Accessible.name: partName.text + ", page " + partPage.text
                                Accessible.onPressAction: { const key = row.p.key; root.act(() => app.work.open(key)) }
                                onClicked: e => {
                                    const key = row.p.key, x = e.x, y = e.y
                                    if (e.button === Qt.RightButton)
                                        root.act(() => root.menuAsked(key, row, x, y))
                                    else
                                        root.act(() => app.work.open(key))
                                }
                                ToolTip.visible: containsMouse && partName.truncated
                                ToolTip.delay: 600
                                ToolTip.text: partName.text
                            }
                        }
                    }
                }
            }
        }
    }

    // ---- the place in the lists: only another thing in front moves them, a refresh does not
    property int pool: 0
    property string place: ""
    onFChanged: {
        if (f.parts.length > pool)
            pool = Math.ceil(f.parts.length / 12) * 12
        Qt.callLater(follow)
    }
    function follow() {
        const on = f.parts.findIndex(p => p.on), here = f.key + "|" + (on < 0 ? "" : f.parts[on].key)
        if (here === place)
            return
        place = here
        const at = root.Window.activeFocusItem
        if (!(at && at.isTextBox === true))
            low.contentY = 0
        column.forceLayout()
        const row = on < 0 ? null : lines.itemAt(on)
        const most = Math.max(0, list.contentHeight - list.height)
        if (!row)
            list.contentY = 0
        else if (row.y < list.contentY)
            list.contentY = Math.min(most, row.y)
        else if (row.y + row.height > list.contentY + list.height)
            list.contentY = Math.min(most, row.y + row.height + 6 - list.height)
        else
            list.contentY = Math.min(most, list.contentY)
    }

    Rectangle { width: 1; height: parent.height; color: Press.line }
}
