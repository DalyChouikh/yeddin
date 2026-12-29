import QtQuick
import "../../yeddin/ui/qml" as Yeddin

// The drawn hand: a flick its way, again and again, and a faint way back, because that is only the way back.
Item {
    id: root
    property string pose: "point"
    property string motion: ""           // up, down, left, right, or none
    property bool acting: false
    property bool leftHand: false
    readonly property real travel: height * (way[1] ? 0.13 : 0.2)
    readonly property var way: ({ up: [0, -1], down: [0, 1], left: [-1, 0], right: [1, 0] })[motion] ?? [0, 0]
    property real at: 0                  // -1 where a flick begins, 1 where it ends

    Item {
        width: parent.width; height: parent.height
        x: root.at * root.way[0] * root.travel
        y: root.at * root.way[1] * root.travel
        opacity: root.motion === "" ? 1 : 0.65 + 0.35 * root.at
        Yeddin.Hand {
            anchors.fill: parent
            pose: root.pose
            palm: root.height * (root.motion === "" ? 0.4 : 0.36)
            transform: Scale { origin.x: root.width / 2; xScale: root.leftHand ? -1 : 1 }
        }
    }
    onMotionChanged: at = motion === "" ? 0 : -1
    SequentialAnimation {
        running: root.acting && root.motion !== ""
        loops: Animation.Infinite
        onStopped: root.at = 0
        PauseAnimation { duration: 520 }
        NumberAnimation { target: root; property: "at"; to: 1; duration: 190; easing.type: Easing.OutCubic }
        PauseAnimation { duration: 260 }
        NumberAnimation { target: root; property: "at"; to: -1; duration: 520; easing.type: Easing.InOutQuad }
    }
}
