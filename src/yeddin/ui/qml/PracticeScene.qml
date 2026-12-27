import QtQuick
import QtQuick.Shapes

// A small screen with a cursor in mouse mode, a music player in swipe mode; dark while asleep, as Yeddin is.
Rectangle {
    id: scene
    LayoutMirroring.enabled: false       // a screen and a player are the same in every language
    LayoutMirroring.childrenInherit: true
    property var p: null
    property string mode: "sleeping"
    property string last: "mouse"        // the mode it had when it fell asleep
    onModeChanged: if (mode === "mouse" || mode === "swipe") last = mode
    readonly property bool asleep: mode !== "mouse" && mode !== "swipe"
    readonly property string step: p ? p.name : ""
    readonly property real unit: height / 278
    radius: 20
    color: asleep ? "#a6060709" : "#59060709"
    border { width: 1; color: "#1fffffff" }
    Behavior on color { ColorAnimation { duration: 420 } }

    // ------------------------------------------------------------------------------------------ the small screen
    Item {
        id: desk
        anchors { fill: parent; margins: 1 }
        clip: true
        opacity: scene.last !== "mouse" ? 0 : scene.asleep ? 0.3 : 1
        scale: scene.last === "mouse" ? 1 : 0.94
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 340 } }
        Behavior on scale { NumberAnimation { duration: 420; easing.type: Easing.OutCubic } }

        Item {      // something to scroll; it never ends
            id: feed
            readonly property int count: 6
            readonly property real cell: 104 * scene.unit
            property real at: (scene.p ? scene.p.scrolled : 0) * 0.36 * scene.unit
            Behavior on at { NumberAnimation { duration: 90 } }
            anchors.horizontalCenter: parent.horizontalCenter
            width: parent.width * 0.56; height: parent.height
            opacity: scene.step === "scroll" ? 1 : 0
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: 300 } }
            Repeater {
                model: feed.count
                Rectangle {
                    required property int index
                    readonly property real place: index * feed.cell + feed.at + 14 * scene.unit
                    readonly property int turns: Math.floor((place + feed.cell) / (feed.count * feed.cell))
                    readonly property int kind: (((index - turns * feed.count) % 4) + 4) % 4
                    y: place - turns * feed.count * feed.cell
                    width: feed.width; height: feed.cell - 14 * scene.unit
                    radius: 14 * scene.unit
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0; color: ["#f6a56b", "#5fc9c2", "#8c8cf0", "#ec86a8"][kind] }
                        GradientStop { position: 1; color: ["#e2688f", "#3f86d6", "#5a56b8", "#8d5cc4"][kind] }
                    }
                    Rectangle { x: 14 * scene.unit; anchors { bottom: parent.bottom; bottomMargin: x } width: parent.width * 0.42; height: 8 * scene.unit; radius: height / 2; color: "#a6ffffff" }
                }
            }
        }

        Item {      // a picture to zoom; as large as it gets, it still fits the small screen
            id: photo
            property real size: scene.p ? Math.min(2, Math.max(0.4, Math.pow(2, scene.p.zoomed / 600))) : 1
            Behavior on size { NumberAnimation { duration: 90 } }
            anchors.centerIn: parent
            width: 200; height: 134
            scale: size * scene.unit
            opacity: scene.step.startsWith("zoom") ? 1 : 0
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: 300 } }
            Rectangle {
                anchors.fill: parent
                radius: 18
                gradient: Gradient {
                    GradientStop { position: 0; color: "#3f5fb8" }
                    GradientStop { position: 0.55; color: "#f08e7a" }
                    GradientStop { position: 1; color: "#ffd59a" }
                }
            }
            Rectangle { x: 118; y: 34; width: 34; height: 34; radius: 17; color: "#fff1c9" }
            Shape {
                anchors.fill: parent
                preferredRendererType: Shape.CurveRenderer
                ShapePath { strokeWidth: -1; fillColor: "#8d4f86"; PathSvg { path: "M0 92 L46 48 L78 80 L104 58 L200 112 L200 116 A18 18 0 0 1 182 134 L18 134 A18 18 0 0 1 0 116 Z" } }
                ShapePath { strokeWidth: -1; fillColor: "#3b2f66"; PathSvg { path: "M0 116 L0 112 L62 86 L112 112 L152 84 L200 108 L200 116 A18 18 0 0 1 182 134 L18 134 A18 18 0 0 1 0 116 Z" } }
            }
        }

        Item {      // the circle to move into
            id: target
            readonly property bool wanted: scene.step === "move" && !(scene.p && scene.p.cheering)
            width: 2 * desk.height * (scene.p ? scene.p.targetRadius : 0); height: width
            x: desk.width * (scene.p ? scene.p.targetX : 0) - width / 2
            y: desk.height * (scene.p ? scene.p.targetY : 0) - height / 2
            opacity: wanted ? 1 : 0
            scale: wanted ? 1 : 1.5
            Behavior on x { SpringAnimation { spring: 3; damping: 0.34 } }
            Behavior on y { SpringAnimation { spring: 3; damping: 0.34 } }
            Behavior on opacity { NumberAnimation { duration: 260 } }
            Behavior on scale { NumberAnimation { duration: 320; easing.type: Easing.OutCubic } }
            Rectangle { anchors.fill: parent; radius: width / 2; color: Qt.alpha(Theme.mouse, 0.2); border { width: 2.5; color: Theme.mouse } }
            Rectangle {
                anchors.centerIn: parent
                width: parent.width; height: width; radius: width / 2
                color: "transparent"; border { width: 2; color: Theme.mouse }
                SequentialAnimation on scale { running: target.wanted && scene.visible; loops: Animation.Infinite; NumberAnimation { from: 1; to: 1.35; duration: 1300; easing.type: Easing.OutCubic } PauseAnimation { duration: 200 } }
                opacity: Math.max(0, (1.35 - scale) * 2)
            }
        }

        Rectangle {     // the button to click
            id: button
            readonly property bool wanted: scene.step === "click"
            readonly property bool good: wanted && scene.p.cheering
            readonly property var place: scene.p ? scene.p.button : [0.5, 0.5, 0.2, 0.2]
            readonly property bool over: scene.p !== null && Math.abs(scene.p.cursorX - place[0]) < place[2] && Math.abs(scene.p.cursorY - place[1]) < place[3]
            width: desk.width * place[2] * 2; height: desk.height * place[3] * 2
            x: desk.width * place[0] - width / 2; y: desk.height * place[1] - height / 2
            radius: height / 2
            color: good ? Theme.mouse : over ? Theme.fillHover : Theme.fill
            border { width: 1.5; color: good ? Theme.mouse : "#59ffffff" }
            opacity: wanted ? 1 : 0
            scale: !wanted ? 0.8 : over && scene.p.pressed ? 0.92 : 1
            Behavior on opacity { NumberAnimation { duration: 240 } }
            Behavior on color { ColorAnimation { duration: 160 } }
            Behavior on scale { SpringAnimation { spring: 6; damping: 0.28; epsilon: 0.002 } }
            Label { anchors.centerIn: parent; text: Words.say(button.good ? "Clicked" : "Click here"); size: 24 * scene.unit; weight: Font.DemiBold; color: button.good ? Theme.onAccent : Theme.ink }
        }

        Shape {         // the cursor; its tip is at 0, 0
            x: desk.width * (scene.p ? scene.p.cursorX : 0.5)
            y: desk.height * (scene.p ? scene.p.cursorY : 0.5)
            width: 1; height: 1
            scale: (scene.p && scene.p.pressed ? 1.25 : 1.55) * scene.unit
            transformOrigin: Item.TopLeft
            preferredRendererType: Shape.CurveRenderer
            Behavior on x { NumberAnimation { duration: 45 } }
            Behavior on y { NumberAnimation { duration: 45 } }
            Behavior on scale { NumberAnimation { duration: 90 } }
            ShapePath {
                fillColor: "white"; strokeColor: "#b0000000"; strokeWidth: 1.2; joinStyle: ShapePath.RoundJoin
                PathSvg { path: "M0 0 L0 17 L4.1 13.2 L6.7 19.2 L9.4 18 L6.8 12.2 L12.2 12 Z" }
            }
        }
    }

    // ------------------------------------------------------------------------------------------------ the player
    Item {
        anchors { fill: parent; margins: 1 }
        clip: true
        Item {
            id: player
            width: 444; height: 278
            anchors.centerIn: parent
            opacity: scene.last !== "swipe" ? 0 : scene.asleep ? 0.3 : 1
            scale: scene.unit * (scene.last === "swipe" ? 1 : 1.06)
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: 340 } }
            Behavior on scale { NumberAnimation { duration: 420; easing.type: Easing.OutCubic } }

            readonly property bool playing: scene.p !== null && scene.p.playing
            property real track: scene.p ? scene.p.track : 0
            Behavior on track { SpringAnimation { spring: 3.2; damping: 0.36; epsilon: 0.002 } }

            Repeater {
                model: 13
                Item {
                    id: cover
                    required property int index
                    readonly property real away: index - 6 - player.track
                    readonly property int kind: (index + 1) % 3
                    readonly property real near: Math.max(0, 1 - Math.abs(away))
                    width: 138; height: 138
                    x: player.width / 2 - width / 2 + away * 150
                    y: 20
                    z: near
                    visible: Math.abs(away) < 2.2
                    scale: 0.68 + 0.32 * near * (player.playing ? 1 : 0.8)
                    opacity: 0.4 + 0.6 * near
                    Behavior on scale { SpringAnimation { spring: 4; damping: 0.32; epsilon: 0.002 } }
                    Rectangle {
                        anchors.fill: parent
                        radius: 18
                        gradient: Gradient {
                            GradientStop { position: 0; color: ["#ff9d6c", "#4fd0c0", "#34356f"][cover.kind] }
                            GradientStop { position: 1; color: ["#b1408c", "#1d4f9b", "#0f1230"][cover.kind] }
                        }
                    }
                    Rectangle { visible: cover.kind === 0; anchors.horizontalCenter: parent.horizontalCenter; y: 34; width: 62; height: 62; radius: 31; color: "#ffe3b8" }
                    Column {
                        visible: cover.kind === 1
                        anchors.centerIn: parent
                        spacing: 13
                        Repeater { model: 4; Rectangle { required property int index; x: index % 2 ? 16 : 0; width: 74; height: 7; radius: 3.5; color: "#c8f4f0ff" } }
                    }
                    Item {
                        visible: cover.kind === 2
                        anchors.fill: parent
                        Repeater { model: 3; Rectangle { required property int index; anchors.centerIn: parent; width: 32 + index * 32; height: width; radius: width / 2; color: "transparent"; border { width: 3; color: Qt.alpha("#a9b0ff", 0.95 - index * 0.3) } } }
                    }
                }
            }

            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                y: 172
                width: 250; height: 4; radius: 2
                color: Theme.fillHover
                Rectangle {
                    property real played: 0.2
                    height: parent.height; radius: 2; color: Theme.ink
                    width: parent.width * (played % 1)
                    Timer { interval: 100; repeat: true; running: player.visible && player.playing; onTriggered: parent.played += 0.0025 }
                }
            }
            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                y: 186
                width: 44; height: 44; radius: 22
                color: scene.step === "pause" ? (scene.p.cheering ? Theme.swipe : Theme.fillHover) : "transparent"
                Behavior on color { ColorAnimation { duration: 220 } }
                Icon { anchors.centerIn: parent; size: 28; weight: 3; name: player.playing ? "pause" : "play"; color: scene.step === "pause" && scene.p.cheering ? Theme.onAccent : Theme.ink }
            }
            Item {      // the volume
                readonly property bool wanted: scene.step.startsWith("volume") || scene.step === "mute"
                readonly property bool muted: scene.p !== null && scene.p.muted
                anchors.horizontalCenter: parent.horizontalCenter
                y: 238
                width: 250; height: 24
                opacity: wanted ? 1 : 0.5
                Behavior on opacity { NumberAnimation { duration: 260 } }
                Icon { anchors.verticalCenter: parent.verticalCenter; size: 24; name: parent.muted ? "muted" : "sound"; color: parent.muted ? Theme.hold : Theme.ink }
                Rectangle {
                    x: 36; anchors.verticalCenter: parent.verticalCenter
                    width: 214; height: 6; radius: 3
                    color: Theme.fillHover
                    Rectangle {
                        height: parent.height; radius: 3
                        width: parent.width * (scene.p ? scene.p.volume : 0)
                        color: parent.parent.muted ? Theme.faint : Theme.ink
                        Behavior on width { SpringAnimation { spring: 4; damping: 0.4 } }
                        Behavior on color { ColorAnimation { duration: 200 } }
                    }
                }
            }
        }
    }
}
