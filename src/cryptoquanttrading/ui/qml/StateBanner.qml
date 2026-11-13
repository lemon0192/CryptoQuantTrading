import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components" as Ui

Rectangle {
    id: banner
    required property var controller
    readonly property var theme: controller.themeTokens
    readonly property string kind: controller.statusKind

    visible: kind !== "ready"
    radius: theme.radius_px
    color: {
        if (kind === "error") return theme.danger_soft
        if (kind === "cancelled") return theme.warning_soft
        if (kind === "loading") return theme.accent_soft
        return theme.surface_elevated
    }
    border.width: 1
    border.color: {
        if (kind === "error") return theme.danger
        if (kind === "cancelled") return theme.warning
        return theme.accent_border
    }
    implicitHeight: contentRow.implicitHeight + theme.spacing_sm * 2

    Accessible.role: Accessible.StatusBar
    Accessible.name: controller.statusMessage + (controller.statusDetail ? ": " + controller.statusDetail : "")

    RowLayout {
        id: contentRow
        anchors.fill: parent
        anchors.leftMargin: theme.spacing_lg
        anchors.rightMargin: theme.spacing_lg
        anchors.topMargin: theme.spacing_sm
        anchors.bottomMargin: theme.spacing_sm
        spacing: theme.spacing_md

        Rectangle {
            width: 10
            height: 10
            radius: 5
            color: {
                if (banner.kind === "error") return theme.danger
                if (banner.kind === "cancelled") return theme.warning
                return theme.accent
            }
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
                font.pixelSize: theme.help_font_px
                elide: Text.ElideRight
            }
        }

        // Sleek pill progress track (avoids Qt Basic square gray progress bar)
        Rectangle {
            visible: banner.kind === "loading"
            Layout.preferredWidth: 150
            height: 8
            radius: 4
            color: theme.surface_sunken
            border.color: theme.border_soft
            border.width: 1

            Rectangle {
                height: parent.height
                radius: 4
                width: Math.max(10, parent.width * Math.min(1, Math.max(0, controller.progressPercent / 100.0)))
                color: theme.accent
                Behavior on width {
                    enabled: !controller.reduceMotion
                    NumberAnimation { duration: 120; easing.type: Easing.OutCubic }
                }
            }
        }

        Ui.CqtButton {
            visible: banner.kind === "loading"
            theme: banner.theme
            reduceMotion: controller.reduceMotion
            variant: "danger"
            controlHeight: 30
            text: "취소 (Esc)"
            helpText: "진행 중인 백그라운드 작업을 안전하게 중단합니다"
            onClicked: controller.cancelActiveTask()
        }

        Ui.CqtButton {
            visible: banner.kind === "error" || banner.kind === "cancelled" || banner.kind === "empty"
            theme: banner.theme
            reduceMotion: controller.reduceMotion
            variant: "standard"
            controlHeight: 30
            text: "닫기"
            helpText: "알림 배너를 닫습니다"
            onClicked: controller.clearStatus()
        }
    }
}
