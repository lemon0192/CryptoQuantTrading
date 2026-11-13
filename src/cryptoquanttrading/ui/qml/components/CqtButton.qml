import QtQuick
import QtQuick.Controls

Button {
    id: btnRoot

    required property var theme
    property string variant: "standard" // "primary" | "standard" | "quiet" | "danger" | "selected"
    property string helpText: ""
    property bool reduceMotion: false
    property int controlHeight: 36

    readonly property bool isPrimary: variant === "primary"
    readonly property bool isQuiet: variant === "quiet"
    readonly property bool isDanger: variant === "danger"
    readonly property bool isSelected: variant === "selected" || highlighted

    implicitHeight: controlHeight
    implicitWidth: Math.max(76, contentLabel.implicitWidth + 28)
    opacity: enabled ? 1.0 : 0.48
    hoverEnabled: true

    Accessible.role: Accessible.Button
    Accessible.name: accessibleNameFallback()
    function accessibleNameFallback() {
        return text
    }

    ToolTip.visible: hovered && helpText.length > 0
    ToolTip.text: helpText
    ToolTip.delay: 350

    scale: (!reduceMotion && pressed && enabled) ? 0.97 : 1.0
    Behavior on scale {
        enabled: !btnRoot.reduceMotion
        NumberAnimation { duration: 100; easing.type: Easing.OutCubic }
    }

    background: Rectangle {
        radius: height / 2
        color: {
            if (!btnRoot.enabled)
                return btnRoot.isQuiet ? "transparent" : theme.disabled_bg
            if (btnRoot.isPrimary)
                return btnRoot.hovered ? theme.accent_hover : theme.accent
            if (btnRoot.isDanger)
                return btnRoot.hovered ? theme.danger : theme.danger_soft
            if (btnRoot.isSelected)
                return btnRoot.hovered ? theme.selected_panel : theme.selected_panel_strong
            if (btnRoot.isQuiet)
                return btnRoot.hovered ? theme.surface_hover : "transparent"
            return btnRoot.hovered ? theme.surface_hover : theme.surface_raised
        }
        border.width: btnRoot.visualFocus ? 2 : (btnRoot.isQuiet && !btnRoot.hovered ? 0 : 1)
        border.color: {
            if (btnRoot.visualFocus)
                return theme.focus_ring
            if (btnRoot.isPrimary)
                return theme.accent
            if (btnRoot.isDanger)
                return theme.danger
            if (btnRoot.isSelected)
                return theme.accent
            return theme.border
        }

        Behavior on color {
            enabled: !btnRoot.reduceMotion
            ColorAnimation { duration: 120; easing.type: Easing.OutCubic }
        }
    }

    contentItem: Text {
        id: contentLabel
        text: btnRoot.text
        color: {
            if (btnRoot.isPrimary)
                return theme.text_on_accent
            if (btnRoot.isDanger)
                return btnRoot.hovered ? "#FFFFFF" : theme.danger
            if (btnRoot.isSelected)
                return theme.accent
            return theme.text_primary
        }
        font.family: theme.sans_font_family
        font.pixelSize: theme.description_font_px
        font.bold: btnRoot.isPrimary || btnRoot.isSelected || btnRoot.isDanger
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        leftPadding: 14
        rightPadding: 14
        elide: Text.ElideRight
    }
}
