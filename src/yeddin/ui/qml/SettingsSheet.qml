import QtQuick

Sheet {
    id: sheet
    objectName: "settings"
    required property var app
    required property var packs
    property bool aiming: reach.active       // shows the active region on the camera
    property real reachShown: reach.shown
    readonly property var o: app.options
    readonly property Item pointedAt: {      // the row to explain
        if (open && grown > 0.9 && !list.moving)
            for (const row of rows.children)
                if (row.pointedAt && row.tip && !aiming) return row
        return null
    }
    sheetHeight: rows.height + 26

    Flickable {
        id: list
        anchors { fill: parent; leftMargin: 22; rightMargin: 22; topMargin: 14; bottomMargin: 12 }
        contentHeight: rows.height
        boundsBehavior: Flickable.DragOverBounds
        interactive: contentHeight > height

        Rectangle {                          // how much more there is
            visible: list.interactive
            parent: list
            x: Words.rightToLeft ? -12 : list.width + 9; y: list.contentY / list.contentHeight * list.height
            width: 3; height: list.height * list.height / list.contentHeight; radius: 1.5
            color: Theme.faint
        }
        Column {
            id: rows
            width: parent.width

            SettingRow {
                name: Words.say("Language")
                tip: Words.say("The language of the window and the menus. The keyboard has its own key for it.")
                Choice {
                    anchors.verticalCenter: parent.verticalCenter
                    name: Words.say("Language")
                    labels: Words.names
                    current: Words.codes.indexOf(sheet.app.language)
                    onChosen: index => sheet.app.setOption("language", Words.codes[index])
                }
            }
            SettingRow {
                name: Words.say("Camera")
                tip: Words.say("The camera that sees your hand. If the wrong one opens, try the next.")
                Row {
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 10
                    RoundButton { width: 30; height: 30; icon: "minus"; name: Words.say("Previous camera"); enabled: sheet.o.camera > 0; opacity: enabled ? 1 : 0.4; onClicked: sheet.app.setOption("camera", sheet.o.camera - 1) }
                    Label { width: 14; height: 30; text: sheet.o.camera + 1; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; font.features: ({ "tnum": 1 }) }
                    RoundButton { width: 30; height: 30; icon: "plus"; name: Words.say("Next camera"); enabled: sheet.o.camera < 9; opacity: enabled ? 1 : 0.4; onClicked: sheet.app.setOption("camera", sheet.o.camera + 1) }
                }
            }
            SettingRow {
                name: Words.say("Hand")
                tip: Words.say("The hand that Yeddin follows.")
                Choice {
                    anchors.verticalCenter: parent.verticalCenter
                    name: Words.say("Hand")
                    labels: [Words.say("Left"), Words.say("Right")]
                    mirrored: false          // left is on the left in every language
                    current: sheet.o.leftHand ? 0 : 1
                    onChosen: index => sheet.app.setOption("leftHand", index === 0)
                }
            }
            SettingRow {
                name: Words.say("Automatic zoom")
                tip: Words.say("Comes closer by itself when you are far from the camera.")
                Toggle { anchors.verticalCenter: parent.verticalCenter; name: Words.say("Automatic zoom"); checked: sheet.o.autoZoom; onToggled: on => sheet.app.setOption("autoZoom", on) }
            }
            SettingRow {
                visible: !sheet.o.autoZoom
                name: Words.say("Zoom")
                tip: Words.say("Brings the picture closer, for a hand far from the camera.")
                note: zoom.shown.toFixed(1).replace(".", Words.language === "fr" ? "," : ".") + "×"
                Slide {
                    id: zoom
                    anchors.verticalCenter: parent.verticalCenter
                    name: Words.say("Zoom, for a hand far from the camera")
                    from: 1; to: 4; step: 0.5
                    value: sheet.o.zoom
                    onCommitted: value => sheet.app.setOption("zoom", value)
                }
            }
            SettingRow {
                name: Words.say("Reach")
                tip: Words.say("How far your hand moves to cross the screen.")
                Slide {
                    id: reach
                    anchors.verticalCenter: parent.verticalCenter
                    name: Words.say("Reach: how far the hand moves to cross the screen")
                    from: 0.6; to: 1.8
                    value: sheet.o.reach
                    onCommitted: value => sheet.app.setOption("reach", value)
                }
            }
            SettingRow {
                name: Words.say("Scroll speed")
                tip: Words.say("How far a page moves with your hand.")
                Slide {
                    anchors.verticalCenter: parent.verticalCenter
                    name: Words.say("Scroll speed")
                    from: 0.25; to: 2.5
                    value: sheet.o.scroll
                    onCommitted: value => sheet.app.setOption("scroll", value)
                }
            }
            SettingRow {
                name: Words.say("Swipe mode")
                tip: Words.say("Flick for the next video, track or slide. Auto: slides during a presentation.")
                Choice {
                    anchors.verticalCenter: parent.verticalCenter
                    name: Words.say("Swipe mode")
                    readonly property var all: ["auto", "videos", "slides"]
                    labels: [Words.say("Auto"), Words.say("Videos"), Words.say("Slides")]
                    current: all.indexOf(sheet.o.swipesFor)
                    onChosen: index => sheet.app.setOption("swipesFor", all[index])
                }
            }
            SettingRow {
                name: Words.say("Spotlight")
                tip: Words.say("During a presentation, darkens the screen except where you point in mouse mode.")
                Toggle { anchors.verticalCenter: parent.verticalCenter; name: Words.say("Spotlight"); checked: sheet.o.spotlight; onToggled: on => sheet.app.setOption("spotlight", on) }
            }
            SettingRow {
                name: Words.say("Natural scrolling")
                tip: Words.say("The page follows your hand, as on a phone.")
                Toggle { anchors.verticalCenter: parent.verticalCenter; name: Words.say("Natural scrolling"); checked: sheet.o.natural; onToggled: on => sheet.app.setOption("natural", on) }
            }
            SettingRow {
                name: Words.say("Mirror the camera")
                tip: Words.say("Shows you as in a mirror. Turn it off if your camera does that already.")
                Toggle { anchors.verticalCenter: parent.verticalCenter; name: Words.say("Mirror the camera"); checked: sheet.o.mirror; onToggled: on => sheet.app.setOption("mirror", on) }
            }
            SettingRow {
                name: Words.say("Show status on the desktop")
                tip: Words.say("The coloured edge, and the small panel in the corner, while the camera is on.")
                Toggle { anchors.verticalCenter: parent.verticalCenter; name: Words.say("Show status on the desktop"); checked: sheet.o.overlay; onToggled: on => sheet.app.setOption("overlay", on) }
            }
            SettingRow {
                name: Words.say("Light in the dark")
                tip: Words.say("When the camera sees too little, the edge of the screen turns white and lights your hand.")
                Toggle { anchors.verticalCenter: parent.verticalCenter; name: Words.say("Light in the dark"); checked: sheet.o.lamp; onToggled: on => sheet.app.setOption("lamp", on) }
            }
            SettingRow {
                name: Words.say("Keyboard on the screen")
                tip: Words.say("Appears when your hand clicks into a text field. Pinch its keys to type.")
                Toggle { anchors.verticalCenter: parent.verticalCenter; name: Words.say("Keyboard on the screen"); checked: sheet.o.keyboard; onToggled: on => sheet.app.setOption("keyboard", on) }
            }
            Repeater {
                model: sheet.packs.all
                SettingRow {
                    id: voice
                    required property var modelData
                    readonly property bool loading: modelData.state === "loading"
                    readonly property bool there: modelData.state === "there"
                    name: Words.say("Voice: %1", Words.say(modelData.name))
                    note: modelData.waiting ? Words.say("Waiting")  // the ring says how far it is
                        : loading ? Words.say("%1 %", Math.floor(100 * modelData.progress)) : ""
                    tip: modelData.waiting ? Words.say("No connection. It goes on by itself when it is back.")
                        : loading ? Words.say("It goes on while this window is closed.")
                        : there ? Words.say("Pinch the microphone on the keyboard, and speak. It takes %1 MB on the disk.", modelData.megabytes)
                        : modelData.problem ? Words.say(modelData.problem)
                        : Words.say("For typing by voice. A download of %1 MB, once. Your voice never leaves this computer.", modelData.megabytes)
                    Item {
                        anchors.verticalCenter: parent.verticalCenter
                        width: voice.loading ? halt.width : pill.width
                        height: 30
                        RoundButton {
                            id: halt
                            visible: voice.loading
                            width: 30; height: 30
                            icon: "stop"
                            name: Words.say("Stop the download")
                            onClicked: voice.modelData.stop()
                            Ring { anchors.fill: parent; thickness: 2.5; color: voice.modelData.waiting ? Theme.soft : Theme.mouse; value: Math.max(0.02, voice.modelData.progress) }
                        }
                        Pill {
                            id: pill
                            property bool sure: false        // asked once more, as a hand slips easily
                            visible: !voice.loading
                            implicitHeight: 30
                            text: Words.say(!voice.there ? (voice.modelData.problem ? "Try again" : "Download") : sure ? "Remove it?" : "Remove")
                            bright: sure
                            onClicked: {
                                if (!voice.there) voice.modelData.download()
                                else if (sure) { sure = false; voice.modelData.remove() }
                                else { sure = true; unsure.restart() }
                            }
                            Timer { id: unsure; interval: 4000; onTriggered: pill.sure = false }
                        }
                    }
                }
            }
            SettingRow {
                visible: sheet.o.canStay
                name: Words.say("Close button")
                tip: Words.say("Hide: Yeddin goes on beside the clock. Quit: the camera turns off too.")
                Choice {
                    anchors.verticalCenter: parent.verticalCenter
                    name: Words.say("What the window's close button does")
                    labels: [Words.say("Hide"), Words.say("Quit")]
                    current: sheet.o.stays ? 0 : 1
                    onChosen: index => sheet.app.setOption("stays", index === 0)
                }
            }
            SettingRow {
                visible: sheet.o.canUpdate
                name: Words.say("Check for updates")
                tip: Words.say("Once a day, Yeddin asks GitHub for the number of the newest version. Nothing about you is sent.")
                Toggle { anchors.verticalCenter: parent.verticalCenter; name: Words.say("Check for updates"); checked: sheet.o.updates; onToggled: on => sheet.app.setOption("updates", on) }
            }
            Item {
                width: parent.width; height: 40
                Label {
                    id: feedback
                    anchors { left: parent.left; bottom: parent.bottom; bottomMargin: 8 }
                    size: 12
                    color: talk.hovered ? Theme.ink : Theme.soft
                    text: Words.say("Send feedback")
                    Press { id: talk; anchors { topMargin: -8; bottomMargin: -8 } give: 1; name: Words.say("Send feedback, in the browser"); role: Accessible.Link; onClicked: sheet.app.sendFeedback() }
                }
                Row {
                    anchors { right: parent.right; bottom: parent.bottom; bottomMargin: 8 }
                    spacing: 12
                    Label {
                        size: 12; color: Theme.faint; font.features: ({ "tnum": 1 })
                        text: (sheet.app.phase === "live" ? Words.say("%1 fps, %2 ms", sheet.app.fps.toFixed(0), sheet.app.latency.toFixed(0)) + "   " : "") + "Yeddin " + sheet.app.version
                    }
                    Label {
                        visible: sheet.o.newer !== ""
                        size: 12; weight: Font.DemiBold; font.features: ({ "tnum": 1 })
                        color: download.hovered ? Theme.ink : Theme.mouse
                        text: Words.say("Get %1", sheet.o.newer)
                        Press { id: download; anchors { topMargin: -8; bottomMargin: -8 } give: 1; name: Words.say("Get Yeddin %1, in the browser", sheet.o.newer); role: Accessible.Link; onClicked: sheet.app.openDownloads() }
                    }
                }
            }
        }
    }
}
