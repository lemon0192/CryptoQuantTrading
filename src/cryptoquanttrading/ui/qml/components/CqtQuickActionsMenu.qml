import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: menuOverlay

    required property var controller
    readonly property var theme: controller.themeTokens
    property bool opened: false

    signal openGuideRequested()

    anchors.fill: parent
    visible: opened
    z: 60

    onOpenedChanged: {
        if (opened)
            menuCard.forceActiveFocus()
    }

    // Backdrop click outside closes menu cleanly
    MouseArea {
        anchors.fill: parent
        enabled: menuOverlay.opened
        onClicked: menuOverlay.opened = false
    }

    Rectangle {
        id: menuCard
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.topMargin: 74
        anchors.rightMargin: 16
        width: 360
        implicitHeight: menuCol.implicitHeight + 32
        radius: theme.radius_quick_action
        color: theme.surface_elevated
        border.width: 1
        border.color: theme.border
        focus: true

        Keys.onEscapePressed: menuOverlay.opened = false

        // Absorb clicks inside the dropdown card
        MouseArea {
            anchors.fill: parent
        }

        ColumnLayout {
            id: menuCol
            anchors.fill: parent
            anchors.margins: 16
            spacing: theme.spacing_md

            RowLayout {
                Layout.fillWidth: true
                spacing: theme.spacing_sm

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2

                    Text {
                        text: "빠른 설정 · 도구"
                        color: theme.text_primary
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.section_title_px
                        font.bold: true
                    }

                    Text {
                        text: "화면 배율, 모션, 로컬 저장 폴더 및 단축키"
                        color: theme.text_secondary
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.weak_font_px
                    }
                }

                CqtButton {
                    theme: menuOverlay.theme
                    reduceMotion: controller.reduceMotion
                    variant: "quiet"
                    controlHeight: 30
                    text: "닫기"
                    onClicked: menuOverlay.opened = false
                }
            }

            Rectangle { Layout.fillWidth: true; height: 1; color: theme.border_soft }

            // ---- Font scale controls ----
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 6

                Text {
                    text: "화면 글자 크기 (" + Math.round(controller.fontScale * 100) + "%)"
                    color: theme.text_secondary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.help_font_px
                    font.bold: true
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: theme.spacing_xs

                    CqtButton {
                        id: fontDecreaseBtn
                        objectName: "fontDecreaseButton"
                        Layout.fillWidth: true
                        theme: menuOverlay.theme
                        reduceMotion: controller.reduceMotion
                        variant: "standard"
                        controlHeight: 34
                        text: "작게 (A-)"
                        helpText: "Ctrl+- 단축키로도 줄일 수 있습니다"
                        onClicked: controller.adjustFontScale(-0.1)
                    }

                    CqtButton {
                        Layout.preferredWidth: 74
                        theme: menuOverlay.theme
                        reduceMotion: controller.reduceMotion
                        variant: "quiet"
                        controlHeight: 34
                        text: "100%"
                        helpText: "기본 글자 크기로 되돌립니다"
                        onClicked: controller.setFontScale(1.0)
                    }

                    CqtButton {
                        id: fontIncreaseBtn
                        objectName: "fontIncreaseButton"
                        Layout.fillWidth: true
                        theme: menuOverlay.theme
                        reduceMotion: controller.reduceMotion
                        variant: "standard"
                        controlHeight: 34
                        text: "크게 (A+)"
                        helpText: "Ctrl+= 단축키로도 키울 수 있습니다"
                        onClicked: controller.adjustFontScale(0.1)
                    }
                }
            }

            // ---- Reduce motion toggle ----
            RowLayout {
                Layout.fillWidth: true
                spacing: theme.spacing_sm

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2

                    Text {
                        text: "애니메이션 줄이기"
                        color: theme.text_primary
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.description_font_px
                        font.bold: true
                    }

                    Text {
                        text: "화면 전환과 버튼 모션을 끕니다"
                        color: theme.text_secondary
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.weak_font_px
                    }
                }

                CqtSwitch {
                    id: reduceMotionSwitch
                    objectName: "reduceMotionCheck"
                    theme: menuOverlay.theme
                    reduceMotion: controller.reduceMotion
                    checked: controller.reduceMotion
                    text: ""
                    helpText: "화면 흔들림이나 애니메이션을 최소화합니다"
                    onToggled: controller.setReduceMotion(checked)
                }
            }

            // ---- Data directory info ----
            Rectangle {
                Layout.fillWidth: true
                radius: theme.radius_control
                color: theme.surface_sunken
                border.color: theme.border_soft
                border.width: 1
                implicitHeight: dirCol.implicitHeight + 16

                ColumnLayout {
                    id: dirCol
                    anchors.fill: parent
                    anchors.margins: 8
                    spacing: 3

                    Text {
                        text: "로컬 데이터 저장 위치 (100% 내 PC 보관)"
                        color: theme.text_secondary
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.weak_font_px
                        font.bold: true
                    }

                    TextEdit {
                        Layout.fillWidth: true
                        readOnly: true
                        selectByMouse: true
                        wrapMode: TextEdit.WrapAnywhere
                        text: controller.dataDirPath
                        color: theme.text_primary
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.weak_font_px
                    }
                }
            }

            // ---- Shortcut & guide opener ----
            CqtButton {
                Layout.fillWidth: true
                theme: menuOverlay.theme
                reduceMotion: controller.reduceMotion
                variant: "selected"
                controlHeight: 36
                text: "단축키 · 6단계 사용 설명서 보기"
                onClicked: {
                    menuOverlay.opened = false
                    menuOverlay.openGuideRequested()
                }
            }
        }
    }
}
