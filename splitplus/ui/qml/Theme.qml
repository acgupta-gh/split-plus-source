pragma Singleton
import QtQuick

// One place for colours, sizes and fonts, so the screens stay consistent.
// The structure is Tax+'s (a dark left panel in both looks, a pale pill for the
// place you are on, amber count badges, small upper-case headings); the hue is
// Split+'s own blue. `dark` is the window's dark look (Help tab, saved).
QtObject {
    property bool dark: false

    // page and cards
    readonly property color bg: dark ? "#0E1620" : "#F2F5F8"
    readonly property color card: dark ? "#15202B" : "#FFFFFF"
    readonly property color raised: dark ? "#16212C" : "#FFFFFF"     // the ribbon
    readonly property color sunken: dark ? "#101922" : "#F6F8FA"
    readonly property color line: dark ? "#26343F" : "#DCE3EA"
    readonly property color lineSoft: dark ? "#1E2A35" : "#E8EDF2"
    readonly property color text: dark ? "#E4ECF3" : "#14212E"
    readonly property color subtext: dark ? "#A6B6C6" : "#4A5A6B"
    readonly property color faint: dark ? "#8798AA" : "#66768A"
    readonly property color hover: dark ? "#1C2935" : "#EEF2F6"
    readonly property color press: dark ? "#223240" : "#E2E8EF"
    readonly property color field: dark ? "#101922" : "#FFFFFF"
    readonly property color fieldEdge: dark ? "#3A4A58" : "#C3CCD6"

    // meaning
    readonly property color accent: dark ? "#5AA2EC" : "#0B62B5"
    readonly property color accentHover: dark ? "#76B3F0" : "#0A559E"
    readonly property color accentPress: dark ? "#4B92DB" : "#084A8A"
    readonly property color accentInk: dark ? "#08131F" : "#FFFFFF"
    readonly property color accentSoft: dark ? "#16304A" : "#E3EEF9"
    readonly property color sure: dark ? "#4CC77E" : "#1F7A4C"
    readonly property color sureSoft: dark ? "#15331F" : "#E2F2EA"
    readonly property color check: dark ? "#E3A94A" : "#8A6410"       // Tax+'s flag amber
    readonly property color checkSoft: dark ? "#3A2D12" : "#F7EFDB"
    readonly property color bad: dark ? "#EF7A66" : "#A82F27"
    readonly property color badSoft: dark ? "#3A1D18" : "#F8E7E5"

    // the left panel: dark in both looks (as Tax+'s)
    readonly property color side: dark ? "#08121C" : "#0F2236"
    readonly property color sideInk: "#CFDDEB"
    readonly property color sideMute: dark ? "#6F8AA3" : "#8AA3BC"
    readonly property color sideStrong: "#FFFFFF"
    readonly property color sideHover: "#17FFFFFF"
    readonly property color sideLine: "#1FFFFFFF"
    readonly property color sideHere: "#E3EEF9"
    readonly property color sideHereInk: "#0F2236"
    readonly property color sideHereMute: "#3D5670"
    readonly property color sideOn: "#7FE0C2"        // done: a mint circle with a tick
    readonly property color sideOnInk: "#0F2236"
    readonly property color sideLogo: "#2F7FD1"
    readonly property color flag: "#B07D14"          // count badge on the dark panel

    readonly property color shadow: dark ? "#66000000" : "#22142030"
    readonly property color toast: "#0F2236"

    // sizes
    readonly property int radius: 10
    readonly property int gap: 12
    readonly property int sideWidth: 208
    readonly property int sideFolded: 56

    // fonts
    readonly property string iconFont: "Segoe Fluent Icons"
    // the first family this PC has (off-screen runs see fewer named styles)
    function pick(names) {
        var have = Qt.fontFamilies()
        for (var i = 0; i < names.length; i++)
            if (have.indexOf(names[i]) >= 0) return names[i]
        return names[names.length - 1]
    }
    readonly property string displayFont: pick(["Segoe UI Variable Display", "Segoe UI Variable", "Segoe UI"])
    readonly property string bodyFont: pick(["Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI"])
    readonly property string monoFont: pick(["Cascadia Mono", "Consolas", "Courier New"])
}
