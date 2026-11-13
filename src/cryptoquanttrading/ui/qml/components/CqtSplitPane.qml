import QtQuick
import QtQuick.Layouts

Item {
    id: splitRoot

    required property var theme
    property real splitRatio: 0.42
    property real defaultRatio: 0.42
    property int minLeftWidth: 280
    property int minRightWidth: 320
    property int dividerWidth: 14
    property bool reduceMotion: false

    property alias leftData: leftSlot.data
    property alias rightData: rightSlot.data

    readonly property int availableSpan: Math.max(200, width - dividerWidth)
    readonly property int effectiveMinLeft: Math.min(minLeftWidth, Math.floor(availableSpan * 0.45))
    readonly property int effectiveMinRight: Math.min(minRightWidth, Math.floor(availableSpan * 0.45))
    readonly property int computedLeftWidth: Math.max(
        effectiveMinLeft,
        Math.min(availableSpan - effectiveMinRight, Math.round(availableSpan * splitRatio))
    )

    implicitHeight: Math.max(leftSlot.childrenRect.height, rightSlot.childrenRect.height, 260)

    Item {
        id: leftSlot
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        width: splitRoot.computedLeftWidth
        clip: true
    }

    Item {
        id: dividerArea
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.left: leftSlot.right
        width: splitRoot.dividerWidth

        property bool dragging: dividerMouse.drag.active

        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.topMargin: 8
            anchors.bottomMargin: 8
            width: 1
            color: (dividerMouse.containsMouse || dividerMouse.pressed) ? theme.accent_border : theme.border_soft
            opacity: (dividerMouse.containsMouse || dividerMouse.pressed) ? 0.9 : 0.55
        }

        // Malbit WorkspaceSplitHandle: 4x36 capsule grip
        Rectangle {
            id: capsuleHandle
            anchors.centerIn: parent
            width: 4
            height: 36
            radius: 2
            color: (dividerMouse.containsMouse || dividerMouse.pressed) ? theme.accent : theme.border
            Behavior on color {
                enabled: !splitRoot.reduceMotion
                ColorAnimation { duration: 120; easing.type: Easing.OutCubic }
            }
        }

        MouseArea {
            id: dividerMouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.SplitHCursor
            onDoubleClicked: splitRoot.splitRatio = splitRoot.defaultRatio
            onPositionChanged: function(mouse) {
                if (!pressed)
                    return
                var mapped = mapToItem(splitRoot, mouse.x, mouse.y)
                var nextW = mapped.x - (splitRoot.dividerWidth / 2)
                var maxW = Math.max(splitRoot.effectiveMinLeft, splitRoot.availableSpan - splitRoot.effectiveMinRight)
                var clampedW = Math.max(splitRoot.effectiveMinLeft, Math.min(maxW, nextW))
                splitRoot.splitRatio = clampedW / Math.max(1, splitRoot.availableSpan)
            }
        }
    }

    Item {
        id: rightSlot
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.left: dividerArea.right
        anchors.right: parent.right
        clip: true
    }
}
