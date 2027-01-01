import QtQuick

// One of a few: the lens slides to the choice and flattens a little on the way.
Item {
    id: choice
    property var labels: []
    property int current: 0
    property string name
    property bool mirrored: Words.rightToLeft
    LayoutMirroring.enabled: mirrored
    LayoutMirroring.childrenInherit: true
    signal chosen(int index)
    implicitHeight: 34
    implicitWidth: (labels.length > 2 ? 66 : 72) * labels.length

    Rectangle { anchors.fill: parent; radius: height / 2; color: Theme.fill }
    Rectangle {
        id: lens
        readonly property real cell: choice.width / Math.max(1, choice.labels.length)
        property real at: choice.current
        x: 3 + (choice.mirrored ? choice.labels.length - 1 - at : at) * cell
        y: 3
        width: cell - 6
        height: parent.height - 6
        radius: height / 2
        color: "#40ffffff"
        border { width: 1; color: "#4dffffff" }
        Behavior on at { id: slide; SpringAnimation { spring: 5; damping: 0.45; epsilon: 0.002 } }
        scale: 1 - Math.min(0.12, Math.abs(at - choice.current) * 0.25)
    }
    Row {
        anchors.fill: parent
        Repeater {
            model: choice.labels
            Item {
                id: cell
                required property int index
                required property string modelData
                width: lens.cell
                height: choice.height
                Label {
                    anchors.centerIn: parent
                    text: cell.modelData
                    size: 13
                    color: cell.index === choice.current ? Theme.ink : Theme.soft
                }
                Press {
                    give: 0.97
                    name: choice.name + ": " + cell.modelData
                    role: Accessible.RadioButton
                    Accessible.checked: cell.index === choice.current
                    onClicked: choice.chosen(cell.index)
                }
            }
        }
    }
}
