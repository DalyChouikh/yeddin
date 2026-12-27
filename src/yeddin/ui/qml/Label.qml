import QtQuick

Text {
    property int weight: Font.Medium
    property real size: 14
    color: Theme.ink
    font.family: Theme.text
    font.pixelSize: size
    font.weight: weight
    font.letterSpacing: /[\u0600-\u06ff]/.test(text) ? 0 : size * (size > 20 ? -0.02 : -0.006)  // Arabic letters touch
    renderType: Text.QtRendering
    elide: Text.ElideRight
}
