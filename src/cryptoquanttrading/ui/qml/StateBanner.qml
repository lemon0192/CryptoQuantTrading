import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: banner
    required property var controller
    readonly property var theme: controller.themeTokens
    readonly property string kind: controller.statusKind

    visible: kind !== "ready"
    color: {
        if (kind === "error") return "#3D1318"
        if (kind === "cancelled") return "#2D2310"
        return theme.surface_elevated
    }
    border.width: 1
    border.color: {
        if (kind === "error") return theme.danger
        if (kind === "cancelled") return theme.warning
        return theme.accent
    }
    radius: theme.radius_px
    implicitHeight: contentRow.implicitHeight + theme.spacing_sm * 2

    Accessible.role: Accessible.StatusBar
    Accessible.name: controller.statusMessage + (controller.statusDetail ? ": " + controller.statusDetail : "")

    RowLayout {
        id: contentRow
        anchors.fill: parent
        anchors.margins: theme.spacing_sm
        spacing: theme.spacing_md

        Rectangle {
            width: 10
            height: 10
            radius: 5
            color: banner.border.color
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2

            Text {
                Layout.fillWidth: true
                text: controller.statusMessage
                color: theme.text_primary
                font.family: theme.sans_font_family
                font.pixelSize: theme.base_font_px
                font.bold: true
                elide: Text.ElideRight
            }

            Text {
                Layout.fillWidth: true
                visible: controller.statusDetail.length > 0
                text: controller.statusDetail
                color: theme.text_secondary
                font.family: theme.mono_font_family
                font.pixelSize: theme.mono_font_px
                elide: Text.ElideRight
            }
        }

        ProgressBar {
            visible: kind === "loading"
            from: 0
            to: 100
            value: controller.progressPercent
            Layout.preferredWidth: 140
        }

        Button {
            visible: kind === "loading"
            text: "Cancel (Esc)"
            onClicked: controller.cancelActiveTask()
            Accessible.role: Accessible.Button
            Accessible.name: "Cancel running background task"
            background: Rectangle {
                color: theme.surface
                border.color: theme.warning
                border.width: 1
                radius: theme.radius_px
            }
            contentItem: Text {
                text: parent.text
                color: theme.text_primary
                font.pixelSize: theme.mono_font_px
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                leftPadding: 8
                rightPadding: 8
            }
        }

        Button {
            visible: kind === "error" || kind === "cancelled" || kind === "empty"
            text: "Dismiss"
            onClicked: controller.clearStatus()
            Accessible.role: Accessible.Button
            Accessible.name: "Dismiss status message"
            background: Rectangle {
                color: theme.surface
                border.color: theme.border
                border.width: 1
                radius: theme.radius_px
            }
            contentItem: Text {
                text: parent.text
                color: theme.text_primary
                font.pixelSize: theme.mono_font_px
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                leftPadding: 8
                rightPadding: 8
            }
        }
    }
}
