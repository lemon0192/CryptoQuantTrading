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

    function fmtDec(val, digits) {
        if (val === undefined || val === null || val === "" || val === "-")
            return "-"
        var n = Number(val)
        return isFinite(n) ? n.toFixed(digits) : String(val)
    }

    function translateWarning(msg) {
        var s = String(msg || "")
        if (s.indexOf("different snapshots") >= 0)
            return "서로 다른 스냅샷(종목·기간) 간 비교가 포함되어 있습니다"
        if (s.indexOf("initial capital") >= 0 || s.indexOf("initial cash") >= 0)
            return "초기 자본금 설정이 다른 실행이 섞여 있습니다"
        if (s.indexOf("fee") >= 0 || s.indexOf("slippage") >= 0)
            return "수수료 또는 슬리피지 가정치가 다른 실행입니다"
        return s
    }

    function formattedWarnings() {
        var arr = chartsCtrl.comparisonWarnings || []
        var out = []
        for (var i = 0; i < arr.length; i++)
            out.push(translateWarning(arr[i]))
        return out.join(" · ")
    }

    Component.onCompleted: chartsCtrl.bindPlots(candlePlot, equityPlot, drawdownPlot)

    Ui.CqtSplitPane {
        anchors.fill: parent
        theme: chartsRoot.theme
        reduceMotion: controller.reduceMotion
        splitRatio: 0.68
        defaultRatio: 0.68
        minLeftWidth: 460
        minRightWidth: 300

        // ---- Left Pane: GPU Charts Canvas & Navigation Toolbar ----
        leftData: ColumnLayout {
            anchors.fill: parent
            spacing: theme.spacing_sm

            // Compact Chart Toolbar Card
            Ui.CqtCard {
                Layout.fillWidth: true
                theme: chartsRoot.theme
                cardPadding: theme.spacing_md
                headerSpacing: 6

                RowLayout {
                    Layout.fillWidth: true
                    spacing: theme.spacing_xs

                    Ui.CqtButton {
                        theme: chartsRoot.theme
                        reduceMotion: controller.reduceMotion
                        variant: "standard"
                        controlHeight: 32
                        text: "◀ 이전"
                        enabled: chartsCtrl.activeRunId.length > 0
                        helpText: "과거 구간으로 이동합니다"
                        onClicked: chartsCtrl.panBars(-20)
                    }
                    Ui.CqtButton {
                        theme: chartsRoot.theme
                        reduceMotion: controller.reduceMotion
                        variant: "standard"
                        controlHeight: 32
                        text: "다음 ▶"
                        enabled: chartsCtrl.activeRunId.length > 0
                        helpText: "최근 구간으로 이동합니다"
                        onClicked: chartsCtrl.panBars(20)
                    }
                    Ui.CqtButton {
                        theme: chartsRoot.theme
                        reduceMotion: controller.reduceMotion
                        variant: "standard"
                        controlHeight: 32
                        text: "확대 +"
                        enabled: chartsCtrl.activeRunId.length > 0
                        helpText: "봉을 더 크게 확대해 봅니다"
                        onClicked: chartsCtrl.zoomFactor(0.65)
                    }
                    Ui.CqtButton {
                        theme: chartsRoot.theme
                        reduceMotion: controller.reduceMotion
                        variant: "standard"
                        controlHeight: 32
                        text: "축소 -"
                        enabled: chartsCtrl.activeRunId.length > 0
                        helpText: "더 넓은 기간을 한눈에 봅니다"
                        onClicked: chartsCtrl.zoomFactor(1.45)
                    }
                    Ui.CqtButton {
                        theme: chartsRoot.theme
                        reduceMotion: controller.reduceMotion
                        variant: "quiet"
                        controlHeight: 32
                        text: "전체 보기"
                        enabled: chartsCtrl.activeRunId.length > 0
                        onClicked: chartsCtrl.resetZoom()
                    }

                    Item { Layout.fillWidth: true }

                    Ui.CqtTag {
                        theme: chartsRoot.theme
                        tone: "accent"
                        text: "표시 " + candlePlot.renderedBarCount + "봉"
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: summaryBadgeTxt.implicitHeight + 12
                    radius: theme.radius_control
                    color: theme.surface_sunken
                    border.color: theme.border_soft
                    border.width: 1

                    Text {
                        id: summaryBadgeTxt
                        objectName: "chartsLedgerSummaryText"
                        anchors.fill: parent
                        anchors.margins: 6
                        text: chartsCtrl.activeRunId.length > 0
                              ? ("활성 실행 " + chartsCtrl.activeRunId + "  ·  최종 자산: " + chartsCtrl.latestEquityText + "  ·  최대 낙폭: " + chartsCtrl.maxDrawdownText)
                              : "실행 결과 대기 중 — 백테스트를 1회 실행하면 차트가 표시됩니다"
                        color: theme.text_primary
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.weak_font_px
                        font.bold: true
                        elide: Text.ElideRight
                    }
                }
            }

            // Primary GPU Candlestick Plot
            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 260
                color: theme.surface_sunken
                border.color: theme.border_soft
                border.width: 1
                radius: theme.radius_px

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
                    badgeSymbol: "③"
                    title: "표시할 백테스트 차트가 아직 없습니다"
                    description: "'② 백테스트' 화면에서 전략을 1회 실행하면 이곳에 캔들·매매 타점·자산 곡선이 즉시 그려집니다."
                    actionText: "② 백테스트로 이동 →"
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
                    radius: 12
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

            // Bottom GPU Equity & Drawdown Sub-Plots
            RowLayout {
                Layout.fillWidth: true
                Layout.fillHeight: false
                Layout.preferredHeight: 176
                Layout.minimumHeight: 150
                Layout.maximumHeight: 196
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
                        opacity: 0.90
                        implicitWidth: eqHdrTxt.implicitWidth + 12
                        implicitHeight: eqHdrTxt.implicitHeight + 6

                        Text {
                            id: eqHdrTxt
                            anchors.centerIn: parent
                            text: chartsRoot.equityHoverValue
                                  ? ("자산 곡선 (" + chartsRoot.fmtDec(chartsRoot.equityHoverValue, 2) + ")")
                                  : ("자산 곡선 (Equity) · 최종 " + chartsRoot.fmtDec(chartsCtrl.latestEquityText, 2))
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
                        opacity: 0.90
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
        }

        // ---- Right Pane: Docked Strategy Run Comparison & Audit Drawer ----
        rightData: Ui.CqtCard {
            anchors.fill: parent
            theme: chartsRoot.theme
            title: "실행 이력 · 성과 비교"
            subtitle: "카드를 클릭하면 왼쪽 3종 GPU 차트가 해당 실행 결과로 전환됩니다."
            badgeText: chartsCtrl.comparisonRows.length + "건"
            badgeBg: theme.accent_soft
            badgeFg: theme.accent

            Rectangle {
                visible: chartsCtrl.comparisonWarnings.length > 0
                Layout.fillWidth: true
                radius: theme.radius_control
                color: theme.warning_soft
                border.color: theme.warning
                border.width: 1
                implicitHeight: warnTxt.implicitHeight + 14

                Text {
                    id: warnTxt
                    objectName: "comparisonWarningText"
                    visible: chartsCtrl.comparisonWarnings.length > 0
                    anchors.fill: parent
                    anchors.margins: 8
                    text: "비교 주의: " + chartsRoot.formattedWarnings()
                    color: theme.warning
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.weak_font_px
                    font.bold: true
                    wrapMode: Text.WordWrap
                }
            }

            Ui.CqtEmptyState {
                visible: chartsCtrl.comparisonRows.length === 0
                Layout.fillWidth: true
                Layout.fillHeight: true
                theme: chartsRoot.theme
                reduceMotion: controller.reduceMotion
                badgeSymbol: "≡"
                title: "비교할 실행 이력이 없습니다"
                description: "같은 스냅샷으로 전략을 여러 번 실행하면 수익률·낙폭·샤프 비율을 나란히 비교합니다."
            }

            ListView {
                id: cmpList
                objectName: "comparisonListView"
                visible: chartsCtrl.comparisonRows.length > 0
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 8
                model: chartsCtrl.comparisonRows

                delegate: Rectangle {
                    required property var modelData
                    readonly property bool selected: chartsCtrl.activeRunId === modelData.run_id
                    width: cmpList.width
                    implicitHeight: cmpCardCol.implicitHeight + 16
                    radius: theme.radius_control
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

                    ColumnLayout {
                        id: cmpCardCol
                        anchors.fill: parent
                        anchors.margins: 8
                        spacing: 4

                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                text: modelData.run_id
                                color: theme.text_primary
                                font.family: theme.mono_font_family
                                font.pixelSize: theme.weak_font_px
                                font.bold: true
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }
                            Ui.CqtTag {
                                theme: chartsRoot.theme
                                tone: String(modelData.cumulative_return_pct || "").indexOf("-") === 0 ? "negative" : "positive"
                                text: modelData.cumulative_return_pct || "-"
                            }
                        }

                        Text {
                            text: "스냅샷 " + String(modelData.snapshot_id).slice(0, 12) + " · 매매 " + modelData.completed_trade_count + "건"
                            color: theme.text_secondary
                            font.family: theme.sans_font_family
                            font.pixelSize: theme.weak_font_px
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }

                        GridLayout {
                            Layout.fillWidth: true
                            columns: 3
                            columnSpacing: theme.spacing_sm
                            rowSpacing: 2

                            Text {
                                text: "자산 " + chartsRoot.fmtDec(modelData.final_equity, 2)
                                color: theme.text_primary
                                font.family: theme.mono_font_family
                                font.pixelSize: theme.weak_font_px
                                Layout.fillWidth: true
                                elide: Text.ElideRight
                            }
                            Text {
                                text: "MDD " + (modelData.max_drawdown_pct || "-")
                                color: theme.warning
                                font.family: theme.mono_font_family
                                font.pixelSize: theme.weak_font_px
                                Layout.fillWidth: true
                                horizontalAlignment: Text.AlignHCenter
                                elide: Text.ElideRight
                            }
                            Text {
                                text: "샤프 " + chartsRoot.fmtDec(modelData.sharpe_ratio, 2)
                                color: theme.text_secondary
                                font.family: theme.mono_font_family
                                font.pixelSize: theme.weak_font_px
                                Layout.fillWidth: true
                                horizontalAlignment: Text.AlignRight
                                elide: Text.ElideRight
                            }
                        }
                    }
                }
            }

            Ui.CqtButton {
                visible: chartsCtrl.activeRunId.length > 0
                Layout.fillWidth: true
                theme: chartsRoot.theme
                reduceMotion: controller.reduceMotion
                variant: "selected"
                text: "④ AI 리서치 탭에 이 실행 기록 보관 →"
                onClicked: controller.selectTab(3)
            }
        }
    }
}
