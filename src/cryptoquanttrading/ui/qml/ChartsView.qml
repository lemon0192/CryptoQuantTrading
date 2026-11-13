import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CryptoQuantCharts 1.0
import "components" as Ui

Item {
    id: chartsRoot
    required property var controller
    readonly property var chartsCtrl: controller.charts
    readonly property var theme: controller.themeTokens

    property real hoverX: -1
    property var hoverInfo: ({"valid": false})
    property string equityHoverValue: ""

    function translateWarning(rawWarning) {
        var text = String(rawWarning || "")
        if (text.indexOf("different snapshots") >= 0)
            return "서로 다른 시세 스냅샷 비교 (기간 차이 주의)"
        if (text.indexOf("different initial capital") >= 0)
            return "초기 자본금이 달라 절대 금액보다 수익률(%) 위주로 비교하세요"
        if (text.indexOf("different fee/slippage") >= 0)
            return "수수료·슬리피지 설정이 서로 다릅니다"
        return text
    }

    function formattedWarnings() {
        var list = chartsCtrl.comparisonWarnings || []
        var out = []
        for (var i = 0; i < list.length; ++i)
            out.push(translateWarning(list[i]))
        return out.join("  ·  ")
    }

    Component.onCompleted: chartsCtrl.bindPlots(candlePlot, equityPlot, drawdownPlot)

    ColumnLayout {
        anchors.fill: parent
        spacing: theme.spacing_sm

        // ---- Toolbar & Performance Readout Card ----
        Ui.CqtCard {
            Layout.fillWidth: true
            theme: chartsRoot.theme
            cardPadding: theme.spacing_md
            headerSpacing: 0

            RowLayout {
                Layout.fillWidth: true
                spacing: theme.spacing_md

                ColumnLayout {
                    spacing: 2
                    Text {
                        text: "고속 GPU 차트 · 다중 전략 성과 비교"
                        color: theme.text_primary
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.panel_title_px
                        font.bold: true
                    }
                    Text {
                        objectName: "chartsLedgerSummaryText"
                        text: "최종 자산 " + chartsCtrl.latestEquityText
                              + "  ·  수익률 " + chartsCtrl.cumulativeReturnText
                              + "  ·  최대 낙폭 " + chartsCtrl.maxDrawdownText
                              + "  ·  표시 봉 " + chartsCtrl.visibleBarRangeText
                        color: theme.accent
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.help_font_px
                    }
                }

                Item { Layout.fillWidth: true }

                Ui.CqtButton { theme: chartsRoot.theme; reduceMotion: controller.reduceMotion; controlHeight: 32; variant: "quiet"; text: "◀ 이전"; helpText: "과거 구간으로 차트를 왼쪽 이동합니다"; onClicked: chartsCtrl.panBars(-20) }
                Ui.CqtButton { theme: chartsRoot.theme; reduceMotion: controller.reduceMotion; controlHeight: 32; variant: "quiet"; text: "다음 ▶"; helpText: "최신 구간으로 차트를 오른쪽 이동합니다"; onClicked: chartsCtrl.panBars(20) }
                Ui.CqtButton { theme: chartsRoot.theme; reduceMotion: controller.reduceMotion; controlHeight: 32; variant: "standard"; text: "확대 +"; helpText: "더 적은 봉을 크게 확대해 봅니다"; onClicked: chartsCtrl.zoomFactor(0.7) }
                Ui.CqtButton { theme: chartsRoot.theme; reduceMotion: controller.reduceMotion; controlHeight: 32; variant: "standard"; text: "축소 -"; helpText: "더 넓은 기간의 봉을 한눈에 봅니다"; onClicked: chartsCtrl.zoomFactor(1.4) }
                Ui.CqtButton { theme: chartsRoot.theme; reduceMotion: controller.reduceMotion; controlHeight: 32; variant: "selected"; text: "전체 보기"; helpText: "확대·이동을 초기화하고 전체 백테스트 구간을 표시합니다"; onClicked: chartsCtrl.resetZoom() }
            }
        }

        // ---- Candlestick + Trade Markers SceneGraph Plot ----
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredHeight: 290
            color: theme.surface_sunken
            border.color: theme.border_soft
            border.width: 1
            radius: theme.radius_px
            clip: true

            FinancialPlotItem {
                id: candlePlot
                objectName: "gpuCandlePlot"
                anchors.fill: parent
                plotKind: "candles"
                positiveColor: theme.positive
                negativeColor: theme.negative
                lineColor: theme.accent
            }

            Ui.CqtEmptyState {
                visible: chartsCtrl.activeRunId.length === 0
                anchors.fill: parent
                theme: chartsRoot.theme
                reduceMotion: controller.reduceMotion
                badgeSymbol: "C"
                title: "표시할 백테스트 차트가 아직 없습니다"
                description: "'전략 백테스트' 화면에서 시뮬레이션을 1회 실행하면 이곳에 캔들·매매 타점·자산 곡선이 자동으로 그려집니다."
                actionText: "전략 백테스트로 이동 →"
                onActionClicked: controller.selectTab(1)
            }

            Rectangle {
                visible: chartsRoot.hoverX >= 0 && chartsCtrl.activeRunId.length > 0
                x: chartsRoot.hoverX
                width: 1
                height: parent.height
                color: theme.text_secondary
                opacity: 0.55
            }

            Rectangle {
                visible: chartsRoot.hoverInfo.valid === true
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.margins: 10
                radius: 10
                color: theme.surface_raised
                border.color: theme.border
                border.width: 1
                implicitWidth: hudTxt.implicitWidth + 18
                implicitHeight: hudTxt.implicitHeight + 10

                Text {
                    id: hudTxt
                    anchors.centerIn: parent
                    text: chartsRoot.hoverInfo.valid
                          ? ("시가 " + chartsRoot.hoverInfo.open
                             + "  ·  고가 " + chartsRoot.hoverInfo.high
                             + "  ·  저가 " + chartsRoot.hoverInfo.low
                             + "  ·  종가 " + chartsRoot.hoverInfo.close)
                          : ""
                    color: theme.text_primary
                    font.family: theme.mono_font_family
                    font.pixelSize: theme.help_font_px
                }
            }

            MouseArea {
                anchors.fill: parent
                enabled: chartsCtrl.activeRunId.length > 0
                hoverEnabled: true
                onPositionChanged: function(mouse) {
                    chartsRoot.hoverX = mouse.x
                    chartsRoot.hoverInfo = candlePlot.lookupAtX(mouse.x)
                    var eqInfo = equityPlot.lookupAtX(mouse.x)
                    chartsRoot.equityHoverValue = eqInfo.valid ? eqInfo.value : ""
                }
                onExited: {
                    chartsRoot.hoverX = -1
                    chartsRoot.hoverInfo = ({"valid": false})
                    chartsRoot.equityHoverValue = ""
                }
            }
        }

        // ---- Equity & Drawdown Split GPU Plots ----
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 156
            spacing: theme.spacing_sm

            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                color: theme.surface_sunken
                border.color: theme.border_soft
                border.width: 1
                radius: theme.radius_px

                FinancialPlotItem {
                    id: equityPlot
                    objectName: "gpuEquityPlot"
                    anchors.fill: parent
                    plotKind: "equity"
                    lineColor: theme.accent
                }

                Rectangle {
                    anchors.top: parent.top
                    anchors.left: parent.left
                    anchors.margins: 8
                    radius: 8
                    color: theme.surface
                    opacity: 0.88
                    implicitWidth: eqHdrTxt.implicitWidth + 12
                    implicitHeight: eqHdrTxt.implicitHeight + 6

                    Text {
                        id: eqHdrTxt
                        anchors.centerIn: parent
                        text: chartsRoot.equityHoverValue
                              ? ("자산 곡선 (" + chartsRoot.equityHoverValue + ")")
                              : ("자산 곡선 (Equity) · 최종 " + chartsCtrl.latestEquityText)
                        color: theme.text_secondary
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.weak_font_px
                        font.bold: true
                    }
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                color: theme.surface_sunken
                border.color: theme.border_soft
                border.width: 1
                radius: theme.radius_px

                FinancialPlotItem {
                    id: drawdownPlot
                    objectName: "gpuDrawdownPlot"
                    anchors.fill: parent
                    plotKind: "drawdown"
                    negativeColor: theme.negative
                }

                Rectangle {
                    anchors.top: parent.top
                    anchors.left: parent.left
                    anchors.margins: 8
                    radius: 8
                    color: theme.surface
                    opacity: 0.88
                    implicitWidth: ddHdrTxt.implicitWidth + 12
                    implicitHeight: ddHdrTxt.implicitHeight + 6

                    Text {
                        id: ddHdrTxt
                        anchors.centerIn: parent
                        text: "고점 대비 낙폭 (%) · MDD " + chartsCtrl.maxDrawdownText
                        color: theme.text_secondary
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.weak_font_px
                        font.bold: true
                    }
                }
            }
        }

        // ---- Multi-Strategy Comparison Table ----
        Ui.CqtCard {
            Layout.fillWidth: true
            Layout.preferredHeight: 152
            theme: chartsRoot.theme
            cardPadding: theme.spacing_md
            headerSpacing: 6

            RowLayout {
                Layout.fillWidth: true
                spacing: theme.spacing_sm

                Text {
                    text: "실행 이력 & 전략 성과 비교 (총 " + chartsCtrl.comparisonRows.length + "건 — 클릭 시 차트 전환)"
                    color: theme.text_primary
                    font.family: theme.sans_font_family
                    font.bold: true
                    font.pixelSize: theme.description_font_px
                }
                Item { Layout.fillWidth: true }

                Rectangle {
                    visible: chartsCtrl.comparisonWarnings.length > 0
                    radius: height / 2
                    color: theme.warning_soft
                    border.color: theme.warning
                    border.width: 1
                    implicitHeight: 24
                    implicitWidth: warnTxt.implicitWidth + 16

                    Text {
                        id: warnTxt
                        objectName: "comparisonWarningText"
                        visible: chartsCtrl.comparisonWarnings.length > 0
                        anchors.centerIn: parent
                        text: chartsRoot.formattedWarnings()
                        color: theme.warning
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.weak_font_px
                        font.bold: true
                    }
                }
            }

            ListView {
                id: cmpList
                objectName: "comparisonListView"
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 4
                model: chartsCtrl.comparisonRows

                delegate: Rectangle {
                    required property var modelData
                    readonly property bool selected: chartsCtrl.activeRunId === modelData.run_id
                    width: cmpList.width
                    height: 32
                    radius: 10
                    color: selected
                           ? theme.selected_panel
                           : (cmpHover.containsMouse ? theme.surface_hover : theme.surface_sunken)
                    border.color: selected ? theme.accent : theme.border_soft
                    border.width: selected ? 1.5 : 1

                    MouseArea {
                        id: cmpHover
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: chartsCtrl.selectRun(modelData.run_id)
                    }

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 10
                        anchors.rightMargin: 10
                        spacing: 10

                        Text { text: modelData.run_id + "  [" + String(modelData.snapshot_id).slice(0, 10) + "]"; Layout.preferredWidth: 210; color: theme.text_primary; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px; font.bold: selected; elide: Text.ElideRight }
                        Text { text: "자산 " + modelData.final_equity; Layout.fillWidth: true; color: theme.text_primary; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px }
                        Text { text: "수익률 " + modelData.cumulative_return_pct; Layout.fillWidth: true; color: theme.accent; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px }
                        Text { text: "낙폭 " + modelData.max_drawdown_pct; Layout.fillWidth: true; color: theme.warning; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px }
                        Text { text: "샤프 " + modelData.sharpe_ratio; Layout.fillWidth: true; color: theme.text_secondary; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px }
                        Text { text: "매매 " + modelData.completed_trade_count + "건"; Layout.preferredWidth: 74; horizontalAlignment: Text.AlignRight; color: theme.text_secondary; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px }
                    }
                }
            }
        }
    }
}
