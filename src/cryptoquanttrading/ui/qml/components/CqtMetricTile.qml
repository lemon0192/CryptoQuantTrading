import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: tileRoot

    required property var theme
    property string label: ""
    property string valueText: "-"
    property string valueObjectName: ""
    property string subText: ""
    property string helpText: ""
    property color valueColor: theme.text_primary

    implicitHeight: tileCol.implicitHeight + 16
    radius: theme.radius_control
    color: theme.surface_sunken
    border.color: tileHover.containsMouse ? theme.border : theme.border_soft
    border.width: 1

    MouseArea {
        id: tileHover
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.NoButton
    }

    ToolTip.visible: tileHover.containsMouse && helpText.length > 0
    ToolTip.text: helpText
    ToolTip.delay: 350

    ColumnLayout {
        id: tileCol
        anchors.fill: parent
        anchors.margins: 10
        spacing: 3

        Text {
            text: tileRoot.label
            color: theme.text_secondary
            font.family: theme.sans_font_family
            font.pixelSize: theme.weak_font_px
            elide: Text.ElideRight
            Layout.fillWidth: true
        }

        Text {
            objectName: tileRoot.valueObjectName
            text: tileRoot.valueText
            color: tileRoot.valueColor
            font.family: theme.mono_font_family
            font.pixelSize: theme.heading_font_px
            fontSizeMode: Text.HorizontalFit
            minimumPixelSize: 12
            font.bold: true
            elide: Text.ElideRight
            Layout.fillWidth: true
        }

        Text {
            visible: tileRoot.subText.length > 0
            text: tileRoot.subText
            color: theme.text_muted
            font.family: theme.mono_font_family
            font.pixelSize: theme.weak_font_px
            elide: Text.ElideRight
            Layout.fillWidth: true
        }
    }
}
