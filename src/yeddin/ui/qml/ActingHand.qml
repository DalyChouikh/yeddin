import QtQuick

// A hand glyph acting out its gesture while `acting`.
Item {
    id: root
    property string pose: "point"
    property string motion: ""
    property bool acting: false
    property color color: Theme.ink
    readonly property real travel: height * 0.16
    readonly property bool both: motion === "apart" || motion === "outward" || motion === "inward"     // two smaller hands
    readonly property real half: glyph.palm * 0.72       // of such a hand's width
    property real spread: 0.5                            // from side by side to as far apart as there is room
    readonly property real side: both ? half + 1 + spread * (width / 2 - 2 * half - 1) : 0
    Behavior on spread { NumberAnimation { duration: 520; easing.type: Easing.InOutCubic } }
    onPoseChanged: glyph.pose = pose     // acting has set it, which ended its binding

    Hand {
        id: glyph
        width: parent.width
        height: parent.height
        color: root.color
        pose: root.pose
        palm: root.height * (root.both ? 0.27 : 0.42)
        duration: 260
        transform: Translate { x: root.side }
        transformOrigin: Item.Bottom
        Behavior on x { SpringAnimation { spring: 4; damping: 0.45 } }
        Behavior on y { SpringAnimation { spring: 4; damping: 0.45 } }
        Behavior on opacity { NumberAnimation { duration: 460; easing.type: Easing.InOutQuad } }
    }

    Hand {
        visible: root.both
        width: parent.width
        height: parent.height
        color: root.color
        pose: root.pose
        palm: glyph.palm
        opacity: glyph.opacity
        transform: [
            Scale { origin.x: root.width / 2; xScale: -1 },
            Translate { x: -root.side }
        ]
    }

    // A timer, because an endless animation with a script in it outlives its item, one more after every mode change.
    Timer {
        property int way: -1
        interval: way < 0 && root.motion === "hold" ? 1500 : 620     // mostly the pose itself
        repeat: true
        triggeredOnStart: true
        running: root.acting && root.motion !== ""
        onTriggered: { way = -way; root.act(way) }
        onRunningChanged: if (!running) { way = -1; root.spread = 0.5; glyph.x = 0; glyph.y = 0; glyph.opacity = 1; glyph.pose = root.pose }
    }
    Behavior on scale { NumberAnimation { duration: 200 } }

    function act(way) {
        if (motion === "pinch") glyph.pose = way > 0 ? "point" : pose
        else if (motion === "vertical") glyph.y = -way * travel
        else if (motion === "horizontal") glyph.x = way * travel
        else if (motion === "right" || motion === "left") { glyph.x = (motion === "right" ? way : -way) * travel; glyph.opacity = way > 0 ? 1 : 0.3 }     // the way back is only that
        else if (motion === "apart") spread = way > 0 ? 1 : 0
        else if (motion === "outward" || motion === "inward") { spread = (motion === "outward") === way > 0 ? 1 : 0; glyph.opacity = way > 0 ? 1 : 0.3 }
        else if (motion === "tilt") glyph.pose = way > 0 ? "thumbs_up" : "thumbs_down"
        else if (motion === "hold") glyph.pose = way > 0 ? "relaxed" : pose
        else if (motion === "stay") glyph.opacity = way > 0 ? 0.35 : 1
    }
}
