import QtQuick
import QtQuick.Controls

CheckBox {
    id: checkRoot

    required property var theme
    property string helpText: ""

    spacing: 8
    padding: 0
    implicitHeight: Math.max(28, contentItem.implicitHeight + 6)
    hoverEnabled: true

    ToolTip.visible: hovered && helpText.length > 0
    ToolTip.text: helpText
    ToolTip.delay: 350

    indicator: Rectangle {
        implicitWidth: 18
        implicitHeight: 18
        x: checkRoot.leftPadding
        y: checkRoot.topPadding + (checkRoot.availableHeight - height) / 2
        radius: 6
        color: checkRoot.checked ? theme.accent : (checkRoot.hovered ? theme.surface_hover : theme.field_bg_alt)
        border.width: checkRoot.visualFocus ? 2 : 1
        border.color: checkRoot.visualFocus
                      ? theme.focus_ring
                      : (checkRoot.checked ? theme.accent : theme.border)

        Canvas {
            anchors.fill: parent
            visible: checkRoot.checked
            readonly property color strokeClr: theme.text_on_accent
            onVisibleChanged: if (visible) requestPaint()
            onStrokeClrChanged: requestPaint()
            onPaint: {
                var ctx = getContext("2d")
                ctx.reset()
                ctx.strokeStyle = strokeClr
                ctx.lineWidth = 2.0
                ctx.lineCap = "round"
                ctx.lineJoin = "round"
                ctx.beginPath()
                ctx.moveTo(4.5, 9.2)
                ctx.lineTo(7.8, 12.5)
                ctx.lineTo(13.5, 5.8)
                ctx.stroke()
            }
        }
    }

    contentItem: Text {
        leftPadding: checkRoot.indicator.width + checkRoot.spacing
        text: checkRoot.text
        color: checkRoot.enabled ? theme.text_primary : theme.text_muted
        font.family: theme.sans_font_family
        font.pixelSize: theme.description_font_px
        verticalAlignment: Text.AlignVCenter
        wrapMode: Text.WordWrap
    }
}
