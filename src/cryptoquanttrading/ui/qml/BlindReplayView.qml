import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CryptoQuantCharts 1.0
import "components" as Ui

Item {
    id: blindRoot
    required property var controller
    readonly property var replayCtrl: controller.blindReplay
    readonly property var catalogCtrl: controller.catalog
    readonly property var theme: controller.themeTokens

    function phaseLabel(phaseCode) {
        if (phaseCode === "awaiting_prediction_lock") return "1단계: 예측 잠금 대기"
        if (phaseCode === "locked_ready_to_reveal") return "2단계: 잠금 완료 · 공개 가능"
        if (phaseCode === "completed") return "훈련 세션 완료"
        return "시작 전"
    }

    function outcomeLabel(code) {
        if (code === "up") return "상승"
        if (code === "down") return "하락"
        if (code === "flat") return "보합"
        if (code === "PENDING") return "결과 대기"
        return String(code || "-")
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

    function probSumValid() {
        var s = Number(upProbInput.text) + Number(downProbInput.text) + Number(flatProbInput.text)
        return isFinite(s) && Math.abs(s - 1.0) < 0.02
    }

    function fmtReturnPct(val) {
        var n = Number(val)
        if (!isFinite(n))
            return String(val || "-")
        return (n * 100 >= 0 ? "+" : "") + (n * 100).toFixed(2) + "%"
    }

    Component.onCompleted: replayCtrl.bindPlot(blindCandlePlot)

    Ui.CqtSplitPane {
        anchors.fill: parent
        theme: blindRoot.theme
        reduceMotion: controller.reduceMotion
        splitRatio: 0.64
        defaultRatio: 0.64
        minLeftWidth: 440
        minRightWidth: 340

        // ---- Left Pane: Session Setup Bar + Isolated Causal GPU Candle Plot ----
        leftData: ColumnLayout {
            anchors.fill: parent
            spacing: theme.spacing_sm

            Ui.CqtCard {
                Layout.fillWidth: true
                theme: blindRoot.theme
                title: "⑤ 미래 차단 블라인드 훈련"
                subtitle: "미래 봉과 Y축 가격대가 완전히 차단됩니다. 확률을 먼저 잠가야만 다음 캔들이 공개됩니다."

                RowLayout {
                    Layout.fillWidth: true
                    spacing: theme.spacing_sm

                    Ui.CqtComboBox {
                        visible: catalogCtrl.snapshotChoices.length > 0
                        Layout.fillWidth: true
                        theme: blindRoot.theme
                        model: catalogCtrl.snapshotChoices
                        textRole: "display_label"
                        currentIndex: blindRoot.selectedSnapshotIndex()
                        displayText: currentIndex >= 0 && catalogCtrl.snapshotChoices[currentIndex]
                                     ? catalogCtrl.snapshotChoices[currentIndex].display_label
                                     : "스냅샷 선택..."
                        onActivated: function(idx) {
                            var row = catalogCtrl.snapshotChoices[idx]
                            if (row && row.snapshot_id) {
                                snapIdField.text = row.snapshot_id
                                catalogCtrl.selectSnapshot(row.snapshot_id)
                            }
                        }
                    }

                    Ui.CqtTextField {
                        id: snapIdField
                        objectName: "blindSnapshotField"
                        Layout.preferredWidth: 196
                        theme: blindRoot.theme
                        text: catalogCtrl.selectedSnapshotId
                        placeholderText: "snap_..."
                        helpText: "훈련할 과거 시세 스냅샷 ID입니다"
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: theme.spacing_sm

                    Ui.CqtCheckBox {
                        id: blindMaskBox
                        theme: blindRoot.theme
                        checked: true
                        text: "종목·날짜 가리기"
                        helpText: "켜면 편향 방지를 위해 종목명과 실제 날짜를 숨깁니다"
                    }

                    Item { Layout.fillWidth: true }

                    Ui.CqtButton {
                        objectName: "startBlindReplayButton"
                        theme: blindRoot.theme
                        reduceMotion: controller.reduceMotion
                        variant: "primary"
                        text: "블라인드 시작 ▶"
                        enabled: !controller.busy
                        helpText: "초기 4봉만 공개하고 미래 데이터를 완전히 잠근 세션을 시작합니다"
                        onClicked: replayCtrl.startReplay(snapIdField.text, 4, blindMaskBox.checked, "BLIND-ASSET-01")
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: hdrInfoTxt.implicitHeight + 12
                    radius: theme.radius_control
                    color: theme.surface_sunken

                    Text {
                        id: hdrInfoTxt
                        objectName: "blindHeaderInfoText"
                        anchors.fill: parent
                        anchors.margins: 7
                        text: replayCtrl.maskedDisplay.symbol
                              ? (replayCtrl.maskedDisplay.symbol
                                 + "  ·  " + blindRoot.phaseLabel(replayCtrl.phase)
                                 + "  ·  공개 " + replayCtrl.maskedDisplay.visible_candle_count + "봉"
                                 + "  ·  남은 봉 " + replayCtrl.maskedDisplay.remaining_steps
                                 + "  ·  SMA3=" + replayCtrl.smaFastText)
                              : "위에서 스냅샷을 고르고 '블라인드 시작'을 누르면 앞 4개 봉부터 차트가 열립니다."
                        color: theme.accent
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.help_font_px
                        font.bold: true
                        elide: Text.ElideRight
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
                clip: true

                FinancialPlotItem {
                    id: blindCandlePlot
                    objectName: "blindCandlePlot"
                    anchors.fill: parent
                    plotKind: "candles"
                    positiveColor: theme.positive
                    negativeColor: theme.negative
                }

                Ui.CqtEmptyState {
                    visible: !replayCtrl.maskedDisplay.symbol
                    anchors.fill: parent
                    theme: blindRoot.theme
                    reduceMotion: controller.reduceMotion
                    badgeSymbol: "⑤"
                    title: "아직 블라인드 훈련이 시작되지 않았습니다"
                    description: "스냅샷을 선택한 뒤 '블라인드 시작 ▶'을 누르면 미래 가격 힌트 없이 초기 4봉만 공개됩니다."
                }

                Rectangle {
                    visible: Boolean(replayCtrl.maskedDisplay.symbol)
                    anchors.top: parent.top
                    anchors.right: parent.right
                    anchors.margins: 10
                    radius: 10
                    color: theme.surface_raised
                    border.color: theme.border
                    border.width: 1
                    implicitWidth: maskedAxisTxt.implicitWidth + 16
                    implicitHeight: maskedAxisTxt.implicitHeight + 10

                    Text {
                        id: maskedAxisTxt
                        objectName: "blindAxisBoundsText"
                        anchors.centerIn: parent
                        text: "공개 범위: " + blindCandlePlot.axisMin.toFixed(2)
                              + " ~ " + blindCandlePlot.axisMax.toFixed(2)
                              + (replayCtrl.maskedDisplay.as_of ? ("  |  시점 " + replayCtrl.maskedDisplay.as_of) : "")
                        color: theme.text_primary
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.weak_font_px
                    }
                }
            }
        }

        // ---- Right Pane: 3-Step Coaching Sidebar & Live Scorecard ----
        rightData: ColumnLayout {
            anchors.fill: parent
            spacing: theme.spacing_sm

            // Step 1 & 2 Controls Card
            Ui.CqtCard {
                Layout.fillWidth: true
                theme: blindRoot.theme
                title: "예측 잠금 → 봉 공개"
                subtitle: "예측을 해시로 봉인해야만 다음 봉(→ 키)을 열 수 있습니다."
                badgeText: blindRoot.phaseLabel(replayCtrl.phase)
                badgeBg: replayCtrl.phase === "locked_ready_to_reveal" ? theme.positive_soft : theme.accent_soft
                badgeFg: replayCtrl.phase === "locked_ready_to_reveal" ? theme.positive : theme.accent

                RowLayout {
                    Layout.fillWidth: true
                    spacing: theme.spacing_sm

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Text { text: "상승 확률"; color: theme.positive; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                        Ui.CqtTextField { id: upProbInput; Layout.fillWidth: true; theme: blindRoot.theme; text: "0.60" }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Text { text: "하락 확률"; color: theme.negative; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                        Ui.CqtTextField { id: downProbInput; Layout.fillWidth: true; theme: blindRoot.theme; text: "0.30" }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Text { text: "보합 확률"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                        Ui.CqtTextField { id: flatProbInput; Layout.fillWidth: true; theme: blindRoot.theme; text: "0.10" }
                    }
                }

                Ui.CqtTag {
                    theme: blindRoot.theme
                    tone: blindRoot.probSumValid() ? "positive" : "warning"
                    text: blindRoot.probSumValid()
                          ? "확률 합계 = 1.00 (정상)"
                          : "확률 합계가 1.00이 되도록 맞춰주세요"
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Text { text: "무효화 조건 (판단 철회 기준)"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px }
                    Ui.CqtTextField {
                        id: invInput
                        Layout.fillWidth: true
                        theme: blindRoot.theme
                        mono: false
                        text: "종가가 단기 이동평균(SMA3) 아래로 하락하면 철회"
                        placeholderText: "내 예측이 틀렸다고 판단할 조건"
                    }
                }

                Ui.CqtTextField {
                    id: fcIdInput
                    Layout.fillWidth: true
                    theme: blindRoot.theme
                    text: ""
                    placeholderText: "예측 ID (비우면 자동 생성)"
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: theme.spacing_sm

                    Ui.CqtButton {
                        objectName: "lockPredictionButton"
                        Layout.fillWidth: true
                        theme: blindRoot.theme
                        reduceMotion: controller.reduceMotion
                        variant: "standard"
                        text: "1단계 · 예측 잠그기"
                        helpText: "현재 확률 예측을 해시 봉인해 수정 불가능하게 만듭니다"
                        onClicked: replayCtrl.lockPrediction(
                            fcIdInput.text,
                            upProbInput.text,
                            downProbInput.text,
                            flatProbInput.text,
                            invInput.text,
                            "블라인드 훈련 사전 예측"
                        )
                    }

                    Ui.CqtButton {
                        objectName: "revealNextBarButton"
                        Layout.fillWidth: true
                        theme: blindRoot.theme
                        reduceMotion: controller.reduceMotion
                        variant: "primary"
                        text: "2단계 · 다음 봉 ▶"
                        helpText: "예측이 잠긴 상태에서만 다음 캔들을 공개합니다 (단축키: →)"
                        onClicked: replayCtrl.revealNextBar()
                    }
                }
            }

            // Step 3: Scorecard & Sealed History Card
            Ui.CqtCard {
                Layout.fillWidth: true
                Layout.fillHeight: true
                theme: blindRoot.theme
                title: "3단계 · 성적표 & 봉인 기록"

                Text {
                    objectName: "blindScorecardText"
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    text: "잠금·봉인 " + replayCtrl.predictions.length + "건"
                          + "  ·  채점 완료 " + (replayCtrl.scorecard.evaluated_count || 0) + "건"
                          + "  ·  방향 적중률 " + (replayCtrl.scorecard.directional_accuracy || "-")
                          + "  ·  Brier 오차 " + (replayCtrl.scorecard.brier_score || "-")
                    color: theme.text_primary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.description_font_px
                    font.bold: true
                }

                ListView {
                    objectName: "blindPredictionsListView"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 4
                    model: replayCtrl.predictions

                    delegate: Rectangle {
                        required property var modelData
                        width: ListView.view.width
                        height: 36
                        radius: 8
                        color: theme.surface_sunken
                        border.color: modelData.sealed ? theme.positive : theme.accent
                        border.width: 1

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 10
                            anchors.rightMargin: 10
                            spacing: 8

                            Ui.CqtTag {
                                theme: blindRoot.theme
                                tone: modelData.sealed ? "positive" : "accent"
                                text: modelData.sealed ? "봉인" : "잠금"
                            }

                            Text {
                                text: modelData.forecast_id
                                      + " · " + modelData.cycle_index + "봉"
                                      + " · 기준 " + modelData.anchor_price
                                      + " → " + blindRoot.outcomeLabel(modelData.realized_outcome)
                                      + " (" + blindRoot.fmtReturnPct(modelData.realized_return) + ")"
                                color: theme.text_primary
                                font.family: theme.mono_font_family
                                font.pixelSize: theme.weak_font_px
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }
                        }
                    }
                }
            }
        }
    }
}
