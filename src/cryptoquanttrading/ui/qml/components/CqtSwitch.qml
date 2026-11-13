import QtQuick
import QtQuick.Controls

Switch {
    id: switchRoot

    required property var theme
    property bool reduceMotion: false
    property string helpText: ""

    padding: 0
    spacing: 8
    hoverEnabled: true
    implicitWidth: indicator.implicitWidth + (text.length > 0 ? spacing + contentLabel.implicitWidth : 0)
    implicitHeight: Math.max(indicator.implicitHeight, contentLabel.implicitHeight)

    ToolTip.visible: hovered && helpText.length > 0
    ToolTip.text: helpText
    ToolTip.delay: 350

    indicator: Rectangle {
        implicitWidth: 42
        implicitHeight: 24
        x: switchRoot.leftPadding
        y: switchRoot.topPadding + (switchRoot.availableHeight - height) / 2
        radius: height / 2
        color: !switchRoot.enabled
               ? theme.disabled_bg
               : (switchRoot.checked ? theme.accent : theme.surface_sunken)
        border.width: switchRoot.visualFocus ? 2 : 1
        border.color: switchRoot.visualFocus
                      ? theme.focus_ring
                      : (switchRoot.checked ? theme.accent : theme.border)

        Rectangle {
            width: 18
            height: 18
            radius: 9
            y: (parent.height - height) / 2
            x: switchRoot.checked ? parent.width - width - 3 : 3
            color: switchRoot.checked ? theme.text_on_accent : theme.text_primary
            Behavior on x {
                enabled: !switchRoot.reduceMotion
                NumberAnimation { duration: 130; easing.type: Easing.OutCubic }
            }
        }
    }

    contentItem: Text {
        id: contentLabel
        leftPadding: switchRoot.indicator.width + switchRoot.spacing
        text: switchRoot.text
        color: switchRoot.enabled ? theme.text_primary : theme.text_muted
        font.family: theme.sans_font_family
        font.pixelSize: theme.description_font_px
        verticalAlignment: Text.AlignVCenter
    }
}
