import QtQuick
import QtQuick.Shapes

// One line icon of the new screens, drawn from the paths of the approved drawing (24 x 24).
Item {
    id: root
    property string name: ""
    property int size: 18
    property color color: Press.ink
    property real stroke: 1.7
    implicitWidth: size
    implicitHeight: size
    readonly property var paths: ({
        "add": "M12 5v14M5 12h14",
        "home": "M4 11l8-7 8 7M6 9.500V20h12V9.500M10 20v-6h4v6",
        "check": "M5 13l4 4L19 7",
        "left": "M15 6l-6 6 6 6",
        "right": "M9 6l6 6-6 6",
        "up": "M6 15l6-6 6 6",
        "down": "M6 9l6 6 6-6",
        "x": "M6 6l12 12M18 6L6 18",
        "undo": "M9 14L4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3",
        "redo": "M15 14l5-5-5-5M20 9H10a6 6 0 0 0 0 12h3",
        "cut": "M3 12h3M9 12h3M15 12h3M21 12h0M6 5h12M6 19h12",
        "join": "M12 4v5M12 20v-5M8 12h8M9 6l3 3 3-3M9 18l3-3 3 3",
        "turn": "M19 12a7 7 0 1 1-2.1-5M19 3v4h-4",
        "out": "M4 4l16 16M7 4h10v9M17 20H7V9",
        "folder": "M3 7a1 1 0 0 1 1-1h5l2 2h9a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z",
        "book": "M5 4h12a2 2 0 0 1 2 2v14H7a2 2 0 0 1-2-2zM5 18a2 2 0 0 1 2-2h12",
        "page": "M7 3h7l4 4v14H7zM14 3v4h4",
        "search": "M11 5a6 6 0 1 0 0 12 6 6 0 0 0 0-12M20 20l-4.5-4.5",
        "more": "M5 12h.01M12 12h.01M19 12h.01",
        "gear": "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1",
        "history": "M12 7v5l3 2M4 12a8 8 0 1 0 2.5-5.8M4 4v4h4",
        "save": "M12 4v11M7 11l5 5 5-5M5 20h14",
        "edit": "M4 20l1-4L16 5l3 3L8 19zM14 7l3 3",
        "eye": "M2.5 12S6 6 12 6s9.500 6 9.500 6S18 18 12 18 2.500 12 2.500 12M12 9.500a2.500 2.500 0 1 0 0 5 2.500 2.500 0 0 0 0-5",
        "table": "M4 5h16v14H4zM4 10h16M4 14.500h16M10 5v14",
        "grid": "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z"
    })
    Shape {
        width: 24
        height: 24
        scale: root.size / 24
        transformOrigin: Item.TopLeft
        preferredRendererType: Shape.CurveRenderer
        visible: root.name !== ""
        ShapePath {
            strokeColor: root.color
            strokeWidth: root.stroke
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: root.paths[root.name] || "" }
        }
    }
}
