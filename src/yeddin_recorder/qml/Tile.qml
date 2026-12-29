import QtQuick
import "../../yeddin/ui/qml"

// A large answer to choose. Its content goes above the word.
Rectangle {
    id: tile
    property string text
    property bool chosen: false
    default property alias content: slot.data
    signal clicked()
    radius: 22
    color: chosen ? Qt.alpha(Theme.mouse, 0.2) : press.hovered ? Theme.fillHover : Theme.fill
    border { width: chosen ? 2 : 1; color: chosen ? Theme.mouse : "#26ffffff" }
    Behavior on color { ColorAnimation { duration: 180 } }
    Behavior on scale { SpringAnimation { spring: 6; damping: 0.32; epsilon: 0.002 } }
    Item { id: slot; anchors { left: parent.left; right: parent.right; top: parent.top; bottom: words.top; margins: 10 } }
    Label {
        id: words
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; bottomMargin: slot.children.length ? 16 : (tile.height - height) / 2 }
        horizontalAlignment: Text.AlignHCenter
        text: tile.text
        size: 15
        weight: Font.DemiBold
    }
    Press { id: press; name: tile.text; give: 0.97; role: Accessible.RadioButton; Accessible.checked: tile.chosen; onClicked: tile.clicked() }
}
