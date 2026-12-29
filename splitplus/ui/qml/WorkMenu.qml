import QtQuick
import QtQuick.Controls
import QtQml.Models

// The one menu of the new screens. Its lines are given when it opens: {id, text, keys, on}, with id ""
// for a line between groups. picked(id) comes after it has closed, so what the entry does may open a
// box, take the keys or change the thing the menu was opened on.
AppMenu {
    id: root
    objectName: "workMenu"
    property var lines: []
    property string choice: ""
    signal picked(string id)

    function show(entries, item, px, py) {
        choice = ""
        lines = []
        if (entries.length === 0) return
        lines = entries
        popup(item, px, py)
    }
    enter: null
    exit: null
    topInset: 0; bottomInset: 0; leftInset: 0; rightInset: 0      // its frame is its size: 4 px under its button
    topPadding: 5
    bottomPadding: 5
    leftPadding: 5
    rightPadding: 5
    function fit() {
        let w = 220
        for (let i = 0; i < count; i++) w = Math.max(w, itemAt(i).implicitWidth)
        width = Math.min(w + leftPadding + rightPadding, 520)
    }
    onClosed: {
        const id = choice
        choice = ""
        if (id !== "") Qt.callLater(root.picked, id)
    }
    background: Rectangle {
        implicitWidth: 230
        radius: Press.radius
        color: Press.raised
        border.color: Press.line
    }
    Instantiator {
        model: root.lines
        delegate: MenuItem {
            id: entry
            required property var modelData
            readonly property bool rule: (modelData.id || "") === ""
            property string entryId: modelData.id || ""
            property string keys: modelData.keys || ""
            objectName: rule ? "" : "workEntry_" + entryId
            text: modelData.text || ""
            enabled: !rule && modelData.on !== false
            activeFocusOnTab: !rule
            implicitHeight: rule ? 11 : 32
            implicitWidth: rule ? 0 : name.implicitWidth + (keyText.visible ? keyText.implicitWidth + 28 : 0) + 20
            padding: 0
            leftPadding: 10
            rightPadding: 10
            leftInset: 0
            rightInset: 0
            topInset: 0
            bottomInset: 0
            indicator: null
            arrow: null
            onTriggered: root.choice = entryId
            background: Rectangle {
                radius: 4
                color: entry.enabled && (entry.highlighted || entry.down) ? Press.accentSoft : "transparent"
                Rectangle {
                    visible: entry.rule
                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter }
                    height: 1
                    color: Press.line
                }
            }
            contentItem: Item {
                visible: !entry.rule
                Text {
                    id: name
                    anchors { left: parent.left; verticalCenter: parent.verticalCenter }
                    width: Math.min(implicitWidth, parent.width - (keyText.visible ? keyText.implicitWidth + 12 : 0))
                    elide: Text.ElideRight
                    text: entry.text
                    font.family: Press.font
                    font.pixelSize: Press.body
                    color: Press.ink
                    opacity: entry.enabled ? 1 : 0.45
                }
                Text {
                    id: keyText
                    visible: entry.keys !== ""
                    anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                    text: entry.keys
                    font.family: Press.font
                    font.pixelSize: Press.small
                    color: Press.ink2
                    opacity: entry.enabled ? 1 : 0.45
                }
            }
        }
        onObjectAdded: (i, o) => root.insertItem(i, o)
        onObjectRemoved: (i, o) => root.removeItem(o)
    }
}
