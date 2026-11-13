import QtQuick

Canvas {
    id: iconCanvas

    property string iconName: "catalog"
    property color strokeColor: "#F1F3F5"
    property bool active: false

    width: 18
    height: 18

    onIconNameChanged: requestPaint()
    onStrokeColorChanged: requestPaint()
    onActiveChanged: requestPaint()

    onPaint: {
        var ctx = getContext("2d")
        ctx.reset()
        ctx.strokeStyle = strokeColor
        ctx.fillStyle = strokeColor
        ctx.lineWidth = active ? 2.0 : 1.6
        ctx.lineCap = "round"
        ctx.lineJoin = "round"

        if (iconName === "catalog") {
            // Stacked data layers
            ctx.beginPath()
            ctx.moveTo(9, 2.5); ctx.lineTo(15.5, 5.8); ctx.lineTo(9, 9.0); ctx.lineTo(2.5, 5.8); ctx.closePath()
            ctx.stroke()
            ctx.beginPath()
            ctx.moveTo(2.5, 9.2); ctx.lineTo(9, 12.4); ctx.lineTo(15.5, 9.2)
            ctx.moveTo(2.5, 12.4); ctx.lineTo(9, 15.6); ctx.lineTo(15.5, 12.4)
            ctx.stroke()
        } else if (iconName === "backtest") {
            // Play triangle inside circle/frame
            ctx.beginPath()
            ctx.arc(9, 9, 6.5, 0, Math.PI * 2)
            ctx.stroke()
            ctx.beginPath()
            ctx.moveTo(7.4, 6.0); ctx.lineTo(12.2, 9.0); ctx.lineTo(7.4, 12.0); ctx.closePath()
            if (active) ctx.fill()
            else ctx.stroke()
        } else if (iconName === "charts") {
            // Two candlesticks + trend
            ctx.beginPath()
            ctx.moveTo(5.2, 3.0); ctx.lineTo(5.2, 15.0)
            ctx.moveTo(12.8, 3.0); ctx.lineTo(12.8, 15.0)
            ctx.stroke()
            ctx.fillRect(3.6, 6.0, 3.2, 5.6)
            ctx.fillRect(11.2, 4.6, 3.2, 6.8)
        } else if (iconName === "research") {
            // Document / sparkle nodes
            ctx.beginPath()
            ctx.roundedRect(3.2, 2.6, 11.6, 12.8, 2.4, 2.4)
            ctx.stroke()
            ctx.beginPath()
            ctx.moveTo(6.0, 6.8); ctx.lineTo(12.0, 6.8)
            ctx.moveTo(6.0, 9.8); ctx.lineTo(12.0, 9.8)
            ctx.moveTo(6.0, 12.8); ctx.lineTo(9.6, 12.8)
            ctx.stroke()
        } else if (iconName === "blind") {
            // Shield / lock veil for blind replay
            ctx.beginPath()
            ctx.roundedRect(4.0, 8.0, 10.0, 7.2, 2.0, 2.0)
            ctx.stroke()
            ctx.beginPath()
            ctx.arc(9.0, 8.0, 3.2, Math.PI, 0, false)
            ctx.stroke()
        } else {
            // Paper & RiskGate shield
            ctx.beginPath()
            ctx.moveTo(9, 2.5)
            ctx.lineTo(15.0, 5.0)
            ctx.lineTo(15.0, 9.5)
            ctx.quadraticCurveTo(15.0, 13.8, 9, 15.8)
            ctx.quadraticCurveTo(3.0, 13.8, 3.0, 9.5)
            ctx.lineTo(3.0, 5.0)
            ctx.closePath()
            ctx.stroke()
            ctx.beginPath()
            ctx.moveTo(6.5, 9.2); ctx.lineTo(8.4, 11.1); ctx.lineTo(12.0, 7.3)
            ctx.stroke()
        }
    }
}
