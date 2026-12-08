import QtQuick

// The letter Alt shows on a ribbon tab or control (PDFrig's key tips): a small
// dark pill drawn over the control, never inside its words.
Rectangle {
    property string tip: ""
    z: 50
    width: Math.max(18, t.implicitWidth + 8)
    height: 18
    radius: 4
    color: Theme.dark ? "#E4ECF3" : "#14212E"
    Text {
        id: t
        anchors.centerIn: parent
        text: parent.tip
        font.family: Theme.monoFont
        font.pixelSize: 11
        font.weight: Font.Bold
        color: Theme.dark ? "#0E1620" : "#FFFFFF"
    }
}
