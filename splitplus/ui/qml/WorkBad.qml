import QtQuick
import QtQuick.Controls

// Bad pages and fixes, over the page area of the new screen: at the left what is better scanned again,
// what Split+ fixed, what he changed himself and what was checked; at the right the page in front, large.
// The rows and what a press MEANS are app.workPages' business (workpages.py); every fix is today's own
// Backend call. The large page is shown as it will be exported; "As scanned" shows it before.
Rectangle {
    id: root
    objectName: "workBadPanel"
    color: Press.bg

    property var work: app.workPages         // a test gives a stand-in
    property var screen: app.work
    property bool keysOn: true
    property bool popupOpen: false
    signal menuAsked(string key, var item, real x, real y)
    signal back()
    signal ask(string what)
    signal enlarge(int page, real fx, real fy)
    function settle() {}                     // nothing here is typed

    readonly property var front: work.front || ({})
    readonly property int page: front.page || 0
    readonly property string pageKey: String(page)
    readonly property bool paperBook: app.modeLabel !== "Chapters"
    // what stands between the page as scanned and the page as it goes out
    readonly property bool changed: !!(front.hasRescan || front.leftOut || (app.pageTurns || {})[pageKey]
                                       || (app.pageCleans || {})[pageKey] || (app.pageTilts || {})[pageKey])
    property bool asScanned: false
    onPageChanged: asScanned = false         // the next page is shown as it goes out, like everywhere
    onChangedChanged: if (!changed) asScanned = false

    // ---- what was checked: opens by itself when nothing else is listed, until he folds it
    property bool atChecked: false           // the marker stands on that row
    property var checkedSet: null
    readonly property var checked: app.checkedLines || []
    readonly property bool checkedOpen: checkedSet !== null ? checkedSet : work.againCount === 0 && work.fixedCount === 0
    readonly property int bookKey: app.bookKey
    onBookKeyChanged: { checkedSet = null; atChecked = false; asScanned = false; list.positionViewAtBeginning() }
    onCheckedChanged: if (checked.length === 0) atChecked = false
    function fold() {
        checkedSet = !checkedOpen
        if (atChecked) Qt.callLater(showChecked)
    }
    function goChecked() { atChecked = true; Qt.callLater(showChecked) }
    function showChecked() {
        const it = list.footerItem
        if (it) list.contentY = Math.max(list.originY, Math.min(it.y, it.y + it.height - list.height))
    }

    // ---- presses
    property string pressedKey: ""
    property real pressedAt: 0
    // The button becomes its opposite under his finger ("Take back" -> "Fix it again"): a double press
    // or a second Enter must not undo the first.
    function press(key, takeBack) {
        if (key === "" || (key === pressedKey && Date.now() - pressedAt < 400)) return
        pressedKey = key
        pressedAt = Date.now()
        atChecked = false
        asScanned = false
        if (takeBack) work.rowBack(key)
        else work.rowDo(key)
        Qt.callLater(root.follow)
    }
    // "It's fine" takes the row away: what comes under his finger then is another one, so a double press is one press.
    property real finedAt: 0
    function fine(key) {
        if (key === "" || Date.now() - finedAt < 400) return
        finedAt = pressedAt = Date.now()
        atChecked = false
        asScanned = false
        work.rowFine(key)
        Qt.callLater(root.follow)
    }
    function mark(key) { atChecked = false; work.rowAt(key) }
    function turn(degrees) { if (page > 0) { asScanned = false; work.turn(degrees) } }
    function leaveOrKeep() { if (page > 0) { asScanned = false; work.leaveOrKeep() } }
    function scanned() {
        if (page > 0 && changed) asScanned = !asScanned
        else if (page > 0) app.message("Nothing was changed on page " + page + ": it goes out as it was scanned.")
    }

    // ---- the rows as they are now (the list draws only those in view)
    Instantiator {
        id: feed
        model: root.work.bad
        delegate: QtObject {
            required property string key
            required property bool head
            required property string button
            required property string back
            required property int page
        }
    }
    function indexOf(key) {
        for (let i = 0; i < feed.count; i++)
            if (feed.objectAt(i) && !feed.objectAt(i).head && feed.objectAt(i).key === key) return i
        return -1
    }
    function endKey(last) {
        for (let n = 0; n < feed.count; n++) {
            const o = feed.objectAt(last ? feed.count - 1 - n : n)
            if (o && !o.head) return o.key
        }
        return ""
    }
    readonly property int numWidth: {        // four digits only in a book that has them
        let most = 0
        for (let i = 0; i < feed.count; i++) most = Math.max(most, feed.objectAt(i) ? feed.objectAt(i).page : 0)
        return most > 999 ? 42 : 32
    }
    function step(by) {
        const last = endKey(true)
        if (atChecked) { if (by < 0 && last !== "") mark(last); return }
        if (by > 0 && (last === "" || front.key === last)) { if (checked.length > 0) goChecked(); return }
        work.rowStep(by)
    }
    function nextList(by) {                  // Ctrl+Tab: list 1, 2, 3, then the next question
        atChecked = false
        if (!work.nextList(by)) screen.nextQuestion()
    }
    // The row in front is brought into view when another one comes in front, or after his own press; what
    // the page checks change meanwhile never moves the list under his eyes.
    readonly property string frontKey: front.key || ""
    onFrontKeyChanged: { atChecked = false; Qt.callLater(follow) }
    // Twice: the rows differ in height, and one just made has its own only after the first look.
    function follow() { intoView(); Qt.callLater(intoView) }
    function intoView() {
        if (atChecked) { showChecked(); return }
        const i = indexOf(frontKey)
        if (i < 0) return
        for (let n = 0; n < 5; n++) {                           // Qt guesses the heights of rows not made yet
            list.positionViewAtIndex(i, ListView.Contain)
            list.forceLayout()
            const it = list.itemAtIndex(i)
            if (!it) continue
            if (it.y + it.height > list.contentY + list.height) list.contentY = it.y + it.height - list.height
            else break
        }
        if (i === 1) list.positionViewAtBeginning()              // with its heading
    }

    // The answer of handle: true = this key is done with. Only the arrows may be held down.
    function handle(ev, ctrl, shift, alt) {
        const k = ev.key, held = ev.isAutoRepeat
        if (alt) {                           // as its menu says; Alt+Up / Alt+Down (another book) are not ours
            if (ctrl || (k !== Qt.Key_Left && k !== Qt.Key_Right)) return false
            if (!held && page > 0) { asScanned = false; work.move(k === Qt.Key_Left ? -1 : 1) }
            return true
        }
        if (k === Qt.Key_Tab || k === Qt.Key_Backtab) {
            if (held) return true
            if (ctrl) nextList(shift || k === Qt.Key_Backtab ? -1 : 1)
            else if (!shift && k === Qt.Key_Tab) ask("table")
            return true
        }
        if (k === Qt.Key_Menu || (k === Qt.Key_F10 && shift)) { if (!held) menuHere(); return true }
        if (ctrl) {
            if (k === Qt.Key_N && !shift) { if (!held && page > 0) work.start(); return true }
            const turns = {[Qt.Key_R]: shift ? 270 : 90, [Qt.Key_U]: 180}[k]
            if (turns === undefined) return false
            if (!held) turn(turns)
            return true
        }
        if (k === Qt.Key_Up || k === Qt.Key_Down || k === Qt.Key_PageUp || k === Qt.Key_PageDown) {
            if (held) { rushing = true; calm.restart() }
            const by = k === Qt.Key_Up ? -1 : k === Qt.Key_Down ? 1 : Math.max(1, Math.floor(list.height / 48)) * (k === Qt.Key_PageUp ? -1 : 1)
            step(by)
            return true
        }
        if (held) return k !== Qt.Key_F5 && k !== Qt.Key_F8 && k !== Qt.Key_F9
        if (k === Qt.Key_Home) { if (endKey(false) !== "") mark(endKey(false)); return true }
        if (k === Qt.Key_End) { if (endKey(true) !== "") mark(endKey(true)); return true }
        if (k === Qt.Key_Escape || k === Qt.Key_B) { back(); return true }
        if (k === Qt.Key_Return || k === Qt.Key_Enter || k === Qt.Key_Delete) { answer(k === Qt.Key_Delete); return true }
        if (k === Qt.Key_L) { leaveOrKeep(); return true }
        if (k === Qt.Key_R) { turn(shift ? 270 : 90); return true }
        if (k === Qt.Key_U) { turn(180); return true }
        if (k === Qt.Key_S) { scanned(); return true }
        if (k === Qt.Key_C) { if (page > 0) work.start(); return true }
        if (k === Qt.Key_P) { if (page > 0 && !paperBook) work.part(); return true }
        if (k === Qt.Key_G) { ask("allPages"); return true }
        if (k === Qt.Key_W) { if (!paperBook) ask("allParts"); return true }
        if (ev.text === "?") { ask("keys"); return true }
        return false
    }
    function answer(takeBack) {              // Enter: the row's first button. Del: only ever "Take back"
        if (atChecked) { if (!takeBack) fold(); return }
        const o = feed.objectAt(indexOf(frontKey))
        if (!o) return
        if (o.button !== "" && !takeBack) press(o.key, false)
        else if (o.back !== "") press(o.key, true)
    }
    function menuHere() {
        const i = indexOf(frontKey), at = i < 0 ? null : list.itemAtIndex(i)
        if (i >= 0 && !atChecked) menuAsked("row:" + frontKey, at || list, 60, at ? at.height : 40)
        else if (page > 0) menuAsked("page:" + page, large, 40, 40)
    }

    // Holding an arrow: the pages passed are not drawn, only the one he stops at.
    property bool rushing: false
    Timer { id: calm; interval: 160; onTriggered: root.rushing = false }

    component Words: Text {
        font.family: Press.font
        font.pixelSize: Press.small
        color: Press.ink2
        textFormat: Text.PlainText
    }

    // ---- the head
    Item {
        id: top
        width: parent.width
        height: 44
        Words {
            id: name
            anchors { left: parent.left; leftMargin: 16; verticalCenter: parent.verticalCenter }
            text: "Bad pages and fixes"
            font.pixelSize: Press.body
            font.weight: Font.Bold
            color: Press.ink
        }
        Words {
            anchors { left: name.right; leftMargin: 12; right: tools.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
            text: "Your book file is never changed. This is about the files that are written."
            elide: Text.ElideRight
        }
        Row {
            id: tools
            anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
            spacing: 4
            WorkButton {
                objectName: "workSaveList"
                visible: root.work.againCount > 0
                compact: true
                look: "quiet"
                text: "Save this list"
                tip: "Save the pages to scan again, as a spreadsheet or as text"
                onClicked: root.ask("saveList")
            }
            WorkButton {
                objectName: "workPanelClose"
                compact: true
                look: "quiet"
                iconName: "x"
                tip: "Close (Esc)"
                onClicked: root.back()
            }
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Press.line }
    }

    // ---- the left column
    Item {
        id: left
        anchors { left: parent.left; top: top.bottom; bottom: parent.bottom }
        width: Math.max(420, Math.round(parent.width * 0.55))

        // how the page checks stand, always in sight
        Column {
            id: status
            anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 16; rightMargin: 16; topMargin: 12 }
            spacing: 8
            readonly property string told: root.work.checksNote || ""      // running, or did not finish
            readonly property bool fine: !app.checkingPages && told === "" && root.work.againCount === 0
            visible: app.checkingPages || told !== "" || fine
            Row {
                width: parent.width
                spacing: 10
                WorkSign {
                    id: statusSign
                    visible: !app.checkingPages
                    st: status.fine ? "seen" : "check"
                }
                Words {
                    objectName: "workBadStatus"
                    width: parent.width - (statusSign.visible ? 26 : 0)
                    wrapMode: Text.WordWrap
                    font.pixelSize: Press.body
                    color: Press.ink
                    text: app.checkingPages ? "Checking pages " + Math.round(app.qualityProgress * 100)
                                              + " %. Bad pages come here when the checks are done."
                          : status.fine ? "No pages need scanning again." : status.told
                }
            }
            Rectangle {
                visible: app.checkingPages
                width: parent.width
                height: 4
                radius: 2
                color: Press.sunk
                border.color: Press.line
                Rectangle {
                    objectName: "workBadBar"
                    width: parent.width * Math.max(0, Math.min(1, app.qualityProgress))
                    height: parent.height
                    radius: 2
                    color: Press.accent
                }
            }
        }

        ListView {
            id: list
            objectName: "workBadList"
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; top: status.visible ? status.bottom : parent.top }
            anchors.topMargin: status.visible ? 6 : 4
            clip: true
            model: root.work.bad
            cacheBuffer: 0                   // rows made only in view: a book switch never cancels one half-made
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {
                id: scroll
                width: 11
                padding: 3
                policy: list.contentHeight > list.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
                background: null
                contentItem: Rectangle { implicitWidth: 5; radius: 2.5; color: Press.ink3 }
            }

            // When rows come or go the list starts afresh: the first row he saw stays where it was.
            property string seenKey: ""
            property real seenOff: 0
            Connections {
                target: root.work.bad
                function onModelAboutToBeReset() {
                    list.seenKey = ""
                    for (let y = list.contentY + 2; y < list.contentY + list.height; y += 20) {
                        const it = list.itemAt(20, y)
                        if (it && !it.head) { list.seenKey = it.key; list.seenOff = it.y - list.contentY; return }
                    }
                }
                function onModelReset() { Qt.callLater(list.again) }
            }
            function again() {
                forceLayout()
                const i = root.indexOf(seenKey)
                if (i > 0) {
                    positionViewAtIndex(i, ListView.Beginning)
                    const most = originY + contentHeight - height
                    contentY = Math.max(originY, Math.min(contentY - seenOff, most))
                }
                if (Date.now() - root.pressedAt < 1000) root.follow()
            }

            delegate: Item {
                id: line
                required property string key
                required property bool head
                required property string st
                required property int page
                required property string text
                required property string sub
                required property string button
                required property string back
                required property string fine
                required property bool on
                required property bool done
                readonly property bool front: on && !root.atChecked
                readonly property bool undone: !done && back === "" && st === "new"      // a fix he took back
                objectName: head ? "" : "workBadRow_" + key
                width: ListView.view.width
                height: head ? 36 : Math.max(40, words.implicitHeight + 14)

                Words {                      // a heading
                    visible: line.head
                    anchors { left: parent.left; leftMargin: 16; bottom: parent.bottom; bottomMargin: 6 }
                    text: line.text
                    font.weight: Font.DemiBold
                }
                Rectangle {
                    visible: !line.head
                    anchors { fill: parent; leftMargin: 16; rightMargin: 16 }
                    radius: Press.radius
                    color: line.front ? Press.accentSoft : over.hovered ? Press.hover : "transparent"
                    HoverHandler { id: over; enabled: !line.head }
                    MouseArea {
                        anchors.fill: parent
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        Accessible.role: Accessible.ListItem
                        Accessible.name: "Page " + line.page + ", " + line.text
                        onClicked: (ev) => {
                            const key = line.key
                            if (ev.button === Qt.RightButton) root.menuAsked("row:" + key, this, ev.x, ev.y)
                            else root.mark(key)
                        }
                    }
                    WorkSign { id: sign; x: 10; anchors.verticalCenter: parent.verticalCenter; st: line.st }
                    Words {
                        id: number
                        anchors { left: sign.right; leftMargin: 6; verticalCenter: parent.verticalCenter }
                        width: root.numWidth
                        horizontalAlignment: Text.AlignRight
                        text: line.page > 0 ? line.page : ""
                        font.pixelSize: Press.body
                        font.weight: Font.Bold
                        color: line.undone ? Press.ink3 : Press.ink
                    }
                    // No Column and no Row here: they lay out a moment later, the row would grow after it was
                    // made, and the list would then stand beside the row in front.
                    Item {
                        id: words
                        anchors { left: number.right; leftMargin: 9; right: parent.right; verticalCenter: parent.verticalCenter }
                        anchors.rightMargin: 18 + act.room + undo.room + good.room
                        implicitHeight: what.implicitHeight + (small.visible ? 2 + small.implicitHeight : 0)
                        height: implicitHeight
                        Words {
                            id: what
                            width: parent.width
                            text: line.text
                            wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                            maximumLineCount: 3
                            elide: Text.ElideRight
                            font.pixelSize: Press.body
                            color: line.undone ? Press.ink3 : Press.ink
                        }
                        Words {
                            id: small
                            visible: line.sub !== ""
                            anchors { left: parent.left; right: parent.right; top: what.bottom; topMargin: 2 }
                            text: line.sub
                            wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                            maximumLineCount: 2
                            elide: Text.ElideRight
                            color: line.undone ? Press.ink3 : Press.ink2
                        }
                    }
                    WorkButton {
                        id: undo
                        objectName: "workBadBack_" + line.key
                        readonly property real room: visible ? implicitWidth + 6 : 0
                        anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
                        visible: line.back !== ""
                        compact: true
                        text: line.back
                        onClicked: root.press(line.key, true)
                    }
                    WorkButton {             // he looked, and nothing is wrong with the page
                        id: good
                        objectName: "workBadFine_" + line.key
                        readonly property real room: visible ? implicitWidth + 6 : 0
                        anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
                        visible: line.fine !== ""
                        compact: true
                        look: "quiet"
                        text: line.fine
                        tip: "Nothing is wrong with this page: take it off this list"
                        onClicked: root.fine(line.key)
                    }
                    WorkButton {
                        id: act
                        objectName: "workBadDo_" + line.key
                        readonly property real room: visible ? implicitWidth + 6 : 0
                        anchors { right: parent.right; rightMargin: 8 + undo.room + good.room; verticalCenter: parent.verticalCenter }
                        visible: line.button !== ""
                        compact: true
                        text: line.button
                        onClicked: root.press(line.key, false)
                    }
                    ToolTip.visible: over.hovered && (what.truncated || small.truncated)
                    ToolTip.delay: 600
                    ToolTip.text: line.text + (line.sub !== "" ? "\n" + line.sub : "")
                }
            }

            footer: Item {
                width: ListView.view ? ListView.view.width : 0
                height: root.checked.length === 0 ? 12 : lookedAt.height + 24
                Column {
                    id: lookedAt
                    visible: root.checked.length > 0
                    anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 16; rightMargin: 16; topMargin: 10 }
                    spacing: 4
                    Rectangle {
                        id: checkedRow
                        objectName: "workChecked"
                        width: parent.width
                        height: 40
                        radius: Press.radius
                        color: root.atChecked ? Press.accentSoft : checkedMouse.containsMouse ? Press.hover : "transparent"
                        WorkIcon {
                            x: 9
                            anchors.verticalCenter: parent.verticalCenter
                            name: root.checkedOpen ? "down" : "right"
                        }
                        Words {
                            x: 35
                            anchors.verticalCenter: parent.verticalCenter
                            text: "What was checked"
                            font.weight: Font.DemiBold
                        }
                        MouseArea {
                            id: checkedMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            Accessible.role: Accessible.Button
                            Accessible.name: "What was checked"
                            Accessible.onPressAction: root.fold()
                            onClicked: root.fold()
                        }
                    }
                    Repeater {
                        model: root.checkedOpen ? root.checked : []
                        delegate: Item {
                            id: check
                            required property var modelData
                            width: lookedAt.width
                            height: said.implicitHeight + 12
                            WorkSign {
                                x: 10
                                y: 7
                                st: check.modelData.tone === "look" ? "check" : check.modelData.tone === "left" ? "new" : "seen"
                            }
                            Column {
                                id: said
                                anchors { left: parent.left; leftMargin: 35; right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
                                spacing: 1
                                Words {
                                    width: parent.width
                                    text: check.modelData.title
                                    wrapMode: Text.WordWrap
                                    font.pixelSize: Press.body
                                    font.weight: Font.DemiBold
                                    color: Press.ink
                                }
                                Words {
                                    objectName: "workCheckedText"
                                    width: parent.width
                                    text: check.modelData.text
                                    wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                                }
                            }
                        }
                    }
                }
            }
        }
        Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Press.line }
    }

    // ---- the page in front, large
    Item {
        id: right
        anchors { left: left.right; right: parent.right; top: top.bottom; bottom: parent.bottom; leftMargin: 12; rightMargin: 12 }
        readonly property bool roomy: width >= 420

        Row {                                // over the middle of the page, unless the switch needs the room
            id: caption
            height: 28
            y: 4
            spacing: 6
            x: Math.max(0, Math.min((right.width - width) / 2, before.x - width - 8))
            Words {
                objectName: "workBadCaption"
                anchors.verticalCenter: parent.verticalCenter
                width: Math.min(implicitWidth, before.x - 8 - (note.visible ? note.width + 6 : 0))
                elide: Text.ElideRight
                textFormat: Text.StyledText
                // "Something is missing after page 88": only the page in bold
                text: String(root.front.head || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/page \d+$/i, "<b>$&</b>")
                color: Press.ink
            }
            Words {
                id: note
                objectName: "workBadNote"
                anchors.verticalCenter: parent.verticalCenter
                visible: text !== ""
                text: root.page <= 0 ? "" : root.asScanned ? (root.front.hasRescan ? "in your book file" : "as scanned")
                      : root.front.leftOut ? "left out" : (root.front.where || "")
                color: root.asScanned ? Press.accent : Press.ink2
            }
        }
        WorkButton {
            id: before
            objectName: "workAsScanned"
            anchors.right: parent.right
            y: 4
            compact: true
            look: "quiet"
            on: root.asScanned
            enabled: root.changed
            visible: root.page > 0
            text: root.front.hasRescan ? (right.roomy ? "The book's own page" : "Own page") : "As scanned"
            keys: "S"
            tip: root.changed ? "Shows the page as it is in your book file. Press again for the page as it goes out."
                              : "Nothing was changed on this page"
            onClicked: root.scanned()
        }
        WorkThumb {
            id: large
            objectName: "workBadPage"
            anchors { left: parent.left; right: parent.right; top: caption.bottom; bottom: below.top; topMargin: 4; bottomMargin: 9 }
            page: root.page
            live: root.visible && !root.rushing
            leftOut: !!root.front.leftOut && !root.asScanned
            blank: "No page to show."
            maps: root.asScanned ? ({}) : ({turns: app.pageTurns, cleans: app.pageCleans, sources: app.pageSources, tilts: app.pageTilts})
            // WorkThumb.asBook (PLAN4 3.1.2): a page with a rescan in its place, drawn from the book itself
            Component.onCompleted: if (large["asBook"] !== undefined) large["asBook"] = Qt.binding(() => root.asScanned)
            WheelHandler {               // the wheel on the page: it is shown over the whole screen, there
                onWheel: (ev) => { if (ev.angleDelta.y > 0 && large.shown) root.enlarge(large.page, point.position.x / parent.width, point.position.y / parent.height) }
            }
            MouseArea {
                anchors.fill: parent
                acceptedButtons: Qt.RightButton
                onClicked: (ev) => root.menuAsked("page:" + root.page, this, ev.x, ev.y)
            }
        }
        Row {
            id: below
            anchors { bottom: parent.bottom; bottomMargin: 8; horizontalCenter: parent.horizontalCenter }
            spacing: 6
            enabled: root.page > 0
            WorkButton { objectName: "workBadLeft"; compact: true; text: "Turn left"; tip: "Turn the page left (Shift+R)"; onClicked: root.turn(270) }
            WorkButton { objectName: "workBadRight"; compact: true; text: "Turn right"; keys: right.roomy ? "R" : ""; tip: "Turn the page right (R)"; onClicked: root.turn(90) }
            WorkButton {
                objectName: "workBadOut"
                compact: true
                iconName: !right.roomy ? "" : root.front.leftOut ? "add" : "out"
                text: root.front.leftOut ? "Keep it" : "Leave out"
                keys: right.roomy ? "L" : ""
                tip: root.front.leftOut ? "Put the page back into its file (L)" : "Leave the page out of its file (L)"
                onClicked: root.leaveOrKeep()
            }
            WorkButton { objectName: "workBadOpen"; compact: true; text: root.paperBook ? "Open its paper" : "Open its chapter"; onClicked: root.work.openChapter() }
        }
    }
}
