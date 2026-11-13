import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components" as Ui

Item {
    id: btRoot
    required property var controller
    readonly property var btCtrl: controller.backtest
    readonly property var theme: controller.themeTokens

    function strategyDisplayTitle(strategyId) {
        if (strategyId === "buy_and_hold")
            return "매수 후 보유 (Buy & Hold · 기준 전략)"
        if (strategyId === "sma_cross")
            return "이동평균선 교차 (SMA Cross · 추세 추종)"
        return strategyId || "-"
    }

    function strategyHelpDescription(strategyId) {
        if (strategyId === "buy_and_hold")
            return "첫 봉에서 설정된 최대 비중만큼 매수한 뒤 기간 끝까지 보유하는 기본 비교용 전략입니다. 별도 파라미터가 필요 없습니다."
        if (strategyId === "sma_cross")
            return "단기 이동평균선(fast_period)이 장기 이동평균선(slow_period)을 상향 돌파하면 매수, 하향 이탈하면 전량 청산합니다."
        return "등록된 퀀트 전략을 T+1 종가·시가 인과 규칙으로 백테스트합니다."
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: theme.spacing_md

        // ---- Strategy & Execution Configuration Card ----
        Ui.CqtCard {
            Layout.fillWidth: true
            theme: btRoot.theme
            title: "전략 선택 · 백테스트 실행 설정"
            subtitle: "과거 스냅샷 데이터 위에 전략과 거래 비용(수수료·슬리피지)을 얹어 미래 정보 유출 없는 T+1 모의 매매를 실행합니다."
            badgeText: "완료된 실행 " + btCtrl.runHistory.length + "회"
            badgeBg: theme.accent_soft
            badgeFg: theme.accent

            GridLayout {
                Layout.fillWidth: true
                columns: 4
                columnSpacing: theme.spacing_md
                rowSpacing: theme.spacing_xs

                Text { text: "스냅샷 선택 또는 ID 입력"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.help_font_px }
                Text { text: "매매 전략 (Strategy)"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.help_font_px }
                Text { text: "전략 파라미터 (key=value, ...)"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.help_font_px }
                Text { text: "초기 자본금 (USDT)"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.help_font_px }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6

                    Ui.CqtTextField {
                        id: snapIdField
                        objectName: "btSnapshotField"
                        Layout.fillWidth: true
                        theme: btRoot.theme
                        text: controller.catalog.selectedSnapshotId
                        placeholderText: "snap_... (오른쪽 목록 선택 가능)"
                        helpText: "데이터 카탈로그에서 만든 스냅샷 ID를 입력하거나 오른쪽 버튼으로 고르세요"
                    }

                    Ui.CqtComboBox {
                        id: snapPicker
                        visible: controller.catalog.snapshots.length > 0
                        Layout.preferredWidth: 118
                        theme: btRoot.theme
                        model: controller.catalog.snapshots
                        textRole: "symbol"
                        displayText: currentIndex >= 0 && controller.catalog.snapshots[currentIndex]
                                     ? (controller.catalog.snapshots[currentIndex].symbol + " (" + controller.catalog.snapshots[currentIndex].timeframe + ")")
                                     : "목록 선택"
                        helpText: "저장된 스냅샷 중 하나를 클릭하면 ID를 자동으로 채워 넣습니다"
                        onActivated: function(idx) {
                            var row = controller.catalog.snapshots[idx]
                            if (row && row.snapshot_id) {
                                snapIdField.text = row.snapshot_id
                                controller.catalog.selectSnapshot(row.snapshot_id)
                            }
                        }
                    }
                }

                Ui.CqtComboBox {
                    id: strategyBox
                    objectName: "btStrategyBox"
                    Layout.fillWidth: true
                    theme: btRoot.theme
                    model: btCtrl.strategies
                    textRole: "strategy_id"
                    displayText: btRoot.strategyDisplayTitle(strategyBox.currentText)
                    helpText: "실행할 매매 알고리즘을 선택합니다"
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6

                    Ui.CqtTextField {
                        id: paramsField
                        objectName: "btParamsField"
                        Layout.fillWidth: true
                        theme: btRoot.theme
                        text: ""
                        placeholderText: strategyBox.currentText === "sma_cross"
                                         ? "예: fast_period=5, slow_period=20"
                                         : "매수 후 보유는 비워 두세요"
                        helpText: "예: fast_period=5, slow_period=20 (쉼표로 구분)"
                    }

                    Ui.CqtButton {
                        visible: strategyBox.currentText === "sma_cross"
                        theme: btRoot.theme
                        reduceMotion: controller.reduceMotion
                        controlHeight: 36
                        variant: "quiet"
                        text: "예시 채우기"
                        helpText: "단기 5일 · 장기 20일 이동평균 교차 기본값을 입력합니다"
                        onClicked: paramsField.text = "fast_period=5, slow_period=20"
                    }
                }

                Ui.CqtTextField {
                    id: cashField
                    objectName: "btCashField"
                    Layout.fillWidth: true
                    theme: btRoot.theme
                    text: "10000"
                    helpText: "시뮬레이션 시작 자본금 (테더 USDT 단위)"
                }

                Text { text: "최대 투자 비중 (0~1)"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.help_font_px }
                Text { text: "거래 수수료 (bps, 10=0.10%)"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.help_font_px }
                Text { text: "예상 슬리피지 (bps)"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.help_font_px }
                Text { text: "실행 제어"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.help_font_px }

                Ui.CqtTextField {
                    id: weightField
                    Layout.fillWidth: true
                    theme: btRoot.theme
                    text: "1"
                    helpText: "자산 중 한 번에 투입할 최대 비율 (1 = 100%, 0.5 = 50%)"
                }

                Ui.CqtTextField {
                    id: feeField
                    Layout.fillWidth: true
                    theme: btRoot.theme
                    text: "10"
                    helpText: "체결 당 거래소 수수료 (10 bps = 0.10%)"
                }

                Ui.CqtTextField {
                    id: slipField
                    Layout.fillWidth: true
                    theme: btRoot.theme
                    text: "5"
                    helpText: "체결 가격 불리 오차 가정치 (5 bps = 0.05%)"
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: theme.spacing_sm

                    Ui.CqtButton {
                        objectName: "btRunButton"
                        Layout.fillWidth: true
                        theme: btRoot.theme
                        reduceMotion: controller.reduceMotion
                        variant: "primary"
                        text: "백테스트 실행 ▶"
                        enabled: !controller.busy
                        helpText: "별도 백그라운드 스레드에서 과거 시뮬레이션을 시작합니다"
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

                    Ui.CqtButton {
                        objectName: "btCancelButton"
                        theme: btRoot.theme
                        reduceMotion: controller.reduceMotion
                        variant: "danger"
                        text: "중단"
                        enabled: controller.busy
                        helpText: "실행 중인 백테스트를 즉시 안전하게 취소합니다"
                        onClicked: btCtrl.cancelBacktest()
                    }
                }
            }

            // Friendly Strategy Explanation Strip
            Rectangle {
                Layout.fillWidth: true
                Layout.topMargin: 4
                implicitHeight: stratDescTxt.implicitHeight + 14
                radius: theme.radius_control
                color: theme.surface_sunken

                Text {
                    id: stratDescTxt
                    anchors.fill: parent
                    anchors.margins: 8
                    text: "선택된 전략 설명: " + btRoot.strategyHelpDescription(strategyBox.currentText)
                    color: theme.text_secondary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.help_font_px
                    wrapMode: Text.WordWrap
                }
            }
        }

        // ---- Performance KPI Scorecard Tiles ----
        Ui.CqtCard {
            Layout.fillWidth: true
            theme: btRoot.theme
            title: "성과 요약 (Key Metrics)"

            RowLayout {
                Layout.fillWidth: true
                spacing: theme.spacing_md

                Ui.CqtMetricTile {
                    Layout.fillWidth: true
                    theme: btRoot.theme
                    label: "최종 평가 자산 (USDT)"
                    valueObjectName: "btFinalEquityText"
                    valueText: btCtrl.summaryMetrics.final_equity || "-"
                    helpText: "초기 자본에 모든 매매 손익과 수수료·슬리피지를 반영한 최종 잔고입니다"
                }

                Ui.CqtMetricTile {
                    Layout.fillWidth: true
                    theme: btRoot.theme
                    label: "누적 수익률 (%)"
                    valueObjectName: "btCumReturnText"
                    valueText: btCtrl.summaryMetrics.cumulative_return_pct || "-"
                    valueColor: theme.accent
                    helpText: "초기 자본 대비 총 수익률 백분율입니다"
                }

                Ui.CqtMetricTile {
                    Layout.fillWidth: true
                    theme: btRoot.theme
                    label: "최대 낙폭 (MDD)"
                    valueText: btCtrl.summaryMetrics.max_drawdown_pct || "-"
                    valueColor: theme.warning
                    helpText: "고점 대비 가장 크게 하락했던 최대 손실 폭(Max Drawdown)입니다"
                }

                Ui.CqtMetricTile {
                    Layout.fillWidth: true
                    theme: btRoot.theme
                    label: "샤프 비율 · 승률"
                    valueText: (btCtrl.summaryMetrics.sharpe_ratio || "-") + "  |  " + (btCtrl.summaryMetrics.win_rate || "-")
                    helpText: "변동성 대비 수익 효율(Sharpe)과 수익 거래 비율(Win Rate)입니다"
                }
            }
        }

        // ---- Completed Trades Ledger ----
        Ui.CqtCard {
            Layout.fillWidth: true
            Layout.fillHeight: true
            theme: btRoot.theme
            title: "체결 완료된 매매 내역 (" + btCtrl.tradesRows.length + "건)"
            subtitle: "매수 진입 후 청산까지 완료된 왕복(Round-trip) 거래 기록입니다. 실행 후 '차트 · 비교' 탭에서 타점을 볼 수 있습니다."

            Rectangle {
                visible: btCtrl.tradesRows.length > 0
                Layout.fillWidth: true
                height: 30
                radius: 8
                color: theme.surface_elevated

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 10
                    anchors.rightMargin: 10
                    spacing: 8

                    Text { text: "거래 ID"; Layout.preferredWidth: 110; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                    Text { text: "진입 가격"; Layout.fillWidth: true; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                    Text { text: "청산 가격"; Layout.fillWidth: true; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                    Text { text: "거래 수량"; Layout.fillWidth: true; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                    Text { text: "순손익 (수수료 차감 후)"; Layout.fillWidth: true; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                }
            }

            Ui.CqtEmptyState {
                visible: btCtrl.tradesRows.length === 0
                Layout.fillWidth: true
                Layout.fillHeight: true
                theme: btRoot.theme
                reduceMotion: controller.reduceMotion
                badgeSymbol: "B"
                title: "아직 청산 완료된 매매 내역이 없습니다"
                description: "위에서 스냅샷과 전략을 고른 뒤 '백테스트 실행'을 누르거나, 매수 후 보유 전략처럼 보유 중인 거래만 있으면 차트 탭에서 자산 곡선을 확인할 수 있습니다."
            }

            ListView {
                id: tradesList
                objectName: "btTradesListView"
                visible: btCtrl.tradesRows.length > 0
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 4
                model: btCtrl.tradesRows

                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    width: tradesList.width
                    height: 32
                    radius: 8
                    color: (index % 2 === 0) ? theme.surface_sunken : "transparent"

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 10
                        anchors.rightMargin: 10
                        spacing: 8

                        Text { text: modelData.trade_id; Layout.preferredWidth: 110; color: theme.text_secondary; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px; elide: Text.ElideRight }
                        Text { text: modelData.entry_price; Layout.fillWidth: true; color: theme.text_primary; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px }
                        Text { text: modelData.exit_price; Layout.fillWidth: true; color: theme.text_primary; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px }
                        Text { text: modelData.quantity; Layout.fillWidth: true; color: theme.text_secondary; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px }
                        Text {
                            text: modelData.net_pnl
                            Layout.fillWidth: true
                            color: Number(modelData.net_pnl) >= 0 ? theme.positive : theme.negative
                            font.family: theme.mono_font_family
                            font.pixelSize: theme.weak_font_px
                            font.bold: true
                        }
                    }
                }
            }
        }
    }
}
