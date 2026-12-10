import QtQuick
import QtQuick.Controls

// "sure" (green) or "check" (amber) pill on a chapter row.
Rectangle {
    id: root
    property string kind: "sure"
    readonly property bool isCheck: kind === "check"
    implicitWidth: Math.max(54, label.implicitWidth + 18)  // one width, so columns line up
    implicitHeight: 22
    radius: height / 2
    color: isCheck ? Theme.checkSoft : Theme.sureSoft

    HoverHandler { id: hover }
    ToolTip.visible: hover.hovered && root.isCheck
    ToolTip.delay: 400
    ToolTip.text: app.terms.check

    Label {
        id: label
        anchors.centerIn: parent
        text: root.isCheck ? "check" : "sure"
        font.pixelSize: 12
        font.weight: Font.DemiBold
        color: root.isCheck ? Theme.check : Theme.sure
    }
}
