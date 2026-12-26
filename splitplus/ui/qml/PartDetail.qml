import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The part in front (a row under its chapter): its name, its doubt if any, and its first and
// last page like a chapter's, with the neighbour's share of a shared page greyed. All of it
// is app.partView (ui/partrows.py).
Panel {
    id: root
    readonly property var pv: app.partView

    Connections {
        target: app
        function onRenameRequested() {
            if (root.visible) {
                nameBox.forceActiveFocus()
                nameBox.selectAll()
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 12
        spacing: 6
        visible: root.pv.selected

        Label {
            objectName: "partHeading"
            Layout.fillWidth: true
            Layout.rightMargin: 24        // clear of the panel's hide button
            text: root.pv.heading
            elide: Text.ElideRight
            font.pixelSize: 13
            color: Theme.subtext
            HoverHandler { id: headingOver }
            ToolTip.visible: headingOver.hovered && truncated
            ToolTip.text: text
            ToolTip.delay: 400
        }
        NameBox {
            id: nameBox
            objectName: "partTitleField"
            Layout.fillWidth: true
            font.family: Theme.displayFont
            font.pixelSize: 17
            implicitHeight: 30
            font.weight: Font.DemiBold
            vm: app.partsEditor
            saved: root.pv.name
            placeholderText: root.pv.title
            onSave: function(name) { root.pv.rename(name) }
            onDone: root.forceActiveFocus()
        }
        Flow {
            Layout.fillWidth: true
            spacing: 8
            ActionButton {
                objectName: "partJoinBefore"
                visible: root.pv.canJoinBefore
                flat: true
                implicitHeight: 26
                text: "Join with the part before"
                ToolTip.visible: hovered
                ToolTip.delay: 500
                ToolTip.text: "Not a part of its own: its pages go to the end of “" + root.pv.beforeName + "”."
                onClicked: root.pv.joinBefore()
            }
            ActionButton {
                objectName: "partOpenReview"
                flat: true
                implicitHeight: 26
                text: "Open in Review"
                ToolTip.visible: hovered
                ToolTip.delay: 500
                ToolTip.text: "Draw where it starts, anywhere on a page (F9)"
                onClicked: root.pv.openInReview()
            }
            ActionButton {
                objectName: "partLeaveOut"
                visible: root.pv.makesFile
                flat: true
                implicitHeight: 26
                text: root.pv.leftOut ? "Put it back in the export" : "Leave this part out"
                ToolTip.visible: hovered
                ToolTip.delay: 500
                ToolTip.text: root.pv.leftOut ? "It gets a file of its own again."
                              : app.isChapterFile ? "Its pages go in no part file."
                              : "No file of its own. The chapter's own file still holds its pages."
                onClicked: root.pv.toggleLeftOut()
            }
            Label {
                objectName: "partInfo"
                height: 26
                verticalAlignment: Text.AlignVCenter
                text: root.pv.countText + (root.pv.printed !== "" ? "    in the book: “" + root.pv.printed + "”" : "") + (root.pv.leftOut ? "  ·  left out of the export" : "")
                font.pixelSize: 13
                color: root.pv.leftOut ? Theme.check : Theme.subtext
            }
        }

        Rectangle {  // the doubt, with the one-click answer
            objectName: "partDoubt"
            Layout.fillWidth: true
            visible: root.pv.isCheck
            implicitHeight: Math.max(why.implicitHeight + 8, 34)
            radius: 6
            color: Theme.checkSoft
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 4
                Label {
                    id: why
                    Layout.fillWidth: true
                    text: root.pv.shortWhy !== "" ? root.pv.shortWhy : "Where this part starts is not certain."
                    HoverHandler { id: whyOver }
                    ToolTip.visible: whyOver.hovered && root.pv.why !== "" && root.pv.why !== root.pv.shortWhy
                    ToolTip.delay: 500
                    ToolTip.text: root.pv.why
                    wrapMode: Text.WordWrap
                    font.pixelSize: 13
                    color: Theme.check
                }
                ActionButton {
                    objectName: "partLooksRight"
                    implicitHeight: 28
                    text: "Looks right"
                    onClicked: root.pv.looksRight()
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 16
            PageEdge {
                id: startEdge
                readonly property bool cut: root.pv.startY > 0
                readonly property bool both: cut && root.pv.endY < 1 && root.pv.startPage === root.pv.endPage
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 1
                caption: "Starts on page"
                fieldName: "partStartField"
                page: root.pv.startPage
                bookKey: app.bookKey
                footer: true
                editable: root.pv.canMoveStart
                note: !root.pv.canMoveStart ? "Begins with the chapter"
                      : (root.pv.makesFile ? "" : "Moving it gives it its own file")
                cutY: cut ? root.pv.startY : -1
                cutSide: "above"
                cutText: "belongs to " + (root.pv.beforeName !== "" ? root.pv.beforeName
                         : root.pv.canMoveStart ? "the part before" : "the chapter before")
                otherY: both ? root.pv.endY : -1
                otherText: endEdge.neighbour
                spacing: 4
                cutShort: cutText.replace("belongs to ", "")
                otherShort: otherText.replace("belongs to ", "")
                onEarlier: root.pv.nudgeStart(-1)
                onLater: root.pv.nudgeStart(1)
                onMoveTo: function(p) { root.pv.moveStartTo(p) }
                onWholePage: root.pv.startAtTop()
            }
            Rectangle { Layout.fillHeight: true; width: 1; color: Theme.lineSoft }
            PageEdge {
                id: endEdge
                readonly property bool cut: root.pv.endY < 1
                readonly property bool both: cut && root.pv.startY > 0 && root.pv.startPage === root.pv.endPage
                readonly property string neighbour: "belongs to " + (root.pv.afterName !== "" ? root.pv.afterName
                                                    : root.pv.canMoveEnd || !root.pv.makesFile ? "the part after"
                                                                                               : "the chapter after")
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 1
                caption: "Ends on page"
                fieldName: "partEndField"
                page: root.pv.endPage
                bookKey: app.bookKey
                footer: true
                editable: root.pv.canMoveEnd
                note: !root.pv.makesFile ? "Bookmark only: no file"
                      : (!root.pv.canMoveEnd ? "Ends with the chapter" : "")
                cutY: cut ? root.pv.endY : -1
                cutSide: "below"
                cutText: neighbour
                otherY: both ? root.pv.startY : -1
                otherText: startEdge.cutText
                spacing: 4
                cutShort: cutText.replace("belongs to ", "")
                otherShort: otherText.replace("belongs to ", "")
                onEarlier: root.pv.nudgeEnd(-1)
                onLater: root.pv.nudgeEnd(1)
                onMoveTo: function(p) { root.pv.moveEndTo(p) }
                onWholePage: root.pv.endAtFoot()
            }
        }
    }
}
