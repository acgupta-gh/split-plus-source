import QtQuick

// "What to write": the cards of the export check, joined, one of them picked.
// choices: [{id, text, tail, count, on, can}], as app.exportCheck.choices gives them.
Item {
    id: root
    property var choices: []
    readonly property int count: choices ? choices.length : 0
    signal picked(string id)

    implicitWidth: 600
    implicitHeight: column.implicitHeight

    function one(i) { return choices && choices[i] !== undefined ? choices[i] : ({}) }
    function pick(i) {
        if (enabled && i >= 0 && i < count && one(i).can !== false && !one(i).on)
            picked(one(i).id)
    }
    function step(by) {
        let now = -1
        for (let i = 0; i < count; i++) if (one(i).on) now = i
        for (let i = now + by; i >= 0 && i < count; i += by)
            if (one(i).can !== false) { pick(i); return }
    }

    Column {
        id: column
        width: root.width
        spacing: -1                          // joined: one line between two cards
        Repeater {
            model: root.count                // a count, so that a press never throws its own card away
            Rectangle {
                id: card
                required property int index
                readonly property var c: root.one(index)
                readonly property bool on: c.on === true
                readonly property bool can: c.can !== false
                readonly property color ink: on ? Press.ink : can ? Press.ink2 : Press.ink3
                objectName: "workPick_" + (c.id || "")
                width: column.width
                height: Math.max(40, name.implicitHeight + 18, tail.implicitHeight + 18)
                color: mouse.containsMouse && can && !on && root.enabled ? Press.hover : Press.raised
                border.color: Press.line
                Accessible.role: Accessible.RadioButton
                Accessible.name: [c.text, c.tail, c.count].filter((t) => t).join(", ")
                Accessible.checked: on
                Accessible.onPressAction: root.pick(index)
                opacity: root.enabled ? 1 : 0.6
                Rectangle {
                    x: 13
                    anchors.verticalCenter: parent.verticalCenter
                    width: 16
                    height: 16
                    radius: 8
                    color: "transparent"
                    border.width: card.on ? 5 : 1.5
                    border.color: card.on ? Press.accent : Press.ink3
                    opacity: card.can ? 1 : 0.45
                }
                Text {
                    id: name
                    x: 38
                    width: 180
                    anchors.verticalCenter: parent.verticalCenter
                    text: card.c.text || ""
                    wrapMode: Text.WordWrap
                    font.family: Press.font
                    font.pixelSize: Press.body
                    font.weight: Font.DemiBold
                    color: card.ink
                }
                Text {
                    id: tail
                    x: 226
                    width: parent.width - x - (files.text === "" ? 13 : files.implicitWidth + 21)
                    anchors.verticalCenter: parent.verticalCenter
                    text: card.c.tail || ""
                    wrapMode: Text.WordWrap
                    font.family: Press.font
                    font.pixelSize: Press.body
                    color: card.can ? Press.ink2 : Press.ink3
                }
                Text {
                    id: files
                    anchors { right: parent.right; rightMargin: 13; verticalCenter: parent.verticalCenter }
                    text: card.c.count || ""
                    font.family: Press.font
                    font.pixelSize: Press.body
                    font.weight: Font.Bold
                    color: card.ink
                }
                MouseArea {
                    id: mouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: card.can ? Qt.PointingHandCursor : Qt.ArrowCursor
                    onClicked: root.pick(card.index)
                }
            }
        }
    }
}
