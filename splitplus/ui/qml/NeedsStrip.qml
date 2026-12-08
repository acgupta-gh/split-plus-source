import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// One line at the top of the plan (Tax+'s "Needs you" line): what is waiting on
// HIM, each part a door to where it is dealt with; what was fixed for him on the
// right. It computes nothing: every count is the one the left panel shows.
Rectangle {
    id: root
    objectName: "needsStrip"
    signal go(int view)

    implicitHeight: 40
    radius: 6
    color: app.needsCount > 0 ? Theme.checkSoft : Theme.sureSoft
    border.color: Theme.dark ? Theme.line : "transparent"

    component Chip: AbstractButton {
        id: chip
        property string glyph: ""
        hoverEnabled: true
        focusPolicy: Qt.NoFocus
        implicitHeight: 26
        implicitWidth: chipRow.implicitWidth + 18
        background: Rectangle {
            radius: 5
            color: chip.hovered ? Theme.sunken : Theme.card
            border.color: Theme.line
        }
        contentItem: Item {
            Row {
                id: chipRow
                anchors.centerIn: parent
                spacing: 6
                Text {
                    text: chip.text
                    font.pixelSize: 13
                    color: Theme.text
                    anchors.verticalCenter: parent.verticalCenter
                }
                Icon { glyph: ""; size: 9; color: Theme.subtext; anchors.verticalCenter: parent.verticalCenter }
            }
        }
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: 8
        spacing: 8
        Label {
            text: "NEEDS YOU"
            font.pixelSize: 11
            font.weight: Font.DemiBold
            font.letterSpacing: 1
            color: Theme.subtext
        }
        Chip {
            objectName: "stripSections"
            visible: app.sectionDoubtCount > 0
            text: "<b>" + app.sectionDoubtCount + "</b> " + (app.modeLabel === "Chapters" ? "chapter" : "paper")
                  + (app.sectionDoubtCount === 1 ? " start" : " starts") + " to check"
            onClicked: root.go(1)
        }
        Chip {
            objectName: "stripParts"
            visible: app.partDoubtCount > 0
            text: "<b>" + app.partDoubtCount + "</b> " + (app.partDoubtCount === 1 ? "part" : "parts") + " to check"
            onClicked: root.go(1)
        }
        Chip {
            objectName: "stripSuggestions"
            visible: app.suggestionCount > 0
            text: "<b>" + app.suggestionCount + "</b> possible " + (app.modeLabel === "Chapters" ? "chapter" : "paper")
                  + (app.suggestionCount === 1 ? "" : "s") + " to decide"
            onClicked: root.go(1)
        }
        Chip {
            objectName: "stripPages"
            visible: app.pageDoubtCount > 0
            text: "<b>" + app.pageDoubtCount + "</b> " + (app.pageDoubtCount === 1 ? "page" : "pages") + " to look at"
            onClicked: root.go(1)
        }
        Label {
            visible: app.needsCount === 0
            text: app.checkingPages ? "nothing so far; pages are still being checked"
                                    : "nothing waiting: ready to export"
            font.pixelSize: 13
            color: app.checkingPages ? Theme.subtext : Theme.sure
        }
        Label {
            visible: app.checkingPages
            text: "Checking pages " + Math.round(app.qualityProgress * 100) + "%"
            font.pixelSize: 13
            color: Theme.accent
        }
        Item { Layout.fillWidth: true }
        StripLink {
            objectName: "stripFixedLink"
            visible: app.fixCount > 0
            text: "Fixed for you: " + app.fixedCount
            onClicked: root.go(2)
        }
        StripLink {
            visible: app.rescanCount > 0
            text: "Rescan: " + app.rescanCount
            onClicked: root.go(3)
        }
    }

    // a quiet text door to another place (underlined on hover)
    component StripLink: Label {
        signal clicked()
        Layout.rightMargin: 6
        font.pixelSize: 13
        font.underline: linkMouse.containsMouse
        color: linkMouse.containsMouse ? Theme.accent : Theme.subtext
        MouseArea {
            id: linkMouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: parent.clicked()
        }
    }
}
