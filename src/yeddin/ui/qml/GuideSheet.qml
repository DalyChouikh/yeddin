import QtQuick

Sheet {
    id: sheet
    required property var app
    required property var status
    property string mode: "mouse"
    readonly property var rows: { app.options; return app.hintsFor(mode) }
    sheetWidth: Math.max(384, Words.line + 20)
    // Nine rows of 36, 4 apart, stay clear of the status at the top of a window of the usual size.
    sheetHeight: 74 + rows.length * (36 + list.spacing) - list.spacing + 62
    Behavior on sheetHeight { SpringAnimation { spring: 4; damping: 0.42 } }
    onOpenChanged: if (open) mode = status.mode === "swipe" ? "swipe" : "mouse"
    Connections {
        target: sheet.status
        function onModeChanged() { if (sheet.status.mode === "mouse" || sheet.status.mode === "swipe") sheet.mode = sheet.status.mode }
    }

    Choice {
        id: tabs
        anchors { top: parent.top; topMargin: 18; left: parent.left; leftMargin: 18; right: parent.right; rightMargin: 18 }
        name: Words.say("Mode")
        labels: [Words.say("Mouse"), Words.say("Swipe")]
        current: sheet.mode === "swipe" ? 1 : 0
        onChosen: index => sheet.mode = index ? "swipe" : "mouse"
    }
    Pill {
        id: practise
        anchors { bottom: parent.bottom; bottomMargin: 14; horizontalCenter: parent.horizontalCenter }
        width: tabs.width
        text: Words.say("Practice")
        onClicked: { sheet.closed(); sheet.app.practise() }
    }
    Flickable {
        anchors { top: tabs.bottom; topMargin: 14; left: parent.left; right: parent.right; bottom: practise.top; leftMargin: 10; rightMargin: 10; bottomMargin: 8 }
        contentHeight: list.height
        interactive: contentHeight > height
        clip: true
        Column {
            id: list
            width: parent.width
            spacing: 4      // a row lights up as a whole: never two that touch
            Repeater {
                model: sheet.rows
                HintRow {
                    required property var modelData
                    width: list.width
                    hint: modelData
                    accent: sheet.mode === "swipe" ? Theme.swipe : Theme.mouse
                    lit: sheet.open && sheet.status.mode === sheet.mode && sheet.status.hand && (sheet.status.zooming ? hint.motion === "apart" : hint.motion !== "apart" && (sheet.status.pose === hint.pose || (hint.pose === "thumbs_up" && sheet.status.pose === "thumbs_down")))
                }
            }
        }
    }
}
