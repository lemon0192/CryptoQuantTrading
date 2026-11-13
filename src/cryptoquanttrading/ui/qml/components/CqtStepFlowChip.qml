import QtQuick
import QtQuick.Controls

Button {
    id: chipRoot

    required property var theme
    property bool selected: false
    property bool reduceMotion: false
    property string helpText: ""

    implicitHeight: 30
    implicitWidth: Math.max(54, chipText.implicitWidth + 20)
    hoverEnabled: true

    ToolTip.visible: hovered && helpText.length > 0
    ToolTip.text: helpText
    ToolTip.delay: 350

    background: Rectangle {
        radius: height / 2
        color: chipRoot.selected
               ? theme.selected_panel
               : (chipRoot.hovered ? theme.surface_hover : theme.surface_sunken)
        border.width: 1
        border.color: chipRoot.selected ? theme.accent : theme.border_soft

        Behavior on color {
            enabled: !chipRoot.reduceMotion
            ColorAnimation { duration: 110; easing.type: Easing.OutCubic }
        }
    }

    contentItem: Text {
        id: chipText
        text: chipRoot.text
        color: chipRoot.selected ? theme.accent : theme.text_secondary
        font.family: theme.sans_font_family
        font.pixelSize: theme.weak_font_px
        font.bold: chipRoot.selected
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        leftPadding: 8
        rightPadding: 8
    }
}
