import QtQuick

// The practice: what to do, and below it the things on which it works. It leaves the side of the window free on which
// the user sees the hand that Yeddin follows.
Item {
    id: practice
    required property Item stage
    required property var app
    property var p: null                 // PracticeModel; the last one stays while the card leaves
    readonly property bool open: app.practice !== null && app.phase === "live"
    readonly property bool wide: width > 820
    property real shown: open ? 1 : 0
    Behavior on shown { SpringAnimation { spring: 2.8; damping: 0.36; epsilon: 0.001 } }
    visible: shown > 0.004
    LayoutMirroring.enabled: Words.rightToLeft
    LayoutMirroring.childrenInherit: true
    Component.onCompleted: p = app.practice
    Connections { target: practice.app; function onPracticeChanged() { if (practice.app.practice) practice.p = practice.app.practice } }

    Glass {
        id: card
        readonly property real pad: 20
        readonly property real room: practice.height - 112 - 22
        readonly property real sceneHeight: Math.min((width - 2 * pad) / 1.6, room - header.height - footer.height)
        stage: practice.stage
        width: Math.min(practice.wide ? practice.width * 0.48 : 500, 620)
        height: header.height + sceneHeight + footer.height
        readonly property real edge: Math.max(28, practice.width * 0.03)
        x: !practice.wide ? (practice.width - width) / 2 : practice.app.options.leftHand ? practice.width - width - edge : edge
        Behavior on x { enabled: practice.shown === 1; SpringAnimation { spring: 2.6; damping: 0.36 } }
        y: Math.max(112, (practice.height - height) / 2) + (1 - practice.shown) * 60
        opacity: Math.min(1, practice.shown * 1.6)
        scale: 0.94 + 0.06 * practice.shown
        radius: 30
        bezel: 20
        depth: 34
        tint: "#94121519"

        Item {
            id: header
            width: parent.width
            height: 112
            Item {
                id: badge
                anchors { left: parent.left; leftMargin: card.pad; verticalCenter: parent.verticalCenter }
                width: 60; height: 60
                readonly property bool good: practice.p !== null && practice.p.cheering
                readonly property bool holding: practice.p !== null && practice.p.held > 0
                Ring { anchors.fill: parent; value: practice.p ? practice.p.held : 0 }
                Rectangle { anchors.fill: parent; radius: width / 2; color: Qt.alpha(Theme.mouse, badge.good ? 1 : 0); Behavior on color { ColorAnimation { duration: 180 } } }
                ActingHand {
                    anchors.fill: parent
                    pose: practice.p ? practice.p.pose : "open_palm"
                    motion: practice.p ? practice.p.motion : ""
                    acting: practice.open && !badge.good && !badge.holding
                    scale: badge.holding ? 0.8 : 1     // room for the ring
                    opacity: badge.good ? 0 : 1
                    Behavior on opacity { NumberAnimation { duration: 140 } }
                }
                Icon {
                    anchors.centerIn: parent
                    name: "check"; size: 34; weight: 2.6; color: Theme.onAccent
                    scale: badge.good ? 1 : 0.2
                    opacity: badge.good ? 1 : 0
                    Behavior on scale { SpringAnimation { spring: 5; damping: 0.24; epsilon: 0.002 } }
                    Behavior on opacity { NumberAnimation { duration: 120 } }
                }
            }
            Column {
                anchors { left: badge.right; leftMargin: 16; right: close.left; rightMargin: 10; verticalCenter: parent.verticalCenter }
                spacing: 3
                Label {
                    id: words
                    property string next: practice.p ? Words.say(practice.p.words) : ""
                    onNextChanged: turn.restart()
                    Component.onCompleted: text = next
                    width: parent.width
                    size: 19
                    weight: Font.DemiBold
                    wrapMode: Text.WordWrap
                    maximumLineCount: 2
                    SequentialAnimation {
                        id: turn
                        NumberAnimation { target: words; property: "opacity"; to: 0; duration: 130 }
                        ScriptAction { script: words.text = words.next }
                        NumberAnimation { target: words; property: "opacity"; to: 1; duration: 260 }
                    }
                }
                Label {
                    readonly property string tip: practice.p ? Words.say(practice.p.tip) : ""
                    visible: tip !== ""
                    width: parent.width
                    text: tip
                    size: 14
                    color: Theme.soft
                    wrapMode: Text.WordWrap
                    maximumLineCount: 2
                }
            }
            RoundButton { id: close; anchors { right: parent.right; rightMargin: 14; top: parent.top; topMargin: 14 } width: 32; height: 32; icon: "close"; name: Words.say("End the practice"); onClicked: practice.app.endPractice() }
        }

        PracticeScene {
            anchors { top: header.bottom; horizontalCenter: parent.horizontalCenter }
            height: card.sceneHeight
            width: card.width - 2 * card.pad
            p: practice.p
            mode: practice.app.status.mode
        }

        Item {
            id: footer
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: card.pad + 2; rightMargin: card.pad - 4 }
            height: 62
            Row {
                anchors { left: parent.left; verticalCenter: parent.verticalCenter }
                spacing: 7
                visible: !otherHand.visible
                Repeater {
                    model: practice.p ? practice.p.count : 0
                    Rectangle {
                        required property int index
                        readonly property bool here: practice.p !== null && index === practice.p.index
                        width: here ? 20 : 7; height: 7; radius: 3.5
                        color: practice.p !== null && index <= practice.p.index ? Theme.ink : Theme.fillHover
                        Behavior on width { SpringAnimation { spring: 5; damping: 0.4 } }
                        Behavior on color { ColorAnimation { duration: 240 } }
                    }
                }
            }
            Pill {
                id: otherHand
                anchors { left: parent.left; verticalCenter: parent.verticalCenter }
                visible: practice.p !== null && practice.p.otherHand !== ""
                text: Words.say(practice.p && practice.p.otherHand === "Left" ? "Use my left hand" : "Use my right hand")
                bright: true
                onClicked: practice.app.setOption("leftHand", practice.p.otherHand === "Left")
            }
            Pill {
                anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                text: Words.say(practice.p && practice.p.index === practice.p.count - 1 ? "Done" : "Skip")
                onClicked: practice.p.skip()
            }
        }
    }
    Shortcut { sequence: "Escape"; enabled: practice.open; onActivated: practice.app.endPractice() }
}
