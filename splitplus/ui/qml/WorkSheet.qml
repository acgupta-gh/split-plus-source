import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A box that stays open while something runs in it (joining files): the frame of WorkAsk, but it closes
// only when it is told to. Its middle (`body`) goes in a column; the thing in it with Layout.fillHeight
// (a list) gives way first when the window is low. `foot`: the framed buttons before the filled one.
//   closable     false while files are being written: Esc and a press beside it then do nothing
//   closeBeside  false once he has set something up in it: only a button or Esc closes it
//   steady       true while something is looked for: the box never gets lower then, so the button he is
//                pressing (move up, move up...) stays under the mouse
//   keys(ev)     the box's own keys; true = used. Never asked while he types
Popup {
    id: root
    property string heading: ""
    property string text: ""
    property int most: 720
    property bool closable: true
    property bool closeBeside: true
    property bool steady: false
    property string main: ""
    property bool mainOn: true
    property string mainTip: ""
    property var keys: function(ev) { return false }
    default property alias body: middle.data
    property alias foot: feet.data
    signal mainPressed()

    property real since: 0                   // when the box, or what its filled button does, last changed
    property real lowest: 0
    readonly property real room: (parent ? parent.height : 640) - 40

    // A press or Enter that was on its way when the button changed its meaning is not an answer
    function awake() { return Date.now() - since > 300 }
    function wake() { since = Date.now() }
    onMainChanged: wake()
    onMainOnChanged: wake()
    onOpened: { wake(); all.forceActiveFocus() }
    onSteadyChanged: lowest = steady && visible ? height : 0

    function typing() {
        const at = all.Window.activeFocusItem
        return !!at && at.isTextBox === true && within(at)
    }
    function within(item) {
        for (let p = item; p; p = p.parent)
            if (p === all) return true
        return false
    }
    function settle() { all.forceActiveFocus() }          // a half-typed name is kept, on what it was typed on
    function answer() {
        if (main === "" || !mainOn || !awake()) return
        settle()
        mainPressed()
    }
    // A text box that is switched off must not leave the keys nowhere. But a menu, or a question that has
    // come up over this box ("PDFs are being joined. Stop and close?"), keeps them.
    function takeKeys() {
        if (!visible) return
        for (let p = all.Window.activeFocusItem; p; p = p.parent)
            if (p === all || (p.parent === root.parent && p !== all.parent)) return
        all.forceActiveFocus()
    }
    Connections {
        target: root.visible ? all.Window.window : null
        function onActiveFocusItemChanged() { Qt.callLater(root.takeKeys) }
    }

    parent: Overlay.overlay
    x: Math.round(((parent ? parent.width : width) - width) / 2)
    y: Math.round(((parent ? parent.height : height) - height) / 2)
    width: Math.min(most, (parent ? parent.width : 1100) - 40)
    height: Math.min(Math.max(all.implicitHeight + 44, lowest), room)
    topInset: 0; bottomInset: 0; leftInset: 0; rightInset: 0      // the style draws the frame outside the box
    topPadding: 22; bottomPadding: 22; leftPadding: 22; rightPadding: 22
    modal: true
    focus: true
    closePolicy: closable && closeBeside ? Popup.CloseOnPressOutside : Popup.NoAutoClose     // Esc: below
    enter: null
    exit: null
    Overlay.modal: Rectangle { color: Qt.rgba(10 / 255, 14 / 255, 16 / 255, 0.5) }
    background: Rectangle { radius: 10; color: Press.raised; border.color: Press.line }

    contentItem: Item {
        id: all
        focus: true
        implicitHeight: column.implicitHeight
        Keys.onPressed: (ev) => {
            const enter = ev.key === Qt.Key_Return || ev.key === Qt.Key_Enter
            if (ev.key === Qt.Key_Escape) {
                ev.accepted = true
                if (root.closable && !ev.isAutoRepeat) root.close()
            } else if (!root.typing() && root.keys(ev)) ev.accepted = true
            else if (enter && (ev.modifiers & ~Qt.KeypadModifier) === 0) {
                ev.accepted = true
                if (!ev.isAutoRepeat) root.answer()
            }
        }
        MouseArea { anchors.fill: parent; onPressed: root.settle() }
        ColumnLayout {
            id: column
            anchors.fill: parent
            spacing: 14
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 4
                Text {
                    objectName: "workSheetHeading"
                    Layout.fillWidth: true
                    text: root.heading
                    wrapMode: Text.WordWrap
                    font.family: Press.font
                    font.pixelSize: 18
                    font.weight: Font.Bold
                    color: Press.ink
                }
                Say {
                    objectName: "workSheetText"
                    Layout.fillWidth: true
                    visible: text !== ""
                    text: root.text
                }
            }
            ColumnLayout {
                id: middle
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 10
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Item { Layout.fillWidth: true }
                Row { id: feet; spacing: 8 }
                WorkButton {
                    objectName: "workSheetMain"
                    visible: root.main !== ""
                    enabled: root.mainOn
                    look: "main"
                    text: root.main
                    keys: "Enter"
                    tip: root.mainTip
                    onClicked: root.answer()
                }
            }
        }
    }

    // ---- small pieces for what stands in such a box
    component Say: Text {
        wrapMode: Text.WrapAtWordBoundaryOrAnywhere        // a path of 200 letters has no spaces to break at
        font.family: Press.font
        font.pixelSize: Press.small
        lineHeight: 1.15
        color: Press.ink2
    }
    component Lane: ScrollBar {
        id: lane
        policy: size < 1 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
        width: 10
        contentItem: Rectangle { radius: 4; color: Press.ink3; opacity: lane.pressed || lane.hovered ? 0.8 : 0.45 }
        background: null
    }
    // Words of any length in a space of at most `most`: they scroll, and he can select and copy them.
    component Words: Flickable {
        id: words
        property string text: ""
        property color color: Press.ink2
        property int most: 76
        implicitHeight: Math.min(most, inside.implicitHeight)
        contentHeight: inside.implicitHeight
        contentWidth: width
        interactive: contentHeight > height
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        ScrollBar.vertical: Lane {}
        TextEdit {
            id: inside
            width: words.width - 14
            text: words.text
            readOnly: true
            selectByMouse: true
            wrapMode: TextEdit.WrapAtWordBoundaryOrAnywhere
            font.family: Press.font
            font.pixelSize: Press.small
            color: words.color
            selectionColor: Press.accent
            selectedTextColor: Press.accentInk
        }
    }
    component Bar: Rectangle {
        id: bar
        property real value: 0
        implicitHeight: 6
        radius: 3
        color: Press.sunk
        Accessible.role: Accessible.ProgressBar
        Accessible.name: Math.round(value * 100) + " %"
        Rectangle {
            width: Math.max(bar.height, parent.width * Math.max(0, Math.min(1, bar.value)))
            height: parent.height
            radius: 3
            color: Press.accent
        }
    }
    // A tick with its words. `on` is what the app holds: a press only asks, so the two never differ.
    component Tick: AbstractButton {
        id: tick
        property bool on: false
        property string keys: ""
        hoverEnabled: true
        focusPolicy: Qt.NoFocus
        padding: 0
        opacity: enabled ? 1 : 0.45
        implicitHeight: Math.max(28, words.implicitHeight + 6)
        implicitWidth: text === "" ? 28 : 26 + words.implicitWidth
        Accessible.role: Accessible.CheckBox
        Accessible.checked: on
        Accessible.name: text
        HoverHandler { cursorShape: tick.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
        background: null
        contentItem: Item {
            Rectangle {
                x: tick.text === "" ? 5 : 0
                anchors.verticalCenter: parent.verticalCenter
                width: 18
                height: 18
                radius: 4
                color: tick.on ? Press.accent : tick.hovered && tick.enabled ? Press.hover : "transparent"
                border.width: 1.5
                border.color: tick.on ? Press.accent : Press.ink3
                WorkIcon { anchors.centerIn: parent; visible: tick.on; name: "check"; size: 14; stroke: 2.6; color: Press.accentInk }
            }
            Text {
                id: words
                visible: tick.text !== ""
                x: 26
                width: parent.width - 26
                anchors.verticalCenter: parent.verticalCenter
                text: tick.text + (tick.keys === "" ? "" : "  <font color=\"" + Press.ink3 + "\">" + tick.keys + "</font>")
                textFormat: Text.StyledText
                wrapMode: Text.WordWrap
                font.family: Press.font
                font.pixelSize: Press.body
                color: Press.ink
            }
        }
    }
}
