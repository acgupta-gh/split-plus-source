import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

// "All pages" (2.4): every page of the book small, as it will be exported, so a
// sideways or upside-down page is easy to spot and to turn. Pages the app thinks
// are sideways / upside down / wide carry an amber mark; turned pages a blue
// (his) or green (the app's) one. Pick pages with a click, Shift+click (a run),
// Ctrl+click (add / remove), Ctrl+A (all) or "Pick marked"; then Turn right /
// left / upside down by button, Ctrl+R / Ctrl+Shift+R / Ctrl+U, or right-click.
// Every turn is one Undo step (Ctrl+Z). Pictures load in the background, only
// for the rows in view, and are kept once made. Nothing here is in the engine:
// it only changes the turns the export applies (Backend.turnPicked).
Item {
    id: root
    objectName: "allPagesView"

    ColumnLayout {
        anchors.fill: parent
        spacing: 10

        ViewHeader {
            Layout.fillWidth: true
            title: "All pages"
            subtitle: !app.hasBook ? "Pick a book on the left."
                      : !app.hasPlan ? "The pages show here once the book is read."
                      : app.bookShort + "  ·  " + app.pageCount + " pages"
                        + (app.markedCount ? "  ·  " + app.markedCount + " to look at" : "")
                        + (app.checkingPages ? "  ·  pages still being checked" : "")
                        + "  ·  " + (app.pickedCount ? app.pickedCount + " picked" : "click a page to pick it")
            ActionButton {
                objectName: "pickMarkedButton"
                visible: app.hasPlan
                enabled: app.markedCount > 0
                glyph: ""
                text: "Pick marked (" + app.markedCount + ")"
                ToolTip.visible: hovered
                ToolTip.text: "Pick the pages marked sideways, upside down or wide"
                onClicked: { app.pickMarkedPages(); grid.forceActiveFocus() }
            }
            ActionButton {
                objectName: "pickNoneButton"
                visible: app.pickedCount > 0
                glyph: ""
                text: "Pick none"
                ToolTip.visible: hovered
                ToolTip.text: "Esc"
                onClicked: { app.pickNoPages(); grid.forceActiveFocus() }
            }
            Rectangle { visible: app.hasPlan; width: 1; height: 24; color: Theme.line }
            ActionButton {
                objectName: "gridTurnLeft"
                visible: app.hasPlan
                enabled: app.pickedCount > 0
                glyph: ""; flip: true
                text: "Turn left"
                ToolTip.visible: hovered
                ToolTip.text: "Ctrl+Shift+R"
                onClicked: app.turnPicked(270)
            }
            ActionButton {
                objectName: "gridTurnRight"
                visible: app.hasPlan
                enabled: app.pickedCount > 0
                glyph: ""
                text: "Turn right"
                ToolTip.visible: hovered
                ToolTip.text: "Ctrl+R"
                onClicked: app.turnPicked(90)
            }
            ActionButton {
                objectName: "gridTurn180"
                visible: app.hasPlan
                enabled: app.pickedCount > 0
                glyph: ""
                text: "Upside down"
                ToolTip.visible: hovered
                ToolTip.text: "Ctrl+U"
                onClicked: app.turnPicked(180)
            }
            ActionButton {
                objectName: "gridUndo"
                visible: app.undoText !== ""
                glyph: ""
                text: "Undo"
                ToolTip.visible: hovered
                ToolTip.text: app.undoText + "  (Ctrl+Z)"
                onClicked: app.undoEdit()
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: !app.hasPlan
            EmptyState {
                anchors.centerIn: parent
                width: Math.min(parent.width - 48, 500)
                glyph: ""
                title: app.hasBook ? "The book is still being read" : "No book picked"
                body: "Every page of the book shows here small, as it will be exported. Sideways or upside-down "
                      + "pages are marked; pick one or many and turn them together."
            }
        }

        Panel {
            visible: app.hasPlan
            Layout.fillWidth: true
            Layout.fillHeight: true

            GridView {
                id: grid
                objectName: "pageGrid"
                anchors.fill: parent
                anchors.margins: 8
                clip: true
                focus: true
                model: app.allPages
                cacheBuffer: 0          // tiles made only in view: a book switch never cancels one half-made
                boundsBehavior: Flickable.StopAtBounds
                readonly property int cols: Math.max(1, Math.floor(width / 132))
                cellWidth: Math.floor(width / cols)
                cellHeight: Math.round((cellWidth - 14) * 1.32) + 34
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                currentIndex: app.currentPage > 0 ? app.currentPage - 1 : -1
                highlightFollowsCurrentItem: false

                function moveTo(page, shift, ctrl) {
                    page = Math.max(1, Math.min(count, page))
                    app.pickPage(page, shift, ctrl)
                    positionViewAtIndex(page - 1, GridView.Contain)
                }
                Keys.onPressed: function(ev) {
                    const ctrl = (ev.modifiers & Qt.ControlModifier) !== 0
                    const shift = (ev.modifiers & Qt.ShiftModifier) !== 0
                    const at = app.currentPage > 0 ? app.currentPage : 0
                    if (ev.key === Qt.Key_A && ctrl) { app.pickAllPages(); ev.accepted = true }
                    else if (ev.key === Qt.Key_Escape && app.pickedCount > 0) { app.pickNoPages(); ev.accepted = true }
                    else if (ev.key === Qt.Key_Right) { moveTo(at + 1, shift, false); ev.accepted = true }
                    else if (ev.key === Qt.Key_Left) { moveTo(at - 1, shift, false); ev.accepted = true }
                    else if (ev.key === Qt.Key_Down) { moveTo(at + cols, shift, false); ev.accepted = true }
                    else if (ev.key === Qt.Key_Up) { moveTo(at - cols, shift, false); ev.accepted = true }
                    else if (ev.key === Qt.Key_Home) { moveTo(1, shift, false); ev.accepted = true }
                    else if (ev.key === Qt.Key_End) { moveTo(count, shift, false); ev.accepted = true }
                    else if (ev.key === Qt.Key_Space && at > 0) { app.pickPage(at, false, true); ev.accepted = true }
                }

                delegate: Item {
                    id: tile
                    required property int page
                    required property int turn
                    required property bool leftOut
                    required property string mark
                    required property string markText
                    required property bool picked
                    required property string start
                    readonly property bool here: app.currentPage === page
                    width: grid.cellWidth
                    height: grid.cellHeight
                    objectName: "pageTile_" + page

                    Rectangle {
                        anchors.fill: parent
                        anchors.margins: 3
                        radius: 6
                        color: tile.picked ? Theme.accentSoft : (hover.containsMouse ? Theme.hover : "transparent")
                        border.color: tile.picked ? Theme.accent : (tile.here ? Theme.fieldEdge : "transparent")
                        border.width: tile.picked ? 2 : 1
                    }

                    Item {
                        id: frame
                        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 7 }
                        height: grid.cellHeight - 34 - 7
                        readonly property real aspect: pic.status === Image.Ready && pic.implicitHeight > 0
                                                       ? pic.implicitWidth / pic.implicitHeight
                                                       : ((tile.turn === 90 || tile.turn === 270) ? 1 / 0.72 : 0.72)
                        Rectangle {
                            id: paper
                            anchors.centerIn: parent
                            width: Math.min(frame.width, frame.height * frame.aspect)
                            height: width / frame.aspect
                            color: "white"
                            border.color: tile.mark === "doubt" || tile.mark === "maybe" || tile.mark === "wide"
                                          ? Theme.check : Theme.line
                            border.width: tile.mark === "doubt" ? 2 : 1
                            Image {
                                id: pic
                                objectName: "pageTileImage"
                                anchors.fill: parent
                                anchors.margins: 1
                                readonly property string rescan: app.pageSources[String(tile.page)] || ""
                                readonly property real tilt: app.pageTilts[String(tile.page)] || 0   // his hand straightening
                                source: app.hasPlan ? "image://pages/" + app.bookKey + "/" + tile.page
                                                      + (tile.turn || rescan !== "" || tilt !== 0
                                                         ? "?" + [tile.turn ? "rot=" + tile.turn : "",
                                                                  rescan !== "" ? "src=" + encodeURIComponent(rescan) : "",
                                                                  tilt !== 0 ? "tilt=" + tilt : ""]
                                                                 .filter(function(x) { return x !== "" }).join("&")
                                                         : "") : ""
                                sourceSize.height: 240
                                asynchronous: true
                                fillMode: Image.PreserveAspectFit
                                opacity: tile.leftOut ? 0.35 : 1
                            }
                            Rectangle {      // the page is turned in the export: which way, by whom
                                visible: tile.turn !== 0
                                anchors { right: parent.right; top: parent.top; margins: 3 }
                                width: 20; height: 20; radius: 10
                                color: tile.mark === "mine" ? Theme.accent : Theme.sure
                                Icon { anchors.centerIn: parent; glyph: ""; size: 11; color: "white" }
                            }
                            Label {
                                visible: tile.leftOut
                                anchors.centerIn: parent
                                text: "left out"
                                font.pixelSize: 11
                                font.weight: Font.DemiBold
                                color: Theme.check
                            }
                        }
                    }

                    ColumnLayout {
                        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 7; bottomMargin: 4 }
                        spacing: 0
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            Label {
                                text: "p. " + tile.page
                                font.pixelSize: 12
                                font.weight: tile.picked ? Font.DemiBold : Font.Normal
                                color: Theme.text
                            }
                            Label {
                                Layout.fillWidth: true
                                visible: tile.markText !== ""
                                text: tile.markText
                                elide: Text.ElideRight
                                horizontalAlignment: Text.AlignRight
                                font.pixelSize: 11
                                font.weight: Font.DemiBold
                                color: tile.mark === "mine" ? Theme.accent : tile.mark === "auto" ? Theme.sure : Theme.check
                            }
                        }
                        Label {
                            Layout.fillWidth: true
                            text: tile.start !== "" ? "Starts: " + tile.start : " "
                            elide: Text.ElideRight
                            font.pixelSize: 10
                            color: Theme.faint
                        }
                    }

                    MouseArea {
                        id: hover
                        anchors.fill: parent
                        hoverEnabled: true
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        cursorShape: Qt.PointingHandCursor
                        onClicked: function(ev) {
                            grid.forceActiveFocus()
                            if (ev.button === Qt.RightButton) {
                                if (!tile.picked)
                                    app.pickPage(tile.page, false, false)
                                pageMenu.popup(hover, ev.x, ev.y)
                                return
                            }
                            app.pickPage(tile.page, (ev.modifiers & Qt.ShiftModifier) !== 0,
                                         (ev.modifiers & Qt.ControlModifier) !== 0)
                        }
                    }
                }
            }
        }
    }

    AppMenu {
        id: pageMenu
        objectName: "pageGridMenu"
        MenuEntry {
            objectName: "gridMenuTurnRight"
            text: app.pickedCount > 1 ? "Turn " + app.pickedCount + " pages right" : "Turn right"
            keys: "Ctrl+R"
            onTriggered: app.turnPicked(90)
        }
        MenuEntry {
            text: app.pickedCount > 1 ? "Turn " + app.pickedCount + " pages left" : "Turn left"
            keys: "Ctrl+Shift+R"
            onTriggered: app.turnPicked(270)
        }
        MenuEntry {
            text: app.pickedCount > 1 ? "Turn " + app.pickedCount + " pages upside down" : "Turn upside down"
            keys: "Ctrl+U"
            onTriggered: app.turnPicked(180)
        }
        MenuLine {}
        // 2.5 C3: as on a page picture's own menu, for every picked page (one Undo step)
        MenuEntry {
            objectName: "gridMenuLeaveOut"
            text: app.pickedCount > 1 ? "Leave " + app.pickedCount + " pages out" : "Leave page out"
            onTriggered: app.leaveOutPicked(true)
        }
        MenuEntry {
            objectName: "gridMenuKeep"
            text: app.pickedCount > 1 ? "Keep " + app.pickedCount + " pages" : "Keep page"
            onTriggered: app.leaveOutPicked(false)
        }
        MenuLine {}
        // 2.10: his page order and rescans, for the page in view (applied when files are written)
        MenuEntry {
            objectName: "gridMenuEarlier"
            text: "Move page earlier"
            keys: "Alt+Left"
            onTriggered: app.movePageBy(-1)
        }
        MenuEntry {
            objectName: "gridMenuLater"
            text: "Move page later"
            keys: "Alt+Right"
            onTriggered: app.movePageBy(1)
        }
        MenuEntry {
            objectName: "gridMenuReplace"
            text: "Replace with rescan…"
            onTriggered: { rescanPicker.insert = false; rescanPicker.open() }
        }
        MenuEntry {
            objectName: "gridMenuInsert"
            text: "Insert rescanned page after it…"
            onTriggered: { rescanPicker.insert = true; rescanPicker.open() }
        }
        MenuEntry {
            objectName: "gridMenuTakeOff"
            text: "Take the rescan off"
            enabled: app.currentHasRescan
            onTriggered: app.takeRescanOff()
        }
        MenuEntry {
            objectName: "gridMenuStraighten"
            text: "Straighten by hand…"
            onTriggered: app.straightenOpen(app.currentPage)
        }
        MenuLine {}
        MenuEntry { text: "Pick all pages"; keys: "Ctrl+A"; onTriggered: app.pickAllPages() }
        MenuEntry { text: "Pick the marked pages"; enabled: app.markedCount > 0; onTriggered: app.pickMarkedPages() }
        MenuLine {}
        // (was "Show this page large", which opened a page panel this place does not have)
        MenuEntry {
            objectName: "gridMenuChapter"
            text: "Show its chapter"
            onTriggered: app.showInChapters(app.currentPage)
        }
        MenuEntry {
            text: app.undoText !== "" ? app.undoText : "Undo"
            keys: "Ctrl+Z"
            enabled: app.undoText !== ""
            onTriggered: app.undoEdit()
        }
    }
    FileDialog {
        id: rescanPicker
        objectName: "gridRescanPicker"
        property bool insert: false
        title: insert ? "Pick the rescanned page(s) to insert after page " + app.currentPage
                      : "Pick the rescan of page " + app.currentPage
        nameFilters: ["PDF or picture (*.pdf *.png *.jpg *.jpeg *.tif *.tiff *.bmp)"]
        onAccepted: insert ? app.insertAfterCurrent(selectedFile) : app.replaceCurrentPage(selectedFile)
    }

    // the Menu key / Shift+F10: the menu of the page in view (picked if nothing is), under it
    function openPageMenu() {
        if (app.currentPage <= 0)
            return
        if (app.pickedCount === 0)
            app.pickPage(app.currentPage, false, false)
        grid.positionViewAtIndex(app.currentPage - 1, GridView.Contain)
        const it = grid.itemAtIndex(app.currentPage - 1)
        if (it)
            pageMenu.popup(it, it.width / 2, it.height / 2)
        else
            pageMenu.popup()
    }
    // sent here to one page (a right-click's "Show in All pages"): scroll to it
    function showCurrent() {
        if (app.currentPage > 0)
            grid.positionViewAtIndex(app.currentPage - 1, GridView.Contain)
        grid.forceActiveFocus()
    }
    Component.onCompleted: Qt.callLater(showCurrent)
    Connections {
        target: app
        function onGoToPlace(v) { if (v === 6) Qt.callLater(root.showCurrent) }
    }

    // turning from the ribbon or the keys lands here when this place is in front
    function turn(deg) { app.turnPicked(deg) }
}
