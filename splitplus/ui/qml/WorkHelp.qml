import QtQuick
import QtQuick.Controls

// "Help and updates" (More menu): what the old Help tab held, as a list of lines to press. It opens nothing
// itself: ask("keys") and ask("about") go to the window, the rest are app's own jobs. No line is in front
// when it opens, so Enter is only "Close" until he goes to a line with the arrows: an update that waits,
// which closes Split+, is never one careless key away.
WorkAsk {
    id: root
    objectName: "workHelpBox"
    signal ask(string what)
    property int at: -1                      // the line in front, -1 none
    readonly property bool waiting: app.updateButtonText !== ""
    // right: beside the words, under: a smaller line below them, on: may be pressed now
    readonly property var lines: [
        {id: "update", text: waiting ? app.updateButtonText : "Check for updates", right: "",
         under: waiting ? "Split+ closes, updates and opens again by itself. Your books and changes are kept."
                        : app.updateStatus !== "" ? app.updateStatus : "Checked each time Split+ starts.",
         on: !waiting || app.updateState === "available"},
        {id: "welcome", text: "Welcome guide", right: "", under: "", on: true},
        {id: "keys", text: "Keys", right: "F1", under: "", on: true},
        {id: "about", text: "About Split+", right: "", under: "", on: true},
        {id: "log", text: "Open the log folder", right: "", under: "", on: true},
        {id: "report", text: "Report a problem", right: "",
         under: "Copies the details and opens the web page. Nothing is sent by itself.", on: true}
    ]
    most: 560
    heading: "Help and updates"
    main: "Close"
    onAboutToShow: at = -1
    // with a line in front Enter is that line's, so "Close" says Esc
    Component.onCompleted: {
        const look = (item) => {
            if (item.objectName === "workAskMain") return item
            for (const c of item.children) { const hit = look(c); if (hit) return hit }
            return null
        }
        const button = look(contentItem)
        if (button) button.keys = Qt.binding(() => root.at >= 0 ? "Esc" : "Enter")
    }

    function press(i) {
        const one = lines[i]
        if (!one || !one.on) return
        if (one.id === "update") { if (waiting) app.installUpdate(); else app.checkForUpdates() }
        else if (one.id === "log") app.openLogFolder()
        else if (one.id === "report") app.reportProblem()
        else {                               // another box comes: this one is out of its way first
            close()
            if (one.id === "welcome") app.showWelcome()
            else ask(one.id)
        }
    }
    function step(by) {                      // over a line that cannot be pressed now
        let i = at < 0 ? (by > 0 ? 0 : lines.length - 1) : at + by
        while (i >= 0 && i < lines.length && !lines[i].on) i += by
        if (i >= 0 && i < lines.length) at = i
    }

    Item {
        width: parent.width
        height: rows.height
        focus: true
        Keys.onPressed: (ev) => {
            const k = ev.key
            if (k === Qt.Key_Down) root.step(1)
            else if (k === Qt.Key_Up) root.step(-1)
            else if ((k === Qt.Key_Return || k === Qt.Key_Enter) && root.at >= 0) { if (!ev.isAutoRepeat) root.press(root.at) }
            else return                      // Enter with no line in front goes on to "Close"
            ev.accepted = true
        }
        Column {
            id: rows
            width: parent.width
            spacing: 2
            Repeater {
                model: 6                     // fixed lines that read root.lines: a new text makes no new line
                Rectangle {
                    id: row
                    required property int index
                    readonly property var one: root.lines[index]
                    objectName: "workHelp_" + one.id
                    width: rows.width
                    height: Math.max(36, words.height + 14)
                    radius: Press.radius
                    color: root.at === index ? Press.accentSoft : mouse.containsMouse && one.on ? Press.hover : "transparent"
                    opacity: one.on ? 1 : 0.6
                    Accessible.role: Accessible.Button
                    Accessible.name: one.text
                    Accessible.onPressAction: root.press(index)
                    Rectangle {              // the line in front, as everywhere: the accent edge
                        visible: root.at === row.index
                        width: 3; height: parent.height - 12; radius: 2
                        anchors.verticalCenter: parent.verticalCenter
                        color: Press.accent
                    }
                    Column {
                        id: words
                        anchors.verticalCenter: parent.verticalCenter
                        x: 12
                        width: parent.width - 24 - (side.visible ? side.implicitWidth + 12 : 0)
                        spacing: 1
                        Text {
                            width: parent.width
                            text: row.one.text
                            elide: Text.ElideRight
                            font.family: Press.font; font.pixelSize: Press.body; font.weight: Font.DemiBold
                            color: Press.ink
                        }
                        Text {
                            objectName: "workHelpUnder_" + row.one.id
                            visible: row.one.under !== ""
                            width: parent.width
                            text: row.one.under
                            wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                            font.family: Press.font; font.pixelSize: Press.small
                            color: Press.ink2
                        }
                    }
                    Text {
                        id: side
                        visible: row.one.right !== ""
                        anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                        text: row.one.right
                        font.family: Press.font; font.pixelSize: Press.small
                        color: Press.ink2
                    }
                    MouseArea {
                        id: mouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: row.one.on ? Qt.PointingHandCursor : Qt.ArrowCursor
                        onClicked: { if (row.one.on) root.at = row.index; root.press(row.index) }
                    }
                }
            }
            Text {
                objectName: "workHelpVersion"
                x: 12
                topPadding: 8
                text: app.versionText + ", " + app.publisherText
                font.family: Press.font; font.pixelSize: Press.small
                color: Press.ink3
            }
        }
    }
}
