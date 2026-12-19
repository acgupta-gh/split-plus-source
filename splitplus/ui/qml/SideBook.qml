import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// One book in the left panel. Like Tax+'s steps: a small circle says where it
// is (a ring while it is worked on, a mint tick when ready, amber when it needs
// him, red when it could not be read), then its short name and state, and the
// count of what needs him as an amber badge. The group heading above it names
// the class and type, so the row shows only publisher, year and volume.
ItemDelegate {
    id: root
    objectName: "sideBook"
    required property int entryIndex
    required property string name
    required property string title
    required property string group
    required property string pagesText
    required property string state
    required property string stateText
    required property double progress
    required property string badge
    property bool current: false
    property bool folded: false
    readonly property bool working: state === "analysing" || state === "checking" || state === "exporting"
    signal remove()
    // the right-click menu: the list answers menuRequested by filling in what may run now
    signal showInFolder()
    signal analyseAgain()
    signal menuRequested()
    property var menuActions: ({ show: true, reanalyse: true, remove: true })

    // atRow: open below the row (keyboard); otherwise where he clicked (x, y in the row)
    function openMenu(atRow, x, y) {
        root.menuRequested()
        if (atRow)
            bookMenu.popup(root, root.folded ? root.width : 12, root.height)
        else
            bookMenu.popup(root, x, y)
    }

    height: folded ? 36 : 42
    padding: 0
    hoverEnabled: true
    focusPolicy: Qt.NoFocus

    ToolTip.visible: hovered
    ToolTip.delay: 500
    ToolTip.text: name + " — " + stateText + (pagesText !== "" ? " · " + pagesText : "")

    TapHandler {
        acceptedButtons: Qt.RightButton
        onTapped: function(point) { root.openMenu(false, point.position.x, point.position.y) }
    }

    AppMenu {
        id: bookMenu
        objectName: "bookMenu"
        // run after the menu has closed: Remove takes this row (and this menu) away
        MenuEntry {
            objectName: "bookMenuShow"
            text: "Show in folder"
            enabled: !!root.menuActions.show
            onTriggered: Qt.callLater(root.showInFolder)
        }
        MenuEntry {
            objectName: "bookMenuReanalyse"
            text: "Find chapters again"
            enabled: !!root.menuActions.reanalyse
            onTriggered: Qt.callLater(root.analyseAgain)
        }
        MenuLine {}
        MenuEntry {
            objectName: "bookMenuRemove"
            text: "Remove from the list"
            enabled: !!root.menuActions.remove
            onTriggered: Qt.callLater(root.remove)
        }
        MenuEntry {     // the list comes back each time now, so finished books need one way out together
            objectName: "bookMenuRemoveExported"
            text: "Remove all exported books" + (enabled ? " (" + app.exportedCount + ")" : "")
            enabled: app.exportedCount > 0
            onTriggered: Qt.callLater(app.removeExportedBooks)
        }
    }

    background: Rectangle {
        radius: 8
        color: root.current ? Theme.sideHere : (root.hovered ? Theme.sideHover : "transparent")
    }

    contentItem: Item {
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: root.folded ? 0 : 10
            anchors.rightMargin: root.folded ? 0 : 8
            spacing: 10

            // where the book is
            Item {
                Layout.preferredWidth: root.folded ? root.width : 22
                Layout.preferredHeight: 22
                Rectangle {
                    anchors.centerIn: parent
                    width: 20; height: 20; radius: 10
                    readonly property bool done: root.state === "done" || root.state === "exported"
                    readonly property bool flagged: root.state === "needs" || root.state === "held"
                    color: done ? Theme.sideOn
                         : root.state === "failed" ? Theme.bad
                         : flagged ? Theme.flag : "transparent"
                    border.width: done || flagged || root.state === "failed" ? 0 : 1.5
                    border.color: root.working ? (root.current ? Theme.accent : "#7FB6EA")
                                : (root.current ? Theme.sideHereMute : Theme.sideMute)
                    Icon {
                        anchors.centerIn: parent
                        size: 10
                        glyph: root.state === "done" ? "" : root.state === "exported" ? ""
                             : root.state === "failed" ? "" : root.state === "held" ? ""
                             : root.state === "stopped" ? "" : ""
                        color: parent.done ? Theme.sideOnInk : "white"
                        visible: glyph !== ""
                    }
                    Text {
                        anchors.centerIn: parent
                        visible: root.state === "needs"
                        text: root.badge
                        font.pixelSize: 10
                        font.weight: Font.Bold
                        color: "white"
                    }
                    Text {
                        anchors.centerIn: parent
                        visible: root.working
                        text: Math.round(root.progress * 100)
                        font.pixelSize: 8
                        font.weight: Font.DemiBold
                        color: root.current ? Theme.sideHereInk : Theme.sideInk
                    }
                }
            }
            ColumnLayout {
                visible: !root.folded
                Layout.fillWidth: true
                spacing: 0
                Label {
                    Layout.fillWidth: true
                    text: root.title
                    elide: Text.ElideRight
                    font.pixelSize: 14
                    font.weight: root.current ? Font.DemiBold : Font.Normal
                    color: root.current ? Theme.sideHereInk : Theme.sideInk
                }
                Label {
                    Layout.fillWidth: true
                    text: root.stateText + (root.pagesText !== "" && !root.working ? " · " + root.pagesText : "")
                    elide: Text.ElideRight
                    font.pixelSize: 11
                    color: root.current ? Theme.sideHereMute
                         : (root.state === "needs" || root.state === "held") ? "#E9C46A"
                         : root.state === "failed" ? "#F2A097" : Theme.sideMute
                }
            }
            ToolButton {
                objectName: "removeBookButton"
                visible: !root.folded && root.hovered
                Layout.preferredWidth: 22
                Layout.preferredHeight: 22
                padding: 0
                focusPolicy: Qt.NoFocus
                contentItem: Icon {
                    glyph: ""
                    size: 10
                    color: root.current ? Theme.sideHereInk : Theme.sideInk
                }
                background: Rectangle {
                    radius: 4
                    color: parent.hovered ? (root.current ? "#1F0F2236" : "#24FFFFFF") : "transparent"
                }
                ToolTip.visible: hovered
                ToolTip.text: "Remove from the list (Ctrl+W). The PDF is not touched."
                onClicked: root.remove()
            }
        }
        Rectangle {   // progress, as a hairline under a book being worked on
            visible: root.working && !root.folded
            anchors { left: parent.left; bottom: parent.bottom; leftMargin: 42; bottomMargin: 2 }
            width: (parent.width - 52) * Math.max(0.02, root.progress)
            height: 2
            radius: 1
            color: root.current ? Theme.accent : "#7FB6EA"
        }
    }
}
