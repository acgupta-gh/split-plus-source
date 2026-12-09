import QtQuick
import QtQuick.Controls

// The thin line between groups of an AppMenu, in the app's own colours.
MenuSeparator {
    topPadding: 3
    bottomPadding: 3
    leftPadding: 10
    rightPadding: 10
    contentItem: Rectangle {
        implicitWidth: 180
        implicitHeight: 1
        color: Theme.line
    }
}
