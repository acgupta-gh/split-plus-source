import QtQuick
import QtQuick.Controls

// One box over the marked row of the table (WorkTableView). `about` is the row it is about, `box`
// which cell, `saved` what the app holds. save(about, box, text) goes out on Enter, Tab, Up, Down
// and when he goes elsewhere, always for the row he typed it on. When the app refuses it, whoever
// uses the box sets `refusedText` (and `refusedNow`): then his words stay, with a red edge, and the
// keys stay here. A new list from the app never wipes what is being typed.
TextField {
    id: root
    property bool isTextBox: true
    property string saved: ""
    property string about: ""
    property string box: ""
    property string refusedText: ""
    property bool refusedNow: refusedText !== ""
    property bool draft: false               // shows a move that is not kept yet
    property var vm: null                    // has nameChoices(text) and nameHint(text): names are offered
    property var choices: []
    property int pick: -1
    property bool dirty: false
    property string typedOn: ""
    readonly property bool choosing: list.visible
    signal save(string about, string box, string text)
    signal moved(int dRow, int dBox)
    signal done()
    signal forget(string about, string box)  // Esc on refused words
    signal undoAsked()
    signal redoAsked()
    signal menuAsked(real x, real y)

    function take() {
        dirty = false
        const t = refusedNow ? refusedText : saved
        if (text !== t) text = t
        if (!activeFocus) cursorPosition = 0
    }
    // true = nothing is left over: written, or as it was. false = refused, his words are still here.
    function keep() {
        list.close()
        if (!dirty && !refusedNow) return true
        const t = text, on = dirty ? typedOn : about
        dirty = false                        // first: the answer may bring another row here
        if (refusedNow || t.trim() !== saved.trim()) save(on, box, t)
        if (!refusedNow) take()
        return !refusedNow
    }
    // The app marked another row while he typed: his words go to the row he typed them on, a moment later
    // (writing at once would change the very mark that is being told).
    property var waiting: null
    function flush() { if (waiting !== null) { const w = waiting; waiting = null; save(w[0], w[1], w[2]) } }
    function edit() { forceActiveFocus(); selectAll() }
    function type(first) {                   // a digit pressed on the row begins the typing
        forceActiveFocus()
        text = first
        typedOn = about
        dirty = true
        cursorPosition = text.length
    }
    function oldBack() {
        list.close()
        if (refusedNow) forget(about, box)
        take()
        selectAll()
    }

    Component.onCompleted: take()
    onSavedChanged: if (!dirty && !refusedNow) take()
    onRefusedNowChanged: take()
    onRefusedTextChanged: if (!dirty) take()
    onAboutChanged: { if (dirty) { waiting = [typedOn, box, text]; Qt.callLater(flush) } take() }
    onTextEdited: {
        if (!dirty) { dirty = true; typedOn = about }
        offer()
    }
    onActiveFocusChanged: {
        if (activeFocus) return
        list.close()
        if (dirty) keep()
        cursorPosition = 0
    }

    Keys.onPressed: (ev) => {
        const k = ev.key, ctrl = !!(ev.modifiers & Qt.ControlModifier), shift = !!(ev.modifiers & Qt.ShiftModifier)
        ev.accepted = false
        if (ev.modifiers & Qt.AltModifier) return
        if (ctrl) {
            if (k === Qt.Key_Z && !shift) {
                ev.accepted = true
                if (dirty || refusedNow) oldBack(); else undoAsked()
            } else if ((k === Qt.Key_Y || k === Qt.Key_Z) && !dirty) {
                ev.accepted = true
                redoAsked()
            }
            return
        }
        const up = k === Qt.Key_Up, down = k === Qt.Key_Down
        if ((up || down) && !shift) {
            ev.accepted = true
            if (list.visible) pick = down ? Math.min(choices.length - 1, pick + 1) : Math.max(-1, pick - 1)
            else if (keep()) moved(down ? 1 : -1, 0)
        } else if (k === Qt.Key_Tab || k === Qt.Key_Backtab) {
            ev.accepted = true
            if (keep()) moved(0, k === Qt.Key_Backtab || shift ? -1 : 1)
        } else if (k === Qt.Key_Return || k === Qt.Key_Enter) {
            ev.accepted = true
            if (ev.isAutoRepeat) return
            if (list.visible && pick >= 0) choose(choices[pick])
            else if (keep()) done()
        } else if (k === Qt.Key_Escape) {
            ev.accepted = true
            if (list.visible) { list.close(); return }
            oldBack()
            done()
        }
    }

    // ---- the names offered while he types (the same list and typo help as NameBox.qml)
    function offer() {
        choices = vm ? vm.nameChoices(text) : []
        const near = vm && text !== saved ? vm.nameHint(text) : ""
        pick = near !== "" ? choices.indexOf(near) : -1
        if (choices.length > 0) list.open(); else list.close()
    }
    function choose(name) {
        if (!dirty) { dirty = true; typedOn = about }
        text = name
        if (keep()) done()
    }

    color: Press.ink
    selectionColor: Press.accent
    selectedTextColor: Press.accentInk
    selectByMouse: true
    font.family: Press.font
    font.pixelSize: Press.body
    font.weight: Font.DemiBold
    font.features: ({"tnum": 1})
    implicitHeight: 26
    leftPadding: 5
    rightPadding: 5
    topPadding: 0
    bottomPadding: 0
    verticalAlignment: TextInput.AlignVCenter
    background: Rectangle {
        radius: Press.radius
        color: Press.raised
        border.width: root.refusedNow || root.draft || root.activeFocus ? 2 : 1
        border.color: root.refusedNow ? Press.unread : root.draft ? Press.cut
                      : root.activeFocus ? Press.accent : Press.line
    }
    ToolTip.visible: hovered && !activeFocus && contentWidth > width - 10
    ToolTip.delay: 600
    ToolTip.text: text
    MouseArea {                              // the row's own menu, not the text box's copy and paste one
        anchors.fill: parent
        acceptedButtons: Qt.RightButton
        cursorShape: Qt.IBeamCursor
        onClicked: (ev) => root.menuAsked(ev.x, ev.y)
    }

    Popup {
        id: list
        objectName: root.objectName + "List"
        readonly property real tall: root.choices.length * 28 + 6
        // above the box where there is no room under it
        y: visible && root.mapToItem(null, 0, root.height).y + tall + 4 > root.Window.height ? -tall - 2 : root.height + 2
        width: Math.max(root.width, 180)
        topInset: 0; bottomInset: 0; leftInset: 0; rightInset: 0      // the style draws outside otherwise
        topPadding: 3; bottomPadding: 3; leftPadding: 3; rightPadding: 3
        focus: false
        enter: null
        exit: null
        closePolicy: Popup.CloseOnPressOutsideParent
        background: Rectangle { radius: Press.radius; color: Press.raised; border.color: Press.line }
        contentItem: ListView {
            implicitHeight: contentHeight
            interactive: false
            model: root.choices
            delegate: ItemDelegate {
                id: choice
                required property int index
                required property string modelData
                objectName: list.objectName + index
                width: ListView.view.width
                height: 28
                topInset: 0; bottomInset: 0; leftInset: 0; rightInset: 0
                topPadding: 0; bottomPadding: 0; leftPadding: 7; rightPadding: 7
                focusPolicy: Qt.NoFocus      // a press must not take the keys from the box
                background: Rectangle {
                    radius: 4
                    color: choice.index === root.pick ? Press.accentSoft : choice.hovered ? Press.hover : "transparent"
                }
                contentItem: Text {
                    text: choice.modelData + (choice.index === root.pick && root.text !== choice.modelData ? "   (Enter)" : "")
                    font.family: Press.font
                    font.pixelSize: Press.small
                    color: Press.ink
                    elide: Text.ElideRight
                    verticalAlignment: Text.AlignVCenter
                }
                onClicked: root.choose(choice.modelData)
            }
        }
    }
}
