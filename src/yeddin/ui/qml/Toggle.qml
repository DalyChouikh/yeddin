import QtQuick

// A switch whose thumb stretches towards where it is going.
Item {
    id: toggle
    property bool checked: false
    property color accent: Theme.mouse
    property string name
    signal toggled(bool on)
    transform: Scale { origin.x: toggle.width / 2; xScale: Words.rightToLeft ? -1 : 1 }
    implicitWidth: 50
    implicitHeight: 30

    Rectangle {
        id: track
        anchors.fill: parent
        radius: height / 2
        color: toggle.checked ? toggle.accent : Theme.fillHover
        Behavior on color { ColorAnimation { duration: 220 } }
    }
    Rectangle {
        id: thumb
        readonly property real pad: 3
        readonly property real stretch: press.down ? 7 : 0
        height: parent.height - 2 * pad
        width: height + stretch
        radius: height / 2
        y: pad
        x: toggle.checked ? toggle.width - width - pad : pad
        color: "white"
        Behavior on x { SpringAnimation { spring: 5; damping: 0.42; epsilon: 0.1 } }
        Behavior on width { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
    }
    Press {
        id: press
        give: 1
        name: toggle.name
        role: Accessible.CheckBox
        Accessible.checked: toggle.checked
        onClicked: toggle.toggled(!toggle.checked)
    }
}
