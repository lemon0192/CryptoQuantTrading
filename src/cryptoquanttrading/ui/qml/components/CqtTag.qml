import QtQuick

Rectangle {
    id: tagRoot

    required property var theme
    property string text: ""
    property string tone: "neutral" // "neutral" | "accent" | "positive" | "warning" | "danger"

    readonly property color fgColor: {
        if (tone === "positive") return theme.positive
        if (tone === "warning") return theme.warning
        if (tone === "danger") return theme.danger
        if (tone === "accent") return theme.accent
        return theme.text_secondary
    }
    readonly property color bgColor: {
        if (tone === "positive") return theme.positive_soft
        if (tone === "warning") return theme.warning_soft
        if (tone === "danger") return theme.danger_soft
        if (tone === "accent") return theme.accent_soft
        return theme.surface_sunken
    }

    radius: height / 2
    color: bgColor
    border.width: 1
    border.color: tone === "neutral" ? theme.border : fgColor
    implicitHeight: lbl.implicitHeight + 8
    implicitWidth: lbl.implicitWidth + 18

    Text {
        id: lbl
        anchors.centerIn: parent
        text: tagRoot.text
        color: tagRoot.fgColor
        font.family: theme.sans_font_family
        font.pixelSize: theme.weak_font_px
        font.bold: true
    }
}
