import QtQuick

// One gesture: the hand making it, how, and what it does. Lights up while the user makes it.
Item {
    id: row
    required property var hint
    property bool lit: false
    property color accent: Theme.mouse
    property bool acting: hover.hovered || lit
    objectName: "hint"
    implicitHeight: 36

    HoverHandler { id: hover }
    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: row.lit ? Qt.alpha(row.accent, 0.26) : hover.hovered ? "#14ffffff" : "transparent"
        Behavior on color { ColorAnimation { duration: 180 } }
    }
    ActingHand {
        id: hand
        anchors { left: parent.left; leftMargin: 11; verticalCenter: parent.verticalCenter }
        width: 38; height: 26       // it stays inside its row, also while it moves
        pose: row.hint.pose
        motion: row.hint.motion
        acting: row.acting
        color: row.lit ? row.accent : Theme.ink
    }
    Label {
        anchors { left: hand.right; leftMargin: 12; right: action.left; rightMargin: 10; verticalCenter: parent.verticalCenter }
        text: Words.say(row.hint.gesture)
    }
    Label {
        id: action
        anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
        text: Words.say(row.hint.action)
        color: row.lit ? Theme.ink : Theme.soft
    }
}
