import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The one "Check" place (2.10, his pick "A"): what Split+ found in this book, as three
// tabs over the same three screens as before (Needs you, Fixed for you, Rescan list).
// The left panel has one entry for all three. Keys: Ctrl+3 / Ctrl+6 / Ctrl+7, and
// Ctrl+Tab / Ctrl+Shift+Tab go round the tabs. Right-click offers the same three.
Item {
    id: root
    objectName: "checkTabs"
    property int view: 0
    signal go(int v)
    implicitHeight: 44

    readonly property var tabs: [
        { v: 1, name: words.needs, count: app.needsCount, strong: true, obj: "checkTabNeeds", keys: "Ctrl+3" },
        { v: 2, name: words.fixed, count: app.fixedCount, strong: false, obj: "checkTabFixed", keys: "Ctrl+6" },
        { v: 3, name: words.rescan, count: app.rescanCount, strong: true, obj: "checkTabRescan", keys: "Ctrl+7" }
    ]

    TapHandler {
        acceptedButtons: Qt.RightButton
        onTapped: function(ep) { tabMenu.popup(root, ep.position.x, ep.position.y) }
    }

    RowLayout {
        anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 16; rightMargin: 16; topMargin: 8 }
        spacing: 4
        Label {
            text: "Check"
            font.family: Theme.displayFont
            font.pixelSize: 15
            font.weight: Font.DemiBold
            color: Theme.text
            Layout.rightMargin: 10
        }
        Repeater {
            model: root.tabs
            delegate: AbstractButton {
                id: tab
                required property var modelData
                objectName: modelData.obj
                readonly property bool current: root.view === modelData.v
                hoverEnabled: true
                focusPolicy: Qt.NoFocus
                implicitHeight: 32
                implicitWidth: tabRow.implicitWidth + 20
                ToolTip.visible: hovered
                ToolTip.text: modelData.name + " (" + modelData.keys + ")"
                onClicked: root.go(modelData.v)
                background: Rectangle {
                    radius: 6
                    color: tab.current ? Theme.accentSoft : (tab.hovered ? Theme.hover : "transparent")
                    Rectangle {
                        visible: tab.current
                        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 8; rightMargin: 8 }
                        height: 2
                        radius: 1
                        color: Theme.accent
                    }
                }
                contentItem: Item {
                    implicitWidth: tabRow.implicitWidth
                    implicitHeight: tabRow.implicitHeight
                    Row {
                        id: tabRow
                        anchors.centerIn: parent
                        spacing: 6
                        Label {
                            text: tab.modelData.name
                            font.pixelSize: 13
                            font.weight: tab.current ? Font.DemiBold : Font.Normal
                            color: tab.current ? Theme.accent : Theme.text
                        }
                        Rectangle {
                            visible: tab.modelData.count > 0
                            anchors.verticalCenter: parent.verticalCenter
                            radius: 8
                            height: 16
                            width: Math.max(16, countLabel.implicitWidth + 8)
                            color: tab.modelData.strong ? Theme.check : Theme.lineSoft
                            Label {
                                id: countLabel
                                anchors.centerIn: parent
                                text: tab.modelData.count
                                font.pixelSize: 11
                                font.weight: Font.DemiBold
                                color: tab.modelData.strong ? "white" : Theme.subtext
                            }
                        }
                    }
                }
            }
        }
        Item { Layout.fillWidth: true }
    }
    Rectangle {
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 16; rightMargin: 16 }
        height: 1
        color: Theme.lineSoft
    }

    AppMenu {
        id: tabMenu
        objectName: "checkTabsMenu"
        MenuEntry { text: words.needs; keys: "Ctrl+3"; onTriggered: root.go(1) }
        MenuEntry { text: words.fixed; keys: "Ctrl+6"; onTriggered: root.go(2) }
        MenuEntry { text: words.rescan; keys: "Ctrl+7"; onTriggered: root.go(3) }
    }
}
