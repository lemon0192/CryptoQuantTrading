import QtQuick
import QtQuick.Layouts

Item {
    id: emptyRoot

    required property var theme
    property string title: ""
    property string description: ""
    property string badgeSymbol: "!"
    property string actionText: ""
    property bool reduceMotion: false

    signal actionClicked()

    implicitHeight: col.implicitHeight + 24

    ColumnLayout {
        id: col
        anchors.centerIn: parent
        width: Math.min(parent.width - 32, 460)
        spacing: theme.spacing_sm

        Rectangle {
            Layout.alignment: Qt.AlignHCenter
            width: 44
            height: 44
            radius: 22
            color: theme.accent_soft
            border.color: theme.accent_border
            border.width: 1

            Text {
                anchors.centerIn: parent
                text: emptyRoot.badgeSymbol
                color: theme.accent
                font.family: theme.sans_font_family
                font.pixelSize: theme.section_title_px
                font.bold: true
            }
        }

        Text {
            visible: emptyRoot.title.length > 0
            text: emptyRoot.title
            color: theme.text_primary
            font.family: theme.sans_font_family
            font.pixelSize: theme.panel_title_px
            font.bold: true
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
        }

        Text {
            visible: emptyRoot.description.length > 0
            text: emptyRoot.description
            color: theme.text_secondary
            font.family: theme.sans_font_family
            font.pixelSize: theme.description_font_px
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
        }

        CqtButton {
            visible: emptyRoot.actionText.length > 0
            Layout.alignment: Qt.AlignHCenter
            theme: emptyRoot.theme
            reduceMotion: emptyRoot.reduceMotion
            variant: "primary"
            text: emptyRoot.actionText
            onClicked: emptyRoot.actionClicked()
        }
    }
}
