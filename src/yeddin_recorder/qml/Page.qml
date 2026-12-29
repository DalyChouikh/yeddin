import QtQuick
import "../../yeddin/ui/qml"

// One page: it rises a little as it comes, and the last one fades.
Item {
    id: page
    property bool open: false
    property real shown: open ? 1 : 0
    Behavior on shown { NumberAnimation { duration: page.open ? 420 : 200; easing.type: Easing.OutCubic } }
    anchors.fill: parent
    visible: shown > 0.004
    enabled: open
    opacity: shown
    transform: Translate { y: (1 - page.shown) * 18 }
    LayoutMirroring.enabled: Words.rightToLeft
    LayoutMirroring.childrenInherit: true
}
