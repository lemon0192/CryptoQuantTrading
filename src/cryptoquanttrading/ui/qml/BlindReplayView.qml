import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CryptoQuantCharts 1.0

Item {
    id: blindRoot
    required property var controller
    readonly property var replayCtrl: controller.blindReplay
    readonly property var theme: controller.themeTokens

    Component.onCompleted: replayCtrl.bindPlot(blindCandlePlot)

    ColumnLayout {
        anchors.fill: parent
        spacing: theme.spacing_sm

        // ---- Blind Session Header & Anti-Leak Status ----
        Rectangle {
            Layout.fillWidth: true
            height: 52
            color: theme.surface
            border.color: theme.border
            border.width: 1
            radius: theme.radius_px

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: theme.spacing_md
                anchors.rightMargin: theme.spacing_md
                spacing: theme.spacing_sm

                TextField {
                    id: snapIdField
                    objectName: "blindSnapshotField"
                    Layout.preferredWidth: 180
                    placeholderText: "Snapshot ID"
                    color: theme.text_primary
                    font.family: theme.mono_font_family
                    background: Rectangle { color: theme.background; border.color: theme.border; radius: 4 }
                }

                CheckBox {
                    id: blindMaskBox
                    text: "Mask Asset/Dates"
                    checked: true
                }

                Button {
                    objectName: "startBlindReplayButton"
                    text: "Start Replay"
                    enabled: !controller.busy
                    onClicked: replayCtrl.startReplay(snapIdField.text, 4, blindMaskBox.checked, "BLIND-ASSET-01")
                }

                Text {
                    objectName: "blindHeaderInfoText"
                    text: replayCtrl.maskedDisplay.symbol
                          ? (replayCtrl.maskedDisplay.symbol
                             + " | phase=" + replayCtrl.phase
                             + " | bars=" + replayCtrl.maskedDisplay.visible_candle_count
                             + " | left=" + replayCtrl.maskedDisplay.remaining_steps
                             + " | SMA3=" + replayCtrl.smaFastText)
                          : "Start session behind ObservationGate (no future axis leak)"
                    color: theme.accent
                    font.family: theme.mono_font_family
                    font.pixelSize: theme.mono_font_px
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }
            }
        }

        // ---- Isolated Causal SceneGraph Candle Chart ----
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredHeight: 280
            color: theme.background
            border.color: theme.border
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

            Rectangle {
                anchors.top: parent.top
                anchors.right: parent.right
                anchors.margins: 8
                radius: 4
                color: theme.surface_elevated
                border.color: theme.border
                border.width: 1
                implicitWidth: maskedAxisTxt.implicitWidth + 14
                implicitHeight: maskedAxisTxt.implicitHeight + 8

                Text {
                    id: maskedAxisTxt
                    objectName: "blindAxisBoundsText"
                    anchors.centerIn: parent
                    text: "Causal Y:[" + blindCandlePlot.axisMin.toFixed(2)
                          + " .. " + blindCandlePlot.axisMax.toFixed(2) + "]"
                          + (replayCtrl.maskedDisplay.as_of ? (" | as_of=" + replayCtrl.maskedDisplay.as_of) : "")
                    color: theme.text_primary
                    font.family: theme.mono_font_family
                    font.pixelSize: theme.mono_font_px
                }
            }
        }

        // ---- Lock-Before-Reveal Controls ----
        Rectangle {
            Layout.fillWidth: true
            height: 92
            color: theme.surface
            border.color: theme.border
            border.width: 1
            radius: theme.radius_px

            RowLayout {
                anchors.fill: parent
                anchors.margins: theme.spacing_sm
                spacing: theme.spacing_sm

                TextField {
                    id: fcIdInput
                    Layout.preferredWidth: 120
                    text: ""
                    placeholderText: "Auto ID"
                    color: theme.text_primary
                    background: Rectangle { color: theme.background; border.color: theme.border; radius: 4 }
                }
                TextField {
                    id: upProbInput
                    Layout.preferredWidth: 68
                    text: "0.60"
                    placeholderText: "Up"
                    color: theme.text_primary
                    background: Rectangle { color: theme.background; border.color: theme.border; radius: 4 }
                }
                TextField {
                    id: downProbInput
                    Layout.preferredWidth: 68
                    text: "0.30"
                    placeholderText: "Down"
                    color: theme.text_primary
                    background: Rectangle { color: theme.background; border.color: theme.border; radius: 4 }
                }
                TextField {
                    id: flatProbInput
                    Layout.preferredWidth: 68
                    text: "0.10"
                    placeholderText: "Flat"
                    color: theme.text_primary
                    background: Rectangle { color: theme.background; border.color: theme.border; radius: 4 }
                }
                TextField {
                    id: invInput
                    Layout.fillWidth: true
                    text: "Close drops below causal SMA3"
                    placeholderText: "Invalidation condition"
                    color: theme.text_primary
                    background: Rectangle { color: theme.background; border.color: theme.border; radius: 4 }
                }

                Button {
                    objectName: "lockPredictionButton"
                    text: "Lock Forecast"
                    onClicked: replayCtrl.lockPrediction(
                        fcIdInput.text,
                        upProbInput.text,
                        downProbInput.text,
                        flatProbInput.text,
                        invInput.text,
                        "Pre-reveal causal replay call"
                    )
                }

                Button {
                    objectName: "revealNextBarButton"
                    text: "Reveal Next Bar >>"
                    onClicked: replayCtrl.revealNextBar()
                }
            }
        }

        // ---- Sealed Predictions & Live Blind Scorecard ----
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 140
            color: theme.surface
            border.color: theme.border
            border.width: 1
            radius: theme.radius_px

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: theme.spacing_sm
                spacing: 4

                Text {
                    objectName: "blindScorecardText"
                    text: "Locked & Sealed Forecasts (" + replayCtrl.predictions.length + ")"
                          + "  |  Evaluated=" + (replayCtrl.scorecard.evaluated_count || 0)
                          + "  |  Acc=" + (replayCtrl.scorecard.directional_accuracy || "-")
                          + "  |  Brier=" + (replayCtrl.scorecard.brier_score || "-")
                    color: theme.text_primary
                    font.family: theme.mono_font_family
                    font.pixelSize: theme.mono_font_px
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
                        height: 28
                        color: theme.background
                        border.color: modelData.sealed ? theme.positive : theme.accent
                        border.width: 1

                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.left: parent.left
                            anchors.leftMargin: 8
                            anchors.right: parent.right
                            anchors.rightMargin: 8
                            text: modelData.forecast_id
                                  + " | step=" + modelData.cycle_index
                                  + " | anchor=" + modelData.anchor_price
                                  + " | " + (modelData.sealed ? "SEALED" : "LOCKED")
                                  + " | outcome=" + modelData.realized_outcome
                                  + " (" + modelData.realized_return + ")"
                            color: theme.text_primary
                            font.family: theme.mono_font_family
                            font.pixelSize: theme.mono_font_px
                            elide: Text.ElideRight
                        }
                    }
                }
            }
        }
    }
}
