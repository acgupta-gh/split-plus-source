import QtQuick
import QtQuick.Controls

// About Split+: the version, the copyright, the licence, "no warranty" and where the source code is
// (the AGPL asks for all of these: never leave one out).
WorkAsk {
    id: root
    objectName: "workAboutBox"
    most: 560
    heading: app.versionText
    text: "Splits a scanned book into one PDF per chapter, or per paper and marking scheme. "
          + "Anything in doubt is asked as a question, and every fix Split+ makes by itself can be undone."
    main: "Close"
    onAboutToShow: { legal.contentY = 0; legal.focus = true }
    readonly property real room: (parent ? parent.height : 640) - 330      // what the rest of the box leaves

    Flickable {
        id: legal
        objectName: "workAboutScroll"
        width: parent.width
        height: Math.min(words.height, Math.max(80, root.room))
        contentHeight: words.height
        clip: true
        focus: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: legal.contentHeight > legal.height + 1 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
        Keys.onUpPressed: contentY = Math.max(0, contentY - 40)
        Keys.onDownPressed: contentY = Math.max(0, Math.min(contentHeight - height, contentY + 40))
        Column {
            id: words
            width: legal.width - 14
            spacing: 10
            Text {
                objectName: "workAboutLegal"
                width: parent.width
                text: app.legalText
                wrapMode: Text.WordWrap
                lineHeight: 1.2
                font.family: Press.font; font.pixelSize: Press.body
                color: Press.ink2
            }
            Text {
                text: "Source code:"
                font.family: Press.font; font.pixelSize: Press.body
                color: Press.ink2
            }
            Text {                           // by mouse, or Tab and then Space
                id: link
                objectName: "workAboutLink"
                width: Math.min(implicitWidth, parent.width)
                text: app.sourceUrl
                wrapMode: Text.WrapAnywhere
                font.family: Press.font; font.pixelSize: Press.body; font.underline: true
                color: Press.accent
                activeFocusOnTab: true
                Accessible.role: Accessible.Link
                Accessible.name: text
                function go() { Qt.openUrlExternally(app.sourceUrl) }
                Keys.onSpacePressed: go()
                Rectangle { z: -1; anchors.fill: parent; radius: 3; color: Press.accentSoft; visible: link.activeFocus }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: link.go() }
            }
        }
    }
}
