import QtQuick

Sheet {
    id: sheet
    objectName: "settings"
    required property var app
    property bool aiming: reach.active       // shows the active region on the camera
    property real reachShown: reach.shown
    readonly property var o: app.options
    readonly property Item pointedAt: {      // the row to explain
        if (open && grown > 0.9 && !list.moving)
            for (const row of rows.children)
                if (row.pointedAt && row.tip && !aiming) return row
        return null
    }
    sheetHeight: 500 + (o.canStay ? 43 : 0) + (o.canUpdate ? 43 : 0)

    Flickable {
        id: list
        anchors { fill: parent; leftMargin: 22; rightMargin: 22; topMargin: 14; bottomMargin: 12 }
        contentHeight: rows.height
        boundsBehavior: Flickable.DragOverBounds
        interactive: contentHeight > height

        Column {
            id: rows
            width: parent.width

            SettingRow {
                name: "Camera"
                tip: "The camera that sees your hand. If the wrong one opens, try the next."
                Row {
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 10
                    RoundButton { width: 30; height: 30; icon: "minus"; name: "Previous camera"; enabled: sheet.o.camera > 0; opacity: enabled ? 1 : 0.4; onClicked: sheet.app.setOption("camera", sheet.o.camera - 1) }
                    Label { width: 14; height: 30; text: sheet.o.camera + 1; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; font.features: ({ "tnum": 1 }) }
                    RoundButton { width: 30; height: 30; icon: "plus"; name: "Next camera"; enabled: sheet.o.camera < 9; opacity: enabled ? 1 : 0.4; onClicked: sheet.app.setOption("camera", sheet.o.camera + 1) }
                }
            }
            SettingRow {
                name: "Hand"
                tip: "The hand that Yeddin follows."
                Choice {
                    anchors.verticalCenter: parent.verticalCenter
                    name: "Hand"
                    labels: ["Left", "Right"]
                    current: sheet.o.leftHand ? 0 : 1
                    onChosen: index => sheet.app.setOption("leftHand", index === 0)
                }
            }
            SettingRow {
                name: "Zoom"
                tip: "Brings the picture closer, for a hand far from the camera."
                note: zoom.shown.toFixed(1) + "×"
                Slide {
                    id: zoom
                    anchors.verticalCenter: parent.verticalCenter
                    name: "Zoom, for a hand far from the camera"
                    from: 1; to: 4; step: 0.5
                    value: sheet.o.zoom
                    onCommitted: value => sheet.app.setOption("zoom", value)
                }
            }
            SettingRow {
                name: "Reach"
                tip: "How far your hand moves to cross the screen."
                Slide {
                    id: reach
                    anchors.verticalCenter: parent.verticalCenter
                    name: "Reach: how far the hand moves to cross the screen"
                    from: 0.6; to: 1.8
                    value: sheet.o.reach
                    onCommitted: value => sheet.app.setOption("reach", value)
                }
            }
            SettingRow {
                name: "Scroll speed"
                tip: "How far a page moves with your hand."
                Slide {
                    anchors.verticalCenter: parent.verticalCenter
                    name: "Scroll speed"
                    from: 0.25; to: 2.5
                    value: sheet.o.scroll
                    onCommitted: value => sheet.app.setOption("scroll", value)
                }
            }
            SettingRow {
                name: "Swipe mode"
                tip: "Videos: flick for the next video or track, pinch to pause. Slides: every flick turns a slide."
                Choice {
                    anchors.verticalCenter: parent.verticalCenter
                    name: "Swipe mode"
                    labels: ["Videos", "Slides"]
                    current: sheet.o.slides ? 1 : 0
                    onChosen: index => sheet.app.setOption("slides", index === 1)
                }
            }
            SettingRow {
                name: "Natural scrolling"
                tip: "The page follows your hand, as on a phone."
                Toggle { anchors.verticalCenter: parent.verticalCenter; name: "Natural scrolling"; checked: sheet.o.natural; onToggled: on => sheet.app.setOption("natural", on) }
            }
            SettingRow {
                name: "Mirror the camera"
                tip: "Shows you as in a mirror. Turn it off if your camera does that already."
                Toggle { anchors.verticalCenter: parent.verticalCenter; name: "Mirror the camera"; checked: sheet.o.mirror; onToggled: on => sheet.app.setOption("mirror", on) }
            }
            SettingRow {
                name: "Show status on the desktop"
                tip: "The coloured edge, and the small panel in the corner, while the camera is on."
                Toggle { anchors.verticalCenter: parent.verticalCenter; name: "Show status on the desktop"; checked: sheet.o.overlay; onToggled: on => sheet.app.setOption("overlay", on) }
            }
            SettingRow {
                name: "Keyboard on the screen"
                tip: "Appears when your hand clicks into a text field. Pinch its keys to type."
                Toggle { anchors.verticalCenter: parent.verticalCenter; name: "Keyboard on the screen"; checked: sheet.o.keyboard; onToggled: on => sheet.app.setOption("keyboard", on) }
            }
            SettingRow {
                visible: sheet.o.canStay
                name: "Close button"
                tip: "Hide: Yeddin goes on beside the clock. Quit: the camera turns off too."
                Choice {
                    anchors.verticalCenter: parent.verticalCenter
                    name: "What the window's close button does"
                    labels: ["Hide", "Quit"]
                    current: sheet.o.stays ? 0 : 1
                    onChosen: index => sheet.app.setOption("stays", index === 0)
                }
            }
            SettingRow {
                visible: sheet.o.canUpdate
                name: "Check for updates"
                tip: "Once a day, Yeddin asks GitHub for the number of the newest version. Nothing about you is sent."
                Toggle { anchors.verticalCenter: parent.verticalCenter; name: "Check for updates"; checked: sheet.o.updates; onToggled: on => sheet.app.setOption("updates", on) }
            }
            Item {
                width: parent.width; height: 40
                Label {
                    id: feedback
                    anchors { left: parent.left; bottom: parent.bottom; bottomMargin: 8 }
                    size: 12
                    color: talk.hovered ? Theme.ink : Theme.soft
                    text: "Send feedback"
                    Press { id: talk; anchors { topMargin: -8; bottomMargin: -8 } give: 1; name: "Send feedback, in the browser"; role: Accessible.Link; onClicked: sheet.app.sendFeedback() }
                }
                Row {
                    anchors { right: parent.right; bottom: parent.bottom; bottomMargin: 8 }
                    spacing: 12
                    Label {
                        size: 12; color: Theme.faint; font.features: ({ "tnum": 1 })
                        text: (sheet.app.phase === "live" ? sheet.app.fps.toFixed(0) + " fps, " + sheet.app.latency.toFixed(0) + " ms   " : "") + "Yeddin " + sheet.app.version
                    }
                    Label {
                        visible: sheet.o.newer !== ""
                        size: 12; weight: Font.DemiBold; font.features: ({ "tnum": 1 })
                        color: open.hovered ? Theme.ink : Theme.mouse
                        text: "Get " + sheet.o.newer
                        Press { id: open; anchors { topMargin: -8; bottomMargin: -8 } give: 1; name: "Get Yeddin " + sheet.o.newer + ", in the browser"; role: Accessible.Link; onClicked: sheet.app.openDownloads() }
                    }
                }
            }
        }
    }
}
