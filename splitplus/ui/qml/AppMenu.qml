import QtQuick
import QtQuick.Controls

// A right-click menu in the app's own look (light or dark, as the app is: Ctrl+Shift+L),
// not Windows' own, and as wide as its longest line so no item is cut short (2.4).
// Lines are MenuEntry (what it does + its key); MenuSeparator between groups.
Menu {
    id: menu
    margins: 6          // always inside the window (his screen is 689 px high)
    topMargin: 6 - topInset            // the style draws the frame outside the menu's own size:
    bottomMargin: 6 - bottomInset      // without these its lower and right edge fell off the window
    leftMargin: 6 - leftInset
    rightMargin: 6 - rightInset
    // a menu taller than the window scrolls instead of running off it
    implicitHeight: Math.min(implicitContentHeight + topPadding + bottomPadding,
                             parent && parent.Window.window ? parent.Window.window.height - topMargin - bottomMargin : 9999)
    topPadding: 4
    bottomPadding: 4
    leftPadding: 0
    rightPadding: 0

    // the widest line decides the width (a Menu does not measure its lines by itself)
    function fit() {
        let w = 200
        for (let i = 0; i < count; i++) {
            const it = itemAt(i)
            if (it && it.visible)
                w = Math.max(w, it.implicitWidth)
        }
        width = Math.min(w + leftPadding + rightPadding, 460)
    }
    onAboutToShow: fit()

    background: Rectangle {
        implicitWidth: 200
        radius: 8
        color: Theme.card
        border.color: Theme.line
    }

    delegate: MenuEntry {}
}
