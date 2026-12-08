import QtQuick

// A Segoe Fluent Icons glyph (Windows 11's own icon font).
Text {
    property string glyph: ""
    property int size: 16
    text: glyph
    font.family: Theme.iconFont
    font.pixelSize: size
    color: Theme.text
    horizontalAlignment: Text.AlignHCenter
    verticalAlignment: Text.AlignVCenter
}
