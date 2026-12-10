import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The left panel, after Tax+'s: the name at the top, the places with their
// counts (this book's chapters, what needs him, what was fixed, pages to
// rescan, past splits), then his books grouped by class and type as his COC
// names say. Dark in both looks. Folds to icons (Ctrl+B).
Rectangle {
    id: root
    objectName: "sidebar"
    property int view: 0
    property bool folded: false
    signal navigate(int view)
    signal addBooks()
    signal addFolder()
    signal toggleFold()
    function openBookMenu() { return bookList.openCurrentMenu() }

    implicitWidth: folded ? Theme.sideFolded : Theme.sideWidth
    color: Theme.side
    Behavior on implicitWidth { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }

    component Heading: Item {
        property string text: ""
        Layout.fillWidth: true
        implicitHeight: root.folded ? 13 : 24
        Rectangle {
            visible: root.folded
            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 8 }
            height: 1
            color: Theme.sideLine
        }
        Label {
            visible: !root.folded
            anchors { left: parent.left; bottom: parent.bottom; leftMargin: 10; bottomMargin: 3 }
            text: parent.text.toUpperCase()
            font.pixelSize: 11
            font.letterSpacing: 1.1
            color: Theme.sideMute
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 8
        anchors.rightMargin: 8
        anchors.topMargin: 10
        anchors.bottomMargin: 8
        spacing: 2

        // ---- the name
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: root.folded ? 0 : 6
            Layout.bottomMargin: 6
            spacing: 10
            Image {
                objectName: "sideLogo"
                Layout.preferredWidth: 34
                Layout.preferredHeight: 34
                Layout.alignment: root.folded ? Qt.AlignHCenter : Qt.AlignLeft
                // his logo (7 Dec 2026): a book in two halves, a gold cut line, a gold +
                source: "../assets/logo-128.png"
                sourceSize: Qt.size(68, 68)
                smooth: true
                mipmap: true
                MouseArea {
                    anchors.fill: parent
                    enabled: root.folded
                    cursorShape: root.folded ? Qt.PointingHandCursor : Qt.ArrowCursor
                    onClicked: root.toggleFold()
                }
            }
            ColumnLayout {
                visible: !root.folded
                Layout.fillWidth: true
                spacing: -1
                Label {
                    text: "Split+"
                    font.family: Theme.displayFont
                    font.pixelSize: 18
                    font.weight: Font.Bold
                    color: Theme.sideStrong
                }
                Label {
                    text: app.publisherText
                    font.pixelSize: 10
                    font.letterSpacing: 0.4
                    color: Theme.sideMute
                }
            }
        }

        // ---- this book
        Heading { text: "This book" }
        SideItem {
            objectName: "navPlan"
            Layout.fillWidth: true
            folded: root.folded
            glyph: ""
            name: app.modeLabel === "Chapters" ? "Chapters" : "Papers"
            sub: app.hasPlan ? app.planSummary : ""
            active: root.view === 0
            onClicked: root.navigate(0)
        }
        SideItem {
            objectName: "navAllPages"
            Layout.fillWidth: true
            folded: root.folded
            glyph: ""
            name: "All pages"
            sub: app.hasPlan ? (app.markedCount ? app.markedCount + " to look at" : "Turn pages") : ""
            active: root.view === 6
            onClicked: root.navigate(6)
        }
        SideItem {
            objectName: "navNeeds"
            Layout.fillWidth: true
            folded: root.folded
            glyph: ""
            name: "Needs you"
            tip: app.terms.needs
            count: app.needsCount
            strongBadge: true
            active: root.view === 1
            onClicked: root.navigate(1)
        }
        SideItem {
            objectName: "navFixed"
            Layout.fillWidth: true
            folded: root.folded
            glyph: ""
            name: "Fixed for you"
            tip: app.terms.fixed
            count: app.fixedCount
            active: root.view === 2
            onClicked: root.navigate(2)
        }
        SideItem {
            objectName: "navRescan"
            Layout.fillWidth: true
            folded: root.folded
            glyph: ""
            name: "Rescan list"
            tip: app.terms.rescan
            count: app.rescanCount
            strongBadge: true
            active: root.view === 3
            onClicked: root.navigate(3)
        }

        Heading { text: "Library" }
        SideItem {
            objectName: "navHistory"
            Layout.fillWidth: true
            folded: root.folded
            glyph: ""
            name: "History"
            sub: "Books split before"
            count: app.history.count
            active: root.view === 4
            onClicked: root.navigate(4)
        }
        SideItem {
            objectName: "navByChapter"
            Layout.fillWidth: true
            folded: root.folded
            glyph: ""
            name: "By chapter"
            sub: "One chapter, several books"
            active: root.view === 5
            onClicked: root.navigate(5)
        }

        // ---- the books, grouped as his COC names say
        Heading { text: "Books" }
        ListView {
            id: bookList
            objectName: "bookList"
            // the Menu key / Shift+F10 with nothing picked in the place in front: the
            // selected book's own menu, opened under its row
            function openCurrentMenu() {
                for (let i = 0; i < count; i++) {
                    const it = itemAtIndex(i)
                    if (it && it.current) {
                        positionViewAtIndex(i, ListView.Contain)
                        it.openMenu(true)
                        return true
                    }
                }
                return false
            }
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 1
            boundsBehavior: Flickable.StopAtBounds
            model: app.books
            section.property: "group"
            section.delegate: Item {
                required property string section
                width: bookList.width
                height: root.folded ? 9 : 22
                Rectangle {
                    visible: root.folded
                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 12 }
                    height: 1
                    color: Theme.sideLine
                }
                Label {
                    visible: !root.folded
                    anchors { left: parent.left; bottom: parent.bottom; leftMargin: 10; bottomMargin: 2 }
                    width: parent.width - 16
                    elide: Text.ElideRight
                    text: parent.section
                    font.pixelSize: 11
                    font.weight: Font.DemiBold
                    color: "#A9C1D8"
                }
            }
            delegate: SideBook {
                width: bookList.width
                folded: root.folded
                current: app.selectedBook === entryIndex
                onClicked: { app.selectBook(entryIndex); if (root.view === 4 || root.view === 5) root.navigate(0) }
                onRemove: app.askRemoveBook(entryIndex)
                onMenuRequested: menuActions = app.bookActions(entryIndex)
                onShowInFolder: app.showBookInFolder(entryIndex)
                onAnalyseAgain: { app.reanalyseBook(entryIndex); if (root.view > 3) root.navigate(0) }
            }
            footer: Column {
                width: bookList.width
                topPadding: 4
                spacing: 1
                SideItem {
                    objectName: "sideAddBooks"
                    width: parent.width
                    folded: root.folded
                    glyph: ""
                    name: "Add books…"
                    onClicked: root.addBooks()
                }
                SideItem {
                    objectName: "sideAddFolder"
                    width: parent.width
                    folded: root.folded
                    glyph: ""
                    name: "Add a folder…"
                    onClicked: root.addFolder()
                }
            }
        }

        // ---- fold
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.sideLine }
        SideItem {
            objectName: "foldButton"
            Layout.fillWidth: true
            folded: root.folded
            glyph: root.folded ? "" : ""
            name: "Fold this panel"
            sub: ""
            onClicked: root.toggleFold()
            ToolTip.text: root.folded ? "Open the panel (Ctrl+B)" : "Fold the panel to icons (Ctrl+B)"
        }
    }
}
