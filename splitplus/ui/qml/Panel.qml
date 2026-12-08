import QtQuick

// A rounded card for every panel: a soft rim in the light look (Tax+'s soft
// tile), a plain edge in the dark look.
Rectangle {
    color: Theme.card
    radius: Theme.radius
    border.color: Theme.dark ? Theme.line : Theme.lineSoft
    border.width: 1
    clip: true
}
