import QtQuick
import QtQuick.Controls

// All parts (W): each kind of part once for the whole book at the left, the pages it begins on at the
// right. Every press is written at once by app.workKinds (workkinds.py), one Undo step each; this only
// shows it. There is ONE name box, laid over the row he types in, so a new list never wipes his words;
// the pages are a fixed set of pictures, re-aimed as he scrolls.
FocusScope {
    id: root
    objectName: "workKinds"
    property var kinds: app.workKinds
    property bool keysOn: false
    readonly property bool typing: box.visible
    readonly property bool popupOpen: wholesBox.visible
    signal menuAsked(string key, var item, real x, real y)
    signal back()
    signal ask(string what)

    readonly property var current: kinds ? kinds.current : ({})
    readonly property string locked: kinds ? kinds.locked : ""
    readonly property bool narrow: width < 960
    readonly property int side: narrow ? 470 : 560
    readonly property int nameW: narrow ? 160 : 200
    readonly property int oneW: narrow ? 96 : 104
    readonly property var maps: ({turns: app.pageTurns, cleans: app.pageCleans, sources: app.pageSources, tilts: app.pageTilts})

    Connections {
        target: root.kinds
        function onEditName() { root.edit() }
        function onShowWholes() { root.openWholes() }
        function onScrollTo(i) { root.show(i) }
        function onTold() { box.follow() }
    }

    // ---- the name box: opened on the marked row, always about the kind it was opened on
    function rowAt(i) { return i >= 0 && i < lines.count ? lines.itemAt(i) : null }
    function rowOf(key) {
        for (let i = 0; i < lines.count; ++i) {
            const it = lines.itemAt(i)
            if (it && it.key === key) return it
        }
        return null
    }
    function edit() {
        const it = rowOf(current.key || "")
        if (it === null) return
        if (locked !== "") { app.message(locked); return }
        show(it.index)
        box.openOn(it)
    }
    // Half typed: kept. Refused: dropped, and said.
    function settle() { if (box.visible) box.leave() }
    function takeKeys() {
        let p = root.parent
        while (p && p.objectName !== "workView") p = p.parent;
        (p || root).forceActiveFocus()
    }
    function show(i) {
        const it = rowAt(i)
        if (it === null) return
        const top = table.y + it.y, end = top + it.height       // (the head line above it too)
        if (top < flick.contentY + 4) flick.contentY = Math.max(0, i === 0 ? 0 : top - 4)
        else if (end > flick.contentY + flick.height - 8) flick.contentY = Math.max(0, end + 8 - flick.height)
    }
    function openWholes() { settle(); wholesBox.at = 0; wholesBox.open() }
    function pressed(key, what) {            // a press on a row: it is marked, then what was pressed is done
        settle()
        kinds.setMark(key)
        if (what === "name") edit()
        else if (what === "saved") kinds.toggleSaved(key)
        else if (what === "one") kinds.toggleOne(key)
    }

    // ---- the keys. WorkView asks this first; alone (a test) it is asked by the focus
    Keys.onPressed: (ev) => {
        if (keysOn && handle(ev, !!(ev.modifiers & Qt.ControlModifier), !!(ev.modifiers & Qt.ShiftModifier),
                             !!(ev.modifiers & Qt.AltModifier)))
            ev.accepted = true
    }
    property real answeredAt: 0
    function handle(ev, ctrl, shift, alt) {
        const k = ev.key, held = ev.isAutoRepeat
        if (popupOpen) return true
        if (typing || alt) return false      // the box has taken its own keys before
        if (ctrl) {
            if (k !== Qt.Key_Z && k !== Qt.Key_Y) return false
            if (!held) { if (k === Qt.Key_Y || shift) kinds.redo(); else kinds.undo() }
            return true
        }
        if (k === Qt.Key_Up || k === Qt.Key_Down) { kinds.step(k === Qt.Key_Up ? -1 : 1); return true }
        if (k === Qt.Key_Home || k === Qt.Key_End) { kinds.step(k === Qt.Key_Home ? -9999 : 9999); return true }
        const enter = k === Qt.Key_Return || k === Qt.Key_Enter
        if (enter || (k === Qt.Key_F2 && !shift)) {
            if (!held && !(enter && Date.now() - answeredAt < 300)) edit()
            return true
        }
        if (k === Qt.Key_Escape || k === Qt.Key_W) { if (!held) back(); return true }
        if (k === Qt.Key_Menu || (k === Qt.Key_F10 && shift)) {
            const it = rowOf(current.key || "")
            if (it !== null && !held) menuAsked(it.key, it, 40, it.height)
            return true
        }
        if (k === Qt.Key_Delete) return true
        if (k === Qt.Key_L) { if (!held && current.key) kinds.toggleSaved(current.key); return true }
        const other = {[Qt.Key_Tab]: "table", [Qt.Key_G]: "allPages", [Qt.Key_B]: "badPages", [Qt.Key_Question]: "keys"}[k]
        if (other === undefined) return false
        if (!held) ask(other)
        return true
    }

    // ---- words, and a lane for scrolling
    component Words: Text {
        font.family: Press.font
        font.pixelSize: Press.small
        color: Press.ink2
        elide: Text.ElideRight
        textFormat: Text.PlainText
    }
    component Lane: ScrollBar {
        width: 11
        padding: 3
        background: null
        contentItem: Rectangle { implicitWidth: 5; radius: 2.5; color: Press.ink3 }
    }
    component Tip: Item {                    // also over a button that is grey: that is where he asks why
        property string text: ""
        anchors.fill: parent
        HoverHandler { id: near }
        ToolTip.visible: near.hovered && text !== ""
        ToolTip.delay: 600
        ToolTip.text: text
    }

    Rectangle { anchors.fill: parent; color: Press.bg }
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onPressed: root.settle(); onWheel: (w) => w.accepted = true }

    // ---- the head
    Item {
        id: head
        width: parent.width
        height: 44
        Words {
            id: heading
            x: 16
            anchors.verticalCenter: parent.verticalCenter
            text: "All parts"
            font.pixelSize: Press.body
            font.weight: Font.Bold
            color: Press.ink
        }
        Words {
            anchors { left: heading.right; leftMargin: 12; right: close.left; rightMargin: 8; verticalCenter: parent.verticalCenter }
            text: root.locked !== "" ? root.locked : "Change a name here and it changes in every chapter."
            color: root.locked !== "" ? Press.check : Press.ink2
        }
        WorkButton {
            id: close
            objectName: "workKindClose"
            anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
            look: "quiet"
            iconName: "x"
            compact: true
            tip: "Close (Esc)"
            onClicked: { root.settle(); root.back() }
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Press.line }
    }

    // ---- the kinds
    Flickable {
        id: flick
        objectName: "workKindList"
        anchors { top: head.bottom; bottom: parent.bottom; left: parent.left }
        width: root.side
        clip: true
        contentHeight: foot.y + foot.height + 12
        boundsBehavior: Flickable.StopAtBounds
        interactive: contentHeight > height
        ScrollBar.vertical: Lane { policy: flick.interactive ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }

        Item {
            id: titles
            x: 24
            y: 12
            width: root.side - 48
            height: 24
            visible: lines.count > 0
            Words { width: root.nameW; text: "Name in every chapter"; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
            Words { x: root.nameW + 12; text: "Found"; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
            Words { x: parent.width - root.oneW - 84; width: 72; text: "Saved"; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
            Words {
                x: parent.width - root.oneW
                width: root.oneW + 8
                text: "Two in a chapter"
                font.weight: Font.DemiBold
                anchors.verticalCenter: parent.verticalCenter
                Tip { text: "When a chapter has this kind more than once" }
            }
        }
        Column {
            id: table
            x: 16
            y: titles.visible ? 36 : 12
            width: root.side - 32
            Repeater {
                id: lines
                model: root.kinds ? root.kinds.rows : null
                delegate: Item {
                    id: row
                    required property int index
                    required property string key
                    required property string name
                    required property string printed
                    required property string found
                    required property string foundWhy
                    required property string other
                    required property string saved
                    required property bool canSave
                    required property string saveWhy
                    required property string one
                    required property bool canOne
                    required property string oneWhy
                    required property bool marked
                    required property bool after
                    required property bool first      // the first row after the chapters: the group's head line is above it
                    readonly property int lead: first ? 44 : 0
                    readonly property string more: (printed !== "" ? "in the book: “" + printed + "”" : "")
                                                   + (printed !== "" && other !== "" ? ", " : "") + other
                    readonly property string refused: root.kinds.refused.key === key ? root.kinds.refused.why : ""
                    objectName: "workKindRow_" + index
                    width: table.width
                    height: lead + 38 + (more !== "" ? 20 : 0) + (refused !== "" ? 22 : 0)
                    Loader {
                        active: row.first
                        width: parent.width
                        height: row.lead
                        sourceComponent: Item {
                            objectName: "workKindAfter"
                            Words {
                                x: 8
                                anchors.verticalCenter: parent.verticalCenter
                                anchors.verticalCenterOffset: 4
                                text: "After the chapters"
                                font.weight: Font.DemiBold
                            }
                            WorkSaves {
                                objectName: "workKindAfterSaves"
                                x: row.width - 8 - root.oneW - 84
                                anchors.verticalCenter: parent.verticalCenter
                                anchors.verticalCenterOffset: 4
                                saves: root.kinds ? root.kinds.afterSaves : ""
                                can: root.locked === ""
                                onPressed: { root.settle(); root.kinds.saveAfter() }
                            }
                        }
                    }
                    Rectangle {
                        id: body
                        y: row.lead
                        width: row.width
                        height: row.height - row.lead
                        radius: Press.radius
                        color: row.marked ? Press.accentSoft : over.hovered ? Press.hover : "transparent"
                        HoverHandler { id: over }
                        MouseArea {
                            anchors.fill: parent
                            acceptedButtons: Qt.LeftButton | Qt.RightButton
                            onPressed: (ev) => {
                                const k = row.key, x = ev.x, y = ev.y
                                root.pressed(k, "")
                                if (ev.button === Qt.RightButton) root.menuAsked(k, body, x, y)
                            }
                        }
                        Rectangle {              // looks like the box that is laid over it while he types
                            objectName: "workKindName_" + row.index
                            x: 8
                            y: 4
                            width: root.nameW
                            height: 30
                            radius: Press.radius
                            color: Press.raised
                            border.color: Press.line
                            Accessible.role: Accessible.EditableText
                            Accessible.name: "Name of every " + row.name + " part"
                            Words {
                                x: 7
                                width: parent.width - 14
                                anchors.verticalCenter: parent.verticalCenter
                                text: row.name
                                font.pixelSize: Press.body
                                color: Press.ink
                                Tip { text: parent.truncated ? row.name : "" }
                            }
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.IBeamCursor
                                onClicked: root.pressed(row.key, "name")
                            }
                        }
                        Words {
                            x: 8 + root.nameW + 12
                            y: 4
                            height: 30
                            verticalAlignment: Text.AlignVCenter
                            text: row.found
                            font.pixelSize: Press.body
                            color: Press.ink
                            Tip { text: row.foundWhy }
                        }
                        WorkButton {
                            objectName: "workKindSaved_" + row.index
                            x: row.width - 8 - root.oneW - 84
                            y: 5
                            width: 72
                            compact: true
                            enabled: row.canSave
                            text: row.saved
                            onClicked: root.pressed(row.key, "saved")
                        }
                        Item { x: row.width - 8 - root.oneW - 84; y: 5; width: 72; height: 28; Tip { text: row.saveWhy } }
                        WorkButton {
                            objectName: "workKindOne_" + row.index
                            x: row.width - 8 - root.oneW
                            y: 5
                            width: root.oneW
                            compact: true
                            enabled: row.canOne
                            text: row.one
                            onClicked: root.pressed(row.key, "one")
                        }
                        Item { x: row.width - 8 - root.oneW; y: 5; width: root.oneW; height: 28; Tip { text: row.oneWhy } }
                        Words {
                            objectName: "workKindMore_" + row.index
                            visible: text !== ""
                            x: 15
                            y: 35
                            width: parent.width - 30
                            text: row.more
                            Tip { text: parent.truncated ? row.more : "" }
                        }
                        Words {
                            objectName: "workKindRefused"
                            visible: text !== ""
                            x: 15
                            y: body.height - 22
                            width: parent.width - 30
                            text: row.refused
                            color: Press.unread
                        }
                    }
                }
            }
        }
        Column {
            id: foot
            x: 16
            y: table.y + table.height + 10
            width: root.side - 32
            spacing: 10
            Words {
                objectName: "workKindEmpty"
                visible: text !== ""
                width: parent.width
                wrapMode: Text.WordWrap
                font.pixelSize: Press.body
                text: root.kinds ? root.kinds.empty : ""
            }
            Words {
                visible: lines.count > 0
                width: parent.width
                wrapMode: Text.WordWrap
                text: "“Saved” off keeps the pages in the chapter's own file and makes no file of the part."
            }
            WorkButton {
                objectName: "workKindWholes"
                visible: root.kinds ? root.kinds.wholes.length > 0 : false
                x: -8
                look: "quiet"
                compact: true
                text: "Chapters kept whole…"
                tip: "Which chapters are saved as one file, with no files of their parts"
                onClicked: root.openWholes()
            }
        }

        TextField {                          // the one name box
            id: box
            objectName: "workKindBox"
            property bool isTextBox: true
            property string about: ""
            property string saved: ""
            property Item row: null
            property var choices: []
            property int pick: -1
            property bool busy: false
            readonly property bool wrong: root.kinds ? root.kinds.refused.key === about && about !== "" : false
            visible: false
            x: table.x + 8
            y: row ? table.y + row.y + row.lead + 4 : 0
            width: root.nameW
            height: 30
            z: 2

            function openOn(it) {
                about = it.key; saved = it.name; row = it
                text = saved
                visible = true
                forceActiveFocus()
                selectAll()
            }
            // the list was made afresh: the same kind, wherever its row is now
            function follow() {
                if (!visible || busy) return
                row = root.rowOf(about)
                if (row !== null) {
                    if (text === saved && saved !== row.name) text = row.name
                    saved = row.name
                    return
                }
                const lost = text !== saved
                shut()
                if (lost) app.message("“" + saved + "” is not in this book any more, so its new name was not used.")
            }
            function shut() {
                list.close()
                const had = activeFocus
                visible = false
                focus = false                // or the keys come back to a box that is not there
                row = null
                if (had) root.takeKeys()
            }
            // true: written, or nothing to write; false: refused, and the box stays as it is
            function keep(words) {
                list.close()
                if (words.trim() === saved) { root.kinds.drop(); return true }
                busy = true                  // the answer comes with a new list
                const why = root.kinds.rename(about, words)
                busy = false
                return why === ""
            }
            function leave() {
                if (busy) return
                const name = saved
                if (!keep(text)) {
                    root.kinds.drop()
                    app.message("The name of “" + name + "” was not changed.")
                }
                shut()
            }
            function go(by) {                // the name in the row above or below
                if (!keep(text)) return
                root.kinds.setMark(about)
                root.kinds.step(by)
                shut()
                root.edit()
            }
            function enter() {
                if (!keep(pick >= 0 && list.visible ? choices[pick] : text)) return
                shut()
                root.answeredAt = Date.now()
            }
            function refresh() {
                choices = root.kinds.nameChoices(text)
                pick = choices.indexOf(root.kinds.nameHint(text))
                if (choices.length > 0) list.open(); else list.close()
            }
            function pickBy(by) { pick = Math.max(-1, Math.min(choices.length - 1, pick + by)) }

            onTextEdited: refresh()
            // Gone to another place on the screen: what is typed is kept. Gone to another program: it waits.
            onActiveFocusChanged: if (!activeFocus && visible && !busy && Window.window && Window.window.active) leave()
            Keys.onReturnPressed: (ev) => { if (!ev.isAutoRepeat) enter() }
            Keys.onEnterPressed: (ev) => { if (!ev.isAutoRepeat) enter() }
            Keys.onTabPressed: go(1)
            Keys.onBacktabPressed: go(-1)
            Keys.onDownPressed: { if (list.visible) pickBy(1); else go(1) }
            Keys.onUpPressed: { if (list.visible) pickBy(-1); else go(-1) }
            Keys.onEscapePressed: {
                if (list.visible) { list.close(); return }
                root.kinds.drop()
                shut()
            }
            Keys.onPressed: (ev) => {
                const ctrl = !!(ev.modifiers & Qt.ControlModifier)
                if (!ctrl || (ev.key !== Qt.Key_Z && ev.key !== Qt.Key_Y)) return
                ev.accepted = true
                if (ev.isAutoRepeat) return
                if (text !== saved) { if (ev.key === Qt.Key_Z) { list.close(); text = saved; selectAll(); root.kinds.drop() } return }
                shut()
                if (ev.key === Qt.Key_Z) root.kinds.undo(); else root.kinds.redo()
            }

            color: Press.ink
            selectionColor: Press.accent
            selectedTextColor: Press.accentInk
            selectByMouse: true
            font.family: Press.font
            font.pixelSize: Press.body
            leftPadding: 7
            rightPadding: 7
            topPadding: 0
            bottomPadding: 0
            verticalAlignment: TextInput.AlignVCenter
            Accessible.name: "Name of every " + saved + " part"
            background: Rectangle {
                radius: Press.radius
                color: Press.raised
                border.width: 2
                border.color: box.wrong ? Press.unread : Press.accent
            }

            Popup {
                id: list
                objectName: "workKindChoices"
                y: box.height + 2
                width: Math.max(box.width, 200)
                topPadding: 3; bottomPadding: 3; leftPadding: 3; rightPadding: 3      // (padding alone loses to the style)
                topInset: 0; bottomInset: 0; leftInset: 0; rightInset: 0
                margins: 6
                focus: false
                enter: null
                exit: null
                closePolicy: Popup.CloseOnPressOutsideParent
                background: Rectangle { radius: Press.radius; color: Press.raised; border.color: Press.line }
                contentItem: Column {
                    Repeater {
                        model: box.choices
                        Rectangle {
                            required property int index
                            required property string modelData
                            objectName: "workKindChoice_" + index
                            width: parent ? parent.width : 0
                            height: 28
                            radius: 4
                            color: index === box.pick ? Press.accentSoft : choice.containsMouse ? Press.hover : "transparent"
                            Words {
                                x: 7
                                width: parent.width - 14
                                anchors.verticalCenter: parent.verticalCenter
                                text: parent.modelData + (parent.index === box.pick && box.text !== parent.modelData ? "   Enter" : "")
                                color: Press.ink
                            }
                            MouseArea {
                                id: choice
                                anchors.fill: parent
                                hoverEnabled: true
                                onClicked: { box.pick = parent.index; box.enter() }
                            }
                        }
                    }
                }
            }
        }
    }

    // ---- the pages the marked kind begins on
    Rectangle { x: root.side; anchors { top: head.bottom; bottom: parent.bottom } width: 1; color: Press.line }
    Item {
        id: begins
        anchors { top: head.bottom; topMargin: 12; bottom: parent.bottom; left: parent.left; leftMargin: root.side + 17; right: parent.right; rightMargin: 4 }
        visible: !!root.current.key
        readonly property int inner: width - 8

        Column {
            id: above
            width: begins.inner
            spacing: 6
            Text {
                objectName: "workKindTitle"
                width: parent.width
                wrapMode: Text.WordWrap
                textFormat: Text.StyledText
                text: "<b>" + String(root.current.name || "").replace(/&/g, "&amp;").replace(/</g, "&lt;") + "</b> " + (root.current.title || "")
                font.family: Press.font
                font.pixelSize: Press.body
                color: Press.ink
            }
            Words {
                objectName: "workKindDiffer"
                visible: (root.current.differs || 0) > 0
                width: parent.width
                text: root.current.differText || ""
                Tip { text: parent.truncated ? parent.text : "" }
            }
            Flow {
                visible: (root.current.differs || 0) > 0
                width: parent.width
                spacing: 6
                WorkButton {
                    objectName: "workKindAlign"
                    compact: true
                    enabled: !!root.current.canAlign
                    text: root.current.alignText || ""
                    tip: "The parts that differ follow this row, the ones you named or drew too"
                    onClicked: { root.settle(); root.kinds.align(root.current.key) }
                }
                WorkButton {
                    objectName: "workKindOther"
                    compact: true
                    text: "Open the first that differs"
                    onClicked: { root.settle(); root.kinds.openFirstOther(root.current.key) }
                }
            }
        }
        Flickable {
            id: pages
            objectName: "workKindPages"
            anchors { top: above.bottom; topMargin: 8; bottom: parent.bottom; left: parent.left; right: parent.right }
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            readonly property var starts: root.kinds ? root.kinds.starts : []
            readonly property int cols: root.narrow ? 3 : 4
            readonly property int gap: 8
            readonly property int cellW: Math.floor((begins.inner - gap * (cols - 1)) / cols)
            readonly property int cellH: 92 + 20 + gap
            // one place per cell in view and one row more; the set only grows
            readonly property int need: (Math.ceil(height / cellH) + 1) * cols
            property int pool: 24
            readonly property int first: Math.max(0, Math.floor((contentY - 3) / cellH)) * cols
            readonly property string about: root.current.key || ""
            onNeedChanged: if (need > pool) pool = need
            onAboutChanged: contentY = 0
            onContentHeightChanged: if (contentY > Math.max(0, contentHeight - height)) contentY = Math.max(0, contentHeight - height)
            contentHeight: 3 + Math.ceil(starts.length / cols) * cellH
            interactive: contentHeight > height
            ScrollBar.vertical: Lane { policy: pages.interactive ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }

            Repeater {
                model: pages.pool
                Item {
                    id: cell
                    required property int index
                    // the cell this picture stands in now: always the same one until it is scrolled away
                    readonly property int n: pages.first + (((index - pages.first) % pages.pool) + pages.pool) % pages.pool
                    readonly property var one: pages.starts[n] || null
                    objectName: "workKindStart_" + index
                    visible: one !== null
                    x: (n % pages.cols) * (pages.cellW + pages.gap)
                    y: 3 + Math.floor(n / pages.cols) * pages.cellH
                    width: pages.cellW
                    height: 112
                    Accessible.role: Accessible.Button
                    Accessible.name: one ? one.text + (one.note ? ", " + one.note : "") : ""
                    WorkThumb {
                        id: pic
                        width: parent.width
                        height: 92
                        page: cell.one ? cell.one.page : 0
                        maps: root.maps
                        cleaned: false
                        live: root.visible && begins.visible
                        wait: pages.moving
                        ring: mouse.containsMouse ? 2 : 0
                        opacity: cell.one && cell.one.out ? 0.4 : 1
                        Rectangle {
                            objectName: "workKindLine"
                            visible: cell.one !== null && cell.one.y > 0
                            y: Math.round((cell.one ? cell.one.y : 0) * parent.height) - 1
                            width: parent.width
                            height: 2
                            color: Press.cut
                        }
                    }
                    Row {
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: 93
                        height: 19
                        spacing: 4
                        Words {
                            width: Math.min(implicitWidth, cell.width - (sign.visible ? 18 : 0))
                            anchors.verticalCenter: parent.verticalCenter
                            text: cell.one ? cell.one.label : ""      // (a long title hid its page number)
                            font.weight: cell.one && cell.one.why ? Font.DemiBold : Font.Normal
                            color: cell.one && cell.one.why ? Press.ink : Press.ink2
                        }
                        WorkSign { id: sign; visible: !!cell.one && cell.one.check; st: "check"; size: 14; anchors.verticalCenter: parent.verticalCenter }
                    }
                    MouseArea {
                        id: mouse
                        property string down: ""
                        anchors.fill: parent
                        hoverEnabled: true
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        cursorShape: Qt.PointingHandCursor
                        onPressed: { down = cell.one ? cell.one.key : ""; root.settle() }
                        onClicked: (ev) => {
                            if (!cell.one || cell.one.key !== down) return
                            if (ev.button === Qt.RightButton) root.menuAsked(down, cell, ev.x, ev.y)
                            else root.kinds.openStart(down)
                        }
                        ToolTip.visible: containsMouse && ToolTip.text !== ""
                        ToolTip.delay: 600
                        ToolTip.text: !cell.one ? "" : cell.one.text + (cell.one.note ? ". " + cell.one.note : "")
                                      + (cell.one.check ? ". Check this" : "")
                    }
                }
            }
        }
    }

    // ---- chapters kept whole: a tick each, written at once
    WorkAsk {
        id: wholesBox
        objectName: "workKindWholesBox"
        property int at: 0
        readonly property var chapters: root.kinds ? root.kinds.wholes : []
        most: 480
        heading: "Chapters kept whole"
        text: "A ticked chapter is saved as one file, with no files of its parts."
        main: "Close"
        onOpened: wholesKeys.forceActiveFocus()
        onClosed: root.takeKeys()
        function tick(i) {
            at = i
            const c = chapters[i]
            if (c) root.kinds.setWhole(c.index, !c.whole)
        }
        FocusScope {
            id: wholesKeys
            width: parent.width
            height: Math.min(wholesList.contentHeight, Math.max(120, (root.Window.height || 689) - 260))
            Keys.onPressed: (ev) => {
                const k = ev.key
                if (k === Qt.Key_Up || k === Qt.Key_Down) {
                    wholesBox.at = Math.max(0, Math.min(wholesBox.chapters.length - 1, wholesBox.at + (k === Qt.Key_Up ? -1 : 1)))
                    wholesList.see(wholesBox.at)
                } else if (k === Qt.Key_Space) { if (!ev.isAutoRepeat) wholesBox.tick(wholesBox.at) }
                else if ((ev.modifiers & Qt.ControlModifier) && (k === Qt.Key_Z || k === Qt.Key_Y)) {
                    if (!ev.isAutoRepeat) { if (k === Qt.Key_Z) root.kinds.undo(); else root.kinds.redo() }
                } else return
                ev.accepted = true
            }
            Flickable {
                id: wholesList
                anchors.fill: parent
                clip: true
                contentHeight: wholesRows.height
                boundsBehavior: Flickable.StopAtBounds
                interactive: contentHeight > height
                ScrollBar.vertical: Lane { policy: wholesList.interactive ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
                function see(i) {
                    if (i * 32 < contentY) contentY = i * 32
                    else if (i * 32 + 32 > contentY + height) contentY = i * 32 + 32 - height
                }
                Column {
                    id: wholesRows
                    width: wholesList.width - 12
                    Repeater {
                        model: wholesBox.chapters.length      // (a number: a tick never makes the rows afresh)
                        Rectangle {
                            id: line
                            required property int index
                            readonly property var one: wholesBox.chapters[index] || ({})
                            objectName: "workKindWhole_" + index
                            width: wholesRows.width
                            height: 32
                            radius: 4
                            color: wholesBox.at === index ? Press.accentSoft : lineMouse.containsMouse ? Press.hover : "transparent"
                            Accessible.role: Accessible.CheckBox
                            Accessible.name: one.title || ""
                            Accessible.checked: !!one.whole
                            Rectangle {
                                x: 8
                                anchors.verticalCenter: parent.verticalCenter
                                width: 18
                                height: 18
                                radius: 4
                                color: line.one.whole ? Press.accent : Press.raised
                                border.color: line.one.whole ? Press.accent : Press.ink3
                                WorkIcon { visible: !!line.one.whole; anchors.centerIn: parent; size: 14; stroke: 2.6; name: "check"; color: Press.accentInk }
                            }
                            Words {
                                x: 36
                                width: parent.width - 44 - pagesText.width
                                anchors.verticalCenter: parent.verticalCenter
                                text: line.one.title || ""
                                font.pixelSize: Press.body
                                color: Press.ink
                            }
                            Words { id: pagesText; anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter } text: line.one.rangeText || "" }
                            MouseArea { id: lineMouse; anchors.fill: parent; hoverEnabled: true; onClicked: wholesBox.tick(line.index) }
                        }
                    }
                }
            }
        }
    }
}
