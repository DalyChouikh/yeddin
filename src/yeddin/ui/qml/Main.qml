import QtQuick
import Yeddin

Window {
    id: root
    required property var app
    required property var packs         // of voice typing; see packs.py
    readonly property var status: app.status
    readonly property bool live: app.phase === "live"
    readonly property color accent: Theme.accent(status.mode, status.hold)
    property bool usingKeyboard: false
    property string sheet: ""
    property real titleHeight: 0        // of the title bar we draw ourselves; see title_bar.py

    width: 1040
    height: 720
    minimumWidth: 620
    minimumHeight: 520
    visible: true
    color: "#0a0b0d"
    title: "Yeddin"
    // The picture reaches under the title bar.
    flags: Qt.Window | Qt.ExpandedClientAreaHint | Qt.NoTitleBarBackgroundHint
    // Handled here because Python can't: Qt's close event doesn't exist there.
    // Hidden, the practice would go on unseen, and the hand would do nothing.
    onVisibilityChanged: if (root.visibility === Window.Hidden || root.visibility === Window.Minimized) root.app.endPractice()
    onClosing: close => { close.accepted = root.app.windowClosing() }

    GlassStage {
        id: stage
        anchors.fill: parent
        light: Qt.vector2d(leanX, -0.85)
        property real leanX: pointer.hovered ? (pointer.point.position.x / Math.max(1, width) - 0.5) * 1.5 : -0.5
        Behavior on leanX { SmoothedAnimation { velocity: 1.6 } }

        ShaderEffect {
            id: ridges
            anchors.fill: parent
            visible: camera.opacity < 1 && stage.accelerated
            fragmentShader: "shaders/ridges.frag.qsb"
            property vector2d size: Qt.vector2d(width, height)
            property vector2d light: stage.light
            property color one: Theme.mouse
            property color two: Theme.swipe
            property color three: Theme.hold
            property real lamps: 1
            property real trouble: root.app.phase === "error" ? 1 : 0
            Behavior on trouble { NumberAnimation { duration: 700 } }
            property real wave: 1
            property real time: 0
            NumberAnimation on time { from: 0; to: 6000; duration: 6000000; running: ridges.visible && root.visibility !== Window.Minimized && root.visibility !== Window.Hidden }
            NumberAnimation { id: rippleOut; target: ridges; property: "wave"; from: 0; to: 1; duration: 2200; easing.type: Easing.OutCubic }
        }

        Item {
            id: camera
            anchors.fill: parent
            opacity: root.live ? 1 : 0
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: 520; easing.type: Easing.InOutQuad } }

            CameraFrame { id: frame; feed: root.app; visible: !stage.accelerated && root.live }
            Item {
                id: shown       // the whole image; what doesn't fit the window's shape is cut off
                readonly property real fit: Math.max(camera.width / Math.max(1, frame.width), camera.height / Math.max(1, frame.height))
                width: frame.width * fit
                height: frame.height * fit
                anchors.centerIn: parent
                scale: root.live ? 1 : 1.05
                Behavior on scale { NumberAnimation { duration: 700; easing.type: Easing.OutCubic } }

                ShaderEffectSource { anchors.fill: parent; sourceItem: stage.accelerated ? frame : null; hideSource: true; smooth: true }
                Item {          // the part where hands are searched: all of it, except while the view glides
                    readonly property var part: root.app.searched
                    x: part[0] * parent.width; y: part[1] * parent.height
                    width: part[2] * parent.width; height: part[3] * parent.height

                    HandLines { anchors.fill: parent; feed: root.app; accent: root.accent }

                    Rectangle {     // where the hand drives the whole screen, while its size is being set
                        readonly property var r: root.app.options.region
                        readonly property real k: settings.reachShown / root.app.options.reach
                        readonly property real cx: (r[0] + r[2]) / 2 + root.status.regionMovedX
                        readonly property real cy: (r[1] + r[3]) / 2 + root.status.regionMovedY
                        width: (r[2] - r[0]) * k * parent.width
                        height: (r[3] - r[1]) * k * parent.height
                        x: Math.max(0, Math.min(parent.width - width, cx * parent.width - width / 2))
                        y: Math.max(0, Math.min(parent.height - height, cy * parent.height - height / 2))
                        radius: 18
                        color: "#14ffffff"
                        border { width: 2; color: Theme.ink }
                        opacity: settings.aiming ? 1 : 0
                        Behavior on opacity { NumberAnimation { duration: 200 } }
                    }
                    Item {          // the point that drives the cursor
                        id: anchor
                        x: root.status.anchorX * parent.width
                        y: root.status.anchorY * parent.height
                        visible: root.status.mode === "mouse" && root.status.anchorX >= 0
                        Rectangle {
                            anchors.centerIn: parent
                            width: root.status.button ? 20 : 30; height: width; radius: width / 2
                            color: root.status.button ? root.accent : "transparent"
                            border { width: 2.5; color: root.accent }
                            Behavior on width { SpringAnimation { spring: 6; damping: 0.3 } }
                        }
                        Rectangle {
                            id: ripple
                            anchors.centerIn: parent
                            width: 30; height: 30; radius: 15
                            color: "transparent"
                            border { width: 2.5; color: root.accent }
                            opacity: 0
                            ParallelAnimation {
                                id: rippling
                                NumberAnimation { target: ripple; property: "scale"; from: 0.8; to: 3.2; duration: 460; easing.type: Easing.OutCubic }
                                NumberAnimation { target: ripple; property: "opacity"; from: 0.9; to: 0; duration: 460; easing.type: Easing.OutQuad }
                            }
                            Connections { target: root.status; function onPressed() { rippling.restart() } }
                        }
                    }
                }
            }
            // The controls stay readable on a bright room.
            Rectangle {
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                height: 200
                gradient: Gradient { GradientStop { position: 0; color: "#00000000" } GradientStop { position: 1; color: "#7a000000" } }
            }
            Rectangle {
                anchors { left: parent.left; right: parent.right; top: parent.top }
                height: 130
                gradient: Gradient { GradientStop { position: 0; color: "#66000000" } GradientStop { position: 1; color: "#00000000" } }
            }
        }
    }
    HoverHandler { id: pointer; onPointChanged: root.usingKeyboard = false }
    Item { anchors.fill: parent; focus: true; Keys.onTabPressed: event => { root.usingKeyboard = true; event.accepted = false } Keys.priority: Keys.BeforeItem }

    Welcome {
        anchors.fill: parent
        stage: stage
        app: root.app
        aside: root.sheet !== ""
        onNextAct: rippleOut.restart()
        opacity: root.live ? 0 : 1
        scale: root.live ? 1.12 : 1
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 380 } }
        Behavior on scale { NumberAnimation { duration: 520; easing.type: Easing.InCubic } }
    }

    // ------------------------------------------------------------------------------------------ status capsule
    Glass {
        id: capsule
        LayoutMirroring.enabled: Words.rightToLeft
        LayoutMirroring.childrenInherit: true
        stage: stage
        anchors.horizontalCenter: parent.horizontalCenter
        y: root.live ? 44 : -90
        width: face.implicitWidth
        height: 56
        Behavior on y { SpringAnimation { spring: 2.6; damping: 0.3 } }
        Behavior on width { SpringAnimation { spring: 4; damping: 0.36 } }
        StatusFace { id: face; status: root.status; anchors.verticalCenter: parent.verticalCenter }
    }

    // ---------------------------------------------------------------------------------------------------- dock
    Glass {
        id: dock
        LayoutMirroring.enabled: Words.rightToLeft
        LayoutMirroring.childrenInherit: true
        stage: stage
        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: practice.open ? -100 : 26 }
        Behavior on anchors.bottomMargin { SpringAnimation { spring: 2.6; damping: 0.34 } }
        enabled: !practice.open
        height: 64
        width: buttons.width + 20
        Row {
            id: buttons
            x: 10
            anchors.verticalCenter: parent.verticalCenter
            spacing: 10

            Rectangle {
                id: power
                readonly property bool running: root.app.phase !== "idle" && root.app.phase !== "error"
                width: running ? 44 : startWords.implicitWidth + 74
                height: 44
                radius: 22
                color: running ? (powerPress.hovered ? Theme.fillHover : Theme.fill) : Theme.ink
                Behavior on width { SpringAnimation { spring: 3.6; damping: 0.34 } }
                Behavior on color { ColorAnimation { duration: 260 } }
                Behavior on scale { SpringAnimation { spring: 6; damping: 0.32; epsilon: 0.002 } }
                Icon { anchors { left: parent.left; leftMargin: power.running ? (power.width - width) / 2 : 16; verticalCenter: parent.verticalCenter } name: power.running ? "stop" : "play"; color: power.running ? Theme.ink : "#101214" }
                Label { id: startWords; anchors { left: parent.left; leftMargin: 45; verticalCenter: parent.verticalCenter } text: Words.say(root.app.phase !== "error" ? "Start" : root.app.canAsk ? "Allow" : "Try again"); size: 16; weight: Font.DemiBold; color: "#101214"; opacity: power.running ? 0 : 1; Behavior on opacity { NumberAnimation { duration: 140 } } }
                Press { id: powerPress; name: Words.say(power.running ? "Stop" : "Start"); onClicked: root.app.start() }
            }
            Item {
                visible: width > 1
                width: root.live ? control.width : 0
                height: 44
                clip: true
                Behavior on width { SpringAnimation { spring: 3.6; damping: 0.4 } }
                Row {
                    id: control
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 11
                    leftPadding: 6; rightPadding: 6
                    Label { anchors.verticalCenter: parent.verticalCenter; text: Words.say("Control"); size: 15 }
                    Toggle { anchors.verticalCenter: parent.verticalCenter; name: Words.say("Control the computer"); checked: root.app.enabled; accent: Theme.mouse; onToggled: on => root.app.enabled = on }
                }
            }
            RoundButton {
                id: guideButton
                name: Words.say("Gestures")
                on: root.sheet === "guide"
                onClicked: root.sheet = on ? "" : "guide"
                Hand { anchors.centerIn: parent; width: 30; height: 30; palm: 11; pose: "two_fingers"; color: guideButton.on ? Theme.onAccent : Theme.ink }
            }
            RoundButton {
                id: settingsButton
                icon: "settings"
                name: Words.say(news ? "Settings, a new version is out" : "Settings")
                news: root.app.options.newer !== ""
                on: root.sheet === "settings"
                onClicked: root.sheet = on ? "" : "settings"
                Ring { objectName: "download"; anchors.fill: parent; color: !root.packs.waiting ? Theme.mouse : settingsButton.on ? Qt.alpha(Theme.onAccent, 0.4) : Theme.soft; value: root.packs.loading ? Math.max(0.02, root.packs.progress) : 0 }
            }
        }
    }

    GuideSheet { stage: stage; app: root.app; status: root.status; origin: guideButton; dock: dock; open: root.sheet === "guide"; onClosed: root.sheet = "" }
    Practice { id: practice; anchors.fill: parent; stage: stage; app: root.app; onOpenChanged: if (open) root.sheet = "" }
    SettingsSheet { id: settings; stage: stage; app: root.app; packs: root.packs; origin: settingsButton; dock: dock; open: root.sheet === "settings"; onClosed: root.sheet = "" }
    Tooltip { stage: stage; row: settings.pointedAt }

    TitleBar { anchors { left: parent.left; right: parent.right; top: parent.top } height: root.titleHeight; host: root }

    Shortcut { sequences: ["Ctrl+Return"]; onActivated: root.app.start() }
}
