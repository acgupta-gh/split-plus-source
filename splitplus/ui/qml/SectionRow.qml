import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// One row of the plan: thumbnail, title, page range, count, badge. A chapter
// whose parts are known (MCQs, exercises, answers...: title, kind, pages) has
// an arrow that opens them underneath.
ItemDelegate {
    id: root
    required property int index
    required property string title
    required property string subtitle
    required property string rangeText
    required property string countText
    required property string certainty
    required property int thumb
    required property bool included
    required property int subCount
    required property var subsections
    required property string partHeader    // "Part A: ..." above the first chapter of a Part, else ""
    required property bool looked
    property bool current: false
    // Open or closed is kept by the backend (app.partView), so it is not lost when the row
    // scrolls away; `open` is kept in step with it both ways.
    property bool open: false
    readonly property bool backendOpen: !!app.partView.openChapters[String(index)]
    onBackendOpenChanged: open = backendOpen
    onOpenChanged: {
        if (open !== backendOpen)
            app.partView.setOpen(index, open)
        Qt.callLater(root.fillParts)
    }
    onSubsectionsChanged: Qt.callLater(root.fillParts)
    Component.onCompleted: {
        open = backendOpen
        Qt.callLater(root.fillParts)
    }
    // The part rows hold pictures: they are NEVER made inside a Python signal (the window can
    // lock for good, see listmodel.update_rows), so the list is handed over with callLater,
    // and only when something in it changed (no flicker on each refresh).
    property var shownParts: []
    property string shownKey: "[]"
    function fillParts() {
        const list = open ? subsections : []
        const key = JSON.stringify(list)
        if (key !== shownKey) {
            shownKey = key
            shownParts = list
        }
    }
    readonly property var seenMap: app.partView.seen
    readonly property bool partFront: current && app.partView.selected
    function partItem(k) {
        for (let i = 0; i < partRepeater.count; i++) {
            const it = partRepeater.itemAt(i)
            if (it && it.modelData.k === k)
                return it
        }
        return null
    }
    // A left click on a part. A name being typed is saved first; that can renumber the parts,
    // so the part is found again by where it starts.
    function pickPart(part) {
        const place = part.place, k = part.k
        root.forceActiveFocus()
        const now = root.subsections.find(function(p) { return p.place === place })
        root.partClicked(now ? now.k : k)
    }
    onPressed: forceActiveFocus()     // a name being typed in the panel is saved before this row opens
    // right-click: on the row, or on one of its parts (k = the part's place in the chapter)
    // (at: the item clicked, x / y: the click in it, so the menu opens where he clicked)
    signal menuAsked(var at, real x, real y)
    signal partMenuAsked(int k, int page, bool check, string partTitle, bool joinable, bool cuts, bool leftOut, var at, real x, real y)
    signal partClicked(int k)

    readonly property int headH: partHeader !== "" ? 30 : 0
    height: headH + 60 + (open && subBox.implicitHeight > 0 ? subBox.implicitHeight + 6 : 0)
    padding: 0
    hoverEnabled: true

    background: Item {
        Rectangle {  // the chapter's own line, below the Part header if there is one
            anchors { left: parent.left; right: parent.right; top: parent.top; topMargin: root.headH }
            height: 60
            radius: 8
            // softer while one of its parts is the thing in front
            color: root.current ? (root.partFront ? Theme.hover : Theme.accentSoft)
                                : (mainHover.hovered ? Theme.hover : "transparent")
            Rectangle {  // accent bar on the open chapter (Tax+'s "you are here")
                visible: root.current
                width: 3; height: 26; radius: 2
                color: root.partFront ? Theme.faint : Theme.accent
                x: 2; y: 17
            }
        }
    }

    contentItem: Item {
        // a right-click anywhere on the row (a part's own line has its own, above this one)
        MouseArea {
            id: rowClick
            objectName: "rowRightClick"
            anchors { fill: parent; topMargin: root.headH }
            acceptedButtons: Qt.RightButton
            onClicked: function(ev) { root.menuAsked(rowClick, ev.x, ev.y) }
        }
        // the Part's name, small and upper-case like the left panel's headings; it is not a chapter
        // (not a row of the list, not a file), and a click on it does nothing
        Item {
            objectName: "partHeader"
            visible: root.partHeader !== ""
            anchors { left: parent.left; right: parent.right; top: parent.top }
            height: root.headH
            MouseArea { anchors.fill: parent }
            Label {
                anchors { left: parent.left; leftMargin: 8; right: parent.right; bottom: parent.bottom; bottomMargin: 4 }
                text: root.partHeader
                elide: Text.ElideRight
                font.pixelSize: 11
                font.letterSpacing: 1.1
                font.capitalization: Font.AllUppercase
                font.weight: Font.DemiBold
                color: Theme.subtext
            }
        }
        RowLayout {
            id: mainRow
            anchors { left: parent.left; right: parent.right; top: parent.top; topMargin: root.headH }
            height: 60
            spacing: 12
            HoverHandler { id: mainHover }
            Item { Layout.preferredWidth: 6 }
            Rectangle {
                Layout.preferredWidth: 34
                Layout.preferredHeight: 46
                color: "white"
                border.color: Theme.line
                radius: 3
                opacity: root.included ? 1 : 0.45
                Image {
                    anchors.fill: parent
                    anchors.margins: 1
                    source: "image://pages/" + app.bookKey + "/" + root.thumb
                            + ((app.pageTurns[String(root.thumb)] || 0) ? "?rot=" + app.pageTurns[String(root.thumb)] : "")
                    sourceSize.height: 110
                    asynchronous: true
                    fillMode: Image.PreserveAspectFit
                }
            }
            // the name takes every pixel the row has left (preferred 0 + fill: the other columns
            // keep their own widths) and is cut only at that edge; the whole name on hover.
            // (It was cut at ~14 letters while ~150 px stood empty: review, 9 Dec 2026.)
            ColumnLayout {
                objectName: "rowTitleBox"
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.minimumWidth: 0
                spacing: 1
                Label {
                    id: titleLabel
                    objectName: "rowTitle"
                    Layout.fillWidth: true
                    text: root.title
                    elide: Text.ElideRight
                    font.pixelSize: 14
                    font.weight: Font.DemiBold
                    font.strikeout: !root.included
                    color: root.included ? Theme.text : Theme.faint
                    HoverHandler { id: titleHover }
                    ToolTip.visible: titleHover.hovered && titleLabel.truncated
                    ToolTip.text: root.title
                    ToolTip.delay: 400
                }
                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 22
                    spacing: 8
                    Label {
                        Layout.fillWidth: true
                        Layout.maximumWidth: implicitWidth
                        text: root.subtitle
                        elide: Text.ElideRight
                        font.pixelSize: 12
                        color: Theme.subtext
                    }
                    Badge {
                        // only a doubt is marked: a column of green "sure" pills on every
                        // row was noise (his "screen too busy", 8 Dec 2026). It sits under the
                        // name, so no empty column is kept for it on the rows that are sure.
                        objectName: "rowBadge"
                        kind: root.certainty
                        visible: root.certainty === "check"
                    }
                    Icon {     // beside the name's second line: the name and page columns keep their width
                        objectName: "rowTick"
                        visible: root.looked
                        glyph: "\uE73E"
                        size: 12
                        color: Theme.sure
                        HoverHandler { id: tickOver }
                        ToolTip.visible: tickOver.hovered
                        ToolTip.text: "Looked at. Right-click to mark it not looked at yet."
                        ToolTip.delay: 400
                    }
                    Item { Layout.fillWidth: true }
                }
            }
            ToolButton {
                visible: root.subCount > 0
                Layout.preferredWidth: 28
                Layout.preferredHeight: 28
                focusPolicy: Qt.NoFocus
                contentItem: Icon { glyph: root.open ? "" : ""; size: 11; color: Theme.subtext }
                background: Rectangle { radius: 4; color: parent.hovered ? Theme.press : "transparent" }
                ToolTip.visible: hovered
                ToolTip.text: root.open ? "Hide its parts" : "Show its " + root.subCount + " parts"
                onClicked: root.open = !root.open
            }
            ColumnLayout {
                objectName: "rowRange"
                Layout.preferredWidth: 80
                Layout.rightMargin: 10
                spacing: 1
                Label {
                    text: root.rangeText
                    font.pixelSize: 13
                    color: Theme.text
                }
                Label {
                    text: root.countText
                    font.pixelSize: 12
                    color: Theme.subtext
                }
            }
        }
        // the parts, as rows of their own (24 Dec 2026): each is a file the export writes
        Column {
            id: subBox
            objectName: "partsBox"
            visible: root.open
            anchors { left: parent.left; right: parent.right; top: mainRow.bottom; leftMargin: 30 }
            spacing: 2
            Repeater {
                id: partRepeater
                model: root.shownParts
                delegate: Rectangle {
                    id: partLine
                    required property var modelData
                    readonly property bool inFront: root.current && app.partView.selected
                                                    && app.partView.selectedKey === modelData.k
                    readonly property bool looked: !!root.seenMap[modelData.place]
                    readonly property bool written: modelData.cuts && !modelData.leftOut && root.included
                    objectName: "partLine_" + modelData.k
                    width: subBox.width
                    height: 40
                    radius: 8
                    color: inFront ? Theme.accentSoft : (over.containsMouse ? Theme.hover : "transparent")
                    function askMenu(x, y) {
                        root.partMenuAsked(modelData.k, modelData.page, modelData.check, modelData.title,
                                           modelData.cuts && !modelData.top, modelData.cuts, modelData.leftOut,
                                           partLine, x, y)
                    }
                    Rectangle {
                        visible: partLine.inFront
                        width: 3; height: 20; radius: 2
                        color: Theme.accent
                        x: 2; y: 10
                    }
                    RowLayout {
                        anchors { fill: parent; leftMargin: 10; rightMargin: 10 }
                        spacing: 8
                        Rectangle {
                            Layout.preferredWidth: 24
                            Layout.preferredHeight: 32
                            color: "white"
                            border.color: Theme.line
                            radius: 2
                            opacity: partLine.written ? 1 : 0.45
                            Image {
                                objectName: "partThumb"
                                anchors.fill: parent
                                anchors.margins: 1
                                source: "image://pages/" + app.bookKey + "/" + partLine.modelData.page
                                        + ((app.pageTurns[String(partLine.modelData.page)] || 0)
                                           ? "?rot=" + app.pageTurns[String(partLine.modelData.page)] : "")
                                sourceSize.height: 80
                                asynchronous: true
                                fillMode: Image.PreserveAspectFit
                            }
                        }
                        Label {
                            id: partName
                            objectName: "partRowTitle"
                            readonly property bool alone: partLine.modelData.said === ""
                            Layout.fillWidth: alone            // the name is never cut short for the heading beside it
                            Layout.preferredWidth: alone ? 0 : Math.min(implicitWidth, partLine.width * 0.45)
                            Layout.minimumWidth: 0
                            // "2  MCQs"; a part with no name is just "Part 2"
                            text: (partLine.modelData.n > 0 && partLine.modelData.name !== ""
                                   ? partLine.modelData.n + "  " : "") + partLine.modelData.title
                            elide: Text.ElideRight
                            font.pixelSize: 13
                            font.weight: partLine.inFront ? Font.DemiBold : Font.Normal
                            font.strikeout: partLine.modelData.leftOut     // as a chapter left out
                            color: partLine.written ? Theme.text : Theme.faint
                        }
                        Label {      // two parts of one name: the heading the book prints over this one
                            objectName: "partRowSaid"
                            visible: partLine.modelData.said !== ""
                            Layout.fillWidth: true
                            Layout.preferredWidth: 0
                            text: "“" + partLine.modelData.said + "”"
                            elide: Text.ElideRight
                            ToolTip.visible: over.containsMouse && truncated
                            ToolTip.delay: 500
                            ToolTip.text: "In the book: " + text
                            font.pixelSize: 11
                            color: Theme.faint
                        }
                        Label {
                            objectName: "partRowBookmark"
                            visible: !partLine.modelData.cuts
                            text: "bookmark only"
                            font.pixelSize: 11
                            color: Theme.faint
                        }
                        Label {      // parts of one kind in one file: which file of the chapter this one is in
                            objectName: "partRowFile"
                            visible: partLine.modelData.fileText !== ""
                            text: partLine.modelData.fileText.split(",")[0]
                            font.pixelSize: 11
                            color: Theme.subtext
                        }
                        Label {
                            objectName: "partRowLeftOut"
                            visible: partLine.modelData.leftOut
                            text: "left out"
                            font.pixelSize: 11
                            color: Theme.check
                        }
                        Badge {
                            objectName: "partRowBadge"
                            kind: "check"
                            visible: partLine.modelData.check
                        }
                        Item {   // the tick keeps its place, so the page ranges line up
                            Layout.preferredWidth: 14
                            Layout.preferredHeight: 14
                            Icon {
                                objectName: "partRowTick"
                                anchors.centerIn: parent
                                visible: partLine.looked
                                glyph: "\uE73E"
                                size: 12
                                color: Theme.sure
                            }
                        }
                        Label {
                            objectName: "partRowRange"
                            Layout.preferredWidth: 80
                            text: partLine.modelData.rangeText
                            font.pixelSize: 12
                            color: Theme.subtext
                        }
                    }
                    MouseArea {      // above the row's own clicks: this part's
                        id: over
                        anchors.fill: parent
                        hoverEnabled: true
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        onClicked: function(ev) {
                            if (ev.button === Qt.RightButton)
                                partLine.askMenu(ev.x, ev.y)
                            else
                                root.pickPart(partLine.modelData)
                        }
                        ToolTip.visible: containsMouse && partName.truncated
                        ToolTip.text: partLine.modelData.title
                        ToolTip.delay: 400
                    }
                }
            }
        }
    }
}
