import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CryptoQuantCharts 1.0

Item {
    id: chartsRoot
    required property var controller
    readonly property var chartsCtrl: controller.charts
    readonly property var theme: controller.themeTokens

    property real hoverX: -1
    property var hoverInfo: ({"valid": false})
    property string equityHoverValue: ""

    Component.onCompleted: chartsCtrl.bindPlots(candlePlot, equityPlot, drawdownPlot)

    ColumnLayout {
        anchors.fill: parent
        spacing: theme.spacing_sm

        // ---- Toolbar & Ledger Metrics Readout ----
        Rectangle {
            Layout.fillWidth: true
            height: 46
            color: theme.surface
            border.color: theme.border
            border.width: 1
            radius: theme.radius_px

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: theme.spacing_md
                anchors.rightMargin: theme.spacing_md
                spacing: theme.spacing_md

                Text {
                    text: "GPU Charts & Comparison"
                    color: theme.text_primary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.base_font_px
                    font.bold: true
                }

                Text {
                    objectName: "chartsLedgerSummaryText"
                    text: "Eq=" + chartsCtrl.latestEquityText
                          + "  |  Ret=" + chartsCtrl.cumulativeReturnText
                          + "  |  MDD=" + chartsCtrl.maxDrawdownText
                          + "  |  Bars=" + chartsCtrl.visibleBarRangeText
                    color: theme.accent
                    font.family: theme.mono_font_family
                    font.pixelSize: theme.mono_font_px
                }

                Item { Layout.fillWidth: true }

                Button { text: "<< Pan"; onClicked: chartsCtrl.panBars(-20) }
                Button { text: "Pan >>"; onClicked: chartsCtrl.panBars(20) }
                Button { text: "Zoom +"; onClicked: chartsCtrl.zoomFactor(0.7) }
                Button { text: "Zoom -"; onClicked: chartsCtrl.zoomFactor(1.4) }
                Button { text: "Reset"; onClicked: chartsCtrl.resetZoom() }
            }
        }

        // ---- Candlestick + Trade Markers SceneGraph Plot ----
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredHeight: 300
            color: theme.background
            border.color: theme.border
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

            // Lightweight crosshair overlay (never dirties SceneGraph vertex buffers)
            Rectangle {
                visible: chartsRoot.hoverX >= 0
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
                anchors.margins: 8
                radius: 4
                color: theme.surface_elevated
                border.color: theme.border
                border.width: 1
                implicitWidth: hudTxt.implicitWidth + 14
                implicitHeight: hudTxt.implicitHeight + 8

                Text {
                    id: hudTxt
                    anchors.centerIn: parent
                    text: chartsRoot.hoverInfo.valid
                          ? ("O " + chartsRoot.hoverInfo.open
                             + "  H " + chartsRoot.hoverInfo.high
                             + "  L " + chartsRoot.hoverInfo.low
                             + "  C " + chartsRoot.hoverInfo.close)
                          : ""
                    color: theme.text_primary
                    font.family: theme.mono_font_family
                    font.pixelSize: theme.mono_font_px
                }
            }

            MouseArea {
                anchors.fill: parent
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
            Layout.preferredHeight: 160
            spacing: theme.spacing_sm

            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                color: theme.background
                border.color: theme.border
                border.width: 1
                radius: theme.radius_px

                FinancialPlotItem {
                    id: equityPlot
                    objectName: "gpuEquityPlot"
                    anchors.fill: parent
                    plotKind: "equity"
                    lineColor: theme.accent
                }

                Text {
                    anchors.top: parent.top
                    anchors.left: parent.left
                    anchors.margins: 6
                    text: chartsRoot.equityHoverValue
                          ? ("Equity Curve (" + chartsRoot.equityHoverValue + ")")
                          : ("Equity Curve · Final " + chartsCtrl.latestEquityText)
                    color: theme.text_secondary
                    font.family: theme.mono_font_family
                    font.pixelSize: theme.mono_font_px
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                color: theme.background
                border.color: theme.border
                border.width: 1
                radius: theme.radius_px

                FinancialPlotItem {
                    id: drawdownPlot
                    objectName: "gpuDrawdownPlot"
                    anchors.fill: parent
                    plotKind: "drawdown"
                    negativeColor: theme.negative
                }

                Text {
                    anchors.top: parent.top
                    anchors.left: parent.left
                    anchors.margins: 6
                    text: "Drawdown % · MDD " + chartsCtrl.maxDrawdownText
                    color: theme.text_secondary
                    font.family: theme.mono_font_family
                    font.pixelSize: theme.mono_font_px
                }
            }
        }

        // ---- Multi-Strategy Comparison Table ----
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 150
            color: theme.surface
            border.color: theme.border
            border.width: 1
            radius: theme.radius_px

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: theme.spacing_sm
                spacing: 4

                RowLayout {
                    Layout.fillWidth: true
                    Text {
                        text: "Strategy Comparison (" + chartsCtrl.comparisonRows.length + " runs)"
                        color: theme.text_primary
                        font.bold: true
                        font.pixelSize: theme.base_font_px
                    }
                    Item { Layout.fillWidth: true }
                    Text {
                        objectName: "comparisonWarningText"
                        visible: chartsCtrl.comparisonWarnings.length > 0
                        text: chartsCtrl.comparisonWarnings.join(" | ")
                        color: theme.warning
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.mono_font_px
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
                        width: cmpList.width
                        height: 28
                        color: chartsCtrl.activeRunId === modelData.run_id
                               ? theme.surface_elevated
                               : theme.background
                        border.color: chartsCtrl.activeRunId === modelData.run_id
                                      ? theme.accent
                                      : theme.border
                        border.width: 1

                        MouseArea {
                            anchors.fill: parent
                            onClicked: chartsCtrl.selectRun(modelData.run_id)
                        }

                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.left: parent.left
                            anchors.leftMargin: 8
                            text: modelData.run_id
                                  + "  [" + modelData.snapshot_id.slice(0, 12) + "]"
                                  + "  eq=" + modelData.final_equity
                                  + "  ret=" + modelData.cumulative_return_pct
                                  + "  mdd=" + modelData.max_drawdown_pct
                                  + "  sharpe=" + modelData.sharpe_ratio
                                  + "  trades=" + modelData.completed_trade_count
                            color: theme.text_primary
                            font.family: theme.mono_font_family
                            font.pixelSize: theme.mono_font_px
                        }
                    }
                }
            }
        }
    }
}
