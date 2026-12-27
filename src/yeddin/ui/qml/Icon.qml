import QtQuick
import QtQuick.Shapes

// Line icons on a 24-pixel grid.
Item {
    id: icon
    property string name
    property color color: Theme.ink
    property real size: 22
    property real weight: 1.9
    readonly property bool solid: name === "play" || name === "stop"
    implicitWidth: size
    implicitHeight: size

    readonly property var paths: ({
        play: "M9 6.6 L17.6 12 L9 17.4 Z",
        stop: "M8.2 8.2 H15.8 V15.8 H8.2 Z",
        settings: "M4 8 H11.6 M17.4 8 H20 M11.6 8 a2.9 2.9 0 1 0 5.8 0 a2.9 2.9 0 1 0 -5.8 0 M4 16 H6.6 M12.4 16 H20 M6.6 16 a2.9 2.9 0 1 0 5.8 0 a2.9 2.9 0 1 0 -5.8 0",
        close: "M7 7 L17 17 M17 7 L7 17",
        minus: "M7 12 H17",
        plus: "M7 12 H17 M12 7 V17",
        pause: "M9 7.4 V16.6 M15 7.4 V16.6",
        check: "M6.4 12.6 L10.4 16.6 L17.6 8.4",
        back: "M9.2 6.4 H19 A1.6 1.6 0 0 1 20.6 8 V16 A1.6 1.6 0 0 1 19 17.6 H9.2 L3.6 12 Z M11.6 9.6 L16.4 14.4 M16.4 9.6 L11.6 14.4",
        enter: "M19 6.6 V11 A2.4 2.4 0 0 1 16.6 13.4 H5.6 M9.4 9.6 L5.6 13.4 L9.4 17.2",
        shift: "M12 5 L19 12 H15.4 V18 H8.6 V12 H5 Z",
        locked: "M12 3.6 L19 10.6 H15.4 V15 H8.6 V10.6 H5 Z M8.6 19 H15.4",
        left: "M14 7 L9 12 L14 17",
        right: "M10 7 L15 12 L10 17",
        globe: "M4 12 a8 8 0 1 0 16 0 a8 8 0 1 0 -16 0 M4 12 H20 M12 4 C8.4 8 8.4 16 12 20 C15.6 16 15.6 8 12 4",
        voice: "M12 3.6 A2.9 2.9 0 0 1 14.9 6.5 V11.5 A2.9 2.9 0 0 1 9.1 11.5 V6.5 A2.9 2.9 0 0 1 12 3.6 Z M5.8 11.2 A6.2 6.2 0 0 0 18.2 11.2 M12 17.4 V20.6",
        sound: "M4.4 10 H7.4 L11.4 6.8 V17.2 L7.4 14 H4.4 Z M14.8 9.4 A4 4 0 0 1 14.8 14.6 M17.4 7 A7.4 7.4 0 0 1 17.4 17",
        muted: "M4.4 10 H7.4 L11.4 6.8 V17.2 L7.4 14 H4.4 Z M15.2 9.8 L19.6 14.2 M19.6 9.8 L15.2 14.2"
    })

    Shape {
        width: 24; height: 24
        scale: icon.size / 24
        transformOrigin: Item.TopLeft
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: icon.color
            strokeWidth: icon.solid ? 2.6 : icon.weight * 24 / icon.size
            fillColor: icon.solid ? icon.color : "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: icon.paths[icon.name] ?? "" }
        }
    }
}
