import QtQuick

// A panel that grows out of the button that opened it, and goes back into it.
Item {
    id: sheet
    required property Item stage
    property Item origin                 // the button
    property Item dock                   // the bar it is in
    property bool open: false
    property real sheetWidth: 344
    property real sheetHeight: 400
    property string title
    default property alias content: body.data
    signal closed()

    property real grown: open ? 1 : 0
    Behavior on grown {
        SpringAnimation { spring: sheet.open ? 3.4 : 5; damping: sheet.open ? 0.34 : 0.5; epsilon: 0.0005; mass: 0.9 }
    }
    visible: grown > 0.004
    anchors.fill: parent
    LayoutMirroring.enabled: Words.rightToLeft
    LayoutMirroring.childrenInherit: true
    property real turned: Words.rightToLeft ? 1 : 0      // on the other side of the window
    Behavior on turned { SpringAnimation { spring: 3; damping: 0.4; epsilon: 0.001 } }

    readonly property rect from: {
        if (!origin) return Qt.rect(width / 2, height, 44, 44)
        origin.width; stage.width; stage.height; open; turned
        const p = origin.mapToItem(sheet, 0, 0)
        return Qt.rect(p.x, p.y, origin.width, origin.height)
    }
    readonly property real toW: Math.min(sheetWidth, width - 32)
    // Above the dock, and beside it if it is too tall for that.
    readonly property bool wide: width > 820
    readonly property real past: dock ? dock.x + dock.width + 16 : width
    readonly property bool beside: wide && sheetHeight > height - 112 - 52 && past + toW + 20 <= width
    readonly property real toH: Math.min(sheetHeight, height - (beside ? 26 + 52 : wide ? 112 + 52 : 132))
    readonly property real toX: wide ? Math.max(beside ? past : 0, Math.min(width - toW - 28, width / 2 + 40)) : (width - toW) / 2
    readonly property real toY: height - (beside ? 26 : wide ? 112 : 108) - toH
    function between(a, b, k) { return a + (b - a) * k }

    MouseArea { anchors.fill: parent; enabled: sheet.open; onClicked: sheet.closed() }

    Glass {
        id: slab
        stage: sheet.stage
        readonly property real k: sheet.grown
        x: sheet.between(sheet.from.x, sheet.between(sheet.toX, sheet.width - sheet.toX - sheet.toW, sheet.turned), k)
        y: sheet.between(sheet.from.y, sheet.toY, Math.min(1.04, k * 1.0))
        width: Math.max(24, sheet.between(sheet.from.width, sheet.toW, k))
        height: Math.max(24, sheet.between(sheet.from.height, sheet.toH, k))
        radius: Math.min(height / 2, sheet.between(22, 30, k))
        bezel: 20
        depth: 34
        tint: "#85161a1e"
        opacity: Math.min(1, k * 4)

        MouseArea { anchors.fill: parent }   // a click on the panel isn't a click beside it
        Item {
            id: body
            anchors.fill: parent
            clip: true
            opacity: Math.max(0, Math.min(1, (slab.k - 0.55) * 2.6))
            enabled: sheet.open
        }
    }
    Shortcut { sequence: "Escape"; enabled: sheet.open; onActivated: sheet.closed() }
}
