pragma Singleton
import QtQuick

// The new screens' own colours, sizes and font (docs/redesign: the "Press" look he chose, 28 Dec 2026).
// The old screens keep Theme.qml until they go. `dark` follows Theme.dark.
QtObject {
    readonly property bool dark: Theme.dark

    readonly property color bg: dark ? "#0f1516" : "#eceff0"
    readonly property color panel: dark ? "#161e20" : "#fafbfb"
    readonly property color raised: dark ? "#1d2729" : "#ffffff"
    readonly property color sunk: dark ? "#0b1011" : "#e3e7e8"
    readonly property color line: dark ? "#2e3b3e" : "#cfd6d8"
    readonly property color ink: dark ? "#e6eded" : "#131b1d"
    readonly property color ink2: dark ? "#abb9bb" : "#455357"
    readonly property color ink3: dark ? "#8c9b9e" : "#5f6d71"
    readonly property color accent: dark ? "#58c2b5" : "#0b5d57"
    readonly property color accentInk: dark ? "#06201d" : "#ffffff"
    readonly property color accentSoft: dark ? "#16393a" : "#d6e9e6"
    readonly property color hover: dark ? "#243033" : "#e6ebec"

    // meaning. "Sure" has no colour on purpose: what is right stays quiet
    readonly property color check: dark ? "#f2bd57" : "#8a5a00"
    readonly property color checkSoft: dark ? "#40300f" : "#fbe8bd"
    readonly property color checkLine: dark ? "#b9821f" : "#d99a1c"
    readonly property color unread: dark ? "#ff9a8d" : "#a3261d"
    readonly property color unreadSoft: dark ? "#48201b" : "#f9dcd8"
    readonly property color unreadLine: dark ? "#d0574a" : "#c9473c"
    readonly property color cut: dark ? "#ff7aa8" : "#d6336c"        // the line where a file begins
    readonly property color cutInk: dark ? "#2c0715" : "#ffffff"
    readonly property color paper: "#fdfdfb"

    readonly property int radius: 6
    readonly property int bar: 44
    readonly property int strip: 36          // the line under it
    readonly property int small: 13          // the smallest text anywhere
    readonly property int body: 14
    readonly property int title: 16
    // the drawing's font, in the app's own folder (free, SIL OFL: licences/HankenGrotesk-OFL.txt); Windows' own if it cannot be read
    readonly property FontLoader ownFont: FontLoader { source: "fonts/HankenGrotesk.ttf" }
    readonly property string font: ownFont.status === FontLoader.Ready ? ownFont.name
                                   : Theme.pick(["Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI"])
}
