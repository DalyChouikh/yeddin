import QtQuick

// The start screen: a hand of glass that goes through the gestures.
Item {
    id: welcome
    required property Item stage
    required property var app
    readonly property var acts: [
        { pose: "open_palm", words: "Open your hand to begin" },
        { pose: "point", words: "Point to move" },
        { pose: "pinch_index", words: "Pinch to click" },
        { pose: "two_fingers", words: "Two fingers to scroll" },
        { pose: "thumbs_up", words: "Thumb up for volume" },
        { pose: "fist", words: "Close your hand to mute" }
    ]
    property int act: 0
    property bool aside: false       // a panel is open: make room for it
    signal nextAct()
    readonly property bool idle: app.phase === "idle"
    property real shift: !aside || width <= 820 ? 0 : Words.rightToLeft ? -190 : 190
    Behavior on shift { SpringAnimation { spring: 2.6; damping: 0.36 } }
    readonly property real side: Math.min(width * 0.62, height * 0.56, 440)

    Timer {
        interval: 2600; repeat: true
        running: welcome.visible && welcome.opacity === 1 && welcome.idle && welcome.Window.visibility !== Window.Minimized
        onTriggered: { welcome.act = (welcome.act + 1) % welcome.acts.length; welcome.nextAct() }
    }

    Item {
        id: hero
        x: (parent.width - width) / 2 - welcome.shift
        y: parent.height * 0.44 - height / 2
        width: welcome.side; height: welcome.side
        GlassHand {
            anchors.fill: parent
            stage: welcome.stage
            palm: welcome.side * 0.30
            duration: 620
            pose: welcome.app.phase === "error" ? "thumbs_down" : welcome.idle ? welcome.acts[welcome.act].pose : "open_palm"
            tint: Qt.alpha(welcome.app.phase === "error" ? Theme.bad : Theme.rest, 0.35)
        }
        scale: welcome.app.phase === "starting" ? 0.94 : 1
        Behavior on scale { SpringAnimation { spring: 2.5; damping: 0.3 } }
    }

    // The words change with the hand: the old ones leave upwards.
    Item {
        id: caption
        anchors { horizontalCenter: hero.horizontalCenter; top: hero.bottom; topMargin: 10 }
        width: 420; height: 34
        property string words: Words.say(welcome.idle ? welcome.acts[welcome.act].words : welcome.app.message)
        property bool flip: false
        onWordsChanged: { flip = !flip; (flip ? b : a).text = words }
        Component.onCompleted: a.text = words
        component Line: Label {
            property bool shown
            width: caption.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            maximumLineCount: 3
            size: welcome.app.phase === "error" ? 16 : 22
            opacity: shown ? 1 : 0
            y: shown ? 0 : 10
            Behavior on opacity { NumberAnimation { duration: 320; easing.type: Easing.OutCubic } }
            Behavior on y { NumberAnimation { duration: 420; easing.type: Easing.OutCubic } }
        }
        Line { id: a; shown: !caption.flip }
        Line { id: b; shown: caption.flip }
    }
}
