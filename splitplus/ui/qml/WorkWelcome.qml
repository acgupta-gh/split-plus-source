import QtQuick
import QtQuick.Controls

// The welcome card: what Split+ does in three steps, and its own words in plain English (the texts are
// app's, ui/terms.py). It opens once by itself, when the window first has the keys, and again from
// Help. Closed any way (Start, Enter, Esc, a press beside it) it counts as seen.
WorkAsk {
    id: root
    objectName: "workWelcomeBox"
    most: 640
    heading: "Welcome to Split+"
    main: "Start"
    onClosed: app.welcomeClosed()
    onAboutToShow: list.contentY = 0

    Flickable {
        id: list
        objectName: "workWelcomeScroll"
        width: parent.width
        height: Math.min(all.height, Math.max(120, (root.parent ? root.parent.height : 640) - 190))
        contentHeight: all.height
        clip: true
        focus: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: list.contentHeight > list.height + 1 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
        function by(px) { contentY = Math.max(0, Math.min(Math.max(0, contentHeight - height), contentY + px)) }
        Keys.onPressed: (ev) => {
            const go = {[Qt.Key_Up]: -40, [Qt.Key_Down]: 40, [Qt.Key_PageUp]: -height, [Qt.Key_PageDown]: height}[ev.key]
            if (go === undefined) return
            by(go)
            ev.accepted = true
        }
        Column {
            id: all
            width: list.width - 14
            spacing: 8
            Repeater {
                model: app.newWelcomeSteps
                Item {
                    id: step
                    required property int index
                    required property string modelData
                    width: all.width
                    height: Math.max(24, stepText.height)
                    Rectangle {
                        width: 24; height: 24; radius: 12
                        color: Press.accentSoft
                        Text { anchors.centerIn: parent; text: step.index + 1; font.family: Press.font; font.pixelSize: Press.small; font.weight: Font.Bold; color: Press.ink }
                    }
                    Text {
                        id: stepText
                        objectName: "workWelcomeStep_" + step.index
                        x: 34; y: 2
                        width: parent.width - x
                        text: step.modelData
                        wrapMode: Text.WordWrap
                        font.family: Press.font; font.pixelSize: Press.body
                        color: Press.ink
                    }
                }
            }
            Text {
                topPadding: 8
                text: "Words you will see"
                font.family: Press.font; font.pixelSize: Press.body; font.weight: Font.Bold
                color: Press.ink
            }
            Repeater {
                model: app.newWelcomeTerms
                Text {
                    required property int index
                    required property string modelData
                    objectName: "workWelcomeTerm_" + index
                    width: all.width
                    text: modelData
                    wrapMode: Text.WordWrap
                    font.family: Press.font; font.pixelSize: Press.small
                    color: Press.ink2
                }
            }
        }
    }
}
