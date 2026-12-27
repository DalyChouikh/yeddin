import QtQuick

// A slider. `moved` follows the drag, `committed` comes once at the end of it.
Item {
    id: slide
    property real from: 0
    property real to: 1
    property real step: 0
    property real value: 0
    property string name
    readonly property bool active: area.pressed
    signal moved(real value)
    signal committed(real value)
    transform: Scale { origin.x: slide.width / 2; xScale: Words.rightToLeft ? -1 : 1 }   // the mouse's places too
    implicitHeight: 30
    implicitWidth: 150
    activeFocusOnTab: true
    Accessible.role: Accessible.Slider
    Accessible.name: name

    property real shown: value
    onValueChanged: if (!area.pressed) shown = value
    readonly property real share: (shown - from) / (to - from)

    function put(v) {
        if (step > 0) v = Math.round(v / step) * step
        shown = Math.max(from, Math.min(to, v))
        moved(shown)
    }
    function nudge(way) { put(shown + (Words.rightToLeft ? -way : way) * (step || (to - from) / 20)); committed(shown) }
    Keys.onLeftPressed: nudge(-1)
    Keys.onRightPressed: nudge(1)

    Rectangle {
        id: track
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width
        height: 6
        radius: 3
        color: Theme.fillHover
        Rectangle { width: Math.max(height, thumb.x + thumb.width / 2); height: parent.height; radius: 3; color: Theme.ink }
    }
    Rectangle {
        id: thumb
        width: 28; height: 20
        radius: 10
        color: "white"
        anchors.verticalCenter: parent.verticalCenter
        x: slide.share * (slide.width - width)
        scale: area.pressed ? 1.22 : area.containsMouse || slide.activeFocus ? 1.08 : 1
        opacity: area.pressed ? 0.82 : 1
        Behavior on scale { SpringAnimation { spring: 5; damping: 0.35 } }
        Behavior on x { enabled: !area.pressed; NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
    }
    MouseArea {
        id: area
        anchors { fill: parent; topMargin: -4; bottomMargin: -4 }
        hoverEnabled: true
        preventStealing: true
        function at(x) { slide.put(slide.from + (x - thumb.width / 2) / (slide.width - thumb.width) * (slide.to - slide.from)) }
        onPressed: mouse => { slide.forceActiveFocus(Qt.MouseFocusReason); at(mouse.x) }
        onPositionChanged: mouse => { if (pressed) at(mouse.x) }
        onReleased: slide.committed(slide.shown)
    }
}
