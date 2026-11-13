import QtQuick
import QtQuick.Controls

ComboBox {
    id: comboRoot

    required property var theme
    property string helpText: ""

    implicitHeight: 36
    leftPadding: 12
    rightPadding: 34

    ToolTip.visible: hovered && helpText.length > 0
    ToolTip.text: helpText
    ToolTip.delay: 350

    contentItem: Text {
        text: comboRoot.displayText
        color: comboRoot.enabled ? theme.text_primary : theme.text_secondary
        font.family: theme.sans_font_family
        font.pixelSize: theme.description_font_px
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }

    indicator: Canvas {
        id: chevronCanvas
        x: comboRoot.width - width - 12
        y: comboRoot.topPadding + (comboRoot.availableHeight - height) / 2
        width: 12
        height: 12
        readonly property color arrowColor: theme.text_secondary
        onArrowColorChanged: requestPaint()
        onPaint: {
            var ctx = getContext("2d")
            ctx.reset()
            ctx.strokeStyle = arrowColor
            ctx.lineWidth = 1.8
            ctx.lineCap = "round"
            ctx.lineJoin = "round"
            ctx.beginPath()
            ctx.moveTo(2, 4)
            ctx.lineTo(6, 8.5)
            ctx.lineTo(10, 4)
            ctx.stroke()
        }
    }

    background: Rectangle {
        radius: theme.radius_control
        color: comboRoot.hovered || comboRoot.popup.visible ? theme.field_bg : theme.field_bg_alt
        border.width: comboRoot.activeFocus || comboRoot.popup.visible ? 2 : 1
        border.color: comboRoot.activeFocus || comboRoot.popup.visible ? theme.focus_ring : theme.border
    }

    delegate: ItemDelegate {
        id: comboDelegate
        required property var modelData
        required property int index
        width: ListView.view ? ListView.view.width : comboRoot.width
        height: 36
        highlighted: comboRoot.highlightedIndex === index

        contentItem: Text {
            text: comboRoot.textRole.length > 0 && comboDelegate.modelData !== null && comboDelegate.modelData !== undefined
                  ? String(comboDelegate.modelData[comboRoot.textRole] !== undefined
                           ? comboDelegate.modelData[comboRoot.textRole]
                           : comboDelegate.modelData)
                  : String(comboDelegate.modelData !== undefined ? comboDelegate.modelData : "")
            color: comboDelegate.highlighted ? theme.accent : theme.text_primary
            font.family: theme.sans_font_family
            font.pixelSize: theme.description_font_px
            font.bold: comboDelegate.highlighted
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
            leftPadding: 10
            rightPadding: 10
        }

        background: Rectangle {
            radius: 10
            color: comboDelegate.highlighted ? theme.selected_panel : (comboDelegate.hovered ? theme.surface_hover : "transparent")
        }
    }

    popup: Popup {
        y: comboRoot.height + 4
        width: comboRoot.width
        implicitHeight: Math.min(260, contentItem.implicitHeight + 12)
        padding: 6

        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: comboRoot.popup.visible ? comboRoot.delegateModel : null
            currentIndex: comboRoot.highlightedIndex
            ScrollIndicator.vertical: ScrollIndicator {}
        }

        background: Rectangle {
            radius: theme.radius_px
            color: theme.surface_raised
            border.color: theme.border
            border.width: 1
        }
    }
}
