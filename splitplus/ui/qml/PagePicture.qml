import QtQuick
import QtQuick.Controls

// A page of the book as a picture, as large as fits the space it is given
// (upright pages portrait, a page turned a quarter landscape). A click makes
// it the page the Pages tab acts on (outlined in the accent colour). By
// default it shows the page AS IT WILL BE EXPORTED (any turn in force, the
// app's or his: app.pageTurns); `asScanned` shows it as in the book; setting
// `turn` previews a turn. `leftOut` greys it with a "left out" mark. The paper
// takes the page's own shape (a landscape scan stays landscape).
Item {
    id: root
    property int bookKey: 0
    property int page: 1
    property bool asScanned: false
    property int turn: asScanned ? 0 : (app.pageTurns[String(page)] || 0)
    // the parts editor: a page the export cleans is shown cleaned (straightened), as it is measured
    property bool showCleaned: false
    readonly property bool cleaned: showCleaned && !asScanned && !!app.pageCleans[String(page)]
    property bool leftOut: false
    property bool selectable: true
    readonly property bool chosen: selectable && app.currentPage === page
    readonly property alias paper: paper          // the page's own rectangle (the parts editor draws on it)
    readonly property real aspect: (pic.status === Image.Ready && pic.implicitHeight > 0)
                                   ? pic.implicitWidth / pic.implicitHeight
                                   : ((turn === 90 || turn === 270) ? 1 / 0.72 : 0.72)   // width / height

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
            id: pic
            objectName: "pagePictureImage"
            anchors.fill: parent
            anchors.margins: root.chosen ? 2 : 1
            // a page replaced by his rescan (2.10) gets its own address, so the cache never shows the old one
            readonly property string rescan: root.asScanned ? "" : (app.pageSources[String(root.page)] || "")
            // straightened by his hand (2.10): shown so, as it will be exported
            readonly property real tilt: root.asScanned ? 0 : (app.pageTilts[String(root.page)] || 0)
            source: root.page > 0 ? "image://pages/" + root.bookKey + "/" + root.page
                                    + (root.turn || root.cleaned || rescan !== "" || tilt !== 0
                                       ? "?" + [root.turn ? "rot=" + root.turn : "", root.cleaned ? "clean=1" : "",
                                                rescan !== "" ? "src=" + encodeURIComponent(rescan) : "",
                                                tilt !== 0 ? "tilt=" + tilt : ""]
                                               .filter(function(x) { return x !== "" }).join("&")
                                       : "") : ""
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
            id: picClick
            objectName: "pagePictureMouse"
            anchors.fill: parent
            enabled: root.selectable
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            cursorShape: root.selectable ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: function(ev) {
                app.selectPage(root.page)
                if (ev.button === Qt.RightButton)
                    root.openMenu(picClick, ev.x, ev.y)
            }
        }
    }

    // Right-click (2.4): what can be done to THIS page. The page is made the current one
    // first, so the items act on it: the same commands as the Pages tab and its keys.
    function openMenu(at, x, y) {
        if (!root.selectable || root.page <= 0)
            return
        app.selectPage(root.page)
        pageMenu.popup(at, x, y)
    }
    AppMenu {
        id: pageMenu
        objectName: "pageMenu"
        // a new chapter can start here only inside the open chapter, after its first page
        readonly property bool canStartHere: app.selectedSection >= 0 && root.page > app.firstPage && !app.isChapterFile
                                             && root.page <= app.lastPage
        MenuEntry { text: "Page " + root.page; enabled: false }
        MenuLine {}
        MenuEntry { objectName: "pageMenuTurnRight"; text: "Turn right"; keys: "Ctrl+R"; onTriggered: app.turnPage(90) }
        MenuEntry { objectName: "pageMenuTurnLeft"; text: "Turn left"; keys: "Ctrl+Shift+R"; onTriggered: app.turnPage(270) }
        MenuEntry { objectName: "pageMenuTurn180"; text: "Turn upside down"; keys: "Ctrl+U"; onTriggered: app.turnPage(180) }
        MenuLine {}
        MenuEntry { objectName: "pageMenuLeaveOut"; text: "Leave page out"; onTriggered: app.leaveOutPage() }
        MenuEntry { objectName: "pageMenuKeep"; text: "Keep page"; onTriggered: app.keepPage() }
        MenuLine {}
        MenuEntry {
            objectName: "pageMenuNewChapter"
            text: "A new chapter starts on this page"
            enabled: pageMenu.canStartHere
            onTriggered: app.splitSectionAt(root.page)
        }
        MenuEntry {
            objectName: "pageMenuAllPages"
            text: "Show in All pages"
            onTriggered: app.showInAllPages(root.page)
        }
        MenuEntry {
            objectName: "pageMenuUndo"
            text: app.undoText !== "" ? app.undoText : "Undo"
            keys: "Ctrl+Z"
            enabled: app.undoText !== ""
            onTriggered: app.undoEdit()
        }
        RedoEntry {}
    }
}
