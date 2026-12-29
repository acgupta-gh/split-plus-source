import QtQuick
import QtQuick.Controls

// One page in the grid of all pages (WorkAllPages): the tag above it when something begins on it, the
// page as it will be exported, and its number with a small word for what was done to it. It holds
// nothing: every value is a role of app.workPages.cells, so a cell can be used again for another page.
Item {
    id: cell
    required property int index
    required property int page
    required property string tag
    required property string tagKind         // "chapter", "part" or "" (nothing begins here)
    required property real tagY              // how far down the page it begins, 0 = at its top
    required property string sign            // "check", "unread" or ""
    required property string word
    required property string tip              // everything there is to say about the page, its number first
    required property bool leftOut
    required property bool picked
    required property bool cur
    property var maps: ({})                  // how the pages look when exported, read once by the grid
    property bool away: false                // put aside by the grid, to be used again: draws nothing
    property bool live: true
    property bool wait: false                // a page not drawn yet waits (a key is held down)
    // The ribbon may lie over the empty places beside it, never over another tag. The grid measures it.
    property real room: width - 10           // from this page to the next tag, or to the end of the row
    property real back: 0                    // and how far it may move left, when the row ends too soon
    readonly property bool starts: tagKind === "chapter"
    readonly property alias ribbon: ribbon
    signal pressed(int page, bool shift, bool ctrl)
    signal opened(int page)
    signal asked(int page, real x, real y)

    objectName: "workGridPage_" + page
    z: starts ? 2 : 0

    WorkThumb {
        id: thumb
        x: 5
        y: 20
        width: cell.width - 10
        height: 128
        page: cell.away ? 0 : cell.page      // a page scrolled past is not drawn: what is in view comes first
        maps: cell.maps
        cleaned: false
        live: cell.live
        wait: cell.wait
        leftOut: cell.leftOut
        ring: cell.picked ? 3 : 0
        Rectangle {                          // the page in front, seen among many picked ones
            visible: cell.cur
            anchors.fill: parent
            anchors.margins: cell.picked ? -4 : -2
            color: "transparent"
            border.color: Press.ink
        }
        Rectangle {
            objectName: "workGridStart"
            visible: cell.starts
            y: Math.round(cell.tagY * parent.height)
            width: parent.width
            height: 2
            color: Press.accent
        }
    }

    Rectangle {
        id: ribbon
        objectName: cell.starts ? "workGridTag_" + cell.page : ""
        visible: cell.starts
        x: 5 + Math.min(0, cell.room - width)
        width: Math.min(name.implicitWidth + 12, cell.width * 3 - 10, cell.room + cell.back)
        height: 19
        radius: 3
        color: Press.accent
        Text {
            id: name
            x: 6
            width: parent.width - 12
            anchors.verticalCenter: parent.verticalCenter
            text: cell.starts ? cell.tag : ""
            textFormat: Text.PlainText
            elide: Text.ElideRight
            font.family: Press.font
            font.pixelSize: Press.small
            font.weight: Font.DemiBold
            color: Press.accentInk
        }
    }
    Text {
        id: part
        objectName: cell.starts ? "" : "workGridTag_" + cell.page
        visible: !cell.starts && cell.tag !== ""
        x: 5
        width: cell.width - 10
        height: 18
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        text: cell.starts ? "" : cell.tag
        textFormat: Text.PlainText
        elide: Text.ElideRight
        font.family: Press.font
        font.pixelSize: Press.small
        color: Press.ink2
    }

    Row {
        anchors.horizontalCenter: parent.horizontalCenter
        y: 152
        height: 18
        spacing: 4
        Loader {
            active: cell.sign !== ""
            visible: active
            anchors.verticalCenter: parent.verticalCenter
            sourceComponent: WorkSign { st: cell.sign; size: 13 }
        }
        Text {
            objectName: "workGridNumber"
            anchors.verticalCenter: parent.verticalCenter
            text: cell.page
            font.family: Press.font
            font.pixelSize: Press.small
            font.weight: cell.cur ? Font.Bold : Font.Normal
            color: cell.cur || mouse.containsMouse ? Press.ink : Press.ink2
        }
        Text {
            objectName: "workGridWord"
            visible: text !== ""
            anchors.verticalCenter: parent.verticalCenter
            text: cell.word
            font.family: Press.font
            font.pixelSize: Press.small
            color: Press.ink2
        }
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        cursorShape: Qt.PointingHandCursor
        readonly property string fullTip: cell.tip !== "Page " + cell.page ? cell.tip : ""      // the number alone stands under it
        Accessible.role: Accessible.ListItem
        Accessible.name: (cell.tip || "Page " + cell.page) + (cell.picked ? ", picked" : "")
        Accessible.onPressAction: cell.pressed(cell.page, false, false)
        onClicked: (e) => {
            if (e.button === Qt.RightButton)
                cell.asked(cell.page, e.x, e.y)
            else
                cell.pressed(cell.page, !!(e.modifiers & Qt.ShiftModifier), !!(e.modifiers & Qt.ControlModifier))
        }
        onDoubleClicked: (e) => {            // with Ctrl or Shift it is two quick picks, never a way out of here
            if (e.button === Qt.RightButton)
                return
            const shift = !!(e.modifiers & Qt.ShiftModifier), ctrl = !!(e.modifiers & Qt.ControlModifier)
            if (shift || ctrl)
                cell.pressed(cell.page, shift, ctrl)
            else
                cell.opened(cell.page)
        }
        ToolTip.visible: containsMouse && fullTip !== ""
        ToolTip.delay: 600
        ToolTip.text: fullTip
    }
}
