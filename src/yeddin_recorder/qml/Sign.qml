import QtQuick
import QtQuick.Shapes
import "../../yeddin/ui/qml"

// The recorder's own line icons, on the same 24-pixel grid as Yeddin's (Icon.qml).
Item {
    id: sign
    property string name
    property color color: Theme.ink
    property real size: 22
    implicitWidth: size
    implicitHeight: size

    readonly property var paths: ({
        points: "M12 20 L7 13.4 L5 8.6 M12 20 L10.4 11.6 L9.8 4.6 M12 20 L14.4 11.8 L15.4 5 M12 20 L17.4 13.4 L19.6 9.4",
        file: "M7.6 4 H13.6 L18 8.4 V18.4 A1.6 1.6 0 0 1 16.4 20 H7.6 A1.6 1.6 0 0 1 6 18.4 V5.6 A1.6 1.6 0 0 1 7.6 4 Z M13.4 4.2 V8.6 H17.8",
        send: "M20 4.4 L10.6 13.8 M20 4.4 L14 20 L10.6 13.8 L4.2 10.6 Z",
        leave: "M10 5 H7 A1.6 1.6 0 0 0 5.4 6.6 V17.4 A1.6 1.6 0 0 0 7 19 H10 M14.6 8.4 L18.4 12 L14.6 15.6 M18 12 H10",
        clock: "M4 12 a8 8 0 1 0 16 0 a8 8 0 1 0 -16 0 M12 7.4 V12 L15 14",
        sofa: "M5.4 11 V8.4 A2 2 0 0 1 7.4 6.4 H16.6 A2 2 0 0 1 18.6 8.4 V11 M3.6 12.6 A1.8 1.8 0 0 1 7.2 12.6 V14 H16.8 V12.6 A1.8 1.8 0 0 1 20.4 12.6 V17 H3.6 Z M6 17 V19 M18 17 V19"
    })
    readonly property var dots: name === "points" ? [[5, 8.6], [9.8, 4.6], [15.4, 5], [19.6, 9.4], [12, 20]] : []

    Shape {
        width: 24; height: 24
        scale: sign.size / 24
        transformOrigin: Item.TopLeft
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: sign.color
            strokeWidth: 1.7 * 24 / sign.size
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: sign.paths[sign.name] ?? "" }
        }
        Repeater {
            model: sign.dots
            Rectangle {
                required property var modelData
                x: modelData[0] - 1.6; y: modelData[1] - 1.6
                width: 3.2; height: 3.2; radius: 1.6
                color: sign.color
            }
        }
    }
}
