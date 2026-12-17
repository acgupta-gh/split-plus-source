import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// One question in "Needs you": the page itself (its top, where a heading stands; the whole
// page when the question is about the page), a few plain words, and Yes / No. A click on the
// picture shows the page large (Review), with the same answers.
Rectangle {
    id: root
    required property int needIndex
    required property int page
    required property string name
    required property string short
    required property string why
    required property int turn
    required property int other            // the page it may really start on (0 = none named)
    required property real startY          // where on the page it starts (0 = at the top)
    required property bool canYes
    required property bool canNo
    property string yesText: "Yes"
    property string noText: "No"
    property bool wholePage: false
    property bool problem: false
    property bool askTurn: false           // "which way?": a button for each way
    property var once: function(answer) { answer() }      // NeedsView: not twice within a double click
    readonly property bool current: app.selectedNeed === needIndex
    signal menuAsked(var at, real x, real y)

    radius: 8
    color: Theme.card
    border.color: current ? Theme.accent : Theme.line
    border.width: current ? 2 : 1
    implicitHeight: col.implicitHeight + 20

    MouseArea {
        id: anywhere
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onClicked: function(ev) {
            app.selectNeed(root.needIndex)
            if (ev.button === Qt.RightButton) root.menuAsked(anywhere, ev.x, ev.y)
        }
    }
    ColumnLayout {
        id: col
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 10 }
        spacing: 6
        Rectangle {
            visible: root.page > 0             // "page not found": nothing to show
            Layout.fillWidth: true
            implicitHeight: 176
            color: root.page > 0 && !root.wholePage ? "white" : Theme.sunken
            border.color: Theme.line
            clip: true
            Image {
                id: pic
                objectName: "needCardImage"
                readonly property int deg: root.turn !== 0 ? root.turn : (app.pageTurns[String(root.page)] || 0)
                readonly property real shape: status === Image.Ready && implicitWidth > 0 ? implicitHeight / implicitWidth : 1.4
                x: 1
                width: parent.width - 2
                height: root.wholePage ? parent.height - 2 : width * shape
                // the part of the page where the start is: its top, or the line it is cut at
                y: root.wholePage ? 1 : 1 - Math.max(0, Math.min(root.startY * height - 50, height - parent.height))
                source: root.page > 0 ? "image://pages/" + app.bookKey + "/" + root.page + (deg ? "?rot=" + deg : "") : ""
                sourceSize.height: 620
                asynchronous: true
                fillMode: Image.PreserveAspectFit
            }
            Rectangle {       // the page is cut here: what is above stays with the one before
                objectName: "needCardCut"
                visible: !root.wholePage && root.page > 0 && root.startY > 0.001
                width: parent.width
                height: 2
                y: pic.y + root.startY * pic.height
                color: Theme.accent
            }
            MouseArea {
                id: picArea
                objectName: "needCardPicture"
                anchors.fill: parent
                enabled: root.page > 0
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                onClicked: function(ev) {
                    if (ev.button === Qt.RightButton) {
                        app.selectNeed(root.needIndex)
                        root.menuAsked(picArea, ev.x, ev.y)
                    } else {
                        app.reviewNeed(root.needIndex)
                    }
                }
                ToolTip.visible: containsMouse
                ToolTip.delay: 500
                ToolTip.text: "Show this page large"
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Label {
                Layout.fillWidth: true
                text: root.name
                textFormat: Text.PlainText
                elide: Text.ElideRight
                font.pixelSize: 14
                font.weight: Font.DemiBold
                color: Theme.text
            }
            Label {
                visible: root.page > 0
                text: "p. " + root.page
                font.pixelSize: 13
                color: Theme.subtext
            }
        }
        Label {
            id: reason
            Layout.fillWidth: true
            Layout.preferredHeight: 34        // two lines, so the buttons of a row stand level
            text: root.short
            textFormat: Text.PlainText
            wrapMode: Text.WordWrap
            maximumLineCount: 2
            elide: Text.ElideRight
            font.pixelSize: 12
            color: Theme.subtext
            HoverHandler { id: over }
            ToolTip.visible: over.hovered && root.why !== root.short
            ToolTip.delay: 500
            ToolTip.text: root.why
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            ActionButton {
                objectName: "needYes"
                visible: root.canYes && root.yesText !== ""
                text: root.yesText
                onClicked: root.once(() => app.answerNeed(root.needIndex, true))
            }
            ActionButton {
                objectName: "needLeft"
                visible: root.askTurn
                text: "Turn left"
                onClicked: root.once(() => app.turnNeed(root.needIndex, 270))
            }
            ActionButton {
                objectName: "needRight"
                visible: root.askTurn
                text: "Turn right"
                onClicked: root.once(() => app.turnNeed(root.needIndex, 90))
            }
            ActionButton {
                objectName: "needNo"
                visible: root.canNo && root.noText !== ""
                text: root.noText
                onClicked: root.once(() => app.answerNeed(root.needIndex, false))
            }
            ActionButton {        // a page tilted too much for the cleaner: he sets the angle himself
                objectName: "needStraighten"
                visible: root.why.startsWith("Page is tilted")
                text: "Straighten by hand…"
                onClicked: root.once(() => app.straightenOpen(root.page))
            }
            ActionButton {
                objectName: "needOther"
                visible: root.other > 0
                text: "It starts on p. " + root.other
                onClicked: root.once(() => app.startElsewhere(root.needIndex))
            }
            ActionButton {
                objectName: "needInChapters"
                visible: root.problem
                text: "Show in Chapters"
                onClicked: { app.selectNeed(root.needIndex); app.goToPlace(0) }
            }
            Item { Layout.fillWidth: true }
        }
    }
}
