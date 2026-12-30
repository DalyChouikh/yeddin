import QtQuick

// Says what a row of a panel is for once the mouse rests on it: beside the panel where there is room, else above the row.
Item {
    id: tooltip
    objectName: "tooltip"
    required property Item stage
    property Item row: null              // the one pointed at
    property Item at: null               // the one it shows
    property string text
    property bool open: false
    anchors.fill: parent

    onRowChanged: {
        if (row === null) { open = false; wait.stop() }
        else if (open) show()
        else wait.restart()
    }
    Timer { id: wait; interval: 450; onTriggered: tooltip.show() }
    Connections {                        // another language, or a download that has ended
        target: tooltip.row
        function onTipChanged() { if (tooltip.open) tooltip.show() }
    }
    function show() {
        if (row === null) return
        const p = row.mapToItem(tooltip, 0, 0), most = width - bubble.width - 12
        const beside = Words.rightToLeft ? p.x + row.width + 22 + 14 : p.x - 22 - bubble.width - 14
        const fits = beside >= 12 && beside <= most
        text = row.tip
        bubble.x = Math.max(12, Math.min(most, fits ? beside : Words.rightToLeft ? p.x + row.width - bubble.width : p.x))
        bubble.y = fits ? p.y + (row.height - bubble.height) / 2 : p.y - bubble.height - 2
        open = true
    }

    Glass {
        id: bubble
        stage: tooltip.stage
        width: 236
        height: words.implicitHeight + 24
        radius: 18
        bezel: 12
        depth: 18
        tint: "#a6121519"
        opacity: tooltip.open ? 1 : 0
        visible: opacity > 0
        scale: tooltip.open ? 1 : 0.96
        Behavior on opacity { NumberAnimation { duration: 160 } }
        Behavior on scale { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
        Label {
            id: words
            anchors { left: parent.left; right: parent.right; leftMargin: 16; rightMargin: 16; verticalCenter: parent.verticalCenter }
            text: tooltip.text
            size: 13
            lineHeight: 1.15
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
        }
    }
}
