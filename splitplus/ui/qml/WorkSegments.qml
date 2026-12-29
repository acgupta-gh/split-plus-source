import QtQuick

// Two or three choices side by side, one of them picked: "A folder for each chapter / part / both".
// options: [{id, text, on, can, tip}], or plain words with `at` = the number of the picked one (its id is
// then its number). tab: it can be reached with Tab and shows it (Settings); on the export check the
// keys stay with the screen, which calls step().
FocusScope {
    id: root
    property var options: []
    property int at: -1
    property bool tab: false
    readonly property int count: options ? options.length : 0
    signal picked(string id)

    activeFocusOnTab: tab
    property real wide: 0                    // all of them in one row; narrower than that, they wrap
    implicitWidth: wide
    implicitHeight: row.implicitHeight
    opacity: enabled ? 1 : 0.45
    Accessible.role: Accessible.Grouping

    function one(i) { return options && options[i] !== undefined ? options[i] : ({}) }
    function idOf(i) { return typeof one(i) === "object" ? String(one(i).id || "") : String(i) }
    function isOn(i) { return typeof one(i) === "object" && one(i).on !== undefined ? one(i).on === true : i === at }
    function can(i) { return one(i).can !== false }
    function pick(i) {
        if (enabled && i >= 0 && i < count && can(i) && !isOn(i))
            picked(idOf(i))
    }
    // the next one that can be picked; stays at the ends
    function step(by) {
        let now = -1
        for (let i = 0; i < count; i++) if (isOn(i)) now = i
        for (let i = now + by; i >= 0 && i < count; i += by)
            if (can(i)) { pick(i); return }
    }
    function measure() {
        let w = 0
        for (let i = 0; i < all.count; i++) if (all.itemAt(i)) w += all.itemAt(i).width + (w > 0 ? row.spacing : 0)
        wide = Math.ceil(w)
    }
    Keys.onLeftPressed: step(-1)
    Keys.onRightPressed: step(1)

    Flow {
        id: row
        width: root.width
        spacing: 6
        // a count, not the list itself: a press never throws away the button under it
        Repeater {
            id: all
            model: root.count
            onItemAdded: root.measure()
            onItemRemoved: root.measure()
            Rectangle {
                id: seg
                required property int index
                readonly property bool on: root.isOn(index)
                readonly property bool can: root.can(index)
                objectName: "workSegment_" + root.idOf(index)
                width: Math.max(boldWidth.width, words.implicitWidth) + 22      // the same width picked or not: nothing jumps
                height: 30
                onWidthChanged: root.measure()
                radius: Press.radius
                color: on ? Press.accentSoft : mouse.containsMouse && can ? Press.hover : Press.raised
                border.color: on ? Press.accent : Press.line
                Accessible.role: Accessible.RadioButton
                Accessible.name: words.text
                Accessible.checked: on
                Accessible.onPressAction: root.pick(index)
                TextMetrics { id: boldWidth; text: words.text; font.family: Press.font; font.pixelSize: Press.small; font.weight: Font.Bold }
                Text {
                    id: words
                    anchors.centerIn: parent
                    text: typeof root.one(seg.index) === "object" ? root.one(seg.index).text || "" : root.one(seg.index)
                    font.family: Press.font
                    font.pixelSize: Press.small
                    font.weight: seg.on ? Font.Bold : Font.Medium
                    color: seg.can ? Press.ink : Press.ink3
                }
                Rectangle {
                    visible: root.tab && root.activeFocus && seg.on
                    anchors.fill: parent
                    anchors.margins: -3
                    radius: Press.radius + 2
                    color: "transparent"
                    border.width: 2
                    border.color: Press.accent
                }
                MouseArea {
                    id: mouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: seg.can ? Qt.PointingHandCursor : Qt.ArrowCursor
                    onClicked: { if (root.tab) root.forceActiveFocus(); root.pick(seg.index) }
                }
            }
        }
    }
}
