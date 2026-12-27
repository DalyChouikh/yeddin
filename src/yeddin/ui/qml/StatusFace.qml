import QtQuick

// The hand being made, the mode, and what was just done. The content of the status capsule, in the window and on the
// desktop.
Item {
    id: face
    required property var status
    readonly property color accent: Theme.accent(status.mode, status.hold)
    implicitWidth: 14 + badge.width + 11 + words.width + 22
    implicitHeight: 56

    Item {
        id: badge
        anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
        width: 40; height: 40
        Rectangle {
            anchors { fill: parent; margins: face.status.hold > 0 ? 5 : 0 }
            radius: width / 2
            color: Qt.alpha(face.accent, 0.22)
            Behavior on color { ColorAnimation { duration: 260 } }
            Behavior on anchors.margins { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
        }
        Ring { anchors.fill: parent; value: face.status.hold }
        Hand {
            anchors.centerIn: parent
            width: 34; height: 34
            palm: 12.5
            pose: face.status.pose
            color: face.accent
            opacity: face.status.hand || face.status.mode === "disabled" ? 1 : 0.4
            Behavior on opacity { NumberAnimation { duration: 260 } }
            Behavior on color { ColorAnimation { duration: 260 } }
        }
    }
    Item {
        id: words
        anchors { left: badge.right; leftMargin: 11; verticalCenter: parent.verticalCenter }
        width: Math.max(title.implicitWidth, face.status.detail ? detail.implicitWidth : 0)
        height: 40
        Label {
            id: title
            anchors.left: parent.left
            text: Words.say(face.status.title)
            size: 15
            weight: Font.DemiBold
            y: face.status.detail ? 2 : (parent.height - height) / 2
            Behavior on y { SpringAnimation { spring: 4; damping: 0.4 } }
        }
        Label {
            id: detail
            property string last
            anchors.left: parent.left
            text: Words.say(face.status.detail) || last
            y: 21
            size: 13
            color: Theme.soft
            opacity: face.status.detail ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 160 } }
            onOpacityChanged: if (opacity === 1) last = text
        }
    }
}
