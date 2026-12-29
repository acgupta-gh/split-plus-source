import QtQuick

// How far the writing is: a thin line, 8 px. f: 0 to 1.
Rectangle {
    id: root
    property real f: 0
    readonly property real at: Math.max(0, Math.min(1, isNaN(f) ? 0 : f))
    implicitHeight: 8
    implicitWidth: 200
    radius: 4
    color: Press.sunk
    Accessible.role: Accessible.ProgressBar
    Accessible.name: Math.round(at * 100) + " percent"
    Rectangle {
        objectName: "workBarFill"
        width: root.at > 0 ? Math.max(root.height, Math.round(root.width * root.at)) : 0
        height: parent.height
        radius: 4
        color: Press.accent
    }
}
