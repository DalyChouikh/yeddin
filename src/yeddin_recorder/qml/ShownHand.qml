import QtQuick
import YeddinRecorder
import "../../yeddin/ui/qml"

// The drawn hand, which does what the user is to do. What comes back from a flick is faint: it is only the way back.
Item {
    id: root
    property string pose: "point"
    property string motion: ""           // up, down, left, right, follow, or none
    property bool acting: false
    property bool leftHand: false
    readonly property bool moves: motion !== ""

    Hand {
        anchors.centerIn: parent
        width: parent.width * 0.74; height: parent.height * 0.74
        visible: !root.moves
        pose: root.pose
        palm: root.height * 0.29
        transform: Scale { origin.x: root.width * 0.37; xScale: root.leftHand ? -1 : 1 }
    }
    MovingHand {
        id: hand
        anchors.fill: parent
        antialiasing: true
        visible: root.moves
        motion: root.motion
        leftHand: root.leftHand
        palm: root.height * (root.motion === "follow" ? 0.22 : 0.25)
        color: Theme.ink
        accent: Theme.swipe
    }
    onMotionChanged: { hand.at = 0; hand.dot = 0; hand.trail = 0; hand.opacity = 1 }

    SequentialAnimation {
        running: root.acting && root.moves && root.motion !== "follow"
        loops: Animation.Infinite
        PropertyAction { target: hand; property: "trail"; value: 1 }
        NumberAnimation { target: hand; property: "at"; from: 0; to: 1; duration: 230; easing.type: Easing.OutQuad }
        NumberAnimation { target: hand; property: "trail"; to: 0; duration: 300; easing.type: Easing.InQuad }
        PauseAnimation { duration: 80 }
        ParallelAnimation {
            NumberAnimation { target: hand; property: "at"; to: 0; duration: 640; easing.type: Easing.InOutQuad }
            SequentialAnimation {
                NumberAnimation { target: hand; property: "opacity"; to: 0.4; duration: 160 }
                PauseAnimation { duration: 320 }
                NumberAnimation { target: hand; property: "opacity"; to: 1; duration: 160 }
            }
        }
        PauseAnimation { duration: 420 }
    }

    // The dot goes ahead, and the hand comes after it.
    component Follows: NumberAnimation { target: hand; duration: 560; easing.type: Easing.InOutQuad }
    component Leg: SequentialAnimation {
        id: leg
        property int to
        ParallelAnimation {
            Follows { property: "dot"; to: leg.to }
            SequentialAnimation { PauseAnimation { duration: 260 } Follows { property: "at"; to: leg.to } }
        }
        PauseAnimation { duration: 380 }
    }
    SequentialAnimation {
        running: root.acting && root.motion === "follow"
        loops: Animation.Infinite
        PropertyAction { target: hand; properties: "at,dot"; value: 0 }
        PauseAnimation { duration: 60 }
        Leg { to: 1 }
        Leg { to: 2 }
        Leg { to: 3 }
        Leg { to: 4 }
    }
}
