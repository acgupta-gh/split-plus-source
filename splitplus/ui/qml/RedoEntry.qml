import QtQuick

// "Redo …" under a right-click menu's Undo: there only while something he undid can come back
// (his pick, 19 Dec 2026), so the menus are no longer than they were.
MenuEntry {
    objectName: "menuRedo"
    text: app.redoText
    keys: "Ctrl+Y"
    visible: app.redoText !== ""
    height: visible ? implicitHeight : 0
    onTriggered: app.redoEdit()
}
