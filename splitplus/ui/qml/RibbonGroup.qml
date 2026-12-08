import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A labelled group of ribbon controls with a hairline after it (Office's
// groups; PDFrig's separators).
Item {
    id: root
    default property alias content: inner.data
    property string label: ""
    property bool separator: true

    // never narrower than its name, so a group label is never cut
    implicitWidth: Math.max(inner.implicitWidth, groupName.implicitWidth) + 16 + (separator ? 1 : 0)
    implicitHeight: 88

    RowLayout {
        id: inner
        anchors { left: parent.left; top: parent.top; topMargin: 2
                  leftMargin: 8 + Math.max(0, (groupName.implicitWidth - inner.implicitWidth) / 2) }
        height: 68
        spacing: 2
    }
    Label {
        id: groupName
        anchors { horizontalCenter: inner.horizontalCenter; bottom: parent.bottom; bottomMargin: 2 }
        text: root.label
        font.pixelSize: 11
        color: Theme.faint
    }
    Rectangle {
        visible: root.separator
        anchors { right: parent.right; top: parent.top; bottom: parent.bottom; topMargin: 6; bottomMargin: 6 }
        width: 1
        color: Theme.line
    }
}
