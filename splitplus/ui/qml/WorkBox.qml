import QtQuick
import QtQuick.Controls

// The text box of the new screens. `saved` is what the app holds; `about` is the key of what the box
// is about. save(about, text) comes on Enter and when he goes elsewhere, always for the thing he
// typed it on, also when another one is in front by then. Esc puts the old text back. done() = the
// keys go back to the screen. While he types, a refresh from the app never wipes his words.
TextField {
    id: root
    property bool isTextBox: true
    property string saved: ""
    property string about: ""
    property bool plain: false               // no frame until he points at it (names above the three pages)
    property string typedOn: ""
    property string typedFrom: ""
    property bool refused: false             // set in onSave when what he typed cannot be: Enter then leaves him in the box
    property string better: ""              // Enter keeps this instead: the name of the list his slip stands for
    property bool showsFirst: false          // a page: what he typed is shown before any answer is taken for it
    readonly property bool changed: activeFocus && text.trim() !== typedFrom.trim()
    signal undoAsked()                       // Ctrl+Z / Ctrl+Y with nothing typed: the last change of the book
    signal redoAsked()
    signal save(string about, string text)
    signal done()

    function take() { text = saved; typedOn = about; typedFrom = saved; cursorPosition = 0 }
    function keep() {
        const t = text, on = typedOn, was = typedFrom
        typedFrom = t
        refused = false
        if (t.trim() !== was.trim())
            save(on, t)
        if (refused)
            typedFrom = was
    }
    function enter() {
        if (better !== "") text = better
        keep()
        if (refused) selectAll()
        else done()
    }
    function edit() { forceActiveFocus(); selectAll() }
    Component.onCompleted: take()
    onSavedChanged: if (!activeFocus || typedOn !== about || text === typedFrom) take()
    onAboutChanged: { if (activeFocus) keep(); take() }
    onActiveFocusChanged: {
        if (activeFocus) { typedOn = about; typedFrom = saved }
        else { keep(); Qt.callLater(take) }          // refused words: the app's own again
    }
    Keys.onReturnPressed: enter()
    Keys.onEnterPressed: enter()
    Keys.onPressed: (ev) => {
        if (ev.modifiers !== Qt.ControlModifier || (ev.key !== Qt.Key_Z && ev.key !== Qt.Key_Y) || text !== typedFrom) return
        ev.accepted = true
        if (!ev.isAutoRepeat) ev.key === Qt.Key_Z ? undoAsked() : redoAsked()
    }
    Keys.onEscapePressed: { take(); done() }

    color: Press.ink
    placeholderTextColor: Press.ink3
    selectionColor: Press.accent
    selectedTextColor: Press.accentInk
    selectByMouse: true
    font.family: Press.font
    font.pixelSize: Press.body
    implicitHeight: 30
    leftPadding: 7
    rightPadding: 7
    topPadding: 0
    bottomPadding: 0
    verticalAlignment: TextInput.AlignVCenter
    background: Rectangle {
        radius: Press.radius
        color: root.plain && !root.activeFocus && !root.hovered ? "transparent" : Press.raised
        border.width: root.activeFocus ? 2 : 1
        border.color: root.activeFocus ? Press.accent
                      : root.plain && !root.hovered ? "transparent" : Press.line
    }
}
