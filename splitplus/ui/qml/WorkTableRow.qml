import QtQuick

// One row of the table: words only, no pictures and no presses of its own (WorkTableView has one
// press area for all rows, so a new list never takes away the row he is pressing). The marked row
// is as much taller as the strip under it.
Item {
    id: root
    required property var model
    required property int index
    property var cols: ({})                  // where each column stands (WorkTableView)
    property int strip: 0
    property bool hovered: false
    readonly property string rowKey: model.key || ""
    readonly property string kind: model.kind || ""
    readonly property bool marked: !!model.marked
    readonly property bool canOpen: !!model.canOpen
    readonly property bool isOpen: !!model.isOpen
    readonly property bool head: kind === "head"
    readonly property bool sub: (model.level || 0) > 0
    readonly property string saves: model.saves || ""        // "After the chapters": "all" | "none" | "some"
    readonly property bool out: !!model.out
    readonly property string fullName: model.name || ""
    readonly property string stateText: model.state || ""
    readonly property bool nameCut: nameText.truncated
    readonly property bool stateCut: stateWords.truncated
    readonly property color quiet: out ? Press.ink3 : Press.ink2
    objectName: "workTableRow_" + index
    height: 30 + (marked ? strip : 0)
    Accessible.role: Accessible.Row
    Accessible.name: [model.number, fullName, model.starts ? "page " + model.starts : "", stateText].filter(t => !!t).join(", ")
    Accessible.selected: marked

    component Cell: Text {
        property var col: [0, 0]
        x: col[0]
        width: col[1]
        height: 29
        verticalAlignment: Text.AlignVCenter
        textFormat: Text.PlainText
        font.family: Press.font
        font.pixelSize: Press.body
        color: root.quiet
    }
    component Num: Cell {
        rightPadding: 6
        horizontalAlignment: Text.AlignRight
        font.features: ({"tnum": 1})
    }

    Rectangle {
        width: parent.width
        height: 30
        color: root.marked ? Press.accentSoft : root.hovered && !root.head ? Press.hover : "transparent"
    }
    Loader {
        objectName: "workTableOpen_" + root.index
        active: root.canOpen
        x: 4
        y: 2
        width: 22
        height: 26
        sourceComponent: Item {
            WorkIcon { anchors.centerIn: parent; size: 14; name: root.isOpen ? "down" : "right"; color: Press.ink2 }
        }
    }
    Cell { col: root.cols.number || [0, 0]; horizontalAlignment: Text.AlignHCenter; text: root.model.number || "" }
    Cell {
        id: nameText
        col: root.cols.name || [0, 0]
        leftPadding: root.sub ? 22 : 6
        rightPadding: 6
        elide: Text.ElideRight
        text: root.fullName
        font.pixelSize: root.head ? Press.small : Press.body
        font.weight: root.head ? Font.DemiBold : root.sub || root.out ? Font.Normal : Font.Medium
        color: root.head ? Press.ink2 : root.out ? Press.ink3 : Press.ink
    }
    Num {
        col: root.cols.start || [0, 0]
        text: root.model.starts || ""
        font.weight: root.out ? Font.Normal : Font.DemiBold
        color: root.model.isDraft ? Press.cut : root.out ? Press.ink3 : Press.ink
    }
    Num { col: root.cols.end || [0, 0]; text: root.model.ends || "" }
    Num { col: root.cols.pages || [0, 0]; text: root.model.pages || "" }
    Num { col: root.cols.parts || [0, 0]; text: root.model.parts || "" }

    // ---- the state: its sign, its words, and what is still open inside a closed chapter
    Item {
        id: stateCell
        readonly property var col: root.cols.state || [0, 0]
        x: col[0] + 8
        width: col[1] - 8 + (root.marked ? 0 : 28)      // the "..." stands beside it on the marked row only
        height: 29
        Loader {                             // the one switch of "After the chapters"
            id: saver
            active: root.saves !== ""
            width: active ? 28 : 0
            height: 16
            anchors.verticalCenter: parent.verticalCenter
            sourceComponent: Rectangle {
                objectName: "workTableSaves"
                radius: 8
                color: root.saves === "all" ? Press.accent : "transparent"
                border.width: root.saves === "all" ? 0 : 1
                border.color: Press.ink3
                Rectangle {
                    x: root.saves === "all" ? parent.width - 14 : root.saves === "some" ? 8 : 2
                    y: 2
                    width: 12
                    height: 12
                    radius: 6
                    color: root.saves === "all" ? Press.accentInk : Press.ink3
                }
            }
        }
        Loader {
            id: sign
            active: !!root.model.st
            width: active ? 16 : 0
            height: 16
            anchors.verticalCenter: parent.verticalCenter
            sourceComponent: WorkSign { st: root.model.st || "" }
        }
        Text {
            id: stateWords
            x: sign.width + saver.width + 5
            width: Math.min(implicitWidth, parent.width - x)
            height: parent.height
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
            text: root.stateText
            font.family: Press.font
            font.pixelSize: Press.small
            font.weight: root.out ? Font.Normal : Font.DemiBold
            color: root.model.st === "check" ? Press.check : root.model.st === "unread" ? Press.unread : root.saves !== "" ? Press.ink : Press.ink3
        }
        Loader {
            active: !!root.model.tail
            x: stateWords.x + (root.stateText !== "" ? stateWords.width + 8 : 0)
            height: parent.height
            sourceComponent: Row {
                spacing: 5
                WorkSign { st: "check"; anchors.verticalCenter: parent.verticalCenter }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.model.tail || ""
                    font.family: Press.font
                    font.pixelSize: Press.small
                    font.weight: Font.DemiBold
                    color: Press.check
                }
            }
        }
    }
    Rectangle { y: 29; width: parent.width; height: 1; color: Qt.alpha(Press.line, 0.6); visible: !root.marked || root.strip === 0 }
}
