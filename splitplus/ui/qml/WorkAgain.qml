import QtQuick
import QtQuick.Controls

// "These files are already in the folder": the one question before anything there is touched. It opens
// by itself when the export asks (app.exportCheck.asked) and gives back one answer: keep, replace,
// missing or cancel. Enter is always "Keep both", which touches nothing. Replace writes over files and
// takes old ones away, so it has no key, and a press only counts when it began well after the box came
// up: the second press of a double press on "Export" can never land on it.
Popup {
    id: root
    objectName: "workAgain"
    readonly property var a: app.exportCheck.again || ({})
    readonly property int changed: a.changed || 0
    readonly property int gone: a.gone || 0
    readonly property int missing: a.missing || 0
    readonly property string why: a.why || ""
    property real openedAt: 0
    property bool answered: true
    property bool replaceMeant: false

    function files(n) { return n === 1 ? "1 file" : n + " files" }
    function are(n) { return n === 1 ? "is" : "are" }
    function give(what) {                    // one answer, whatever else is pressed on the way out
        if (answered) return
        answered = true
        close()
        app.exportCheck.answer(what)
    }
    function soon(ms) { return Date.now() - openedAt < ms }

    Connections {
        target: app.exportCheck
        function onAsked() { if (app.exportCheck.takes) root.open() }
        function onTold() { if (root.opened && root.a.on === false) { root.answered = true; root.close() } }
    }

    parent: Overlay.overlay
    x: Math.round((parent.width - width) / 2)
    y: Math.round((parent.height - height) / 2)
    width: Math.min(620, parent ? parent.width - 40 : 620)
    height: Math.min(520, parent ? parent.height - 40 : 520, head.height + 14 + all.height + 18 + feet.height + 48)
    topInset: 0; bottomInset: 0; leftInset: 0; rightInset: 0      // the style draws the frame outside the box
    topPadding: 24; bottomPadding: 24; leftPadding: 24; rightPadding: 24
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape         // a press beside it does nothing: that may be the end of a double press
    enter: null
    exit: null
    Overlay.modal: Rectangle { color: Qt.rgba(10 / 255, 14 / 255, 16 / 255, 0.5) }
    background: Rectangle { radius: 10; color: Press.raised; border.color: Press.line }
    onAboutToShow: { answered = false; replaceMeant = false; openedAt = Date.now(); flick.contentY = 0 }
    onOpened: { openedAt = Date.now(); keys.forceActiveFocus() }
    onClosed: give("cancel")                 // Esc

    component Name: Text {
        width: parent.width
        wrapMode: Text.WordWrap
        textFormat: Text.PlainText
        font.family: Press.font
        font.pixelSize: Press.body
        font.weight: Font.DemiBold
        color: Press.ink
    }
    component Words: Text {
        width: parent.width
        wrapMode: Text.WrapAtWordBoundaryOrAnywhere
        textFormat: Text.PlainText
        font.family: Press.font
        font.pixelSize: Press.body
        lineHeight: 1.15
        color: Press.ink2
    }
    component Names: Column {
        id: names
        property var list: []
        property int count: 0
        width: parent.width
        visible: list.length > 0
        Repeater {
            model: names.list.slice(0, 4)
            Text {
                id: one
                required property string modelData
                x: 14
                width: names.width - 14
                height: 20
                text: modelData
                textFormat: Text.PlainText
                elide: Text.ElideMiddle
                font.family: Press.font
                font.pixelSize: Press.small
                color: Press.ink2
                HoverHandler { id: over }
                ToolTip.visible: over.hovered && one.truncated
                ToolTip.delay: 600
                ToolTip.text: modelData
            }
        }
        Text {
            x: 14
            height: 20
            visible: text !== ""
            text: names.count > 4 ? "and " + (names.count - 4) + " more" : ""
            font.family: Press.font
            font.pixelSize: Press.small
            color: Press.ink2
        }
    }

    contentItem: FocusScope {
        id: keys
        focus: true
        Keys.onPressed: (ev) => {
            const k = ev.key
            ev.accepted = true
            if (k === Qt.Key_Return || k === Qt.Key_Enter) { if (!ev.isAutoRepeat && !root.soon(300)) root.give("keep") }
            else if (k === Qt.Key_Escape) { if (!ev.isAutoRepeat) root.give("cancel") }
            else if (k === Qt.Key_Up) root.scroll(-40)
            else if (k === Qt.Key_Down) root.scroll(40)
            else if (k === Qt.Key_PageUp) root.scroll(30 - flick.height)
            else if (k === Qt.Key_PageDown) root.scroll(flick.height - 30)
            else if (k === Qt.Key_Home) root.scroll(-1e6)
            else if (k === Qt.Key_End) root.scroll(1e6)
        }

        Column {
            id: head
            width: parent.width
            spacing: 4
            Text {
                width: parent.width
                text: "These files are already in the folder"
                wrapMode: Text.WordWrap
                font.family: Press.font
                font.pixelSize: 16
                font.weight: Font.Bold
                color: Press.ink
            }
            Text {
                id: path
                width: parent.width
                text: root.a.folder || ""
                textFormat: Text.PlainText
                elide: Text.ElideMiddle
                font.family: Press.font
                font.pixelSize: Press.body
                color: Press.ink2
                HoverHandler { id: overPath }
                ToolTip.visible: overPath.hovered && path.truncated
                ToolTip.delay: 600
                ToolTip.text: text
            }
        }
        Flickable {
            id: flick
            objectName: "workAgainText"
            anchors { top: head.bottom; topMargin: 14; left: parent.left; right: parent.right; bottom: feet.top; bottomMargin: 18 }
            contentHeight: all.height
            clip: true
            interactive: contentHeight > height + 1
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {
                width: 11
                padding: 3
                background: null
                policy: flick.interactive ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
                contentItem: Rectangle { implicitWidth: 5; radius: 2.5; color: Press.ink3 }
            }
            Column {
                id: all
                width: flick.width - 16
                spacing: 14
                Column {
                    objectName: "workAgainKeepText"
                    width: parent.width
                    spacing: 2
                    Name { text: "Keep both" }
                    Words { text: "The new files go to a new folder beside it" + (root.a.keepName ? ": “" + root.a.keepName + "”." : ".") }
                }
                Column {
                    objectName: "workAgainReplaceText"
                    width: parent.width
                    spacing: 2
                    Name { text: "Replace" }
                    Words {
                        readonly property int n: root.a.over === undefined ? -1 : root.a.over
                        text: n < 0 ? "Files with the same names are written over, and files of the last export that this one does not write again are removed."
                              : n === 0 ? "No file is written over." : root.files(n) + " " + root.are(n) + " written over."
                    }
                    Names { list: root.a.overNames || []; count: root.a.over || 0 }
                    Row {
                        objectName: "workAgainChanged"
                        visible: root.changed > 0
                        width: parent.width
                        topPadding: 6
                        spacing: 8
                        WorkSign { st: "unread"; size: 18 }
                        Column {
                            width: parent.width - 26
                            spacing: 2
                            Name { text: "You changed " + root.files(root.changed) + " there since the last export." }
                            Words { text: "Replace loses " + (root.changed === 1 ? "that change:" : "those changes:") }
                            Names { list: root.a.changedNames || []; count: root.changed }
                        }
                    }
                    Words {
                        visible: root.gone > 0
                        topPadding: 6
                        text: (root.gone === 1 ? "1 old file" : root.gone + " old files") + " of the last export " + root.are(root.gone)
                              + " removed, because this export does not write " + (root.gone === 1 ? "it" : "them") + " again:"
                    }
                    Names { visible: root.gone > 0 && list.length > 0; list: root.a.goneNames || []; count: root.gone }
                }
                Column {
                    objectName: "workAgainMissingText"
                    visible: root.missing > 0
                    width: parent.width
                    spacing: 2
                    Name { text: "Only the missing files" }
                    Words {
                        text: root.why !== "" ? "Not possible: " + root.why.replace(/\.+$/, "") + "."
                                              : root.files(root.missing) + " " + root.are(root.missing) + " not there. Nothing else in the folder is touched."
                    }
                    Names { visible: root.why === "" && list.length > 0; list: root.a.missingNames || []; count: root.missing }
                }
            }
        }
        Row {
            id: feet
            anchors { right: parent.right; bottom: parent.bottom }
            spacing: 8
            WorkButton { objectName: "workAgainCancel"; height: 36; text: "Cancel"; keys: "Esc"; onClicked: root.give("cancel") }
            WorkButton {
                objectName: "workAgainMissing"
                visible: root.missing > 0 && root.why === ""
                height: 36
                text: root.missing === 1 ? "Only the missing file" : "Only the missing " + root.missing + " files"
                onClicked: if (!root.soon(300)) root.give("missing")
            }
            WorkButton {
                objectName: "workAgainReplace"
                height: 36
                text: "Replace"
                // the press itself must have begun late enough, on this button; a second press of a pair never counts
                onPressed: root.replaceMeant = !root.soon(Math.max(700, Application.styleHints.mouseDoubleClickInterval + 100))
                onClicked: if (root.replaceMeant) root.give("replace")
                onCanceled: root.replaceMeant = false
            }
            WorkButton { objectName: "workAgainKeep"; look: "main"; text: "Keep both"; keys: "Enter"; onClicked: if (!root.soon(300)) root.give("keep") }
        }
    }
    function scroll(by) {
        flick.contentY = Math.max(0, Math.min(Math.max(0, flick.contentHeight - flick.height), flick.contentY + by))
    }
}
