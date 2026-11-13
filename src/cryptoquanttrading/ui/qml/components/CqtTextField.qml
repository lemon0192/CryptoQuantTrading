import QtQuick
import QtQuick.Controls

TextField {
    id: fieldRoot

    required property var theme
    property bool mono: true
    property string helpText: ""

    implicitHeight: 36
    leftPadding: 12
    rightPadding: 12
    topPadding: 0
    bottomPadding: 0
    verticalAlignment: TextInput.AlignVCenter
    selectByMouse: true
    clip: true

    color: enabled ? theme.text_primary : theme.text_secondary
    placeholderTextColor: theme.text_muted
    selectionColor: theme.accent
    selectedTextColor: theme.text_on_accent
    font.family: mono ? theme.mono_font_family : theme.sans_font_family
    font.pixelSize: mono ? theme.mono_font_px : theme.description_font_px

    ToolTip.visible: hovered && helpText.length > 0
    ToolTip.text: helpText
    ToolTip.delay: 350

    background: Rectangle {
        radius: theme.radius_control
        color: !fieldRoot.enabled
               ? theme.disabled_bg
               : (fieldRoot.hovered || fieldRoot.activeFocus ? theme.field_bg : theme.field_bg_alt)
        border.width: fieldRoot.activeFocus ? 2 : 1
        border.color: fieldRoot.activeFocus ? theme.focus_ring : theme.border
    }
}
