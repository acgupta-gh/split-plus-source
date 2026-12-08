import QtQuick
import QtQuick.Controls

// A page of the book as a picture, as large as fits the space it is given
// (upright pages portrait, a page turned a quarter landscape). A click makes
// it the page the Pages tab acts on (outlined in the accent colour). `turn`
// previews a turn; `leftOut` greys it with a "left out" mark.
Item {
    id: root
    property int bookKey: 0
    property int page: 1
    property int turn: 0
    property bool leftOut: false
    property bool selectable: true
    readonly property bool chosen: selectable && app.currentPage === page
    readonly property real aspect: (turn === 90 || turn === 270) ? 1 / 0.72 : 0.72   // width / height

    Rectangle {
        id: paper
        anchors.centerIn: parent
        width: Math.min(root.width, root.height * root.aspect)
        height: width / root.aspect
        color: "white"
        radius: 4
        border.color: root.chosen ? Theme.accent : Theme.line
        border.width: root.chosen ? 2 : 1

        Image {
            anchors.fill: parent
            anchors.margins: root.chosen ? 2 : 1
            source: root.page > 0 ? "image://pages/" + root.bookKey + "/" + root.page + (root.turn ? "?rot=" + root.turn : "") : ""
            sourceSize.height: 700
            asynchronous: true
            fillMode: Image.PreserveAspectFit
            opacity: root.leftOut ? 0.35 : 1
        }
        Rectangle {
            visible: root.leftOut
            anchors.centerIn: parent
            width: lo.implicitWidth + 20
            height: 26
            radius: 13
            color: Theme.checkSoft
            Label { id: lo; anchors.centerIn: parent; text: "left out"; font.pixelSize: 12; font.weight: Font.DemiBold; color: Theme.check }
        }
        MouseArea {
            anchors.fill: parent
            enabled: root.selectable
            cursorShape: root.selectable ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: app.selectPage(root.page)
        }
    }
}
