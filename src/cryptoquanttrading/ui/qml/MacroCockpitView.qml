import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CryptoQuantCharts 1.0
import "components" as Ui

Item {
    id: cockpitRoot

    required property var controller
    readonly property var theme: controller.themeTokens
    readonly property var ctrl: controller.cockpit
    readonly property var summary: ctrl.summary
    readonly property var verdict: summary.verdict || ({})
    readonly property var weights: summary.weights || ({"liquidity": 40, "diplomacy": 35, "news": 15, "market": 10, "total": 100})
    readonly property var wallet: summary.wallet || ({"equity_usd": "$10,000.00", "current_weight_pct": 0, "last_bar_change_pct": "0.00%"})
    readonly property var llmInfo: summary.llm || ({"provider": "gemini", "model_name": "gemini-2.5-flash", "has_key": false, "masked_key": ""})

    property var hoverCandleInfo: ({"valid": false})
    property string hoveredPinText: ""
    property real hoverX: -1

    Connections {
        target: ctrl
        function onCockpitChanged() {
            if (weights.liquidity !== undefined) wLiqSlider.value = weights.liquidity
            if (weights.diplomacy !== undefined) wGeoSlider.value = weights.diplomacy
            if (weights.news !== undefined) wNewsSlider.value = weights.news
            if (weights.market !== undefined) wTechSlider.value = weights.market
        }
    }

    function openAiSettings() {
        providerBox.currentIndex = Math.max(0, ["gemini", "openai", "ollama", "fallback"].indexOf(llmInfo.provider || "gemini"))
        modelField.text = llmInfo.model_name || "gemini-2.5-flash"
        endpointField.text = llmInfo.endpoint_url || ""
        secretField.text = ""
        aiConfigDialog.open()
    }

    function domainBadgeLabel(dom) {
        if (dom === "liquidity") return "💧 유동성"
        if (dom === "diplomacy") return "🌐 외교"
        if (dom === "news") return "📰 뉴스"
        return "📈 시장"
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: theme.spacing_sm

        // ---- Top Koyfin-Style 4-Metric Macro Pulse Strip ----
        RowLayout {
            Layout.fillWidth: true
            spacing: theme.spacing_sm

            Ui.CqtMetricTile {
                Layout.fillWidth: true
                theme: cockpitRoot.theme
                label: "💧 통화발행 · 유동성 (M2/RRP)"
                valueText: summary.liquidity_headline || "+3.4% YoY"
                valueColor: theme.positive
                subText: "공식 거시 지표 가중 " + (weights.liquidity || 40) + "%"
            }

            Ui.CqtMetricTile {
                Layout.fillWidth: true
                theme: cockpitRoot.theme
                label: "🌐 외교 · 지정학 리스크"
                valueText: "충돌 첩보 " + (verdict.rumor_conflict_count || 0) + "건"
                valueColor: (verdict.rumor_conflict_count || 0) > 0 ? theme.negative : theme.text_primary
                subText: summary.diplomacy_headline || "지정학 감시 중"
            }

            Ui.CqtMetricTile {
                Layout.fillWidth: true
                theme: cockpitRoot.theme
                label: "📰 거시 · 크립토 뉴스"
                valueText: summary.news_headline || "뉴스 감시"
                valueColor: theme.accent
                subText: "팩트 우선 · 루머 신뢰 할인"
            }

            Ui.CqtMetricTile {
                Layout.fillWidth: true
                theme: cockpitRoot.theme
                label: "🎯 AI 권고 비중 · 레짐"
                valueText: (verdict.target_weight_pct !== undefined ? verdict.target_weight_pct : 35) + "%  ·  " + (verdict.confidence_label || "중립")
                valueColor: (verdict.target_weight_pct || 0) >= 35 ? theme.positive : theme.accent
                subText: verdict.regime_label || "매크로 맥락 종합"
            }
        }

        // ---- 3-Column Cockpit Body ----
        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

            GridLayout {
                width: Math.max(960, cockpitRoot.width - 12)
                columns: 3
                columnSpacing: theme.spacing_md
                rowSpacing: theme.spacing_md

                // ==================== LEFT COLUMN: FEEDS + 1-LINE INTEL + WEIGHTS ====================
                ColumnLayout {
                    Layout.preferredWidth: Math.max(300, Math.floor(parent.width * 0.27))
                    Layout.fillHeight: true
                    Layout.alignment: Qt.AlignTop
                    spacing: theme.spacing_sm

                    Ui.CqtCard {
                        Layout.fillWidth: true
                        theme: cockpitRoot.theme
                        title: "📡 정보 · 첩보 피드"
                        subtitle: "무료 RSS·FRED 지표와 내가 입력한 첩보를 함께 분석합니다."
                        badgeText: ctrl.feedRows.length + "건"

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6

                            Ui.CqtButton {
                                Layout.fillWidth: true
                                theme: cockpitRoot.theme
                                reduceMotion: controller.reduceMotion
                                variant: "primary"
                                controlHeight: 32
                                text: "🔄 최신 RSS·유동성 자동 수집"
                                onClicked: ctrl.refreshAutoFeeds()
                            }
                        }

                        // Filter Chips
                        Flow {
                            Layout.fillWidth: true
                            spacing: 6

                            Repeater {
                                model: [
                                    ({"id": "all", "label": "전체"}),
                                    ({"id": "liquidity", "label": "💧유동성"}),
                                    ({"id": "diplomacy", "label": "🌐외교"}),
                                    ({"id": "news", "label": "📰뉴스"}),
                                    ({"id": "rumor", "label": "🕵️첩보만"})
                                ]

                                Ui.CqtButton {
                                    required property var modelData
                                    theme: cockpitRoot.theme
                                    reduceMotion: controller.reduceMotion
                                    controlHeight: 28
                                    variant: ctrl.feedFilter === modelData.id ? "selected" : "quiet"
                                    text: modelData.label
                                    onClicked: ctrl.setFeedFilter(modelData.id)
                                }
                            }
                        }

                        // 1-Line Quick Intel Entry
                        Rectangle {
                            Layout.fillWidth: true
                            radius: theme.radius_control
                            color: theme.surface_sunken
                            border.color: theme.border_soft
                            border.width: 1
                            implicitHeight: quickIntelCol.implicitHeight + 16

                            ColumnLayout {
                                id: quickIntelCol
                                anchors.fill: parent
                                anchors.margins: 8
                                spacing: 6

                                Ui.CqtTextField {
                                    id: quickIntelInput
                                    Layout.fillWidth: true
                                    theme: cockpitRoot.theme
                                    placeholderText: "첩보나 뉴스 한 줄 입력 (예: 중동 해협 긴장 루머)..."
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 4

                                    Ui.CqtComboBox {
                                        id: intelDomainBox
                                        Layout.fillWidth: true
                                        theme: cockpitRoot.theme
                                        model: ["diplomacy", "liquidity", "news"]
                                        displayText: currentText === "diplomacy" ? "🌐 외교" : (currentText === "liquidity" ? "💧 유동성" : "📰 뉴스")
                                    }

                                    Ui.CqtComboBox {
                                        id: intelKindBox
                                        Layout.fillWidth: true
                                        theme: cockpitRoot.theme
                                        model: ["rumor", "fact"]
                                        displayText: currentText === "rumor" ? "🕵️ 첩보" : "✅ 팩트"
                                    }

                                    Ui.CqtComboBox {
                                        id: intelDirBox
                                        Layout.fillWidth: true
                                        theme: cockpitRoot.theme
                                        model: ["bearish", "bullish"]
                                        displayText: currentText === "bearish" ? "📉 악재" : "📈 호재"
                                    }
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 6

                                    Ui.CqtButton {
                                        theme: cockpitRoot.theme
                                        reduceMotion: controller.reduceMotion
                                        controlHeight: 28
                                        variant: "quiet"
                                        text: "예시 첩보"
                                        onClicked: {
                                            quickIntelInput.text = "[외신 첩보] 주요국 핵심 광물·관세 재협상 중단 루머 (공식 확인 전)"
                                            intelDomainBox.currentIndex = 0
                                            intelKindBox.currentIndex = 0
                                            intelDirBox.currentIndex = 0
                                        }
                                    }

                                    Item { Layout.fillWidth: true }

                                    Ui.CqtButton {
                                        theme: cockpitRoot.theme
                                        reduceMotion: controller.reduceMotion
                                        controlHeight: 28
                                        variant: "primary"
                                        text: "피드 추가 · AI 재분석"
                                        onClicked: {
                                            ctrl.addQuickIntel(
                                                quickIntelInput.text,
                                                intelDomainBox.currentText,
                                                intelKindBox.currentText === "rumor",
                                                intelDirBox.currentText
                                            )
                                            quickIntelInput.text = ""
                                        }
                                    }
                                }
                            }
                        }

                        // Feed List
                        ListView {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 230
                            clip: true
                            spacing: 6
                            model: ctrl.feedRows

                            delegate: Rectangle {
                                required property var modelData
                                width: ListView.view ? ListView.view.width : 280
                                implicitHeight: feedItemCol.implicitHeight + 14
                                radius: 10
                                color: theme.surface_sunken
                                border.color: modelData.is_rumor ? theme.warning : theme.border_soft
                                border.width: 1

                                ColumnLayout {
                                    id: feedItemCol
                                    anchors.fill: parent
                                    anchors.margins: 7
                                    spacing: 4

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 4

                                        Ui.CqtTag {
                                            theme: cockpitRoot.theme
                                            tone: modelData.is_rumor ? "warning" : "positive"
                                            text: modelData.is_rumor ? "🕵️ 첩보" : "✅ 팩트"
                                        }

                                        Ui.CqtTag {
                                            theme: cockpitRoot.theme
                                            tone: "accent"
                                            text: cockpitRoot.domainBadgeLabel(modelData.domain)
                                        }

                                        Item { Layout.fillWidth: true }

                                        Text {
                                            text: modelData.source_name || ""
                                            color: theme.text_secondary
                                            font.family: theme.sans_font_family
                                            font.pixelSize: theme.weak_font_px
                                            elide: Text.ElideRight
                                            Layout.maximumWidth: 120
                                        }
                                    }

                                    Text {
                                        Layout.fillWidth: true
                                        text: modelData.summary || ""
                                        color: theme.text_primary
                                        font.family: theme.sans_font_family
                                        font.pixelSize: theme.help_font_px
                                        wrapMode: Text.WordWrap
                                    }
                                }
                            }
                        }
                    }

                    // Domain Priority Weights
                    Ui.CqtCard {
                        Layout.fillWidth: true
                        theme: cockpitRoot.theme
                        title: "⚖️ 매크로 영역별 가중치"
                        badgeText: (summary.auto_weight_mode ? "AI 자동 · " : "수동 · ") + "총합 " + (weights.total || 100) + "%"

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6

                            Ui.CqtButton {
                                Layout.fillWidth: true
                                theme: cockpitRoot.theme
                                reduceMotion: controller.reduceMotion
                                text: "수동 고정"
                                variant: summary.auto_weight_mode ? "quiet" : "selected"
                                controlHeight: 28
                                onClicked: ctrl.setAutoWeightMode(false)
                            }

                            Ui.CqtButton {
                                Layout.fillWidth: true
                                theme: cockpitRoot.theme
                                reduceMotion: controller.reduceMotion
                                text: "AI 국면 자동"
                                variant: summary.auto_weight_mode ? "selected" : "quiet"
                                controlHeight: 28
                                onClicked: ctrl.setAutoWeightMode(true)
                            }
                        }

                        Text {
                            Layout.fillWidth: true
                            visible: (summary.weight_reason || "").length > 0
                            text: summary.weight_reason || ""
                            color: summary.auto_weight_mode ? theme.accent : theme.text_secondary
                            font.family: theme.sans_font_family
                            font.pixelSize: theme.weak_font_px
                            wrapMode: Text.WordWrap
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4

                            RowLayout {
                                Layout.fillWidth: true
                                Text { text: "💧 통화 · 유동성"; Layout.preferredWidth: 106; color: theme.text_primary; font.pixelSize: theme.help_font_px }
                                Slider { id: wLiqSlider; Layout.fillWidth: true; from: 0; to: 80; stepSize: 5; value: weights.liquidity !== undefined ? weights.liquidity : 40; onMoved: ctrl.setWeights(Math.round(wLiqSlider.value), Math.round(wGeoSlider.value), Math.round(wNewsSlider.value), Math.round(wTechSlider.value)) }
                                Text { text: Math.round(wLiqSlider.value) + "%"; Layout.preferredWidth: 36; horizontalAlignment: Text.AlignRight; color: theme.text_primary; font.family: theme.mono_font_family; font.pixelSize: theme.help_font_px }
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                Text { text: "🌐 외교 · 지정학"; Layout.preferredWidth: 106; color: theme.text_primary; font.pixelSize: theme.help_font_px }
                                Slider { id: wGeoSlider; Layout.fillWidth: true; from: 0; to: 80; stepSize: 5; value: weights.diplomacy !== undefined ? weights.diplomacy : 35; onMoved: ctrl.setWeights(Math.round(wLiqSlider.value), Math.round(wGeoSlider.value), Math.round(wNewsSlider.value), Math.round(wTechSlider.value)) }
                                Text { text: Math.round(wGeoSlider.value) + "%"; Layout.preferredWidth: 36; horizontalAlignment: Text.AlignRight; color: theme.text_primary; font.family: theme.mono_font_family; font.pixelSize: theme.help_font_px }
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                Text { text: "📰 거시 · 뉴스"; Layout.preferredWidth: 106; color: theme.text_primary; font.pixelSize: theme.help_font_px }
                                Slider { id: wNewsSlider; Layout.fillWidth: true; from: 0; to: 80; stepSize: 5; value: weights.news !== undefined ? weights.news : 15; onMoved: ctrl.setWeights(Math.round(wLiqSlider.value), Math.round(wGeoSlider.value), Math.round(wNewsSlider.value), Math.round(wTechSlider.value)) }
                                Text { text: Math.round(wNewsSlider.value) + "%"; Layout.preferredWidth: 36; horizontalAlignment: Text.AlignRight; color: theme.text_primary; font.family: theme.mono_font_family; font.pixelSize: theme.help_font_px }
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                Text { text: "📈 가격 추세"; Layout.preferredWidth: 106; color: theme.text_primary; font.pixelSize: theme.help_font_px }
                                Slider { id: wTechSlider; Layout.fillWidth: true; from: 0; to: 80; stepSize: 5; value: weights.market !== undefined ? weights.market : 10; onMoved: ctrl.setWeights(Math.round(wLiqSlider.value), Math.round(wGeoSlider.value), Math.round(wNewsSlider.value), Math.round(wTechSlider.value)) }
                                Text { text: Math.round(wTechSlider.value) + "%"; Layout.preferredWidth: 36; horizontalAlignment: Text.AlignRight; color: theme.text_primary; font.family: theme.mono_font_family; font.pixelSize: theme.help_font_px }
                            }
                        }
                    }
                }

                // ==================== CENTER COLUMN: GPU CHART + FACT vs RUMOR CONTEXT ====================
                ColumnLayout {
                    Layout.preferredWidth: Math.max(380, Math.floor(parent.width * 0.43))
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.alignment: Qt.AlignTop
                    spacing: theme.spacing_sm

                    Ui.CqtCard {
                        Layout.fillWidth: true
                        theme: cockpitRoot.theme
                        title: "📈 " + (summary.symbol || "BTCUSDT") + " (" + (summary.timeframe || "1h") + ") · 매크로 이벤트 핀 차트"
                        subtitle: "Bybit 실시간 시세와 매크로 팩트/첩보 발생 시점을 함께 확인합니다."

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            Ui.CqtTag {
                                theme: cockpitRoot.theme
                                tone: summary.price_positive ? "positive" : "negative"
                                text: (summary.latest_price || "$91,420") + " (" + (summary.price_change_pct || "+0.00%") + ")"
                            }
                            Ui.CqtTag {
                                theme: cockpitRoot.theme
                                tone: summary.is_demo_data ? "warning" : "accent"
                                text: summary.data_origin_label || "⚠️ DEMO (가상)"
                            }
                            Item { Layout.fillWidth: true }
                            Ui.CqtButton {
                                theme: cockpitRoot.theme
                                reduceMotion: controller.reduceMotion
                                controlHeight: 28
                                text: "🌐 Bybit 최신 시세 동기화"
                                onClicked: ctrl.fetchLiveCandles()
                            }
                        }

                        Text {
                            visible: (summary.data_load_error || "").length > 0
                            Layout.fillWidth: true
                            text: "⚠️ " + (summary.data_load_error || "")
                            color: theme.warning
                            font.pixelSize: theme.weak_font_px
                            wrapMode: Text.WordWrap
                        }

                        Rectangle {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 225
                            color: theme.surface_sunken
                            border.color: theme.border_soft
                            border.width: 1
                            radius: theme.radius_control

                            FinancialPlotItem {
                                id: cockpitCandlePlot
                                objectName: "cockpitCandlePlot"
                                anchors.fill: parent
                                plotKind: "candles"
                                positiveColor: theme.positive
                                negativeColor: theme.negative
                                lineColor: theme.accent
                                Component.onCompleted: ctrl.bindPlot(cockpitCandlePlot)
                            }

                            // Event Pins Overlay
                            Repeater {
                                model: ctrl.macroPins
                                Rectangle {
                                    required property var modelData
                                    x: Math.max(8, Math.min(parent.width - 32, modelData.x_ratio * parent.width - 12))
                                    y: 10
                                    width: 24
                                    height: 24
                                    radius: 12
                                    color: modelData.is_rumor ? theme.warning_soft : theme.positive_soft
                                    border.color: modelData.is_rumor ? theme.warning : theme.positive
                                    border.width: 1

                                    Text {
                                        anchors.centerIn: parent
                                        text: modelData.icon
                                        font.pixelSize: 12
                                    }

                                    MouseArea {
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        onEntered: cockpitRoot.hoveredPinText = "[" + modelData.source_name + "] " + modelData.summary
                                        onExited: cockpitRoot.hoveredPinText = ""
                                    }
                                }
                            }

                            MouseArea {
                                anchors.fill: parent
                                acceptedButtons: Qt.NoButton
                                hoverEnabled: true
                                onPositionChanged: function(mouse) {
                                    cockpitRoot.hoverX = mouse.x
                                    cockpitRoot.hoverCandleInfo = cockpitCandlePlot.lookupAtX(mouse.x)
                                }
                                onExited: {
                                    cockpitRoot.hoverX = -1
                                    cockpitRoot.hoverCandleInfo = ({"valid": false})
                                }
                            }
                        }

                        Text {
                            Layout.fillWidth: true
                            color: cockpitRoot.hoveredPinText.length > 0 ? theme.warning : theme.text_secondary
                            font.family: theme.mono_font_family
                            font.pixelSize: theme.weak_font_px
                            elide: Text.ElideRight
                            text: cockpitRoot.hoveredPinText.length > 0
                                  ? ("📌 " + cockpitRoot.hoveredPinText)
                                  : (cockpitRoot.hoverCandleInfo.valid
                                     ? ("시가 " + cockpitRoot.hoverCandleInfo.open + " · 고가 " + cockpitRoot.hoverCandleInfo.high + " · 저가 " + cockpitRoot.hoverCandleInfo.low + " · 종가 " + cockpitRoot.hoverCandleInfo.close)
                                     : "차트 위에 마우스를 올리면 캔들 가격과 매크로 이벤트 메모가 표시됩니다.")
                        }
                    }

                    // Fact vs Rumor AI Synthesis Card
                    Ui.CqtCard {
                        Layout.fillWidth: true
                        theme: cockpitRoot.theme
                        title: "🧠 AI 맥락 판독: 확정 정보 vs 미확인 첩보"
                        badgeText: verdict.model_label || "Gemini"

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            Text {
                                Layout.fillWidth: true
                                text: verdict.narrative || ""
                                color: theme.text_primary
                                font.family: theme.sans_font_family
                                font.pixelSize: theme.description_font_px
                                wrapMode: Text.WordWrap
                            }
                        }

                        Text {
                            visible: (summary.ai_status_note || "").length > 0
                            Layout.fillWidth: true
                            text: "ℹ️ " + (summary.ai_status_note || "")
                            color: theme.warning
                            font.pixelSize: theme.weak_font_px
                            wrapMode: Text.WordWrap
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8

                            // Confirmed Facts Column
                            Rectangle {
                                Layout.fillWidth: true
                                radius: 10
                                color: theme.positive_soft
                                border.color: theme.positive
                                border.width: 1
                                implicitHeight: factCol.implicitHeight + 14

                                ColumnLayout {
                                    id: factCol
                                    anchors.fill: parent
                                    anchors.margins: 8
                                    spacing: 4

                                    Text { text: "✅ 확정 정보 (신뢰 100%)"; color: theme.positive; font.bold: true; font.pixelSize: theme.help_font_px }
                                    Repeater {
                                        model: verdict.fact_summaries || []
                                        Text {
                                            required property var modelData
                                            Layout.fillWidth: true
                                            text: "• " + modelData
                                            color: theme.text_primary
                                            font.pixelSize: theme.weak_font_px
                                            wrapMode: Text.WordWrap
                                        }
                                    }
                                }
                            }

                            // Unconfirmed Rumors Column
                            Rectangle {
                                Layout.fillWidth: true
                                radius: 10
                                color: theme.warning_soft
                                border.color: theme.warning
                                border.width: 1
                                implicitHeight: rumorCol.implicitHeight + 14

                                ColumnLayout {
                                    id: rumorCol
                                    anchors.fill: parent
                                    anchors.margins: 8
                                    spacing: 4

                                    Text { text: "🕵️ 미확인 첩보 (45% 할인 + 꼬리위험)"; color: theme.warning; font.bold: true; font.pixelSize: theme.help_font_px }
                                    Repeater {
                                        model: verdict.rumor_summaries || []
                                        Text {
                                            required property var modelData
                                            Layout.fillWidth: true
                                            text: "• " + modelData
                                            color: theme.text_primary
                                            font.pixelSize: theme.weak_font_px
                                            wrapMode: Text.WordWrap
                                        }
                                    }
                                    Text {
                                        visible: (verdict.rumor_summaries || []).length === 0
                                        text: "• 현재 등록된 미확인 첩보 없음"
                                        color: theme.text_secondary
                                        font.pixelSize: theme.weak_font_px
                                    }
                                }
                            }
                        }

                        // Domain Contribution Bars
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 5
                            Repeater {
                                model: verdict.domain_contributions || []
                                RowLayout {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    spacing: 8

                                    Text {
                                        text: modelData.label
                                        Layout.preferredWidth: 106
                                        color: theme.text_secondary
                                        font.pixelSize: theme.weak_font_px
                                    }

                                    Rectangle {
                                        Layout.fillWidth: true
                                        height: 8
                                        radius: 4
                                        color: theme.surface_sunken
                                        Rectangle {
                                            height: parent.height
                                            radius: 4
                                            width: Math.min(parent.width, Math.max(4, Math.abs(modelData.contribution_pt) / 40.0 * parent.width))
                                            color: modelData.contribution_pt >= 0 ? theme.positive : theme.negative
                                        }
                                    }

                                    Text {
                                        text: (modelData.contribution_pt >= 0 ? "+" : "") + modelData.contribution_pt
                                        Layout.preferredWidth: 44
                                        horizontalAlignment: Text.AlignRight
                                        color: modelData.contribution_pt >= 0 ? theme.positive : theme.negative
                                        font.family: theme.mono_font_family
                                        font.pixelSize: theme.weak_font_px
                                        font.bold: true
                                    }
                                }
                            }
                        }

                        Rectangle {
                            Layout.fillWidth: true
                            radius: 8
                            color: theme.negative_soft
                            border.color: theme.negative
                            border.width: 1
                            implicitHeight: invText.implicitHeight + 12
                            Text {
                                id: invText
                                anchors.fill: parent
                                anchors.margins: 6
                                wrapMode: Text.WordWrap
                                color: theme.text_primary
                                font.pixelSize: theme.weak_font_px
                                text: "🚨 무효화(손절) 기준: " + (verdict.invalidation_rule || "")
                            }
                        }
                    }
                }

                // ==================== RIGHT COLUMN: AI COPILOT + FREQUI PAPER WALLET ====================
                ColumnLayout {
                    Layout.preferredWidth: Math.max(300, Math.floor(parent.width * 0.28))
                    Layout.fillHeight: true
                    Layout.alignment: Qt.AlignTop
                    spacing: theme.spacing_sm

                    // OpenBB AI Copilot
                    Ui.CqtCard {
                        Layout.fillWidth: true
                        theme: cockpitRoot.theme
                        title: "💬 AI 매크로 참모 (Copilot)"
                        subtitle: "루머 진위 가정이나 비중 변경을 자연어로 지시하세요."
                        badgeText: llmInfo.provider ? llmInfo.provider.toUpperCase() : "GEMINI"

                        ListView {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 245
                            clip: true
                            spacing: 6
                            model: ctrl.copilotHistory

                            delegate: Rectangle {
                                required property var modelData
                                width: ListView.view ? ListView.view.width : 280
                                implicitHeight: msgTxt.implicitHeight + 14
                                radius: 10
                                color: modelData.role === "user" ? theme.accent_soft : theme.surface_sunken
                                border.color: modelData.role === "user" ? theme.accent : theme.border_soft
                                border.width: 1

                                Text {
                                    id: msgTxt
                                    anchors.fill: parent
                                    anchors.margins: 7
                                    wrapMode: Text.WordWrap
                                    color: theme.text_primary
                                    font.family: theme.sans_font_family
                                    font.pixelSize: theme.help_font_px
                                    text: (modelData.role === "ai" ? "🧠 " : "나: ") + modelData.text
                                }
                            }
                        }

                        Flow {
                            Layout.fillWidth: true
                            spacing: 5
                            Repeater {
                                model: ["루머가 거짓이면?", "외교 더 보수적으로", "핵심 위험은?"]
                                Ui.CqtButton {
                                    required property var modelData
                                    theme: cockpitRoot.theme
                                    reduceMotion: controller.reduceMotion
                                    controlHeight: 26
                                    variant: "quiet"
                                    text: modelData
                                    onClicked: ctrl.askCopilot(modelData)
                                }
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            Ui.CqtTextField {
                                id: copilotInput
                                Layout.fillWidth: true
                                theme: cockpitRoot.theme
                                placeholderText: "AI 참모에게 질문 또는 가중치 조정 지시..."
                                onAccepted: {
                                    ctrl.askCopilot(copilotInput.text)
                                    copilotInput.text = ""
                                }
                            }
                            Ui.CqtButton {
                                theme: cockpitRoot.theme
                                reduceMotion: controller.reduceMotion
                                variant: "primary"
                                controlHeight: 34
                                text: "질문"
                                onClicked: {
                                    ctrl.askCopilot(copilotInput.text)
                                    copilotInput.text = ""
                                }
                            }
                        }
                    }

                    // FreqUI Paper Wallet & RiskGate Console
                    Ui.CqtCard {
                        Layout.fillWidth: true
                        theme: cockpitRoot.theme
                        title: "💼 모의 계좌 · RiskGate"
                        badgeText: summary.emergency_stop_active ? "비상 정지 중" : "승인 가능"
                        badgeBg: summary.emergency_stop_active ? theme.negative_soft : theme.positive_soft
                        badgeFg: summary.emergency_stop_active ? theme.negative : theme.positive

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            Ui.CqtMetricTile {
                                Layout.fillWidth: true
                                theme: cockpitRoot.theme
                                label: "총 모의 자산"
                                valueText: wallet.equity_usd || "$10,000"
                            }
                            Ui.CqtMetricTile {
                                Layout.fillWidth: true
                                theme: cockpitRoot.theme
                                label: "현재 비중"
                                valueText: (wallet.current_weight_pct || 0) + "%"
                                valueColor: theme.accent
                            }
                            Ui.CqtMetricTile {
                                Layout.fillWidth: true
                                theme: cockpitRoot.theme
                                label: "AI 권고"
                                valueText: (verdict.target_weight_pct !== undefined ? verdict.target_weight_pct : 35) + "%"
                                valueColor: theme.positive
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            Ui.CqtButton {
                                Layout.fillWidth: true
                                theme: cockpitRoot.theme
                                reduceMotion: controller.reduceMotion
                                variant: "primary"
                                controlHeight: 34
                                text: "✅ AI 권고대로 반영"
                                onClicked: ctrl.applyRecommendedWeight()
                            }
                            Ui.CqtButton {
                                theme: cockpitRoot.theme
                                reduceMotion: controller.reduceMotion
                                controlHeight: 34
                                text: "▶ 1봉"
                                onClicked: ctrl.stepSimulatedBar()
                            }
                            Ui.CqtButton {
                                theme: cockpitRoot.theme
                                reduceMotion: controller.reduceMotion
                                variant: "danger"
                                controlHeight: 34
                                text: summary.emergency_stop_active ? "🔓 해제" : "🛑 정지"
                                onClicked: ctrl.toggleEmergencyStop()
                            }
                        }

                        Repeater {
                            model: ctrl.auditLogs.slice(0, 4)
                            Text {
                                required property var modelData
                                Layout.fillWidth: true
                                elide: Text.ElideRight
                                font.pixelSize: theme.weak_font_px
                                color: modelData.status === "차단됨" ? theme.negative : theme.text_secondary
                                text: "• [" + modelData.status + "] " + modelData.detail
                            }
                        }
                    }
                }
            }
        }
    }

    // ---- AI Provider & API Key Modal (1-B) ----
    Dialog {
        id: aiConfigDialog
        modal: true
        anchors.centerIn: parent
        width: 480
        padding: 18

        background: Rectangle {
            radius: theme.radius_dialog
            color: theme.surface_elevated
            border.color: theme.border
            border.width: 1
        }

        contentItem: ColumnLayout {
            spacing: theme.spacing_sm

            Text {
                text: "🔑 AI 두뇌 · API 키 설정 (리서치 전용)"
                color: theme.text_primary
                font.family: theme.sans_font_family
                font.pixelSize: theme.section_title_px
                font.bold: true
            }
            Text {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: "거래소 주문 키가 아닌, 뉴스·유동성·외교 맥락 분석에 사용할 LLM 모델 설정입니다."
                color: theme.text_secondary
                font.pixelSize: theme.weak_font_px
            }

            Text { text: "AI 제공자"; color: theme.text_secondary; font.pixelSize: theme.weak_font_px }
            Ui.CqtComboBox {
                id: providerBox
                Layout.fillWidth: true
                theme: cockpitRoot.theme
                model: ["gemini", "openai", "ollama", "fallback"]
                displayText: currentText === "gemini" ? "Google Gemini API"
                             : (currentText === "openai" ? "OpenAI API"
                             : (currentText === "ollama" ? "로컬 Ollama (무료)" : "오프라인 매크로 가중치 엔진"))
                onActivated: {
                    if (currentText === "gemini") {
                        modelField.text = "gemini-2.5-flash"
                        endpointField.text = "https://generativelanguage.googleapis.com/v1beta"
                    } else if (currentText === "openai") {
                        modelField.text = "gpt-4.1-mini"
                        endpointField.text = "https://api.openai.com/v1/chat/completions"
                    } else if (currentText === "ollama") {
                        modelField.text = "qwen2.5:7b-instruct"
                        endpointField.text = "http://127.0.0.1:11434/api/generate"
                    } else {
                        modelField.text = "macro-weighted-v1"
                        endpointField.text = ""
                    }
                }
            }

            Text { text: "모델 이름"; color: theme.text_secondary; font.pixelSize: theme.weak_font_px }
            Ui.CqtTextField { id: modelField; Layout.fillWidth: true; theme: cockpitRoot.theme }

            Text { text: "API 엔드포인트"; color: theme.text_secondary; font.pixelSize: theme.weak_font_px }
            Ui.CqtTextField { id: endpointField; Layout.fillWidth: true; theme: cockpitRoot.theme }

            Text {
                visible: providerBox.currentText === "gemini" || providerBox.currentText === "openai"
                text: "LLM API 키 (로컬 전용 설정 파일에만 보관 · 비워두면 기존 키 또는 환경변수 사용)"
                color: theme.text_secondary
                font.pixelSize: theme.weak_font_px
            }
            Ui.CqtTextField {
                id: secretField
                visible: providerBox.currentText === "gemini" || providerBox.currentText === "openai"
                Layout.fillWidth: true
                theme: cockpitRoot.theme
                echoMode: TextInput.Password
                placeholderText: llmInfo.has_key ? ("저장됨: " + llmInfo.masked_key) : "API 키 입력..."
            }

            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                Ui.CqtButton {
                    theme: cockpitRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: "quiet"
                    text: "취소"
                    onClicked: aiConfigDialog.close()
                }
                Ui.CqtButton {
                    theme: cockpitRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: "primary"
                    text: "저장 및 적용"
                    onClicked: {
                        ctrl.configureLlm(
                            providerBox.currentText,
                            modelField.text,
                            endpointField.text,
                            secretField.text
                        )
                        aiConfigDialog.close()
                    }
                }
            }
        }
    }
}
