import QtQuick
import Yeddin
import "../../yeddin/ui/qml"

Window {
    id: root
    required property var app            // Recorder, see window.py
    readonly property bool live: app.page === "camera" || app.page === "guide"
    readonly property bool wide: width > 900
    property var v: ({})                // what the guide says; the last of it stays while its page leaves
    property bool usingKeyboard: false
    property real titleHeight: 0        // of the title bar we draw ourselves; see title_bar.py in Yeddin

    width: 1040
    height: 720
    minimumWidth: 760
    minimumHeight: 600
    visible: true
    color: "#0a0b0d"
    title: "Yeddin recorder"
    flags: Qt.Window | Qt.ExpandedClientAreaHint | Qt.NoTitleBarBackgroundHint
    Connections { target: root.app; function onViewChanged() { if (root.app.view.words !== undefined) root.v = root.app.view } }

    GlassStage {
        id: ground
        anchors.fill: parent
        light: Qt.vector2d(leanX, -0.85)
        property real leanX: pointer.hovered ? (pointer.point.position.x / Math.max(1, width) - 0.5) * 1.5 : -0.5
        Behavior on leanX { SmoothedAnimation { velocity: 1.6 } }

        ShaderEffect {
            id: ridges
            anchors.fill: parent
            visible: camera.opacity < 1 && ground.accelerated
            fragmentShader: "../../yeddin/ui/qml/shaders/ridges.frag.qsb"
            property vector2d size: Qt.vector2d(width, height)
            property vector2d light: ground.light
            property color one: Theme.mouse
            property color two: Theme.swipe
            property color three: Theme.hold
            property real lamps: 1
            property real trouble: root.app.page === "error" ? 1 : 0
            Behavior on trouble { NumberAnimation { duration: 700 } }
            property real wave: 1
            property real time: 0
            NumberAnimation on time { from: 0; to: 6000; duration: 6000000; running: ridges.visible && root.visibility !== Window.Minimized && root.active }
        }

        Item {
            id: camera
            anchors.fill: parent
            opacity: root.live && root.app.image !== null && frame.width > 1 ? 1 : 0
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: 420; easing.type: Easing.InOutQuad } }

            CameraFrame { id: frame; feed: root.app; visible: !ground.accelerated && root.live }
            Item {
                id: picture     // the whole image; what doesn't fit the window's shape is cut off
                readonly property real fit: Math.max(camera.width / Math.max(1, frame.width), camera.height / Math.max(1, frame.height))
                width: frame.width * fit
                height: frame.height * fit
                anchors.centerIn: parent
                ShaderEffectSource { anchors.fill: parent; sourceItem: ground.accelerated ? frame : null; hideSource: true; smooth: true }
                HandLines { anchors.fill: parent; feed: root.app; accent: Theme.mouse }

                Item {          // what the fingertip follows
                    id: dot
                    // From place to place in two seconds, half of it at rest. For a right hand; else mirrored.
                    readonly property var places: [[0.62, 0.42], [0.84, 0.36], [0.55, 0.62], [0.72, 0.28], [0.86, 0.6], [0.6, 0.34], [0.78, 0.5], [0.52, 0.45], [0.7, 0.4]]
                    readonly property real way: (root.v.value ?? 0) * 8
                    readonly property var from: places[Math.min(8, Math.floor(way))]
                    readonly property var to: places[Math.min(8, Math.floor(way) + 1)]
                    readonly property real part: { const t = Math.min(1, (way - Math.floor(way)) * 2); return t * t * (3 - 2 * t) }
                    readonly property real across: from[0] + (to[0] - from[0]) * part
                    x: (root.app.hand === "Left" ? 1 - across : across) * parent.width
                    y: (from[1] + (to[1] - from[1]) * part) * parent.height
                    opacity: root.app.page === "guide" && root.v.name === "point/follow" && !root.v.cheering ? 1 : 0
                    visible: opacity > 0
                    Behavior on opacity { NumberAnimation { duration: 240 } }
                    readonly property bool met: Math.hypot(root.app.fingertip.x * parent.width - x, root.app.fingertip.y * parent.height - y) < 46
                    property color tone: met ? Theme.mouse : Theme.swipe
                    Behavior on tone { ColorAnimation { duration: 160 } }
                    Rectangle { anchors.centerIn: parent; width: 62; height: 62; radius: 31; color: "#590a0b0d" }     // stands out on a bright wall
                    Rectangle {
                        anchors.centerIn: parent
                        width: 56; height: 56; radius: 28
                        color: Qt.alpha(dot.tone, 0.4)
                        border { width: 4; color: dot.tone }
                        scale: dot.met ? 1.12 : 1
                        Behavior on scale { SpringAnimation { spring: 5; damping: 0.3; epsilon: 0.002 } }
                    }
                    Rectangle { anchors.centerIn: parent; width: 16; height: 16; radius: 8; color: Theme.ink }
                }
            }
            Rectangle {         // the words stay readable on a bright room
                anchors { left: parent.left; right: parent.right; top: parent.top }
                height: 90
                gradient: Gradient { GradientStop { position: 0; color: "#990a0b0d" } GradientStop { position: 1; color: "#000a0b0d" } }
            }
        }
        HoverHandler { id: pointer }
    }

    component Card: Glass {
        stage: ground
        radius: 30
        bezel: 20
        depth: 34
        tint: "#a6121519"
    }
    component Title: Label { size: 26; weight: Font.DemiBold; wrapMode: Text.WordWrap; elide: Text.ElideNone; horizontalAlignment: Text.AlignLeft }
    component Said: Label { size: 15; color: Theme.soft; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.18; horizontalAlignment: Text.AlignLeft }

    // ------------------------------------------------------------------------------------------- what it is about
    Page {
        id: welcome
        open: root.app.page === "welcome"
        GlassHand {
            id: hero
            property int act: 0
            readonly property var acts: ["open_palm", "point", "open_palm", "fist"]
            visible: root.wide
            stage: ground
            width: Math.min(parent.width * 0.36, 400); height: width
            anchors { left: parent.left; leftMargin: parent.width * 0.045; verticalCenter: parent.verticalCenter }
            palm: width * 0.30
            duration: 620
            pose: acts[act]
            Timer { interval: 2600; repeat: true; running: welcome.open && root.active; onTriggered: hero.act = (hero.act + 1) % hero.acts.length }
        }
        Card {
            id: terms
            width: root.wide ? Math.min(540, parent.width * 0.53) : 560
            height: inside.height + 60
            anchors { verticalCenter: parent.verticalCenter; verticalCenterOffset: root.titleHeight / 2 + 12 }
            // Beside the hand; without it, in the middle.
            anchors.right: root.wide ? parent.right : undefined
            anchors.rightMargin: parent.width * 0.05
            anchors.horizontalCenter: root.wide ? undefined : parent.horizontalCenter
            Column {
                id: inside
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 30 }
                spacing: 18
                Column {
                    width: parent.width
                    spacing: 6
                    Title { width: parent.width; text: Words.say("Show Yeddin your hand") }
                    Said { width: parent.width; text: Words.say("It takes about 4 minutes, and helps Yeddin work for new people.") }
                }
                Repeater {
                    model: [
                        { sign: "points", words: Words.say("Saved: the points of your hand, your two answers, and some facts about the camera and the computer. No picture, no sound.") },
                        { sign: "file", words: Words.say("All of it goes into one file on your desktop. The recorder sends nothing.") },
                        { sign: "send", words: Words.say("You send that file to %1, who makes Yeddin and studies it with an AI assistant.", root.app.maker) },
                        { sign: "leave", words: Words.say("Close the window before the end, and nothing is saved.") }
                    ]
                    Item {
                        required property var modelData
                        width: inside.width
                        height: Math.max(line.height, 40)
                        Rectangle {
                            id: spot
                            anchors { left: parent.left; verticalCenter: parent.verticalCenter }
                            width: 40; height: 40; radius: 20
                            color: Theme.fill
                            Sign { anchors.centerIn: parent; name: parent.parent.modelData.sign }
                        }
                        Said {
                            id: line
                            anchors { left: spot.right; leftMargin: 14; right: parent.right; verticalCenter: parent.verticalCenter }
                            text: parent.modelData.words
                            color: Theme.ink
                            weight: Font.Normal
                        }
                    }
                }
                Item {
                    width: parent.width
                    height: 40
                    Pill { anchors { right: parent.right; verticalCenter: parent.verticalCenter } height: 40; bright: true; text: Words.say("I agree"); onClicked: root.app.agree() }
                }
            }
        }
        Choice {
            anchors { right: parent.right; rightMargin: parent.width * 0.05; top: parent.top; topMargin: root.titleHeight + 18 }
            LayoutMirroring.enabled: false
            mirrored: false
            width: 270
            name: "Language"
            labels: Words.names
            current: Words.codes.indexOf(Words.language)
            onChosen: index => root.app.setLanguage(Words.codes[index])
        }
    }

    // ------------------------------------------------------------------------------------------- two questions
    Page {
        id: questions
        open: root.app.page === "questions"
        Card {
            anchors.centerIn: parent
            width: 560
            height: asked.height + 60
            Column {
                id: asked
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 30 }
                spacing: 14
                Title { width: parent.width; size: 21; text: Words.say("Which hand do you point with?") }
                Row {
                    width: parent.width
                    spacing: 14
                    layoutDirection: Qt.LeftToRight      // the left hand is on the left in every language
                    LayoutMirroring.enabled: false
                    Repeater {
                        model: ["Left", "Right"]
                        Tile {
                            id: side
                            required property string modelData
                            width: (asked.width - 14) / 2; height: 178
                            text: Words.say(modelData)
                            chosen: root.app.hand === modelData
                            onClicked: root.app.setHand(modelData)
                            Hand {
                                anchors.fill: parent
                                pose: "point"
                                palm: height * 0.4
                                transform: Scale { origin.x: side.width / 2 - 10; xScale: side.modelData === "Left" ? -1 : 1 }
                            }
                        }
                    }
                }
                Item { width: 1; height: 4 }
                Title { width: parent.width; size: 21; text: Words.say("Have you used Yeddin before?") }
                Row {
                    width: parent.width
                    spacing: 14
                    Repeater {
                        model: ["No", "Yes"]
                        Tile {
                            required property string modelData
                            width: (asked.width - 14) / 2; height: 54
                            text: Words.say(modelData)
                            chosen: root.app.before === modelData
                            onClicked: root.app.setBefore(modelData)
                        }
                    }
                }
                Item {
                    width: parent.width
                    height: 48
                    Pill {
                        readonly property bool ready: root.app.hand !== "" && root.app.before !== ""
                        anchors { right: parent.right; bottom: parent.bottom }
                        height: 40
                        bright: ready
                        enabled: ready
                        opacity: ready ? 1 : 0.45
                        text: Words.say("Continue")
                        onClicked: root.app.answered()
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------------------------------------- the camera
    Page {
        id: sit
        open: root.app.page === "camera"
        Card {
            id: seat
            readonly property bool seen: camera.opacity > 0
            anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 28 }
            width: Math.min(parent.width - 56, 820)
            height: Math.max(said.height + 40, 92)
            Column {
                id: said
                anchors { left: parent.left; leftMargin: 28; right: buttons.left; rightMargin: 20; verticalCenter: parent.verticalCenter }
                spacing: 4
                Title { width: parent.width; size: 19; text: Words.say(!seat.seen ? "Opening the camera" : root.app.lying ? "Lie down or lean back, as when you watch something" : "Sit as you usually do") }
                Said {
                    width: parent.width
                    visible: seat.seen
                    color: root.app.dark ? Theme.hold : Theme.soft
                    text: Words.say(root.app.dark ? "More light helps Yeddin see your hand." : "Leave room beside your head, so that the camera sees your hand there.")
                }
            }
            Row {
                id: buttons
                anchors { right: parent.right; rightMargin: 24; verticalCenter: parent.verticalCenter }
                spacing: 10
                opacity: seat.seen ? 1 : 0
                enabled: seat.seen
                Pill { height: 40; text: Words.say("Other camera"); onClicked: root.app.otherCamera() }
                Pill { height: 40; bright: true; text: Words.say("Continue"); onClicked: root.app.begin() }
            }
        }
    }

    // ------------------------------------------------------------------------------------------- step by step
    Page {
        id: guide
        readonly property bool asking: root.v.asking ?? false     // whether to do the step again
        open: root.app.page === "guide"
        Shortcut {
            sequences: ["Return", "Enter"]
            enabled: guide.open && guide.asking && !(root.activeFocusItem instanceof Press)
            onActivated: root.app.answer(false)
        }
        Card {
            readonly property real edge: Math.max(24, parent.width * 0.027)
            width: 330
            height: Math.min(parent.height - root.titleHeight - 2 * edge, 520)
            x: root.app.hand === "Left" ? parent.width - width - edge : edge      // the hand's side stays free
            y: root.titleHeight + (parent.height - root.titleHeight - height) / 2

            Item {
                id: badge
                readonly property bool good: root.v.cheering ?? false
                anchors { top: parent.top; topMargin: 34; horizontalCenter: parent.horizontalCenter }
                width: 190; height: 190
                Rectangle { anchors.fill: parent; radius: width / 2; color: Theme.fill }
                Ring { anchors.fill: parent; thickness: 6; color: Theme.mouse; value: root.v.value ?? 0 }
                Rectangle { anchors { fill: parent; margins: 14 } radius: width / 2; color: Qt.alpha(Theme.mouse, badge.good ? 1 : 0); Behavior on color { ColorAnimation { duration: 180 } } }
                ShownHand {
                    anchors.fill: parent
                    pose: root.v.pose ?? "open_palm"
                    motion: root.v.motion ?? ""
                    leftHand: root.app.hand === "Left"
                    acting: guide.open && !guide.asking
                    opacity: badge.good ? 0 : 1
                    Behavior on opacity { NumberAnimation { duration: 140 } }
                }
                Icon {
                    anchors.centerIn: parent
                    name: "check"; size: 150; weight: 11; color: Theme.onAccent
                    scale: badge.good ? 1 : 0.2
                    opacity: badge.good ? 1 : 0
                    Behavior on scale { SpringAnimation { spring: 5; damping: 0.24; epsilon: 0.002 } }
                    Behavior on opacity { NumberAnimation { duration: 120 } }
                }
            }
            Column {
                anchors { left: parent.left; right: parent.right; leftMargin: 26; rightMargin: 26; top: badge.bottom; topMargin: 26 }
                spacing: 10
                Title { width: parent.width; size: 21; horizontalAlignment: Text.AlignHCenter; text: root.v.words ? Words.say(root.v.words) : "" }
                Said { width: parent.width; horizontalAlignment: Text.AlignHCenter; color: root.v.warning ? Theme.hold : Theme.soft; text: root.v.tip ? Words.say(root.v.tip) : "" }
            }
            Pill {
                anchors { horizontalCenter: parent.horizontalCenter; bottom: dots.top; bottomMargin: 20 }
                visible: root.v.stuck ?? false
                height: 40
                bright: true
                text: Words.say("My hand is up, go on")
                onClicked: root.app.handIsUp()
            }
            Row {
                anchors { horizontalCenter: parent.horizontalCenter; bottom: dots.top; bottomMargin: 20 }
                spacing: 10
                enabled: guide.asking
                opacity: guide.asking ? 1 : 0
                visible: opacity > 0
                Behavior on opacity { NumberAnimation { duration: guide.asking ? 220 : 90 } }
                Pill { height: 40; text: Words.say("Do it again"); onClicked: root.app.answer(true) }
                Pill { height: 40; bright: true; text: Words.say("Continue") + (root.v.goes_on_s ? "  " + root.v.goes_on_s : ""); onClicked: root.app.answer(false) }
            }
            Row {
                id: dots
                anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 26 }
                spacing: 7
                Repeater {
                    model: root.v.count ?? 0
                    Rectangle {
                        required property int index
                        readonly property bool here: index === root.v.index
                        width: here ? 20 : 7; height: 7; radius: 3.5
                        color: index <= root.v.index ? Theme.ink : Theme.fillHover
                        Behavior on width { SpringAnimation { spring: 5; damping: 0.4 } }
                        Behavior on color { ColorAnimation { duration: 240 } }
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------------------------------------- kept; and more?
    Page {
        id: more
        open: root.app.page === "more"
        Card {
            anchors.centerIn: parent
            width: Math.min(parent.width - 80, 720)
            height: offers.height + 60
            Column {
                id: offers
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 30 }
                spacing: 20
                Column {
                    width: parent.width
                    spacing: 6
                    Title { width: parent.width; text: Words.say("Thank you, your recording is saved") }
                    Said { width: parent.width; text: Words.say(root.app.didLying && root.app.didOrdinary ? "That was everything." : "Two more things would help, if you like.") }
                }
                Row {
                    id: pair
                    width: parent.width
                    spacing: 14
                    Repeater {
                        model: [
                            { sign: "clock", title: Words.say("10 minutes in the background"), words: Words.say("Do what you usually do at this computer. It shows how often Yeddin would wake up by itself. The camera stays on."), did: root.app.didOrdinary },
                            { sign: "sofa", title: Words.say("2 minutes on the sofa or in bed"), words: Words.say("Some of it again, the way you lie or lean when you watch something."), did: root.app.didLying }
                        ]
                        Rectangle {
                            id: offer
                            required property var modelData
                            required property int index
                            width: (pair.width - 14) / 2
                            height: 236
                            radius: 22
                            color: Theme.fill
                            border { width: 1; color: "#26ffffff" }
                            Sign { id: mark; anchors { left: parent.left; top: parent.top; margins: 20 } size: 28; name: offer.modelData.sign }
                            Column {
                                anchors { left: parent.left; right: parent.right; top: mark.bottom; margins: 20; topMargin: 12 }
                                spacing: 6
                                Title { width: parent.width; size: 17; text: offer.modelData.title }
                                Said { width: parent.width; size: 14; text: offer.modelData.words }
                            }
                            Pill {
                                anchors { right: parent.right; bottom: parent.bottom; margins: 16 }
                                visible: !offer.modelData.did
                                text: Words.say("Start")
                                onClicked: offer.index === 0 ? root.app.leaveRunning() : root.app.lieDown()
                            }
                            Rectangle {
                                anchors { right: parent.right; bottom: parent.bottom; margins: 16 }
                                visible: offer.modelData.did
                                width: 36; height: 36; radius: 18
                                color: Theme.mouse
                                Icon { anchors.centerIn: parent; name: "check"; weight: 2.4; color: Theme.onAccent }
                            }
                        }
                    }
                }
                Item {
                    width: parent.width
                    height: 40
                    Pill { anchors { right: parent.right; verticalCenter: parent.verticalCenter } height: 40; bright: true; text: Words.say("Finish"); onClicked: root.app.finish() }
                }
            }
        }
    }

    // ------------------------------------------------------------------------------------------- ten minutes
    Page {
        id: ordinary
        open: root.app.page === "ordinary"
        Card {
            anchors.centerIn: parent
            width: 480
            height: 440
            Item {
                id: watch
                anchors { top: parent.top; topMargin: 36; horizontalCenter: parent.horizontalCenter }
                width: 170; height: 170
                readonly property int remaining: root.v.name === "natural/ordinary" ? root.v.left_s : 600
                Rectangle { anchors.fill: parent; radius: width / 2; color: Theme.fill }
                Ring { anchors.fill: parent; thickness: 6; color: Theme.mouse; value: Math.max(0.001, 1 - watch.remaining / 600) }
                Label { anchors.centerIn: parent; size: 38; weight: Font.DemiBold; text: Math.floor(watch.remaining / 60) + ":" + String(watch.remaining % 60).padStart(2, "0") }
            }
            Column {
                anchors { left: parent.left; right: parent.right; leftMargin: 34; rightMargin: 34; top: watch.bottom; topMargin: 24 }
                spacing: 8
                Title { width: parent.width; size: 21; horizontalAlignment: Text.AlignHCenter; text: Words.say("Now do something else at this computer") }
                Said { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: Words.say("You can put this window away. The camera stays on until the time is up.") }
            }
            Pill { anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 26 } height: 40; text: Words.say("Stop here"); onClicked: root.app.stopHere() }
        }
    }

    // ------------------------------------------------------------------------------------------- the file
    Page {
        id: done
        property bool uploading: false      // the page for it is open in the browser
        open: root.app.page === "done"
        Card {
            anchors.centerIn: parent
            width: 560
            height: last.height + 64
            Column {
                id: last
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 32 }
                spacing: 18
                Column {
                    width: parent.width
                    spacing: 6
                    Title { width: parent.width; text: Words.say("Thank you!") }
                    Said { width: parent.width; text: !root.app.canUpload ? Words.say("Now send this file to %1. After that you can delete it, and the recorder too.", root.app.maker)
                               : !done.uploading ? Words.say("Upload this file to %1. Google asks you to sign in, and sends your name along.", root.app.maker)
                               : Words.say("Choose this file on the page in your browser. After that you can delete it, and the recorder too.") }
                }
                Rectangle {
                    width: parent.width
                    height: 76
                    radius: 22
                    color: Theme.fill
                    border { width: 1; color: "#26ffffff" }
                    Sign { id: paper; anchors { left: parent.left; leftMargin: 20; verticalCenter: parent.verticalCenter } size: 30; name: "file" }
                    Column {
                        anchors { left: paper.right; leftMargin: 14; right: show.left; rightMargin: 14; verticalCenter: parent.verticalCenter }
                        spacing: 3
                        Label { width: parent.width; size: 15; weight: Font.DemiBold; elide: Text.ElideMiddle; horizontalAlignment: Text.AlignLeft; text: root.app.file }
                        Said { width: parent.width; size: 13; text: root.app.onDesktop ? Words.say("On your desktop") : Words.say("In the folder %1", root.app.folder) }
                    }
                    Pill { id: show; anchors { right: parent.right; rightMargin: 20; verticalCenter: parent.verticalCenter } text: Words.say("Show it"); onClicked: root.app.showFile() }
                }
                Item {
                    width: parent.width
                    height: 40
                    Row {
                        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                        spacing: 10
                        Pill { height: 40; bright: !upload.visible || !upload.bright; text: Words.say("Close"); onClicked: root.close() }
                        Pill { id: upload; visible: root.app.canUpload; height: 40; bright: !done.uploading; text: Words.say(done.uploading ? "Open the page again" : "Upload it"); onClicked: { root.app.upload(); done.uploading = true } }
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------------------------------------- it can't go on
    Page {
        id: trouble
        open: root.app.page === "error"
        Card {
            anchors.centerIn: parent
            width: 540
            height: wrong.height + 64
            Column {
                id: wrong
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 32 }
                spacing: 26
                Title { width: parent.width; size: 19; lineHeight: 1.2; text: root.app.message }
                Row {
                    anchors.right: parent.right
                    spacing: 10
                    Pill { visible: root.app.file !== ""; height: 40; text: Words.say("Finish"); onClicked: root.app.finish() }
                    Pill { height: 40; text: Words.say("Other camera"); onClicked: root.app.otherCamera() }
                    Pill { height: 40; bright: true; text: Words.say("Try again"); onClicked: root.app.tryAgain() }
                }
            }
        }
    }

    TitleBar { width: parent.width; height: root.titleHeight; host: root }
    Item {      // Tab shows where the keyboard is, a click hides it
        anchors.fill: parent
        focus: true
        Keys.onTabPressed: event => { root.usingKeyboard = true; event.accepted = false }
        Keys.onBacktabPressed: event => { root.usingKeyboard = true; event.accepted = false }
    }
    TapHandler { onTapped: root.usingKeyboard = false }
}
