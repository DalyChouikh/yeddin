import QtQuick
import QtQuick.Window
import Yeddin

// The screen goes darker except around the cursor (see spotlight.py). Four dark sides around one painted hole: moving
// it draws nothing anew.
Window {
    id: spot
    property bool wanted: false
    property point at: Qt.point(0, 0)
    readonly property real dots: Screen.devicePixelRatio    // no seam between the parts at any scale of the screen
    function whole(x) { return Math.round(x * dots) / dots }

    color: "transparent"
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint
    visible: shade.opacity > 0

    Item {
        id: shade
        anchors.fill: parent
        opacity: spot.wanted ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 240; easing.type: Easing.OutCubic } }

        SpotHole {
            id: hole
            shade: "#94000000"
            width: spot.whole(spot.height * 0.36); height: width
            x: spot.whole(spot.at.x - width / 2); y: spot.whole(spot.at.y - height / 2)
        }
        Rectangle { color: hole.shade; width: parent.width; height: Math.max(0, hole.y) }
        Rectangle { color: hole.shade; y: hole.y + hole.height; width: parent.width; height: Math.max(0, parent.height - y) }
        Rectangle { color: hole.shade; y: hole.y; width: Math.max(0, hole.x); height: hole.height }
        Rectangle { color: hole.shade; x: hole.x + hole.width; y: hole.y; width: Math.max(0, parent.width - x); height: hole.height }
    }
}
