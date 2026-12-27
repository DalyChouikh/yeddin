import QtQuick

// The status on the desktop: a capsule in the corner that opens into the mode's gestures when the mode changes. The
// window never takes a click or the focus; Python places it (see overlay.py).
Window {
    id: island
    required property var status
    property bool wanted: false          // the camera runs, and the settings want it
    readonly property color accent: Theme.accent(status.mode, status.hold)
    property color edge: accent          // for the edges of the screens
    property real edgeOpacity: status.mode === "disabled" ? 0 : status.mode === "sleeping" && status.hold === 0 ? 0.45 : 1
    Behavior on edge { ColorAnimation { duration: 280 } }
    Behavior on edgeOpacity { NumberAnimation { duration: 280 } }

    width: Words.line + 56
    height: 490
    color: "transparent"
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint
    visible: body.opacity > 0

    Item {
        id: body
        readonly property bool open: island.status.expanded && island.status.hints.length > 0
        anchors { right: parent.right; bottom: parent.bottom; margins: 16 }
        width: open ? Words.line + 16 : face.implicitWidth
        height: face.height + (open ? list.height + 10 : 0)
        opacity: island.wanted ? 1 : 0
        scale: island.wanted ? 1 : 0.9
        transformOrigin: Item.BottomRight
        Behavior on opacity { NumberAnimation { duration: 220 } }
        Behavior on scale { SpringAnimation { spring: 4; damping: 0.4; epsilon: 0.001 } }
        Behavior on width { SpringAnimation { spring: 3.6; damping: 0.36 } }
        Behavior on height { SpringAnimation { spring: 3.6; damping: 0.36 } }

        Rectangle {
            anchors.fill: parent
            radius: 28
            gradient: Gradient {
                GradientStop { position: 0; color: "#f0262a2f" }
                GradientStop { position: 1; color: "#f0171a1d" }
            }
        }
        Rim { anchors.fill: parent; radius: 28 }

        Column {
            id: list
            LayoutMirroring.enabled: Words.rightToLeft
            LayoutMirroring.childrenInherit: true
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 8 }
            opacity: body.open ? 1 : 0
            visible: opacity > 0
            spacing: 4      // as in GuideSheet.qml
            Behavior on opacity { NumberAnimation { duration: 200 } }
            Repeater {
                model: island.status.hints
                HintRow {
                    required property var modelData
                    required property int index
                    width: Words.line
                    hint: modelData
                    accent: island.accent
                    lit: island.status.hand && (island.status.zooming ? hint.motion === "apart" : hint.motion !== "apart" && island.status.pose === hint.pose)
                    opacity: body.open ? 1 : 0
                    Behavior on opacity { SequentialAnimation { PauseAnimation { duration: body.open ? 60 + index * 35 : 0 } NumberAnimation { duration: 180 } } }
                }
            }
        }
        StatusFace { id: face; LayoutMirroring.enabled: Words.rightToLeft; LayoutMirroring.childrenInherit: true; anchors { left: parent.left; bottom: parent.bottom } status: island.status }
    }
}
