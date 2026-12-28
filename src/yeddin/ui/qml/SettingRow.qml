import QtQuick

Item {
    id: row
    property string name
    property string note
    property string tip                  // for the tooltip: what it is for
    readonly property bool pointedAt: hover.hovered || keyed
    readonly property bool keyed: {      // the keyboard is on its control
        let item = Window.window && Window.window.usingKeyboard ? Window.activeFocusItem : null
        while (item && item !== row) item = item.parent
        return item === row
    }
    default property alias control: slot.data
    implicitHeight: 41
    width: parent ? parent.width : 0
    HoverHandler { id: hover }
    Label { id: label; anchors { left: parent.left; verticalCenter: parent.verticalCenter } text: row.name }
    Label {
        objectName: "note"
        anchors { left: label.right; leftMargin: 8; verticalCenter: parent.verticalCenter }
        width: Math.min(implicitWidth, row.width - label.width - slot.width - 16)
        elide: Text.ElideRight
        text: row.note
        color: Theme.soft
        font.features: ({ "tnum": 1 })
    }
    Item { id: slot; anchors { right: parent.right; top: parent.top; bottom: parent.bottom } width: childrenRect.width }
}
