import QtQuick
import QtQuick.Layouts

Rectangle {
    id: cardRoot

    required property var theme
    property string title: ""
    property string subtitle: ""
    property string badgeText: ""
    property color badgeBg: theme.accent_soft
    property color badgeFg: theme.accent
    property bool elevated: false
    property bool sunken: false
    property int cardPadding: theme.spacing_lg
    property int headerSpacing: theme.spacing_md
    default property alias contentData: innerBody.data

    implicitHeight: mainCol.implicitHeight + cardPadding * 2
    radius: theme.radius_px
    color: sunken ? theme.surface_sunken : (elevated ? theme.surface_elevated : theme.surface)
    border.width: 1
    border.color: elevated ? theme.border : theme.border_soft

    ColumnLayout {
        id: mainCol
        anchors.fill: parent
        anchors.margins: cardRoot.cardPadding
        spacing: cardRoot.headerSpacing

        RowLayout {
            visible: cardRoot.title.length > 0 || cardRoot.subtitle.length > 0 || cardRoot.badgeText.length > 0
            Layout.fillWidth: true
            spacing: theme.spacing_sm

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 3

                Text {
                    visible: cardRoot.title.length > 0
                    text: cardRoot.title
                    color: theme.text_primary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.section_title_px
                    font.bold: true
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                }

                Text {
                    visible: cardRoot.subtitle.length > 0
                    text: cardRoot.subtitle
                    color: theme.text_secondary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.help_font_px
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                }
            }

            Rectangle {
                visible: cardRoot.badgeText.length > 0
                radius: height / 2
                color: cardRoot.badgeBg
                border.color: cardRoot.badgeFg
                border.width: 1
                implicitHeight: badgeLbl.implicitHeight + 8
                implicitWidth: badgeLbl.implicitWidth + 18

                Text {
                    id: badgeLbl
                    anchors.centerIn: parent
                    text: cardRoot.badgeText
                    color: cardRoot.badgeFg
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.weak_font_px
                    font.bold: true
                }
            }
        }

        ColumnLayout {
            id: innerBody
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: theme.spacing_sm
        }
    }
}
