import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components" as Ui

ApplicationWindow {
    id: root
    objectName: "mainWindow"
    visible: false
    width: 1380
    height: 880
    minimumWidth: 1020
    minimumHeight: 680
    title: "크립토 퀀트 연구소 · 모의투자 & 전략 검증 (Simulation Only)"
    color: theme.background

    readonly property var theme: appController.themeTokens

    // ---- Global Keyboard Shortcuts ----
    Shortcut { sequence: "Ctrl+1"; onActivated: appController.selectTab(0) }
    Shortcut { sequence: "Ctrl+2"; onActivated: appController.selectTab(1) }
    Shortcut { sequence: "Ctrl+3"; onActivated: appController.selectTab(2) }
    Shortcut { sequence: "Ctrl+4"; onActivated: appController.selectTab(3) }
    Shortcut { sequence: "Ctrl+5"; onActivated: appController.selectTab(4) }
    Shortcut { sequence: "Ctrl+6"; onActivated: appController.selectTab(5) }
    Shortcut { sequence: "Esc"; onActivated: appController.cancelActiveTask() }
    Shortcut { sequence: "Alt+H"; onActivated: appController.toggleHighContrast() }
    Shortcut { sequence: "Ctrl+="; onActivated: appController.adjustFontScale(0.1) }
    Shortcut { sequence: "Ctrl+-"; onActivated: appController.adjustFontScale(-0.1) }
    Shortcut {
        sequence: "Right"
        enabled: appController.activeTabIndex === 4
        onActivated: appController.blindReplay.revealNextBar()
    }

    Item {
        anchors.fill: parent

        ColumnLayout {
            anchors.fill: parent
            anchors.leftMargin: theme.spacing_lg
            anchors.rightMargin: theme.spacing_lg
            anchors.topMargin: theme.spacing_md
            anchors.bottomMargin: floatingTabDock.height + 24
            spacing: theme.spacing_md

            // ---- Malbit Floating Top Header Islands (Identity + Controls) ----
            RowLayout {
                Layout.fillWidth: true
                spacing: theme.spacing_md

                // Left Identity Island
                Rectangle {
                    id: headerIdentityIsland
                    radius: height / 2
                    color: theme.panel_soft
                    border.color: theme.border
                    border.width: 1
                    implicitHeight: 48
                    implicitWidth: leftIslandRow.implicitWidth + 28

                    RowLayout {
                        id: leftIslandRow
                        anchors.centerIn: parent
                        spacing: theme.spacing_md

                        // Minimal geometric brand badge
                        Rectangle {
                            width: 28
                            height: 28
                            radius: 14
                            color: theme.accent_soft
                            border.color: theme.accent
                            border.width: 1.5

                            Text {
                                anchors.centerIn: parent
                                text: "Q"
                                color: theme.accent
                                font.family: theme.mono_font_family
                                font.pixelSize: theme.panel_title_px
                                font.bold: true
                            }
                        }

                        Text {
                            text: "크립토 퀀트 연구소"
                            color: theme.text_primary
                            font.family: theme.sans_font_family
                            font.pixelSize: theme.section_title_px
                            font.bold: true
                            Accessible.role: Accessible.Heading
                            Accessible.name: "크립토 퀀트 연구소"
                        }

                        Rectangle {
                            width: 1
                            height: 18
                            color: theme.border
                        }

                        Rectangle {
                            id: simBadge
                            objectName: "simulationOnlyBadge"
                            radius: height / 2
                            color: theme.positive_soft
                            border.color: theme.positive
                            border.width: 1
                            implicitHeight: 28
                            implicitWidth: simBadgeLabel.implicitWidth + 20
                            Accessible.role: Accessible.StaticText
                            Accessible.name: appController.simulationBannerText

                            Text {
                                id: simBadgeLabel
                                anchors.centerIn: parent
                                text: "모의투자 전용 · 실거래 차단"
                                color: theme.positive
                                font.family: theme.sans_font_family
                                font.pixelSize: theme.weak_font_px
                                font.bold: true
                            }

                            MouseArea {
                                id: simBadgeHover
                                anchors.fill: parent
                                hoverEnabled: true
                                acceptedButtons: Qt.NoButton
                            }
                            ToolTip.visible: simBadgeHover.containsMouse
                            ToolTip.text: appController.simulationBannerText + " (실제 거래소 API 주문 기능이 비활성화되어 있습니다)"
                            ToolTip.delay: 300
                        }
                    }
                }

                Item { Layout.fillWidth: true }

                // Right Controls Island
                Rectangle {
                    id: headerControlsIsland
                    radius: height / 2
                    color: theme.panel_soft
                    border.color: theme.border
                    border.width: 1
                    implicitHeight: 48
                    implicitWidth: rightIslandRow.implicitWidth + 20

                    RowLayout {
                        id: rightIslandRow
                        anchors.centerIn: parent
                        spacing: theme.spacing_sm

                        // Theme Segmented Pills
                        Rectangle {
                            radius: height / 2
                            color: theme.surface_sunken
                            border.color: theme.border_soft
                            border.width: 1
                            implicitHeight: 34
                            implicitWidth: themeSegRow.implicitWidth + 8

                            RowLayout {
                                id: themeSegRow
                                anchors.centerIn: parent
                                spacing: 2

                                Ui.CqtButton {
                                    theme: root.theme
                                    reduceMotion: appController.reduceMotion
                                    controlHeight: 28
                                    variant: appController.themeVariant === "dark_slate" ? "selected" : "quiet"
                                    text: "다크"
                                    helpText: "말빛 다크 테마로 전환합니다"
                                    onClicked: appController.setThemeVariant("dark_slate")
                                }
                                Ui.CqtButton {
                                    theme: root.theme
                                    reduceMotion: appController.reduceMotion
                                    controlHeight: 28
                                    variant: appController.themeVariant === "light" ? "selected" : "quiet"
                                    text: "화이트"
                                    helpText: "말빛 순백(화이트) 테마로 전환합니다"
                                    onClicked: appController.setThemeVariant("light")
                                }
                                Ui.CqtButton {
                                    objectName: "highContrastButton"
                                    theme: root.theme
                                    reduceMotion: appController.reduceMotion
                                    controlHeight: 28
                                    variant: appController.highContrast ? "selected" : "quiet"
                                    text: "고대비"
                                    helpText: "고대비 접근성 테마를 켜거나 끕니다 (단축키: Alt+H)"
                                    onClicked: appController.toggleHighContrast()
                                }
                            }
                        }

                        // Font Scale Pills
                        Ui.CqtButton {
                            objectName: "fontDecreaseButton"
                            theme: root.theme
                            reduceMotion: appController.reduceMotion
                            controlHeight: 32
                            variant: "quiet"
                            text: "가-"
                            helpText: "전체 글자 크기를 줄입니다 (Ctrl+-)"
                            onClicked: appController.adjustFontScale(-0.1)
                        }
                        Text {
                            text: Math.round(appController.fontScale * 100) + "%"
                            color: theme.text_secondary
                            font.family: theme.mono_font_family
                            font.pixelSize: theme.weak_font_px
                        }
                        Ui.CqtButton {
                            objectName: "fontIncreaseButton"
                            theme: root.theme
                            reduceMotion: appController.reduceMotion
                            controlHeight: 32
                            variant: "quiet"
                            text: "가+"
                            helpText: "전체 글자 크기를 키웁니다 (Ctrl+=)"
                            onClicked: appController.adjustFontScale(0.1)
                        }

                        Rectangle { width: 1; height: 18; color: theme.border }

                        Ui.CqtSwitch {
                            objectName: "reduceMotionCheck"
                            theme: root.theme
                            reduceMotion: appController.reduceMotion
                            checked: appController.reduceMotion
                            text: "모션 줄이기"
                            helpText: "화면 전환과 버튼 애니메이션을 꺼서 눈의 피로를 줄입니다"
                            onToggled: appController.setReduceMotion(checked)
                        }

                        Ui.CqtButton {
                            id: guideBtn
                            theme: root.theme
                            reduceMotion: appController.reduceMotion
                            controlHeight: 32
                            variant: guidePopup.visible ? "selected" : "standard"
                            text: "? 사용 안내"
                            helpText: "단축키와 데이터 저장 경로, 기능 설명을 봅니다"
                            onClicked: guidePopup.open()
                        }
                    }
                }
            }

            // ---- Current Workspace Intro Strip (Always tells the user what this tab does!) ----
            RowLayout {
                Layout.fillWidth: true
                spacing: theme.spacing_sm

                Text {
                    readonly property var activeTab: appController.workspaceTabs[appController.activeTabIndex]
                    text: activeTab ? activeTab.description : ""
                    color: theme.text_secondary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.description_font_px
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }

                Text {
                    text: "저장 위치: " + appController.dataDirPath
                    color: theme.text_muted
                    font.family: theme.mono_font_family
                    font.pixelSize: theme.weak_font_px
                    elide: Text.ElideMiddle
                    Layout.maximumWidth: 340
                }
            }

            // ---- Global Asynchronous Feedback Banner ----
            StateBanner {
                objectName: "globalStateBanner"
                Layout.fillWidth: true
                controller: appController
            }

            // ---- Primary Workspace Stack ----
            StackLayout {
                id: workspaceStack
                objectName: "workspaceStack"
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: appController.activeTabIndex

                DataCatalogView {
                    objectName: "dataCatalogView"
                    controller: appController
                }

                BacktestView {
                    objectName: "backtestView"
                    controller: appController
                }

                ChartsView {
                    objectName: "chartsView"
                    controller: appController
                }

                ResearchView {
                    objectName: "researchView"
                    controller: appController
                }

                BlindReplayView {
                    objectName: "blindReplayView"
                    controller: appController
                }

                PaperRiskView {
                    objectName: "paperRiskView"
                    controller: appController
                }
            }
        }

        // ---- Malbit Floating Bottom Capsule Tab Bar ----
        Rectangle {
            id: floatingTabDock
            objectName: "floatingTabDock"
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 12
            height: 62
            width: Math.min(parent.width - 32, tabRow.implicitWidth + 20)
            radius: height / 2
            color: theme.panel_soft
            border.color: theme.material_rim
            border.width: 1

            RowLayout {
                id: tabRow
                anchors.centerIn: parent
                spacing: 6

                Repeater {
                    model: appController.workspaceTabs

                    Rectangle {
                        id: tabPill
                        required property var modelData
                        readonly property bool selected: appController.activeTabIndex === modelData.index

                        implicitHeight: 48
                        implicitWidth: Math.max(122, pillContent.implicitWidth + 24)
                        radius: height / 2
                        color: tabPill.selected
                               ? theme.selected_panel_strong
                               : (tabMouse.containsMouse ? theme.surface_hover : "transparent")
                        border.width: tabPill.selected ? 1.5 : (tabBtnFocus.activeFocus ? 2 : 0)
                        border.color: tabBtnFocus.activeFocus
                                      ? theme.focus_ring
                                      : (tabPill.selected ? theme.accent : "transparent")

                        Behavior on color {
                            enabled: !appController.reduceMotion
                            ColorAnimation { duration: 140; easing.type: Easing.OutCubic }
                        }

                        FocusScope {
                            id: tabBtnFocus
                            anchors.fill: parent
                            Accessible.role: Accessible.PageTab
                            Accessible.name: modelData.label + " (" + modelData.shortcut + ")"
                            Accessible.description: modelData.description
                        }

                        MouseArea {
                            id: tabMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: appController.selectTab(modelData.index)
                        }

                        ToolTip.visible: tabMouse.containsMouse
                        ToolTip.text: modelData.label + " (" + modelData.shortcut + ")\n" + modelData.description
                        ToolTip.delay: 300

                        ColumnLayout {
                            id: pillContent
                            anchors.centerIn: parent
                            spacing: 2

                            RowLayout {
                                Layout.alignment: Qt.AlignHCenter
                                spacing: 6

                                Ui.CqtTabIcon {
                                    iconName: modelData.iconName || "catalog"
                                    strokeColor: tabPill.selected ? theme.accent : theme.text_secondary
                                    active: tabPill.selected
                                    width: 16
                                    height: 16
                                }

                                Text {
                                    text: modelData.label
                                    color: tabPill.selected ? theme.text_primary : theme.text_secondary
                                    font.family: theme.sans_font_family
                                    font.pixelSize: theme.description_font_px
                                    font.bold: tabPill.selected
                                }
                            }

                            Rectangle {
                                Layout.alignment: Qt.AlignHCenter
                                width: tabPill.selected ? 24 : 0
                                height: 2.5
                                radius: 1.5
                                color: theme.accent
                                visible: tabPill.selected
                                Behavior on width {
                                    enabled: !appController.reduceMotion
                                    NumberAnimation { duration: 160; easing.type: Easing.OutCubic }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // ---- Quick Guide & Keyboard Shortcuts Popover ----
    Popup {
        id: guidePopup
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 48, 560)
        modal: true
        focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        padding: theme.spacing_xl

        background: Rectangle {
            radius: theme.radius_dialog
            color: theme.surface_raised
            border.color: theme.border
            border.width: 1
        }

        contentItem: ColumnLayout {
            spacing: theme.spacing_md

            RowLayout {
                Layout.fillWidth: true
                Text {
                    text: "단축키 & 연구 워크플로우 안내"
                    color: theme.text_primary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.heading_font_px
                    font.bold: true
                    Layout.fillWidth: true
                }
                Ui.CqtButton {
                    theme: root.theme
                    reduceMotion: appController.reduceMotion
                    controlHeight: 30
                    variant: "quiet"
                    text: "닫기 (Esc)"
                    onClicked: guidePopup.close()
                }
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: flowTxt.implicitHeight + 16
                radius: theme.radius_control
                color: theme.accent_soft
                border.color: theme.accent_border
                border.width: 1

                Text {
                    id: flowTxt
                    anchors.fill: parent
                    anchors.margins: 10
                    text: "추천 순서: ① 데이터 카탈로그에서 시세 스냅샷 생성 → ② 전략 백테스트 실행 → ③ 차트·비교에서 손익·낙폭 확인 → ④ AI 리서치로 근거 검증·보고서 저장 → ⑤ 블라인드 훈련 & 모의투자로 검증"
                    color: theme.text_primary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.help_font_px
                    wrapMode: Text.WordWrap
                }
            }

            Repeater {
                model: appController.shortcutHints

                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: theme.spacing_md

                    Rectangle {
                        radius: 8
                        color: theme.surface_sunken
                        border.color: theme.border
                        border.width: 1
                        implicitHeight: 26
                        implicitWidth: 82

                        Text {
                            anchors.centerIn: parent
                            text: modelData.shortcut
                            color: theme.accent
                            font.family: theme.mono_font_family
                            font.pixelSize: theme.weak_font_px
                            font.bold: true
                        }
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 1
                        Text {
                            text: modelData.label
                            color: theme.text_primary
                            font.family: theme.sans_font_family
                            font.pixelSize: theme.description_font_px
                            font.bold: true
                        }
                        Text {
                            text: modelData.description
                            color: theme.text_secondary
                            font.family: theme.sans_font_family
                            font.pixelSize: theme.weak_font_px
                            wrapMode: Text.WordWrap
                            Layout.fillWidth: true
                        }
                    }
                }
            }
        }
    }
}
