import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CryptoQuantCharts 1.0
import "components" as Ui

Item {
    id: blindRoot
    required property var controller
    readonly property var replayCtrl: controller.blindReplay
    readonly property var theme: controller.themeTokens

    function phaseLabel(phaseCode) {
        if (phaseCode === "awaiting_prediction_lock") return "예측 잠금 대기 중"
        if (phaseCode === "locked_ready_to_reveal") return "예측 잠금 완료 · 공개 가능"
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

    Component.onCompleted: replayCtrl.bindPlot(blindCandlePlot)

    ColumnLayout {
        anchors.fill: parent
        spacing: theme.spacing_sm

        // ---- Session Header & Anti-Leak Controls ----
        Ui.CqtCard {
            Layout.fillWidth: true
            theme: blindRoot.theme
            title: "미래 차단 블라인드 훈련"
            subtitle: "미래 캔들과 Y축 범위가 ObservationGate 뒤에서 완전히 격리됩니다. 먼저 상승/하락 확률을 잠가야만 다음 봉을 열 수 있습니다."

            RowLayout {
                Layout.fillWidth: true
                spacing: theme.spacing_sm

                Ui.CqtTextField {
                    id: snapIdField
                    objectName: "blindSnapshotField"
                    Layout.preferredWidth: 170
                    theme: blindRoot.theme
                    text: controller.catalog.selectedSnapshotId
                    placeholderText: "스냅샷 ID (snap_...)"
                    helpText: "훈련에 사용할 과거 시세 스냅샷 ID입니다"
                }

                Ui.CqtComboBox {
                    visible: controller.catalog.snapshots.length > 0
                    Layout.preferredWidth: 120
                    theme: blindRoot.theme
                    model: controller.catalog.snapshots
                    textRole: "symbol"
                    displayText: currentIndex >= 0 && controller.catalog.snapshots[currentIndex]
                                 ? (controller.catalog.snapshots[currentIndex].symbol + " (" + controller.catalog.snapshots[currentIndex].timeframe + ")")
                                 : "스냅샷 고르기"
                    onActivated: function(idx) {
                        var row = controller.catalog.snapshots[idx]
                        if (row && row.snapshot_id) {
                            snapIdField.text = row.snapshot_id
                            controller.catalog.selectSnapshot(row.snapshot_id)
                        }
                    }
                }

                Ui.CqtCheckBox {
                    id: blindMaskBox
                    theme: blindRoot.theme
                    checked: true
                    text: "종목명·날짜 숨기기"
                    helpText: "켜면 편향을 없애기 위해 자산명과 실제 날짜를 블라인드 라벨로 가립니다"
                }

                Ui.CqtButton {
                    objectName: "startBlindReplayButton"
                    theme: blindRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: "primary"
                    text: "블라인드 시작"
                    enabled: !controller.busy
                    helpText: "초기 4개 봉만 공개하고 미래 데이터를 완전히 잠근 세션을 시작합니다"
                    onClicked: replayCtrl.startReplay(snapIdField.text, 4, blindMaskBox.checked, "BLIND-ASSET-01")
                }

                Rectangle { width: 1; height: 24; color: theme.border_soft }

                Text {
                    objectName: "blindHeaderInfoText"
                    text: replayCtrl.maskedDisplay.symbol
                          ? (replayCtrl.maskedDisplay.symbol
                             + "  ·  " + blindRoot.phaseLabel(replayCtrl.phase)
                             + "  ·  공개 " + replayCtrl.maskedDisplay.visible_candle_count + "봉"
                             + "  ·  남은 봉 " + replayCtrl.maskedDisplay.remaining_steps
                             + "  ·  SMA3=" + replayCtrl.smaFastText)
                          : "스냅샷을 선택한 뒤 '블라인드 시작'을 눌러 주세요"
                    color: theme.accent
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.help_font_px
                    font.bold: true
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }
            }
        }

        // ---- Isolated Causal SceneGraph Candle Chart ----
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredHeight: 270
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
                badgeSymbol: "?"
                title: "아직 블라인드 훈련이 시작되지 않았습니다"
                description: "위에서 스냅샷을 선택하고 '블라인드 시작'을 누르면 미래 가격 힌트 없이 앞부분 캔들만 화면에 나타납니다."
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
                    text: "공개 가격 범위: " + blindCandlePlot.axisMin.toFixed(2)
                          + " ~ " + blindCandlePlot.axisMax.toFixed(2)
                          + (replayCtrl.maskedDisplay.as_of ? ("  |  기준 시각 " + replayCtrl.maskedDisplay.as_of) : "")
                    color: theme.text_primary
                    font.family: theme.mono_font_family
                    font.pixelSize: theme.weak_font_px
                }
            }
        }

        // ---- Lock-Before-Reveal Prediction Controls ----
        Ui.CqtCard {
            Layout.fillWidth: true
            theme: blindRoot.theme
            cardPadding: theme.spacing_md
            headerSpacing: 6

            RowLayout {
                Layout.fillWidth: true
                spacing: theme.spacing_sm

                ColumnLayout {
                    spacing: 2
                    Text { text: "예측 ID (비우면 자동)"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px }
                    Ui.CqtTextField {
                        id: fcIdInput
                        Layout.preferredWidth: 118
                        theme: blindRoot.theme
                        text: ""
                        placeholderText: "자동 생성"
                    }
                }
                ColumnLayout {
                    spacing: 2
                    Text { text: "상승 확률"; color: theme.positive; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                    Ui.CqtTextField { id: upProbInput; Layout.preferredWidth: 74; theme: blindRoot.theme; text: "0.60"; helpText: "상승+하락+보합 확률의 합이 1.00이 되어야 합니다" }
                }
                ColumnLayout {
                    spacing: 2
                    Text { text: "하락 확률"; color: theme.negative; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                    Ui.CqtTextField { id: downProbInput; Layout.preferredWidth: 74; theme: blindRoot.theme; text: "0.30" }
                }
                ColumnLayout {
                    spacing: 2
                    Text { text: "보합 확률"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                    Ui.CqtTextField { id: flatProbInput; Layout.preferredWidth: 74; theme: blindRoot.theme; text: "0.10" }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Text { text: "예측 무효화 기준 (내 판단이 틀렸다고 볼 가격·조건)"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px }
                    Ui.CqtTextField {
                        id: invInput
                        Layout.fillWidth: true
                        theme: blindRoot.theme
                        mono: false
                        text: "종가가 단기 이동평균(SMA3) 아래로 하락하면 철회"
                        placeholderText: "무효화 조건을 적으세요"
                    }
                }

                Ui.CqtButton {
                    objectName: "lockPredictionButton"
                    Layout.alignment: Qt.AlignBottom
                    theme: blindRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: "standard"
                    text: "1. 예측 잠그기"
                    helpText: "현재 확률 예측을 해시 봉인하여 다음 봉 공개 후 수정할 수 없게 잠급니다"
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
                    Layout.alignment: Qt.AlignBottom
                    theme: blindRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: "primary"
                    text: "2. 다음 봉 공개 ▶"
                    helpText: "예측이 잠긴 상태에서만 다음 캔들을 1개 공개하고 예측 정확도를 채점합니다 (단축키: →)"
                    onClicked: replayCtrl.revealNextBar()
                }
            }
        }

        // ---- Sealed Predictions & Live Scorecard ----
        Ui.CqtCard {
            Layout.fillWidth: true
            Layout.preferredHeight: 146
            theme: blindRoot.theme
            cardPadding: theme.spacing_md
            headerSpacing: 6

            Text {
                objectName: "blindScorecardText"
                text: "잠금·봉인된 예측 " + replayCtrl.predictions.length + "건"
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
                    height: 32
                    radius: 8
                    color: theme.surface_sunken
                    border.color: modelData.sealed ? theme.positive : theme.accent
                    border.width: 1

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 10
                        anchors.rightMargin: 10
                        spacing: 10

                        Ui.CqtTag {
                            theme: blindRoot.theme
                            tone: modelData.sealed ? "positive" : "accent"
                            text: modelData.sealed ? "봉인 완료" : "잠금 중"
                        }

                        Text {
                            text: modelData.forecast_id
                                  + "  |  단계 " + modelData.cycle_index
                                  + "  |  기준가 " + modelData.anchor_price
                                  + "  |  실제 결과: " + blindRoot.outcomeLabel(modelData.realized_outcome)
                                  + " (" + modelData.realized_return + ")"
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
