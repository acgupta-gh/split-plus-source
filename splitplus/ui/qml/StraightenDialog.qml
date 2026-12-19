import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// "Straighten by hand…" (2.10): a page tilted too much for Split+ to straighten by itself.
// The page large, turned live as he moves the slider (the picture comes from the same
// straightening the export uses), a faint grid of level lines to judge it by, the angle as a
// slider (-15..15, steps of 0.1), a number box and Left / Right a little. Right of the middle turns
// the page right, as his hand moves (19 Dec 2026; `angle` itself stays anticlockwise, as the export uses it). Straighten / No tilt = ONE
// Undo step each (app.straightenPage); Cancel and Esc change nothing. Nothing is overwritten
// and the book PDF is never written to, so nothing needs asking (EVERY SCREEN check 5).
Dialog {
    id: root
    objectName: "straightenDialog"
    property int page: 0
    property real angle: 0             // degrees anticlockwise (+ turns the page to the left)
    property string note: ""

    modal: true
    closePolicy: Popup.CloseOnEscape   // Esc = Cancel: nothing changes
    anchors.centerIn: Overlay.overlay
    width: Math.min(760, (Overlay.overlay ? Overlay.overlay.width : 800) - 60)
    height: Math.min(660, (Overlay.overlay ? Overlay.overlay.height : 700) - 30)
    padding: 18
    topPadding: 6
    bottomPadding: 4
    topInset: 0; bottomInset: 0; leftInset: 0; rightInset: 0      // the style draws 32 px past each side
    background: Rectangle { radius: 12; color: Theme.card; border.color: Theme.line }

    function openFor(p, start, why) {
        page = p
        angle = Math.max(-15, Math.min(15, Math.round(start * 10) / 10))
        note = why
        open()
    }
    function setAngle(a) {
        if (isNaN(a)) return
        angle = Math.max(-15, Math.min(15, Math.round(a * 10) / 10))
    }
    function apply(a) {
        app.straightenPage(page, a)
        close()
    }
    readonly property real shown: angle === 0 ? 0 : -angle      // what he sees: + is to the right
    onShownChanged: if (!box.activeFocus) box.text = shown.toFixed(1)

    header: ColumnLayout {
        spacing: 2
        Label {
            Layout.topMargin: 14
            Layout.leftMargin: 18
            text: "Straighten page " + root.page + " by hand"
            font.family: Theme.displayFont
            font.pixelSize: 19
            font.weight: Font.DemiBold
            color: Theme.text
        }
        Label {
            Layout.leftMargin: 18
            Layout.rightMargin: 18
            Layout.fillWidth: true
            text: "Drag the slider: right turns the page right, left turns it left. Stop when its lines of "
                  + "print run along the level lines. Only the exported files change; the book PDF does not."
                  + (root.note !== "" ? " " + root.note : "")
            wrapMode: Text.WordWrap
            font.pixelSize: 12
            color: Theme.subtext
        }
    }

    contentItem: ColumnLayout {
        spacing: 8
        Item {
            id: stage
            Layout.fillWidth: true
            Layout.fillHeight: true
            Rectangle {
                id: paper
                anchors.centerIn: parent
                readonly property real aspect: (pic.status === Image.Ready && pic.implicitHeight > 0)
                                               ? pic.implicitWidth / pic.implicitHeight : 0.72
                width: Math.min(stage.width, stage.height * aspect)
                height: width / aspect
                color: "white"
                border.color: Theme.line
                Image {
                    id: pic
                    objectName: "straightenPicture"
                    anchors.fill: parent
                    anchors.margins: 1
                    readonly property int turn: app.pageTurns[String(root.page)] || 0
                    readonly property string rescan: app.pageSources[String(root.page)] || ""
                    source: root.visible && root.page > 0
                            ? "image://pages/" + app.bookKey + "/" + root.page + "?"
                              + [turn ? "rot=" + turn : "", rescan !== "" ? "src=" + encodeURIComponent(rescan) : "",
                                 "tilt=" + root.angle.toFixed(1)].filter(function(x) { return x !== "" }).join("&")
                            : ""
                    sourceSize.height: 640
                    asynchronous: true
                    cache: false
                    fillMode: Image.PreserveAspectFit
                }
                Repeater {          // the faint level lines he lines the print up with
                    model: 24
                    Rectangle {
                        required property int index
                        x: 1
                        width: paper.width - 2
                        y: (index + 1) * paper.height / 25
                        height: 1
                        color: Theme.accent
                        opacity: 0.22
                    }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            ActionButton {
                objectName: "straightenLeft"
                text: "Left a little"
                onClicked: root.setAngle(root.angle + 0.1)
            }
            Slider {
                id: slider
                objectName: "straightenSlider"
                Layout.fillWidth: true
                from: -15; to: 15; stepSize: 0.1
                snapMode: Slider.SnapAlways
                value: root.shown
                onMoved: root.setAngle(-value)
            }
            ActionButton {
                objectName: "straightenRight"
                text: "Right a little"
                onClicked: root.setAngle(root.angle - 0.1)
            }
            TextBox {
                id: box
                objectName: "straightenBox"
                Layout.preferredWidth: 64
                horizontalAlignment: Text.AlignRight
                text: root.shown.toFixed(1)
                validator: DoubleValidator { bottom: -15; top: 15; decimals: 1; notation: DoubleValidator.StandardNotation }
                onEditingFinished: root.setAngle(-parseFloat(text.replace(",", ".")))
                onActiveFocusChanged: if (!activeFocus) text = root.shown.toFixed(1)
            }
            Label { text: "°"; font.pixelSize: 13; color: Theme.text }
        }
    }

    footer: Item {
        implicitHeight: 58
        RowLayout {
            anchors { fill: parent; leftMargin: 18; rightMargin: 18; bottomMargin: 12; topMargin: 4 }
            spacing: 10
            ActionButton {
                objectName: "straightenNone"
                text: "No tilt"
                onClicked: root.apply(0)
            }
            Item { Layout.fillWidth: true }
            ActionButton {
                objectName: "straightenCancel"
                text: "Cancel"
                onClicked: root.close()
            }
            AccentButton {
                objectName: "straightenApply"
                text: "Straighten"
                onClicked: root.apply(root.angle)
            }
        }
    }
}
