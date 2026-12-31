import QtQuick
import QtQuick.Controls
import QtQml.Models

// The left list of the new screen: Needs you, Look at, Done. Rows are never thrown away while the
// book changes: `rows` is a copy of app.work.rows, shown by a pool of rows that only grows. So a
// press never loses the row under it, the place he scrolled to stays, and an answer costs no redraw.
Rectangle {
    id: root
    objectName: "workList"
    implicitWidth: 252
    color: Press.panel
    signal menuAsked(string key, var item, real x, real y)
    signal going()                           // a row or a heading was pressed: what lies over the page makes room

    property var rows: []                    // one plain object a row, in the order shown
    property int pool: 0
    property string front: ""                // the row marked now
    property int numWidth: 0                 // no numbers at all (papers): no column for them

    // ---- words
    function word(st) {
        return ({check: "Check this", unread: "Could not read", seen: "Looked at",
                 "new": "Not looked at", out: "Not saved"})[st] || ""
    }

    // ---- what a press does
    // A half-typed name is kept first, on what it was typed on: the box saves when it loses the keys.
    function settle() {
        const at = root.Window.activeFocusItem
        if (!at || at.isTextBox !== true)
            return
        at.focus = false                     // else a screen that is a focus scope hands it back to the box
        let p = root.parent
        while (p && p.objectName !== "workView")
            p = p.parent;
        (p || root).forceActiveFocus()
    }
    function go(key) { settle(); going(); app.work.open(key) }
    function goHead(group) {
        settle()
        going()
        if (group === "need")
            app.work.openNeed()
        else if (group === "parts")
            app.work.openParts()
        else
            app.work.openLook()
    }

    // ---- the copy of the rows, and the place in the list
    Instantiator {
        id: feed
        model: app.work.rows
        delegate: QtObject {
            required property string key
            required property bool head
            required property string group
            required property string st
            required property var num
            required property string title
            required property string tail
            required property var pageText
            required property bool on
            required property bool quiet
            required property var count
            required property string saves
        }
        onObjectAdded: Qt.callLater(root.take)
        onObjectRemoved: Qt.callLater(root.take)
    }
    Connections {
        target: app.work.rows
        function onDataChanged() { Qt.callLater(root.take) }
        function onModelReset() { Qt.callLater(root.take) }
    }
    Component.onCompleted: take()

    function idOf(r) { return r.group + "|" + (r.head ? "head" : r.key !== "" ? r.key : "=" + r.title) }
    function take() {
        // what he sees now, from the top: the first of it that is still there stays where it is
        const seen = []
        for (let i = 0; i < rows.length; i++) {
            const it = lines.itemAt(i)
            if (it && it.y + it.height > flick.contentY && it.y < flick.contentY + flick.height)
                seen.push([idOf(rows[i]), it.y - flick.contentY])
        }
        const now = []
        let on = "", widest = 0
        for (let i = 0; i < feed.count; i++) {
            const o = feed.objectAt(i)
            if (!o)
                continue
            const num = o.num === undefined || o.num === null ? "" : String(o.num)
            now.push({key: o.key, head: o.head, group: o.group, st: o.st, num: num, title: o.title, tail: o.tail,
                      pageText: o.pageText === undefined || o.pageText === null ? "" : String(o.pageText),
                      on: o.on, quiet: o.quiet, count: o.count || 0, saves: o.saves || ""})
            widest = Math.max(widest, num.length)
            if (o.on && on === "")
                on = idOf(o)
        }
        numWidth = widest === 0 ? 0 : widest < 3 ? 18 : 32
        if (now.length > pool)
            pool = Math.ceil(now.length / 40) * 40
        rows = now
        column.forceLayout()

        const at = {}
        for (let i = 0; i < now.length; i++)
            at[idOf(now[i])] = i
        if (flick.contentY > 0)
            for (const [id, y] of seen)
                if (at[id] !== undefined) {
                    put(lines.itemAt(at[id]).y - y)
                    break
                }
        if (on !== front) {                  // only a new place moves the list: his own scrolling stays
            front = on
            if (on !== "")
                show(lines.itemAt(at[on]))
        }
    }
    function put(y) { flick.contentY = Math.max(0, Math.min(y, column.height - flick.height)) }
    function show(item) {
        if (item.y - 32 < flick.contentY)    // 32: the heading that stays on top
            put(item.y - 32)
        else if (item.y + item.height + 8 > flick.contentY + flick.height)
            put(item.y + item.height + 8 - flick.height)
    }

    // ---- the heading of a group
    component Head: Rectangle {
        id: head
        property var h: ({})
        readonly property bool door: ["need", "look", "parts"].includes(h.group) && h.count > 0
        height: 32
        color: Press.panel
        Text {
            id: headText
            x: 12
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 4
            text: head.h.title || ""
            font.family: Press.font
            font.pixelSize: Press.small
            font.weight: Font.DemiBold
            font.underline: headMouse.containsMouse && head.door
            color: Press.ink2
        }
        Text {
            id: headCount
            anchors.left: headText.right
            anchors.leftMargin: 6
            anchors.baseline: headText.baseline
            text: head.h.count === undefined ? "" : head.h.count
            font.family: Press.font
            font.pixelSize: Press.small
            font.weight: Font.Bold
            color: Press.ink
        }
        MouseArea {
            id: headMouse
            objectName: parent.objectName + "Press"
            height: parent.height
            width: headCount.x + headCount.width + 8
            enabled: head.door
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            Accessible.role: Accessible.Button
            Accessible.name: headText.text + " " + headCount.text
            Accessible.onPressAction: root.goHead(head.h.group)
            onClicked: root.goHead(head.h.group)
        }
        WorkButton {
            id: several
            objectName: parent.objectName + "More"
            visible: head.h.group === "need" && head.h.count > 0
            anchors.right: parent.right
            anchors.rightMargin: 8
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 0
            compact: true
            look: "quiet"
            iconName: "more"
            tip: "Answer several at once"
            onClicked: { root.settle(); root.menuAsked("needs", several, 0, several.height + 4) }
        }
    }

    Flickable {
        id: flick
        objectName: "workListFlick"
        anchors.fill: parent
        anchors.rightMargin: 1
        clip: true
        contentHeight: column.height
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {
            id: bar
            width: 11
            padding: 3
            policy: flick.contentHeight > flick.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
            background: null
            contentItem: Rectangle { implicitWidth: 5; radius: 2.5; color: Press.ink3 }
        }

        Column {
            id: column
            width: flick.width
            bottomPadding: 12
            Repeater {
                id: lines
                model: root.pool
                Item {
                    id: row
                    required property int index
                    readonly property var r: root.rows[index] || null
                    readonly property bool isRow: r !== null && !r.head && r.key !== ""
                    readonly property bool isPart: r !== null && r.st === "part"      // "Part A: ...": the rows below are of it
                    readonly property color ink: r !== null && (r.quiet || r.st === "out") ? Press.ink3 : Press.ink
                    objectName: r === null ? "" : r.head ? "workHead_" + r.group
                                : isPart ? "workPart_" + r.group : r.key === "" ? "workNone_" + r.group : "workRow_" + r.key
                    visible: r !== null
                    width: column.width
                    height: r === null ? 0 : r.head ? 32 : isRow ? Math.max(26, name.implicitHeight + 8) : none.implicitHeight + 8

                    Loader {
                        active: row.r !== null && row.r.head
                        width: parent.width
                        sourceComponent: Head { objectName: row.objectName + "Line"; width: row.width; h: row.r || ({}) }
                    }
                    Text {                   // "No questions left.", "Part A: ..."
                        id: none
                        visible: row.r !== null && !row.r.head && !row.isRow
                        x: 12
                        y: 2
                        width: parent.width - 24 - (afterSaves.active ? afterSaves.width + 8 : 0)
                        text: visible ? row.r.title : ""
                        wrapMode: Text.WordWrap
                        font.family: Press.font
                        font.pixelSize: Press.small
                        font.weight: row.isPart ? Font.DemiBold : Font.Normal
                        color: row.isPart ? Press.ink2 : Press.ink3
                    }
                    Loader {                 // "After the chapters": saved or not, all of it at once
                        id: afterSaves
                        active: row.isPart && row.r.saves !== ""
                        anchors { right: parent.right; rightMargin: 14; verticalCenter: none.verticalCenter }
                        sourceComponent: WorkSaves {
                            objectName: "workListAfterSaves"
                            saves: row.r ? row.r.saves : ""
                            worded: false
                            onPressed: { root.settle(); app.work.saveAfter() }
                        }
                    }

                    Rectangle {
                        anchors.fill: parent
                        visible: row.isRow
                        color: row.isRow && row.r.on ? Press.accentSoft : mouse.containsMouse ? Press.hover : "transparent"
                    }
                    Item {
                        visible: row.isRow
                        x: 8
                        y: 4
                        width: 18
                        height: 18
                        Rectangle {          // "not looked at": most rows, so not a drawn shape
                            visible: row.isRow && row.r.st === "new"
                            anchors.centerIn: parent
                            width: 8
                            height: 8
                            radius: 4
                            color: "transparent"
                            border.color: Press.ink3
                            border.width: 1.2
                        }
                        Loader {
                            anchors.centerIn: parent
                            active: row.isRow && row.r.st !== "new" && row.r.st !== ""
                            sourceComponent: WorkSign { st: row.isRow ? row.r.st : "" }
                        }
                    }
                    Text {
                        id: number
                        visible: row.isRow && root.numWidth > 0
                        x: 30
                        y: 4
                        width: root.numWidth
                        horizontalAlignment: Text.AlignRight
                        elide: Text.ElideRight
                        text: row.isRow ? row.r.num : ""
                        font.family: Press.font
                        font.pixelSize: Press.body
                        font.weight: name.font.weight
                        color: Press.ink2
                    }
                    Text {
                        id: name
                        objectName: "workRowName"
                        visible: row.isRow
                        x: 30 + (root.numWidth > 0 ? root.numWidth + 4 : 0)
                        y: 4
                        width: row.width - x - (page.text !== "" ? page.implicitWidth + 8 : 0) - page.anchors.rightMargin
                        text: !row.isRow ? "" : row.r.tail === "" ? root.plain(row.r.title)
                              : root.plain(row.r.title) + " <font color=\"" + Press.ink3 + "\">" + root.plain(row.r.tail) + "</font>"
                        textFormat: Text.StyledText
                        wrapMode: Text.Wrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                        lineHeight: 18
                        lineHeightMode: Text.FixedHeight
                        font.family: Press.font
                        font.pixelSize: Press.body
                        font.weight: row.isRow && row.r.on ? Font.DemiBold : Font.Normal
                        color: row.ink
                    }
                    Text {
                        id: page
                        visible: row.isRow
                        anchors.right: parent.right
                        anchors.rightMargin: 14
                        y: 4
                        text: row.isRow ? row.r.pageText : ""
                        font.family: Press.font
                        font.pixelSize: Press.body
                        color: Press.ink2
                    }
                    MouseArea {
                        id: mouse
                        anchors.fill: parent
                        enabled: row.isRow
                        hoverEnabled: true
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        cursorShape: Qt.PointingHandCursor
                        Accessible.role: Accessible.ListItem
                        Accessible.name: !row.isRow ? "" : [row.r.num, row.r.title, row.r.tail, root.word(row.r.st),
                                          row.r.pageText === "" ? "" : "page " + row.r.pageText].filter(t => t !== "").join(", ")
                        Accessible.onPressAction: root.go(row.r.key)
                        onClicked: e => {
                            const key = row.r.key
                            if (e.button === Qt.RightButton) {
                                root.settle()
                                root.menuAsked(key, row, e.x, e.y)
                            } else
                                root.go(key)
                        }
                        ToolTip.visible: containsMouse && name.truncated
                        ToolTip.delay: 600
                        ToolTip.text: row.isRow ? row.r.title + (row.r.tail === "" ? "" : " " + row.r.tail) : ""
                    }
                }
            }
        }
    }
    // a title may hold < or &: never read as markup
    function plain(t) { return t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;") }

    // The heading of the group he is in stays on top; the next one pushes it away.
    Head {
        id: stuck
        objectName: "workHeadStuck"
        readonly property int which: {
            let at = -1
            for (let i = 0; i < root.rows.length; i++) {
                const it = lines.itemAt(i)
                if (root.rows[i].head && it && it.y <= flick.contentY)
                    at = i
            }
            return at
        }
        readonly property real nextY: {
            for (let i = which + 1; i < root.rows.length; i++)
                if (root.rows[i].head && lines.itemAt(i))
                    return lines.itemAt(i).y - flick.contentY
            return 9999
        }
        visible: which >= 0 && flick.contentY > 0
        width: flick.width - 11
        y: Math.min(0, nextY - height)
        h: which >= 0 && root.rows[which] ? root.rows[which] : ({})
    }

    Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Press.line }
}
