import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components" as Ui

Item {
    id: btRoot
    required property var controller
    readonly property var btCtrl: controller.backtest
    readonly property var catalogCtrl: controller.catalog
    readonly property var theme: controller.themeTokens

    property var formValues: ({})

    function currentForm() {
        var forms = btCtrl.strategyForms
        var i = strategyBox.currentIndex
        return (i >= 0 && i < forms.length) ? forms[i] : null
    }

    function strategyDisplayTitle(strategyId) {
        var f = currentForm()
        return f ? f.title : (strategyId || "-")
    }

    function strategyHelpDescription(strategyId) {
        var f = currentForm()
        return f ? f.description : "등록된 퀀트 전략을 T+1 종가·시가 인과 규칙으로 백테스트합니다."
    }

    function setFormValue(key, text) {
        var v = Object.assign({}, formValues)
        v[key] = text
        formValues = v
    }

    function selectedSnapshotIndex() {
        var list = catalogCtrl.snapshotChoices
        var cur = catalogCtrl.selectedSnapshotId
        for (var i = 0; i < list.length; i++) {
            if (list[i].snapshot_id === cur)
                return i
        }
        return list.length > 0 ? 0 : -1
    }

    function effectiveParametersText() {
        if (manualParamsSwitch.checked)
            return paramsField.text
        return btCtrl.previewParametersText(strategyBox.currentText, formValues)
    }

    Ui.CqtSplitPane {
        anchors.fill: parent
        theme: btRoot.theme
        reduceMotion: controller.reduceMotion
        splitRatio: 0.38
        defaultRatio: 0.38
        minLeftWidth: 340
        minRightWidth: 460

        // ---- Left Pane: Strategy & Execution Parameters ----
        leftData: Ui.CqtCard {
            anchors.fill: parent
            theme: btRoot.theme
            title: "② 백테스트 조건 설정"
            subtitle: "T+1 인과 규칙과 거래 비용으로 전략을 검증합니다."
            badgeText: "실행 " + btCtrl.runHistory.length + "회"
            badgeBg: theme.accent_soft
            badgeFg: theme.accent
            cardPadding: theme.spacing_md
            headerSpacing: theme.spacing_sm

            Flickable {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                contentWidth: width
                contentHeight: formCol.implicitHeight + 4

                ColumnLayout {
                    id: formCol
                    width: parent.width
                    spacing: 6

                    // 1. Snapshot Selector
                    Text {
                        text: "1) 검증할 시세 스냅샷 선택"
                        color: theme.text_primary
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.help_font_px
                        font.bold: true
                    }

                    Ui.CqtComboBox {
                        id: snapPicker
                        visible: catalogCtrl.snapshotChoices.length > 0
                        Layout.fillWidth: true
                        theme: btRoot.theme
                        model: catalogCtrl.snapshotChoices
                        textRole: "display_label"
                        currentIndex: btRoot.selectedSnapshotIndex()
                        displayText: currentIndex >= 0 && catalogCtrl.snapshotChoices[currentIndex]
                                     ? catalogCtrl.snapshotChoices[currentIndex].display_label
                                     : "저장된 스냅샷 선택..."
                        helpText: "데이터 카탈로그에서 저장한 시세 스냅샷을 선택합니다"
                        onActivated: function(idx) {
                            var row = catalogCtrl.snapshotChoices[idx]
                            if (row && row.snapshot_id) {
                                snapIdField.text = row.snapshot_id
                                catalogCtrl.selectSnapshot(row.snapshot_id)
                            }
                        }
                    }

                    Ui.CqtButton {
                        visible: catalogCtrl.snapshotChoices.length === 0
                        Layout.fillWidth: true
                        theme: btRoot.theme
                        reduceMotion: controller.reduceMotion
                        variant: "selected"
                        text: "스냅샷이 없습니다 · ① 데이터 탭으로 이동 →"
                        onClicked: controller.selectTab(0)
                    }

                    Ui.CqtTextField {
                        id: snapIdField
                        objectName: "btSnapshotField"
                        Layout.fillWidth: true
                        theme: btRoot.theme
                        text: catalogCtrl.selectedSnapshotId
                        placeholderText: "직접 입력 시 snap_... (위 목록 선택 시 자동 입력)"
                        helpText: "스냅샷 고유 ID (위 드롭다운을 선택하면 자동으로 채워집니다)"
                    }

                    Rectangle { Layout.fillWidth: true; height: 1; color: theme.border_soft }

                    // 2. Strategy Selection
                    Text {
                        text: "2) 매매 전략 (알고리즘)"
                        color: theme.text_primary
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.help_font_px
                        font.bold: true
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
                        onCurrentTextChanged: btRoot.formValues = ({})
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: stratDescTxt.implicitHeight + 14
                        radius: theme.radius_control
                        color: theme.surface_sunken
                        border.color: theme.border_soft
                        border.width: 1

                        Text {
                            id: stratDescTxt
                            anchors.fill: parent
                            anchors.margins: 8
                            text: btRoot.strategyHelpDescription(strategyBox.currentText)
                            color: theme.text_secondary
                            font.family: theme.sans_font_family
                            font.pixelSize: theme.weak_font_px
                            wrapMode: Text.WordWrap
                        }
                    }

                    // 3. Dynamic Korean Strategy Parameters (generated from strategyForms)
                    Repeater {
                        model: (manualParamsSwitch.checked || !btRoot.currentForm()) ? [] : btRoot.currentForm().fields
                        delegate: ColumnLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            spacing: 3
                            Text { text: modelData.label; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px }
                            Ui.CqtTextField {
                                Layout.fillWidth: true
                                theme: btRoot.theme
                                text: btRoot.formValues[modelData.key] !== undefined ? btRoot.formValues[modelData.key] : modelData.default
                                helpText: modelData.help_text
                                onTextEdited: btRoot.setFormValue(modelData.key, text)
                            }
                        }
                    }

                    Text {
                        objectName: "btParamPreviewText"
                        visible: !manualParamsSwitch.checked && btRoot.currentForm() !== null && btRoot.currentForm().fields.length > 0
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        property string preview: btCtrl.previewParametersText(strategyBox.currentText, btRoot.formValues)
                        text: preview.indexOf("⚠") === 0 ? preview : "적용될 설정: " + preview
                        color: preview.indexOf("⚠") === 0 ? theme.warning : theme.text_secondary
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.weak_font_px
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: theme.spacing_xs

                        Ui.CqtCheckBox {
                            id: manualParamsSwitch
                            theme: btRoot.theme
                            checked: false
                            text: "파라미터 문자열 직접 편집 (고급)"
                        }
                    }

                    Ui.CqtTextField {
                        id: paramsField
                        objectName: "btParamsField"
                        visible: manualParamsSwitch.checked
                        Layout.fillWidth: true
                        theme: btRoot.theme
                        text: ""
                        placeholderText: "예: fast_period=5, slow_period=20"
                        helpText: "key=value 형식의 파라미터 문자열"
                    }

                    Rectangle { Layout.fillWidth: true; height: 1; color: theme.border_soft }

                    // 4. Capital & Cost Inputs
                    Text {
                        text: "3) 투자 자본 · 거래 비용"
                        color: theme.text_primary
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.help_font_px
                        font.bold: true
                    }

                    GridLayout {
                        Layout.fillWidth: true
                        columns: 2
                        columnSpacing: theme.spacing_sm
                        rowSpacing: 4

                        Text { text: "초기 자본금 (USDT)"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px }
                        Text { text: "최대 투자 비중 (0~1)"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px }

                        Ui.CqtTextField {
                            id: cashField
                            objectName: "btCashField"
                            Layout.fillWidth: true
                            theme: btRoot.theme
                            text: "10000"
                            helpText: "시작 모의 자본금 (테더 USDT)"
                        }

                        Ui.CqtTextField {
                            id: weightField
                            Layout.fillWidth: true
                            theme: btRoot.theme
                            text: "1"
                            helpText: "자산 중 진입 비중 (1 = 100%, 0.5 = 50%)"
                        }

                        Text { text: "거래 수수료 (10 bps = 0.10%)"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px }
                        Text { text: "예상 슬리피지 (5 bps = 0.05%)"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px }

                        Ui.CqtTextField {
                            id: feeField
                            Layout.fillWidth: true
                            theme: btRoot.theme
                            text: "10"
                            helpText: "체결 당 거래소 수수료 (bps 단위)"
                        }

                        Ui.CqtTextField {
                            id: slipField
                            Layout.fillWidth: true
                            theme: btRoot.theme
                            text: "5"
                            helpText: "체결 가격 불리 오차 가정치 (bps 단위)"
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        Layout.topMargin: theme.spacing_xs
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
                            onClicked: manualParamsSwitch.checked ? btCtrl.executeBacktest(
                                snapIdField.text,
                                strategyBox.currentText,
                                paramsField.text,
                                weightField.text,
                                cashField.text,
                                feeField.text,
                                slipField.text,
                                false
                            ) : btCtrl.executeBacktestWithForm(
                                snapIdField.text,
                                strategyBox.currentText,
                                btRoot.formValues,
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
            }
        }

        // ---- Right Pane: Performance KPI Scorecard + Trades Ledger ----
        rightData: ColumnLayout {
            anchors.fill: parent
            spacing: theme.spacing_md

            Ui.CqtCard {
                Layout.fillWidth: true
                theme: btRoot.theme
                title: "성과 요약 (Key Metrics)"
                subtitle: "백테스트 완료 즉시 아래 지표가 갱신되며, '차트 · 비교' 탭에 자동 등록됩니다."

                GridLayout {
                    Layout.fillWidth: true
                    columns: 2
                    columnSpacing: theme.spacing_md
                    rowSpacing: theme.spacing_sm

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
                        label: "누적 수익률"
                        valueObjectName: "btCumReturnText"
                        valueText: btCtrl.summaryMetrics.cumulative_return_pct || "-"
                        valueColor: (btCtrl.summaryMetrics.cumulative_return !== undefined && Number(btCtrl.summaryMetrics.cumulative_return) >= 0) ? theme.positive : theme.negative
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
                        label: "샤프 비율  |  승률"
                        valueText: (btCtrl.summaryMetrics.sharpe_ratio !== undefined ? Number(btCtrl.summaryMetrics.sharpe_ratio).toFixed(2) : "-")
                                   + "  |  "
                                   + (btCtrl.summaryMetrics.win_rate || "-")
                        helpText: "변동성 대비 수익 효율(Sharpe)과 수익 거래 비율(Win Rate)입니다"
                    }
                }

                Ui.CqtButton {
                    visible: (btCtrl.summaryMetrics.final_equity || "").length > 0
                    Layout.fillWidth: true
                    theme: btRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: "selected"
                    text: "③ 차트·비교 탭에서 캔들·매매 타점 보기 →"
                    onClicked: controller.selectTab(2)
                }
            }

            Ui.CqtCard {
                Layout.fillWidth: true
                Layout.fillHeight: true
                theme: btRoot.theme
                title: "체결 완료된 매매 내역 (" + btCtrl.tradesRows.length + "건)"
                subtitle: "매수 진입 후 청산까지 완료된 왕복(Round-trip) 거래 기록입니다."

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

                        Text { text: "거래 ID"; Layout.preferredWidth: 96; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                        Text { text: "진입 가격"; Layout.preferredWidth: 1; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                        Text { text: "청산 가격"; Layout.preferredWidth: 1; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                        Text { text: "수량"; Layout.preferredWidth: 1; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                        Text { text: "순손익"; Layout.preferredWidth: 1; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                    }
                }

                Ui.CqtEmptyState {
                    visible: btCtrl.tradesRows.length === 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    theme: btRoot.theme
                    reduceMotion: controller.reduceMotion
                    badgeSymbol: "②"
                    title: "청산 완료된 매매 내역이 아직 없습니다"
                    description: "왼쪽에서 스냅샷과 전략을 고르고 '백테스트 실행'을 누르세요. (매수 후 보유 전략은 끝까지 보유하므로 차트 탭에서 자산 곡선으로 확인합니다.)"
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

                            Text { text: modelData.trade_id; Layout.preferredWidth: 96; color: theme.text_secondary; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px; elide: Text.ElideRight }
                            Text { text: Number(modelData.avg_entry_price).toFixed(2); Layout.preferredWidth: 1; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight; color: theme.text_primary; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px; elide: Text.ElideRight }
                            Text { text: Number(modelData.exit_price).toFixed(2); Layout.preferredWidth: 1; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight; color: theme.text_primary; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px; elide: Text.ElideRight }
                            Text { text: Number(modelData.quantity).toFixed(4); Layout.preferredWidth: 1; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight; color: theme.text_secondary; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px; elide: Text.ElideRight }
                            Text {
                                text: Number(modelData.net_pnl).toFixed(2)
                                Layout.preferredWidth: 1; Layout.fillWidth: true
                                horizontalAlignment: Text.AlignRight
                                color: Number(modelData.net_pnl) >= 0 ? theme.positive : theme.negative
                                font.family: theme.mono_font_family
                                font.pixelSize: theme.weak_font_px
                                font.bold: true
                                elide: Text.ElideRight
                            }
                        }
                    }
                }
            }
        }
    }
}
