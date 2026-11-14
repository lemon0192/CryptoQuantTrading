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

                        // Global Ticker & Timeframe Anchor (TradingView Master Sync)
                        Ui.CqtComboBox {
                            id: globalTickerCombo
                            objectName: "globalTickerCombo"
                            theme: mainWindow.theme
                            implicitWidth: 140
                            implicitHeight: 32
                            model: ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
                            currentIndex: Math.max(0, model.indexOf(appController.cockpit.summary.symbol || "BTCUSDT"))
                            displayText: currentText === "BTCUSDT" ? "₿ BTCUSDT" : (currentText === "ETHUSDT" ? "Ξ ETHUSDT" : "◎ SOLUSDT")
                            onActivated: appController.cockpit.setGlobalContext(currentText, globalTfCombo.currentText)
                        }

                        Ui.CqtComboBox {
                            id: globalTfCombo
                            objectName: "globalTfCombo"
                            theme: mainWindow.theme
                            implicitWidth: 88
                            implicitHeight: 32
                            model: ["1h", "4h", "1d"]
                            currentIndex: Math.max(0, model.indexOf(appController.cockpit.summary.timeframe || "1h"))
                            displayText: currentText === "1h" ? "1시간" : (currentText === "4h" ? "4시간" : "일봉")
                            onActivated: appController.cockpit.setGlobalContext(globalTickerCombo.currentText, currentText)
                        }

                        Ui.CqtButton {
                            id: aiKeyHeaderBtn
                            objectName: "aiKeyHeaderButton"
                            theme: mainWindow.theme
                            reduceMotion: appController.reduceMotion
                            controlHeight: 32
                            variant: "standard"
                            text: "🧠 " + ((appController.cockpit.summary.llm && appController.cockpit.summary.llm.model_name) || "Gemini") + " · 키"
                            helpText: "Gemini / OpenAI / 로컬 Ollama AI 모델 및 API 키를 설정합니다"
                            onClicked: macroCockpitView.openAiSettings()
                        }

                        Item { Layout.fillWidth: true }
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

            // ---- Primary Workspace: One-Screen Macro Cockpit OR Tabbed Views ----
            MacroCockpitView {
                id: macroCockpitView
                objectName: "macroCockpitView"
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: appController.cockpitMode
                controller: appController
            }

            StackLayout {
                id: workspaceStack
                objectName: "workspaceStack"
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: !appController.cockpitMode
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

                // Primary 1-Screen Cockpit Pill
                Rectangle {
                    id: cockpitPill
                    objectName: "cockpitTabPill"
                    readonly property bool selected: appController.cockpitMode
                    implicitHeight: 46
                    implicitWidth: Math.max(146, cockpitPillRow.implicitWidth + 24)
                    radius: height / 2
                    color: selected
                           ? theme.selected_panel_strong
                           : (cockpitMouse.containsMouse ? theme.surface_hover : "transparent")
                    border.width: selected ? 1.5 : 0
                    border.color: selected ? theme.accent : "transparent"

                    RowLayout {
                        id: cockpitPillRow
                        anchors.centerIn: parent
                        spacing: 6
                        Text {
                            text: "① 매크로 상황실"
                            color: cockpitPill.selected ? theme.text_primary : theme.text_secondary
                            font.family: theme.sans_font_family
                            font.pixelSize: theme.description_font_px
                            font.bold: cockpitPill.selected
                        }
                    }

                    ToolTip.visible: cockpitMouse.containsMouse
                    ToolTip.text: "뉴스·통화량·외교 첩보 수집, AI 맥락 판독, AI 참모 채팅, 모의 계좌를 한 화면에서 실행합니다."
                    ToolTip.delay: 350

                    MouseArea {
                        id: cockpitMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: appController.setCockpitMode(true)
                    }
                }

                Repeater {
                    model: appController.workspaceTabs

                    Rectangle {
                        id: tabPill
                        required property var modelData
                        readonly property bool isCoreSimpleTab: modelData.index === 1 || modelData.index === 2
                        readonly property bool selected: !appController.cockpitMode && appController.activeTabIndex === modelData.index

                        visible: appController.advancedMode || isCoreSimpleTab
                        implicitHeight: 46
                        implicitWidth: visible ? Math.max(106, pillContent.implicitWidth + 20) : 0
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

                Rectangle { width: 1; height: 24; color: theme.border_soft }

                Ui.CqtButton {
                    id: advModePill
                    objectName: "advancedModeToggle"
                    theme: mainWindow.theme
                    reduceMotion: appController.reduceMotion
                    controlHeight: 36
                    variant: appController.advancedMode ? "selected" : "quiet"
                    text: appController.advancedMode ? "🔬 고급 모드 ON" : "🔬 고급 연구"
                    helpText: "켜면 데이터 스냅샷·AI 원장·블라인드 훈련·모의투자 감사 상세 탭이 함께 표시됩니다."
                    onClicked: appController.setAdvancedMode(!appController.advancedMode)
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
                    text: "처음 사용하시나요? 매크로 상황실 & 연구 흐름 안내"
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
                    text: "① 매크로 상황실: 상단에서 종목(BTC/ETH/SOL)을 고르고 무료 RSS·유동성 자동 수집, 첩보 1줄 입력, 통화/외교 가중치 조절로 AI 맥락 판단과 모의 계좌 반영을 한 화면에서 실행합니다.\n"
                          + "② 백테스트 · ③ 차트: 필요할 때 과거 캔들 스냅샷으로 전략 수익률과 GPU 차트를 비교합니다.\n"
                          + "🔬 고급 연구 모드: 하단 스위치를 켜면 데이터 스냅샷 관리, 근거 원장, 미래 차단 블라인드 훈련, 상세 모의투자 감사 탭이 추가로 열립니다."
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
