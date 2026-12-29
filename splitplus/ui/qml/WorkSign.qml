import QtQuick
import QtQuick.Shapes

// The signs of the new screens: a different SHAPE, colour and word each, never colour alone.
// st: check (amber diamond), unread (red hatched sheet), seen (tick), new (ring), out (left out).
// words: with its word; pill: in a soft frame, as above a question.
Item {
    id: root
    property string st: ""
    property bool words: false
    property bool pill: false
    property int size: 16
    readonly property string word: ({check: "Check this", unread: "Could not read", seen: "Looked at",
                                     "new": "Not looked at", out: "Not saved"})[st] || ""
    implicitWidth: words ? row.implicitWidth + (pill ? 14 : 0) : size
    implicitHeight: words ? (pill ? 24 : 18) : size
    Accessible.role: Accessible.StaticText
    Accessible.name: word

    Rectangle {
        visible: root.pill
        anchors.fill: parent
        radius: root.st === "unread" ? 3 : height / 2
        color: root.st === "unread" ? Press.unreadSoft : Press.checkSoft
        border.color: root.st === "unread" ? Press.unreadLine : Press.checkLine
    }
    Row {
        id: row
        anchors.verticalCenter: parent.verticalCenter
        x: root.pill ? 6 : 0
        spacing: 5
        Item {
            width: root.size
            height: root.size
            anchors.verticalCenter: parent.verticalCenter
            WorkIcon {
                visible: root.st === "seen" || root.st === "out"
                size: root.size
                name: root.st === "seen" ? "check" : "out"
                color: Press.ink3
            }
            Rectangle {
                visible: root.st === "new"
                anchors.centerIn: parent
                width: Math.round(root.size * 0.45)
                height: width
                radius: width / 2
                color: "transparent"
                border.color: Press.ink3
                border.width: 1.2
            }
            Shape {
                visible: root.st === "check" || root.st === "unread"
                width: 24
                height: 24
                scale: root.size / 24
                transformOrigin: Item.TopLeft
                preferredRendererType: Shape.CurveRenderer
                ShapePath {
                    strokeColor: "transparent"
                    fillColor: root.st === "unread" ? Press.unreadLine : Press.checkLine
                    PathSvg { path: root.st === "unread" ? "M5 3h14v18H5z" : "M12 2l10 10-10 10L2 12z" }
                }
                ShapePath {
                    strokeColor: root.st === "unread" ? Press.unreadSoft : "#1b1200"
                    strokeWidth: root.st === "unread" ? 2.2 : 2
                    fillColor: "transparent"
                    capStyle: ShapePath.RoundCap
                    joinStyle: ShapePath.RoundJoin
                    PathSvg { path: root.st === "unread" ? "M5 9l14-6M5 16l14-7M7 21l12-6"
                                                         : "M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 .8-1 1.500M12 16.5h.01" }
                }
            }
        }
        Text {
            visible: root.words
            anchors.verticalCenter: parent.verticalCenter
            text: root.word
            font.family: Press.font
            font.pixelSize: Press.small
            font.weight: Font.DemiBold
            color: root.st === "check" ? Press.check : root.st === "unread" ? Press.unread : Press.ink3
        }
    }
}
