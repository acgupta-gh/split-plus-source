import QtQuick
import QtQuick.Controls
import QtQuick.Window

// "Straighten by hand", over the whole new screen: the page at the left as high as fits, with level lines
// to judge its print by, and at the right the slider, a little left or right, and a box for the number.
// The page turns under his hand at once; when he stops it is drawn again by the very straightening the
// export uses. Straighten and No tilt = one Undo step each (app.straightenPage); Cancel and Esc change nothing.
Popup {
    id: root
    objectName: "workStraightenBox"
    property int page: 0
    property real angle: 0                   // degrees anticlockwise, as the export uses it
    property string note: ""
    property int bookKey: 0
    property real openedAt: 0
    readonly property real shown: angle === 0 ? 0 : -angle      // what he sees: + is to the right

    // Asked for by a Python signal: opened when that call is over (as WorkOrder, and for the same reason).
    function openFor(p, start, why) { Qt.callLater(root.show, p, start, why, app.bookKey) }
    function show(p, start, why, uid) {
        if (uid !== app.bookKey) return
        page = p
        bookKey = uid
        note = why || ""
        setAngle(start || 0)
        drawn = angle
        asked = angle
        open()
    }
    function setAngle(a) {
        if (isNaN(a)) return
        angle = Math.max(-15, Math.min(15, Math.round(a * 10) / 10))
        still.restart()
    }
    function apply(a) {
        const p = page
        close()
        app.straightenPage(p, a)
    }
    readonly property int bookNow: app.bookKey
    onBookNowChanged: if (visible && bookNow !== bookKey) close()      // his angle was for the other book's page

    // ---- the picture: `asked` is what is being drawn, `drawn` what the picture on the screen holds
    property real asked: 0
    property real drawn: 0
    Timer { id: still; interval: 200; onTriggered: root.asked = root.angle }

    parent: Overlay.overlay
    x: 12
    y: 12
    width: (parent ? parent.width : 1100) - 24
    height: (parent ? parent.height : 640) - 24
    padding: 0
    topInset: 0; bottomInset: 0; leftInset: 0; rightInset: 0
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape         // a press beside it must not throw his angle away
    enter: null
    exit: null
    Overlay.modal: Rectangle { color: Qt.rgba(10 / 255, 14 / 255, 16 / 255, 0.5) }
    background: Rectangle { radius: 10; color: Press.bg; border.color: Press.line }
    onOpened: { openedAt = Date.now(); keys.forceActiveFocus() }

    component Words: Text {
        width: parent ? parent.width : 0
        wrapMode: Text.WordWrap
        font.family: Press.font
        font.pixelSize: Press.body
        color: Press.ink2
        textFormat: Text.PlainText
        lineHeight: 1.15
    }

    contentItem: FocusScope {
        id: keys
        focus: true
        Keys.onPressed: (ev) => {
            const k = ev.key
            if (k === Qt.Key_Left || k === Qt.Key_Right) {       // may be held down; in the box they move in the number
                if (!box.activeFocus) root.setAngle(root.angle + (k === Qt.Key_Left ? 0.1 : -0.1))
                ev.accepted = true
            } else if (k === Qt.Key_Return || k === Qt.Key_Enter) {
                ev.accepted = true
                if (!ev.isAutoRepeat && Date.now() - root.openedAt > 300) root.apply(root.angle)
            }
        }
        Item {
            id: stage
            anchors { left: parent.left; top: parent.top; bottom: parent.bottom; right: side.left; margins: 12; rightMargin: 16 }
            Rectangle {
                id: paper
                objectName: "workStraightenPaper"
                readonly property real aspect: pic.implicitHeight > 0 && pic.status !== Image.Null ? pic.implicitWidth / pic.implicitHeight : 0.72
                width: Math.round(Math.min(stage.width, stage.height * aspect))
                height: Math.round(Math.min(stage.height, stage.width / aspect))
                anchors.centerIn: parent
                color: Press.paper
                clip: true
                Image {
                    id: pic
                    objectName: "workStraightenPicture"
                    anchors.fill: parent
                    readonly property int turn: (app.pageTurns || {})[String(root.page)] || 0
                    readonly property string rescan: (app.pageSources || {})[String(root.page)] || ""
                    source: root.visible && root.page > 0
                            ? "image://pages/" + app.bookKey + "/" + root.page + "?"
                              + [turn ? "rot=" + turn : "", rescan !== "" ? "src=" + encodeURIComponent(rescan) : "",
                                 "tilt=" + root.asked.toFixed(1)].filter((x) => x !== "").join("&")
                            : ""
                    // drawn to the height asked for before it is turned: a page turned a quarter gets it as its width
                    sourceSize.height: Math.max(400, Math.ceil((turn % 180 ? stage.width * 0.7 : stage.height) * Screen.devicePixelRatio / 100) * 100)
                    asynchronous: true
                    cache: false
                    retainWhileLoading: true  // the page never goes blank under his hand
                    onStatusChanged: if (status === Image.Ready) root.drawn = root.asked
                    onSourceChanged: if (status === Image.Ready) root.drawn = root.asked
                    rotation: root.drawn - root.angle      // the rest of the way, at once
                    smooth: true
                }
                Repeater {                   // the level lines he lines the print up with
                    model: 24
                    Rectangle {
                        required property int index
                        width: paper.width
                        y: Math.round((index + 1) * paper.height / 25)
                        height: 1
                        color: "#0b5d57"     // on paper, so the same in light and dark
                        opacity: 0.32
                    }
                }
                Rectangle { anchors.fill: parent; color: "transparent"; border.color: "#2e000000" }
            }
        }
        Rectangle {
            id: side
            anchors { right: parent.right; top: parent.top; bottom: parent.bottom; margins: 1 }
            width: 300
            radius: 10
            color: Press.panel
            Rectangle { width: 1; height: parent.height; color: Press.line }
            Column {
                id: top
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 20; topMargin: 16 }
                spacing: 9
                Words { text: "Straighten page " + root.page; font.pixelSize: 18; font.weight: Font.Bold; color: Press.ink }
                Words { text: "Turn the page until its lines of print run along the level lines." }
                Slider {
                    id: slider
                    objectName: "workTilt"
                    width: parent.width
                    height: 32
                    leftPadding: 0
                    rightPadding: 0
                    from: -15; to: 15; stepSize: 0.1
                    snapMode: Slider.SnapAlways
                    focusPolicy: Qt.NoFocus
                    value: root.shown
                    onPressedChanged: if (pressed) root.keep()
                    onMoved: root.setAngle(-value)
                    background: Rectangle {
                        y: slider.height / 2 - 2
                        width: slider.width
                        height: 4
                        radius: 2
                        color: Press.line
                        Rectangle { x: parent.width / 2 - 1; y: -5; width: 2; height: 14; color: Press.ink3 }      // level
                    }
                    handle: Rectangle {
                        x: slider.visualPosition * (slider.width - width)
                        y: (slider.height - height) / 2
                        width: 20; height: 20; radius: 10
                        color: Press.accent
                        border.color: Press.raised
                        border.width: 2
                    }
                }
                Row {
                    spacing: 6
                    WorkBox {
                        id: box
                        objectName: "workTiltBox"
                        width: 64
                        horizontalAlignment: Text.AlignRight
                        about: "tilt"
                        saved: root.shown.toFixed(1)
                        Accessible.name: "Degrees to the right"
                        onSave: (about, t) => {
                            const n = Number(t.trim().replace(",", ".").replace("\u2212", "-"))
                            if (t.trim() === "" || isNaN(n)) app.message("“" + t + "” is not a number of degrees.")
                            else {
                                if (Math.abs(n) > 15) app.message("Straighten by at most 15° either way.")
                                root.setAngle(-n)
                            }
                        }
                        onDone: keys.forceActiveFocus()
                    }
                    Words {
                        anchors.verticalCenter: parent.verticalCenter
                        width: implicitWidth
                        text: "degrees (minus = to the left)"
                    }
                }
                WorkButton { objectName: "workTiltLeft"; width: parent.width; wide: true; text: "A little left"; keys: "Left"; onClicked: { root.keep(); root.setAngle(root.angle + 0.1) } }
                WorkButton { objectName: "workTiltRight"; width: parent.width; wide: true; text: "A little right"; keys: "Right"; onClicked: { root.keep(); root.setAngle(root.angle - 0.1) } }
                WorkButton { objectName: "workTiltNone"; width: parent.width; wide: true; text: "No tilt"; tip: "The page goes out as scanned, not straightened by you"; onClicked: root.apply(0) }
            }
            Flickable {                      // the note can be long: it scrolls, the buttons stay
                anchors { left: top.left; right: top.right; top: top.bottom; bottom: foot.top; topMargin: 10; bottomMargin: 10 }
                clip: true
                contentHeight: more.implicitHeight
                boundsBehavior: Flickable.StopAtBounds
                Words {
                    id: more
                    objectName: "workTiltNote"
                    text: "Only the files that are written change, never your book file." + (root.note !== "" ? " " + root.note : "")
                }
            }
            Column {
                id: foot
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 20; bottomMargin: 16 }
                spacing: 8
                WorkButton { objectName: "workTiltYes"; width: parent.width; wide: true; look: "main"; text: "Straighten"; keys: "Enter"; onClicked: { root.keep(); root.apply(root.angle) } }
                WorkButton { objectName: "workTiltCancel"; width: parent.width; wide: true; text: "Cancel"; keys: "Esc"; onClicked: root.close() }
            }
        }
    }
    function keep() { if (box.activeFocus) { box.keep(); keys.forceActiveFocus() } }      // a number half typed counts
}
