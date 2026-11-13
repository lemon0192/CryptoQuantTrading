import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: btRoot
    required property var controller
    readonly property var btCtrl: controller.backtest
    readonly property var theme: controller.themeTokens

    ColumnLayout {
        anchors.fill: parent
        spacing: theme.spacing_md

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: cfgCol.implicitHeight + theme.spacing_md * 2
            color: theme.surface
            border.color: theme.border
            border.width: 1
            radius: theme.radius_px

            ColumnLayout {
                id: cfgCol
                anchors.fill: parent
                anchors.margins: theme.spacing_md
                spacing: theme.spacing_sm

                RowLayout {
                    Layout.fillWidth: true
                    Text {
                        text: "Strategy & Backtest Runner (Worker Thread)"
                        color: theme.text_primary
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.heading_font_px
                        font.bold: true
                        Accessible.role: Accessible.Heading
                        Accessible.name: "Strategy and Backtest Runner"
                    }
                    Item { Layout.fillWidth: true }
                    Text {
                        text: "Completed Runs: " + btCtrl.runHistory.length
                        color: theme.text_secondary
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.mono_font_px
                    }
                }

                GridLayout {
                    Layout.fillWidth: true
                    columns: 4
                    columnSpacing: theme.spacing_sm
                    rowSpacing: theme.spacing_sm

                    Text { text: "Snapshot ID"; color: theme.text_secondary; font.pixelSize: theme.mono_font_px }
                    Text { text: "Strategy"; color: theme.text_secondary; font.pixelSize: theme.mono_font_px }
                    Text { text: "Params (k=v, ...)"; color: theme.text_secondary; font.pixelSize: theme.mono_font_px }
                    Text { text: "Initial Cash (USDT)"; color: theme.text_secondary; font.pixelSize: theme.mono_font_px }

                    TextField {
                        id: snapIdField
                        objectName: "btSnapshotField"
                        Layout.fillWidth: true
                        text: controller.catalog.selectedSnapshotId
                        placeholderText: "snap_..."
                        color: theme.text_primary
                        font.family: theme.mono_font_family
                        background: Rectangle {
                            color: theme.background
                            border.color: snapIdField.activeFocus ? theme.focus_ring : theme.border
                            border.width: 1
                            radius: theme.radius_px
                        }
                    }

                    ComboBox {
                        id: strategyBox
                        objectName: "btStrategyBox"
                        Layout.fillWidth: true
                        model: btCtrl.strategies
                        textRole: "strategy_id"
                    }

                    TextField {
                        id: paramsField
                        objectName: "btParamsField"
                        Layout.fillWidth: true
                        text: ""
                        placeholderText: "e.g. fast_period=5, slow_period=20"
                        color: theme.text_primary
                        font.family: theme.mono_font_family
                        background: Rectangle {
                            color: theme.background
                            border.color: paramsField.activeFocus ? theme.focus_ring : theme.border
                            border.width: 1
                            radius: theme.radius_px
                        }
                    }

                    TextField {
                        id: cashField
                        objectName: "btCashField"
                        Layout.fillWidth: true
                        text: "10000"
                        color: theme.text_primary
                        font.family: theme.mono_font_family
                        background: Rectangle {
                            color: theme.background
                            border.color: cashField.activeFocus ? theme.focus_ring : theme.border
                            border.width: 1
                            radius: theme.radius_px
                        }
                    }

                    Text { text: "Max Weight"; color: theme.text_secondary; font.pixelSize: theme.mono_font_px }
                    Text { text: "Fee (bps)"; color: theme.text_secondary; font.pixelSize: theme.mono_font_px }
                    Text { text: "Slippage (bps)"; color: theme.text_secondary; font.pixelSize: theme.mono_font_px }
                    Item {}

                    TextField {
                        id: weightField
                        Layout.fillWidth: true
                        text: "1"
                        color: theme.text_primary
                        font.family: theme.mono_font_family
                        background: Rectangle {
                            color: theme.background
                            border.color: theme.border
                            border.width: 1
                            radius: theme.radius_px
                        }
                    }

                    TextField {
                        id: feeField
                        Layout.fillWidth: true
                        text: "10"
                        color: theme.text_primary
                        font.family: theme.mono_font_family
                        background: Rectangle {
                            color: theme.background
                            border.color: theme.border
                            border.width: 1
                            radius: theme.radius_px
                        }
                    }

                    TextField {
                        id: slipField
                        Layout.fillWidth: true
                        text: "5"
                        color: theme.text_primary
                        font.family: theme.mono_font_family
                        background: Rectangle {
                            color: theme.background
                            border.color: theme.border
                            border.width: 1
                            radius: theme.radius_px
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: theme.spacing_sm

                        Button {
                            objectName: "btRunButton"
                            Layout.fillWidth: true
                            text: "Run Backtest"
                            enabled: !controller.busy
                            onClicked: btCtrl.executeBacktest(
                                snapIdField.text,
                                strategyBox.currentText,
                                paramsField.text,
                                weightField.text,
                                cashField.text,
                                feeField.text,
                                slipField.text,
                                false
                            )
                        }

                        Button {
                            objectName: "btCancelButton"
                            text: "Cancel"
                            enabled: controller.busy
                            onClicked: btCtrl.cancelBacktest()
                        }
                    }
                }
            }
        }

        // ---- Performance Scorecard Row ----
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: metricsRow.implicitHeight + theme.spacing_md * 2
            color: theme.surface
            border.color: theme.border
            border.width: 1
            radius: theme.radius_px

            RowLayout {
                id: metricsRow
                anchors.fill: parent
                anchors.margins: theme.spacing_md
                spacing: theme.spacing_lg

                ColumnLayout {
                    Text { text: "Final Equity"; color: theme.text_secondary; font.pixelSize: theme.mono_font_px }
                    Text {
                        objectName: "btFinalEquityText"
                        text: btCtrl.summaryMetrics.final_equity || "-"
                        color: theme.text_primary
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.heading_font_px
                        font.bold: true
                    }
                }
                ColumnLayout {
                    Text { text: "Cumulative Return"; color: theme.text_secondary; font.pixelSize: theme.mono_font_px }
                    Text {
                        objectName: "btCumReturnText"
                        text: btCtrl.summaryMetrics.cumulative_return_pct || "-"
                        color: theme.accent
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.heading_font_px
                        font.bold: true
                    }
                }
                ColumnLayout {
                    Text { text: "Max Drawdown"; color: theme.text_secondary; font.pixelSize: theme.mono_font_px }
                    Text {
                        text: btCtrl.summaryMetrics.max_drawdown_pct || "-"
                        color: theme.warning
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.heading_font_px
                        font.bold: true
                    }
                }
                ColumnLayout {
                    Text { text: "Sharpe / Win Rate"; color: theme.text_secondary; font.pixelSize: theme.mono_font_px }
                    Text {
                        text: (btCtrl.summaryMetrics.sharpe_ratio || "-") + "  |  " + (btCtrl.summaryMetrics.win_rate || "-")
                        color: theme.text_primary
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.base_font_px
                        font.bold: true
                    }
                }
                Item { Layout.fillWidth: true }
            }
        }

        // ---- Completed Trades Ledger ----
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: theme.surface
            border.color: theme.border
            border.width: 1
            radius: theme.radius_px

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: theme.spacing_md
                spacing: theme.spacing_sm

                Text {
                    text: "Completed Trades (" + btCtrl.tradesRows.length + ")"
                    color: theme.text_primary
                    font.bold: true
                    font.pixelSize: theme.base_font_px
                }

                Text {
                    visible: btCtrl.tradesRows.length === 0
                    text: "No completed round-trip trades in the active run."
                    color: theme.text_secondary
                    font.pixelSize: theme.mono_font_px
                }

                ListView {
                    id: tradesList
                    objectName: "btTradesListView"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 4
                    model: btCtrl.tradesRows

                    delegate: Rectangle {
                        required property var modelData
                        width: tradesList.width
                        height: 28
                        color: theme.background
                        border.color: theme.border
                        border.width: 1
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.left: parent.left
                            anchors.leftMargin: 8
                            text: modelData.trade_id
                                  + "  entry=" + modelData.entry_price
                                  + " -> exit=" + modelData.exit_price
                                  + "  qty=" + modelData.quantity
                                  + "  net_pnl=" + modelData.net_pnl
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
