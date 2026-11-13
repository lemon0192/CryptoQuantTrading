import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components" as Ui

ApplicationWindow {
    id: mainWindow
    objectName: "mainWindow"
    visible: false
    width: 1440
    height: 920
    minimumWidth: 1120
    minimumHeight: 720
    title: "CryptoQuant Lab · 로컬 퀀트 연구소 (모의투자 전용)"

    readonly property var theme: appController.themeTokens
    readonly property var currentTabMeta: appController.workspaceTabs[appController.activeTabIndex] || ({"label": "", "description": "", "stepBadge": "①"})

    color: theme.background

    function applyTheme(variantName) {
        appController.setThemeVariant(variantName)
    }

    function shortHeaderHint(idx) {
        if (idx === 0) return "과거 캔들 수집 · 결측 검증 · 스냅샷"
        if (idx === 1) return "T+1 인과 전략 백테스트 · 성과 요약"
        if (idx === 2) return "GPU 캔들·매매 타점 · 다중 전략 비교"
        if (idx === 3) return "실험 아카이브 · 팩트/루머 분리 · 시나리오"
        if (idx === 4) return "미래 차단 예측 잠금 · 한 봉씩 실전 훈련"
        if (idx === 5) return "100% 가상 지갑 · RiskGate · 비상 정지"
        return ""
    }

    // ---- Global Keyboard Shortcuts ----
    Shortcut { sequence: "Ctrl+1"; onActivated: appController.selectTab(0) }
    Shortcut { sequence: "Ctrl+2"; onActivated: appController.selectTab(1) }
    Shortcut { sequence: "Ctrl+3"; onActivated: appController.selectTab(2) }
    Shortcut { sequence: "Ctrl+4"; onActivated: appController.selectTab(3) }
    Shortcut { sequence: "Ctrl+5"; onActivated: appController.selectTab(4) }
    Shortcut { sequence: "Ctrl+6"; onActivated: appController.selectTab(5) }
    Shortcut { sequence: "Alt+H"; onActivated: appController.toggleHighContrast() }
    Shortcut { sequence: "Ctrl+="; onActivated: appController.adjustFontScale(0.1) }
    Shortcut { sequence: "Ctrl+-"; onActivated: appController.adjustFontScale(-0.1) }
    Shortcut {
        sequence: "Escape"
        onActivated: {
            if (quickActionsMenu.opened)
                quickActionsMenu.opened = false
            else
                appController.cancelActiveTask()
        }
    }
    Shortcut {
        sequence: "Right"
        enabled: appController.activeTabIndex === 4
        onActivated: appController.blindReplay.revealNextBar()
    }

    Item {
        id: rootFrame
        anchors.fill: parent

        // ---- Main Shell Layout (Floating Top Header + Workspace + Bottom Dock Clearance) ----
        ColumnLayout {
            anchors.fill: parent
            anchors.topMargin: 12
            anchors.leftMargin: 16
            anchors.rightMargin: 16
            anchors.bottomMargin: 84
            spacing: theme.spacing_sm

            // ---- Sleek Malbit Floating Top Header Islands ----
            RowLayout {
                Layout.fillWidth: true
                spacing: theme.spacing_md

                // Left Island: Brand + Safety Pill + Active Step Description
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: 54
                    radius: height / 2
                    color: theme.panel_soft
                    border.color: theme.material_rim
                    border.width: 1

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 18
                        anchors.rightMargin: 18
                        spacing: theme.spacing_sm

                        Rectangle {
                            width: 10
                            height: 10
                            radius: 5
                            color: theme.accent
                        }

                        Text {
                            text: "CryptoQuant Lab"
                            color: theme.text_primary
                            font.family: theme.sans_font_family
                            font.pixelSize: theme.section_title_px
                            font.bold: true
                        }

                        Ui.CqtTag {
                            objectName: "simulationOnlyBadge"
                            theme: mainWindow.theme
                            tone: "positive"
                            text: "모의투자 전용"
                        }

                        Rectangle { width: 1; height: 20; color: theme.border_soft }

                        Text {
                            Layout.fillWidth: true
                            text: currentTabMeta.stepBadge + " " + currentTabMeta.label + "  ·  " + mainWindow.shortHeaderHint(appController.activeTabIndex)
                            color: theme.text_secondary
                            font.family: theme.sans_font_family
                            font.pixelSize: theme.help_font_px
                            elide: Text.ElideRight
                        }
                    }
                }

                // Right Island: 4-Theme Switcher + Quick Actions (⋯) Trigger
                Rectangle {
                    implicitHeight: 54
                    implicitWidth: headerCtrlRow.implicitWidth + 16
                    radius: height / 2
                    color: theme.panel_soft
                    border.color: theme.material_rim
                    border.width: 1

                    RowLayout {
                        id: headerCtrlRow
                        anchors.centerIn: parent
                        spacing: 6

                        // 4-Theme Pill Switcher (다크 | 화이트 | 베이지 | 고대비)
                        Rectangle {
                            radius: height / 2
                            color: theme.surface_sunken
                            border.color: theme.border_soft
                            border.width: 1
                            implicitHeight: 38
                            implicitWidth: themeSwitchRow.implicitWidth + 8

                            RowLayout {
                                id: themeSwitchRow
                                anchors.centerIn: parent
                                spacing: 2

                                Ui.CqtButton {
                                    objectName: "themeDarkButton"
                                    theme: mainWindow.theme
                                    reduceMotion: appController.reduceMotion
                                    controlHeight: 30
                                    variant: appController.themeVariant === "dark_slate" ? "selected" : "quiet"
                                    text: "다크"
                                    helpText: "차분한 몰입형 다크 테마로 전환합니다"
                                    onClicked: mainWindow.applyTheme("dark_slate")
                                }

                                Ui.CqtButton {
                                    objectName: "themeLightButton"
                                    theme: mainWindow.theme
                                    reduceMotion: appController.reduceMotion
                                    controlHeight: 30
                                    variant: appController.themeVariant === "light" ? "selected" : "quiet"
                                    text: "화이트"
                                    helpText: "깨끗한 밝은 화이트 테마로 전환합니다"
                                    onClicked: mainWindow.applyTheme("light")
                                }

                                Ui.CqtButton {
                                    objectName: "themeBeigeButton"
                                    theme: mainWindow.theme
                                    reduceMotion: appController.reduceMotion
                                    controlHeight: 30
                                    variant: appController.themeVariant === "beige" ? "selected" : "quiet"
                                    text: "베이지"
                                    helpText: "눈이 편안한 따뜻한 말빛 베이지 테마로 전환합니다"
                                    onClicked: mainWindow.applyTheme("beige")
                                }

                                Ui.CqtButton {
                                    objectName: "highContrastButton"
                                    theme: mainWindow.theme
                                    reduceMotion: appController.reduceMotion
                                    controlHeight: 30
                                    variant: appController.highContrast ? "selected" : "quiet"
                                    text: "고대비"
                                    helpText: "시인성을 극대화한 고대비 모드(Alt+H)"
                                    onClicked: appController.toggleHighContrast()
                                }
                            }
                        }

                        Ui.CqtButton {
                            id: quickActionsBtn
                            objectName: "quickActionsButton"
                            theme: mainWindow.theme
                            reduceMotion: appController.reduceMotion
                            controlHeight: 38
                            implicitWidth: 46
                            variant: quickActionsMenu.opened ? "selected" : "standard"
                            text: ""
                            helpText: "글자 크기, 애니메이션 줄이기, 데이터 폴더, 단축키 안내 열기"
                            onClicked: quickActionsMenu.opened = !quickActionsMenu.opened

                            Row {
                                anchors.centerIn: parent
                                spacing: 4
                                Repeater {
                                    model: 3
                                    Rectangle {
                                        width: 4
                                        height: 4
                                        radius: 2
                                        color: quickActionsMenu.opened ? theme.accent : theme.text_primary
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // ---- Conditional Async Status Banner (Hidden when ready to save screen height) ----
            StateBanner {
                id: statusBanner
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

                        implicitHeight: 46
                        implicitWidth: Math.max(118, pillContent.implicitWidth + 22)
                        radius: height / 2
                        color: tabPill.selected
                               ? theme.selected_panel_strong
                               : (pillMouse.containsMouse ? theme.surface_hover : "transparent")
                        border.width: tabPill.selected ? 1.5 : 0
                        border.color: tabPill.selected ? theme.accent : "transparent"

                        Behavior on color {
                            enabled: !appController.reduceMotion
                            ColorAnimation { duration: 120; easing.type: Easing.OutCubic }
                        }

                        RowLayout {
                            id: pillContent
                            anchors.centerIn: parent
                            spacing: 6

                            Ui.CqtTabIcon {
                                iconName: tabPill.modelData.iconName
                                strokeColor: tabPill.selected ? theme.accent : theme.text_secondary
                                active: tabPill.selected
                                width: 16
                                height: 16
                            }

                            Text {
                                text: tabPill.modelData.stepBadge + " " + tabPill.modelData.shortLabel
                                color: tabPill.selected ? theme.text_primary : theme.text_secondary
                                font.family: theme.sans_font_family
                                font.pixelSize: theme.description_font_px
                                font.bold: tabPill.selected
                            }
                        }

                        ToolTip.visible: pillMouse.containsMouse
                        ToolTip.text: tabPill.modelData.label + " (" + tabPill.modelData.shortcut + ") — " + tabPill.modelData.description
                        ToolTip.delay: 350

                        MouseArea {
                            id: pillMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: appController.selectTab(tabPill.modelData.index)
                        }
                    }
                }
            }
        }

        // ---- Anchored Malbit Quick Actions Menu (keeps children findable by QObject tree) ----
        Ui.CqtQuickActionsMenu {
            id: quickActionsMenu
            controller: appController
            onOpenGuideRequested: guidePopup.open()
        }
    }

    // ---- First-time Guide & Keyboard Shortcuts Modal Dialog ----
    Dialog {
        id: guidePopup
        modal: true
        anchors.centerIn: parent
        width: 580
        padding: 20

        background: Rectangle {
            radius: theme.radius_dialog
            color: theme.surface_elevated
            border.color: theme.border
            border.width: 1
        }

        contentItem: ColumnLayout {
            spacing: theme.spacing_md

            RowLayout {
                Layout.fillWidth: true
                Text {
                    text: "처음 사용하시나요? 6단계 연구 흐름 · 단축키 안내"
                    color: theme.text_primary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.section_title_px
                    font.bold: true
                    Layout.fillWidth: true
                }
                Ui.CqtButton {
                    theme: mainWindow.theme
                    reduceMotion: appController.reduceMotion
                    variant: "quiet"
                    controlHeight: 30
                    text: "닫기"
                    onClicked: guidePopup.close()
                }
            }

            Rectangle {
                Layout.fillWidth: true
                radius: theme.radius_control
                color: theme.surface_sunken
                border.color: theme.border_soft
                border.width: 1
                implicitHeight: flowText.implicitHeight + 20

                Text {
                    id: flowText
                    anchors.fill: parent
                    anchors.margins: 10
                    wrapMode: Text.WordWrap
                    color: theme.text_primary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.description_font_px
                    text: "① 데이터: 종목과 기간을 골라 과거 캔들 스냅샷을 저장합니다.\n"
                          + "② 백테스트: 위 스냅샷을 선택해 전략(매수후보유 / 이평선교차)과 수수료로 수익률을 검증합니다.\n"
                          + "③ 차트·비교: 캔들과 매매 타점, 자산 곡선, 최대 낙폭(MDD)을 GPU 차트로 비교합니다.\n"
                          + "④ AI 리서치: 실험 기록을 보관하고 팩트/루머 분리 근거로 상승·하락·횡보 시나리오를 만듭니다.\n"
                          + "⑤ 블라인드: 미래 가격과 종목명을 가린 채 예측을 먼저 잠그며 실전 감각을 훈련합니다.\n"
                          + "⑥ 모의투자: 100% 가상 지갑과 3중 안전장치(비상 정지 포함)로 전략 신호를 점검합니다."
                }
            }

            Text {
                text: "주요 단축키"
                color: theme.text_secondary
                font.family: theme.sans_font_family
                font.pixelSize: theme.help_font_px
                font.bold: true
            }

            Repeater {
                model: appController.shortcutHints

                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: theme.spacing_sm

                    Ui.CqtTag {
                        theme: mainWindow.theme
                        tone: "accent"
                        text: modelData.shortcut
                    }

                    Text {
                        text: modelData.action + " — " + modelData.description
                        color: theme.text_primary
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.help_font_px
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                    }
                }
            }
        }
    }
}
