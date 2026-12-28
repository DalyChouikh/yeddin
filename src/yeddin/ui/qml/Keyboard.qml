import QtQuick

// The keyboard on the screen. The window takes clicks but never the focus; Python decides when and where it is there
// (see keyboard.py). A key acts for the place where the fingers met: the hand moves a little while they are closed.
Window {
    id: keyboard
    required property var keys
    property bool wanted: false
    property real letter: 76                       // a letter's width, with its share of the gaps
    readonly property real letters: 11.5 + 2 * pad / 76  // the whole width
    readonly property real pad: 12
    readonly property real row: Math.round(letter * 0.78)
    readonly property real bar: 30
    readonly property var voice: keys.voice
    readonly property var pack: voice.pack
    readonly property bool asks: voice.state === "asking"

    width: Math.round(11.5 * letter + 2 * pad)
    height: Math.round(5 * row + pad + bar)
    color: "transparent"
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint
    visible: body.opacity > 0
    onWantedChanged: if (!wanted) others.hide()

    component Face: Rectangle {                    // what a key looks like
        id: face
        property bool plain: true                  // a letter, brighter than the keys that do something
        property bool hovered: false
        property bool down: false
        property bool on: false
        property string text
        property string icon
        radius: 11
        color: on || down ? Theme.mouse : hovered ? "#4affffff" : plain ? "#29ffffff" : "#14ffffff"
        scale: down ? 0.93 : 1
        Behavior on scale { SpringAnimation { spring: 7; damping: 0.36; epsilon: 0.002 } }
        Behavior on color { enabled: !face.down; ColorAnimation { duration: 110 } }
        Label {
            anchors.centerIn: parent
            text: face.text
            size: Math.round(keyboard.letter * (face.plain ? 0.31 : 0.215))
            color: face.on || face.down ? Theme.onAccent : Theme.ink
        }
        Icon {
            anchors.centerIn: parent
            visible: face.icon !== ""
            name: face.icon
            size: Math.round(keyboard.letter * 0.32)
            color: face.on || face.down ? Theme.onAccent : Theme.ink
        }
    }

    Item {
        id: body
        anchors.fill: parent
        opacity: keyboard.wanted ? 1 : 0
        scale: keyboard.wanted ? 1 : 0.96
        Behavior on opacity { NumberAnimation { duration: 160 } }
        Behavior on scale { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }

        Rectangle {
            anchors.fill: parent
            radius: 24
            gradient: Gradient {
                GradientStop { position: 0; color: "#f7262a2f" }
                GradientStop { position: 1; color: "#f7171a1d" }
            }
        }
        Rim { anchors.fill: parent; radius: 24 }

        // the upper edge: hold it to move the keyboard
        MouseArea {
            id: grip
            property point from
            anchors { left: parent.left; right: parent.right; top: parent.top }
            height: keyboard.bar
            hoverEnabled: true
            onPressed: mouse => from = Qt.point(mouse.x, mouse.y)
            onPositionChanged: mouse => {
                if (!pressed) return
                keyboard.x += mouse.x - from.x
                keyboard.y += mouse.y - from.y
            }
            Rectangle {
                anchors.centerIn: parent
                visible: !waves.visible && !words.visible
                width: 44; height: 5; radius: 2.5
                color: grip.containsMouse ? Theme.soft : Theme.fillHover
            }
            // the microphone is open: the voice moves these
            Row {
                id: waves
                anchors.centerIn: parent
                visible: keyboard.voice.state === "listening" && !words.visible
                spacing: 4
                Repeater {
                    model: [0.45, 0.7, 1, 0.8, 0.95, 0.6, 0.4]
                    Rectangle {
                        required property real modelData
                        anchors.verticalCenter: parent.verticalCenter
                        width: 4; radius: 2
                        height: 4 + 18 * modelData * keyboard.voice.loudness
                        color: Theme.mouse
                        Behavior on height { NumberAnimation { duration: 90 } }
                    }
                }
            }
            Label {
                id: words
                anchors.centerIn: parent
                visible: text !== ""
                size: 13
                color: keyboard.voice.problem ? Theme.bad : Theme.soft
                text: keyboard.voice.problem ? Words.say(keyboard.voice.problem)
                    : keyboard.voice.state === "writing" ? Words.say("Writing…")
                    : keyboard.pack && keyboard.pack.waiting ? Words.say("Voice typing waits for a connection, %1 %", Math.floor(100 * keyboard.pack.progress))
                    : keyboard.pack && keyboard.pack.state === "loading" ? Words.say("Downloading voice typing, %1 %", Math.floor(100 * keyboard.pack.progress))
                    : keyboard.voice.deaf ? Words.say("Voice typing isn't downloaded for this language") : ""
            }
        }
        Item {
            id: shut
            anchors { right: parent.right; top: parent.top }
            width: 60; height: keyboard.bar + 4
            Icon { anchors.centerIn: parent; name: "close"; size: 17; color: way_out.hovered ? Theme.ink : Theme.soft }
            Press { id: way_out; name: Words.say("Close the keyboard"); onClicked: keyboard.keys.close() }
        }

        Column {
            x: keyboard.pad
            y: keyboard.bar
            Repeater {
                model: keyboard.keys.rows
                Row {
                    id: line
                    required property var modelData
                    anchors.horizontalCenter: parent.horizontalCenter
                    Repeater {
                        model: line.modelData
                        Item {
                            id: key
                            objectName: "key"
                            required property var modelData
                            readonly property string kind: modelData.kind
                            readonly property string text: modelData.text
                            readonly property var more: modelData.more
                            readonly property bool repeats: kind === "back" || kind === "left" || kind === "right"
                            readonly property string letter: keyboard.keys.shift > 0 && kind === "char" ? text.toUpperCase() : text
                            width: keyboard.letter * modelData.width
                            height: keyboard.row
                            function act() { keyboard.keys.press(kind, text) }

                            Face {
                                anchors { fill: parent; margins: Math.max(2.5, keyboard.letter * 0.042) }
                                plain: key.kind === "char" || key.kind === "space"
                                hovered: area.containsMouse
                                down: area.pressed
                                on: key.kind === "shift" && keyboard.keys.shift > 0 || key.kind === "voice" && keyboard.voice.state === "listening"
                                text: key.kind === "space" ? keyboard.keys.language : key.letter
                                icon: key.kind === "shift" ? (keyboard.keys.shift === 2 ? "locked" : "shift")
                                    : key.kind === "language" ? "globe" : ["back", "enter", "left", "right", "voice"].includes(key.kind) ? key.kind : ""
                            }
                            // The whole cell, so that there is no gap to miss a key by.
                            MouseArea {
                                id: area
                                property bool offered: false     // its relatives are shown: letting go chooses one
                                anchors.fill: parent
                                hoverEnabled: true
                                onPressed: {
                                    offered = false
                                    others.hide()
                                    if (key.repeats) { key.act(); again.interval = 450; again.start() }
                                    else if (key.more.length > 0) held.start()
                                }
                                onPositionChanged: mouse => { if (offered) others.point(area.mapToItem(others, mouse.x, mouse.y)) }
                                onReleased: {
                                    again.stop(); held.stop()
                                    if (offered) others.choose()
                                    else if (!key.repeats) key.act()
                                }
                                onCanceled: { again.stop(); held.stop() }
                            }
                            Timer { id: again; repeat: true; onTriggered: { interval = 70; key.act() } }
                            Timer { id: held; interval: 450; onTriggered: { area.offered = true; others.show(key) } }
                            Accessible.role: Accessible.Button
                            Accessible.name: kind === "char" ? letter : kind
                            Accessible.onPressAction: act()
                        }
                    }
                }
            }
        }

        // before the first time: what is downloaded, and that no voice ever leaves the computer
        Rectangle {
            anchors { fill: parent; topMargin: keyboard.bar; leftMargin: keyboard.pad; rightMargin: keyboard.pad; bottomMargin: keyboard.pad }
            visible: opacity > 0
            opacity: keyboard.asks ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 160 } }
            radius: 15
            color: "#20242a"
            enabled: keyboard.asks
            MouseArea { anchors.fill: parent; hoverEnabled: true }
            Column {
                anchors.centerIn: parent
                LayoutMirroring.enabled: Words.rightToLeft
                LayoutMirroring.childrenInherit: true
                spacing: Math.round(keyboard.row * 0.28)
                Label {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: Words.say("Speak, and Yeddin types")
                    size: Math.round(keyboard.letter * 0.3)
                    weight: Font.DemiBold
                }
                Label {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: keyboard.pack ? Words.say("Your voice never leaves this computer. Needed once, for %1: a download of %2 MB.", Words.say(keyboard.pack.name.replace(", ", " and ")), keyboard.pack.megabytes) : ""
                    size: Math.round(keyboard.letter * 0.2)
                    color: Theme.soft
                }
                Row {
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 12
                    Pill { text: Words.say("Download"); bright: true; implicitHeight: Math.round(keyboard.row * 0.8); onClicked: keyboard.voice.download() }
                    Pill { text: Words.say("Not now"); implicitHeight: Math.round(keyboard.row * 0.8); onClicked: keyboard.voice.give_up() }
                }
            }
        }

        // a letter's relatives, above it
        Item {
            id: others
            property var letters: []
            property int at: -1
            property real cell: keyboard.letter * 0.92
            visible: letters.length > 0
            width: letters.length * cell + 10
            height: keyboard.row + 6
            function show(key) {
                const p = key.mapToItem(body, 0, 0)
                letters = key.more.map(c => keyboard.keys.shift > 0 ? c.toUpperCase() : c)
                at = -1
                x = Math.max(6, Math.min(body.width - width - 6, p.x + key.width / 2 - cell / 2 - 5))
                y = p.y - height + 2
            }
            function hide() { letters = []; at = -1 }
            function point(p) {
                const i = Math.floor((p.x - 5) / cell)
                at = p.y >= -8 && p.y < height && i >= 0 && i < letters.length ? i : -1
            }
            function choose() { if (at >= 0) { keyboard.keys.press("char", letters[at]); hide() } }
            Rectangle { anchors.fill: parent; radius: 15; color: "#fa3a4047"; border { width: 1; color: "#40ffffff" } }
            Row {
                x: 5; y: 3
                Repeater {
                    model: others.letters
                    Face {
                        required property string modelData
                        required property int index
                        width: others.cell; height: others.height - 6
                        color: others.at === index ? Theme.mouse : "transparent"
                        text: modelData
                        on: others.at === index
                    }
                }
            }
            MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                onPositionChanged: mouse => others.point(Qt.point(mouse.x, mouse.y))
                onExited: others.at = -1
                onPressed: mouse => others.point(Qt.point(mouse.x, mouse.y))
                onReleased: others.choose()
            }
        }
    }
}
