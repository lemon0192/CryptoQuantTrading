import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components" as Ui

Item {
    id: researchRoot
    required property var controller
    readonly property var researchCtrl: controller.research
    readonly property var theme: controller.themeTokens
    property string selectedBias: "bullish"
    property string reviseDecision: "WAIT"
    property bool evidenceIsFact: true

    function scenarioTitle(name) {
        var n = String(name || "").toLowerCase()
        if (n === "bull") return "강세 시나리오 (상승)"
        if (n === "bear") return "약세 시나리오 (하락)"
        if (n === "sideways") return "횡보 시나리오 (박스권)"
        return n.toUpperCase()
    }

    function scenarioTone(name) {
        var n = String(name || "").toLowerCase()
        if (n === "bull") return theme.positive
        if (n === "bear") return theme.negative
        return theme.warning
    }

    function biasKoreanLabel(code) {
        if (code === "bullish") return "상승 우위"
        if (code === "bearish") return "하락 우위"
        return "중립·관망"
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: theme.spacing_md

        // ---- Top Action Toolbar ----
        Ui.CqtCard {
            Layout.fillWidth: true
            theme: researchRoot.theme
            title: "④ 실험 보관 · AI 근거 검증 · 보고서 내보내기"
            subtitle: "① 백테스트 결과를 해시와 함께 영구 보관하고, ② 확인된 팩트만으로 3가지 시나리오를 생성한 뒤 JSON/CSV 보고서를 내보냅니다."

            RowLayout {
                Layout.fillWidth: true
                spacing: theme.spacing_sm

                ColumnLayout {
                    spacing: 2
                    Text { text: "실험 이름 (보관용)"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px }
                    Ui.CqtTextField {
                        id: expNameField
                        objectName: "researchExpNameField"
                        Layout.preferredWidth: 168
                        theme: researchRoot.theme
                        mono: false
                        text: researchCtrl.suggestedExperimentName
                        placeholderText: "예: 이평선교차_테스트"
                        helpText: "재현 가능한 실험 보관함에 저장할 이름입니다"
                    }
                }

                Ui.CqtButton {
                    objectName: "archiveExperimentButton"
                    Layout.alignment: Qt.AlignBottom
                    theme: researchRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: "standard"
                    text: "최신 백테스트 저장"
                    enabled: !controller.busy
                    helpText: "방금 완료한 백테스트 설정과 결과 해시를 보관함에 저장합니다"
                    onClicked: researchCtrl.archiveLatestBacktest(expNameField.text, "rule-v1", "prompt-v1")
                }

                Rectangle { width: 1; height: 34; Layout.alignment: Qt.AlignBottom; color: theme.border_soft }

                ColumnLayout {
                    spacing: 2
                    Text { text: "예측 ID (체계적 기록)"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px }
                    Ui.CqtTextField {
                        id: forecastIdField
                        objectName: "researchForecastIdField"
                        Layout.preferredWidth: 124
                        theme: researchRoot.theme
                        text: researchCtrl.suggestedForecastId
                        placeholderText: "자동 번호"
                        helpText: "생성할 예측 체인의 고유 식별자입니다"
                    }
                }

                ColumnLayout {
                    spacing: 2
                    Text { text: "사전 시각 (Bias)"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px }
                    RowLayout {
                        spacing: 4
                        Ui.CqtStepFlowChip {
                            theme: researchRoot.theme
                            reduceMotion: controller.reduceMotion
                            selected: researchRoot.selectedBias === "bullish"
                            text: "상승"
                            onClicked: researchRoot.selectedBias = "bullish"
                        }
                        Ui.CqtStepFlowChip {
                            theme: researchRoot.theme
                            reduceMotion: controller.reduceMotion
                            selected: researchRoot.selectedBias === "neutral"
                            text: "중립"
                            onClicked: researchRoot.selectedBias = "neutral"
                        }
                        Ui.CqtStepFlowChip {
                            theme: researchRoot.theme
                            reduceMotion: controller.reduceMotion
                            selected: researchRoot.selectedBias === "bearish"
                            text: "하락"
                            onClicked: researchRoot.selectedBias = "bearish"
                        }
                    }
                }

                Ui.CqtButton {
                    objectName: "runThesisButton"
                    Layout.alignment: Qt.AlignBottom
                    theme: researchRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: "primary"
                    text: "AI 근거·시나리오 분석"
                    enabled: !controller.busy
                    helpText: "미확인 루머와 미래 시점 자료를 자동 배제하고 상승/하락/횡보 시나리오를 만듭니다"
                    onClicked: researchCtrl.runScenarioAnalysisNow(
                        forecastIdField.text,
                        researchRoot.selectedBias
                    )
                }

                Ui.CqtButton {
                    objectName: "exportReportsButton"
                    Layout.alignment: Qt.AlignBottom
                    theme: researchRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: "standard"
                    text: "보고서(JSON·CSV) 내보내기"
                    enabled: !controller.busy
                    helpText: "요약 지표, 자산 곡선, 매매 내역, 스트레스 결과를 파일로 저장합니다"
                    onClicked: researchCtrl.exportLatestReports("", "report")
                }

                Item { Layout.fillWidth: true }
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: analystStatusLbl.implicitHeight + 12
                radius: theme.radius_control
                color: theme.surface_sunken
                border.color: theme.border_soft
                border.width: 1

                Text {
                    id: analystStatusLbl
                    objectName: "analystStatusText"
                    anchors.fill: parent
                    anchors.margins: 6
                    text: "AI 근거 분석 상태: " + researchCtrl.analystStatusText
                    color: theme.accent
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.help_font_px
                    font.bold: true
                    wrapMode: Text.WordWrap
                }
            }
        }

        // ---- Malbit Split Master-Detail Area ----
        Ui.CqtSplitPane {
            Layout.fillWidth: true
            Layout.fillHeight: true
            theme: researchRoot.theme
            reduceMotion: controller.reduceMotion
            splitRatio: 0.34
            defaultRatio: 0.34
            minLeftWidth: 290
            minRightWidth: 440

            // Left Pane: Saved Reproducible Experiments
            leftData: Ui.CqtCard {
                anchors.fill: parent
                theme: researchRoot.theme
                title: "저장된 재현 실험 (" + researchCtrl.experiments.length + "건)"
                subtitle: "설계 해시와 결과 해시가 함께 기록되어 언제든 재현할 수 있습니다."

                Ui.CqtEmptyState {
                    visible: researchCtrl.experiments.length === 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    theme: researchRoot.theme
                    reduceMotion: controller.reduceMotion
                    badgeSymbol: "④"
                    title: "저장된 실험이 아직 없습니다"
                    description: "백테스트를 1회 실행한 뒤 위에서 '최신 백테스트 저장'을 누르면 영구 실험 노트에 기록됩니다."
                    actionText: "② 백테스트로 이동 →"
                    onActionClicked: controller.selectTab(1)
                }

                ListView {
                    objectName: "experimentsListView"
                    visible: researchCtrl.experiments.length > 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 6
                    model: researchCtrl.experiments

                    delegate: Rectangle {
                        required property var modelData
                        readonly property bool selected: researchCtrl.activeExperimentId === modelData.experiment_id
                        width: ListView.view.width
                        height: 60
                        radius: theme.radius_control
                        color: selected
                               ? theme.selected_panel
                               : (expHover.containsMouse ? theme.surface_hover : theme.surface_sunken)
                        border.color: selected ? theme.accent : theme.border_soft
                        border.width: selected ? 1.5 : 1

                        MouseArea {
                            id: expHover
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: researchCtrl.selectExperiment(modelData.experiment_id)
                        }

                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: 8
                            spacing: 3

                            Text {
                                text: modelData.experiment_name + "  (" + modelData.experiment_id + ")"
                                color: theme.text_primary
                                font.family: theme.sans_font_family
                                font.pixelSize: theme.description_font_px
                                font.bold: true
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }
                            Text {
                                text: "설정 " + String(modelData.spec_hash).slice(0, 10)
                                      + "  ·  결과 " + String(modelData.result_digest).slice(0, 10)
                                color: theme.text_secondary
                                font.family: theme.mono_font_family
                                font.pixelSize: theme.weak_font_px
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }
                        }
                    }
                }

                Text {
                    objectName: "experimentDetailDigestText"
                    Layout.fillWidth: true
                    text: researchCtrl.activeExperimentDetail.result_digest
                          ? ("선택된 결과 무결성 해시: " + String(researchCtrl.activeExperimentDetail.result_digest).slice(0, 24))
                          : "항목을 클릭하면 무결성 해시가 표시됩니다"
                    color: theme.text_secondary
                    font.family: theme.mono_font_family
                    font.pixelSize: theme.weak_font_px
                    elide: Text.ElideRight
                }
            }

            // Right Pane: Evidence Ledger, Scenarios Triad & Revision Chain
            rightData: ColumnLayout {
                anchors.fill: parent
                spacing: theme.spacing_sm

                Ui.CqtCard {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    theme: researchRoot.theme
                    title: "시점 기준 근거 원장 (" + researchCtrl.evidenceRows.length + "건)"
                    subtitle: "확인된 팩트(초록·채택)와 미확인 루머·미래 시점 정보(주황·제외)를 엄격히 분리해 표시합니다."

                    Ui.CqtEmptyState {
                        visible: researchCtrl.evidenceRows.length === 0
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        theme: researchRoot.theme
                        reduceMotion: controller.reduceMotion
                        badgeSymbol: "✓"
                        title: "아직 분류된 근거 항목이 없습니다"
                        description: "아래 입력칸에 근거를 직접 추가한 뒤 'AI 근거·시나리오 분석'을 누르면 팩트와 루머로 판별해 분류합니다."
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        Ui.CqtStepFlowChip {
                            theme: researchRoot.theme
                            reduceMotion: controller.reduceMotion
                            selected: researchRoot.evidenceIsFact
                            text: "확인된 사실"
                            onClicked: researchRoot.evidenceIsFact = true
                        }
                        Ui.CqtStepFlowChip {
                            theme: researchRoot.theme
                            reduceMotion: controller.reduceMotion
                            selected: !researchRoot.evidenceIsFact
                            text: "미확인 루머"
                            onClicked: researchRoot.evidenceIsFact = false
                        }
                        Ui.CqtTextField {
                            id: evidenceSummaryField
                            objectName: "evidenceSummaryField"
                            Layout.fillWidth: true
                            theme: researchRoot.theme
                            mono: false
                            placeholderText: "근거 한 줄 요약 (예: 현물 ETF 순유입 발표)"
                            helpText: "루머로 표시한 항목은 확률 계산에서 자동 제외됩니다"
                        }
                        Ui.CqtTextField {
                            id: evidenceSourceField
                            Layout.preferredWidth: 120
                            theme: researchRoot.theme
                            mono: false
                            placeholderText: "출처"
                            helpText: "출처 이름 (비우면 자동 입력)"
                        }
                        Ui.CqtButton {
                            objectName: "addEvidenceButton"
                            theme: researchRoot.theme
                            reduceMotion: controller.reduceMotion
                            variant: "standard"
                            text: "근거 추가"
                            enabled: !controller.busy
                            onClicked: {
                                researchCtrl.addQuickEvidence(evidenceSummaryField.text, evidenceSourceField.text, researchRoot.evidenceIsFact, "")
                                evidenceSummaryField.text = ""
                            }
                        }
                    }

                    ListView {
                        objectName: "evidenceListView"
                        visible: researchCtrl.evidenceRows.length > 0
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        spacing: 6
                        model: researchCtrl.evidenceRows

                        delegate: Rectangle {
                            required property var modelData
                            width: ListView.view.width
                            height: 46
                            radius: theme.radius_control
                            color: modelData.admissible ? theme.positive_soft : theme.warning_soft
                            border.color: modelData.admissible ? theme.positive : theme.warning
                            border.width: 1

                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 10
                                anchors.rightMargin: 10
                                spacing: 10

                                Ui.CqtTag {
                                    theme: researchRoot.theme
                                    tone: modelData.admissible ? "positive" : "warning"
                                    text: modelData.admissible ? "팩트 채택" : "루머·미래 제외"
                                }

                                Text {
                                    text: modelData.evidence_id
                                    color: theme.text_secondary
                                    font.family: theme.mono_font_family
                                    font.pixelSize: theme.weak_font_px
                                }

                                Text {
                                    text: modelData.source_name + "  —  "
                                          + (modelData.exclusion_reason
                                             ? ("제외 사유: " + modelData.exclusion_reason)
                                             : modelData.summary)
                                    color: theme.text_primary
                                    font.family: theme.sans_font_family
                                    font.pixelSize: theme.help_font_px
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }
                            }
                        }
                    }
                }

                // Scenarios Triad
                RowLayout {
                    visible: researchCtrl.scenarioTriadRows.length > 0
                    Layout.fillWidth: true
                    Layout.fillHeight: false
                    Layout.preferredHeight: 152
                    spacing: theme.spacing_sm

                    Repeater {
                        model: researchCtrl.scenarioTriadRows

                        Rectangle {
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            radius: theme.radius_px
                            color: theme.surface
                            border.color: researchRoot.scenarioTone(modelData.name)
                            border.width: 1

                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: 10
                                spacing: 4

                                Text {
                                    text: researchRoot.scenarioTitle(modelData.name) + " · " + modelData.implied_bias
                                    color: researchRoot.scenarioTone(modelData.name)
                                    font.family: theme.sans_font_family
                                    font.bold: true
                                    font.pixelSize: theme.description_font_px
                                }
                                Text {
                                    text: "발동 조건: " + modelData.trigger_condition
                                    color: theme.text_primary
                                    font.family: theme.sans_font_family
                                    font.pixelSize: theme.weak_font_px
                                    wrapMode: Text.WordWrap
                                    Layout.fillWidth: true
                                }
                                Text {
                                    text: "무효화 조건: " + modelData.invalidation
                                    color: theme.text_secondary
                                    font.family: theme.sans_font_family
                                    font.pixelSize: theme.weak_font_px
                                    wrapMode: Text.WordWrap
                                    Layout.fillWidth: true
                                }
                            }
                        }
                    }
                }

                // Immutable Forecast Revision History
                Ui.CqtCard {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 190
                    theme: researchRoot.theme
                    cardPadding: theme.spacing_md
                    headerSpacing: 6

                    Text {
                        objectName: "revisionChainHeaderText"
                        text: "예측 수정 이력 (불변 해시 체인 · 총 " + researchCtrl.revisionHistoryRows.length + "회 수정)"
                        color: theme.text_primary
                        font.family: theme.sans_font_family
                        font.bold: true
                        font.pixelSize: theme.description_font_px
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        Repeater {
                            model: [
                                { code: "WAIT", label: "관망" },
                                { code: "NO_TRADE", label: "거래 안 함" },
                                { code: "REDUCE_RISK", label: "위험 축소" }
                            ]
                            delegate: Ui.CqtStepFlowChip {
                                required property var modelData
                                theme: researchRoot.theme
                                reduceMotion: controller.reduceMotion
                                selected: researchRoot.reviseDecision === modelData.code
                                text: modelData.label
                                onClicked: researchRoot.reviseDecision = modelData.code
                            }
                        }
                        Ui.CqtTextField {
                            id: reviseReasonField
                            objectName: "reviseReasonField"
                            Layout.fillWidth: true
                            theme: researchRoot.theme
                            mono: false
                            placeholderText: "수정 사유 (필수)"
                            helpText: "수정은 기존 기록을 지우지 않고 새 버전으로 해시 체인에 추가됩니다"
                        }
                        Ui.CqtButton {
                            objectName: "reviseForecastButton"
                            theme: researchRoot.theme
                            reduceMotion: controller.reduceMotion
                            variant: "standard"
                            text: "예측 수정"
                            enabled: !controller.busy && researchCtrl.activeForecastId.length > 0
                            onClicked: {
                                researchCtrl.reviseActiveForecastNow(reviseReasonField.text, researchRoot.reviseDecision, "0")
                                reviseReasonField.text = ""
                            }
                        }
                    }

                    ListView {
                        objectName: "revisionHistoryListView"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        spacing: 4
                        model: researchCtrl.revisionHistoryRows

                        delegate: Rectangle {
                            required property var modelData
                            width: ListView.view.width
                            height: 30
                            radius: 8
                            color: theme.surface_sunken
                            border.color: modelData.revised_after_expiry ? theme.warning : theme.border_soft
                            border.width: 1

                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                anchors.left: parent.left
                                anchors.leftMargin: 10
                                anchors.right: parent.right
                                anchors.rightMargin: 10
                                text: "버전 v" + modelData.revision
                                      + "  |  판단: " + modelData.decision
                                      + "  |  해시 " + modelData.digest_short
                                      + " ← 이전 " + modelData.previous_digest_short
                                      + "  |  사유: " + modelData.revision_reason
                                color: theme.text_primary
                                font.family: theme.mono_font_family
                                font.pixelSize: theme.weak_font_px
                                elide: Text.ElideRight
                            }
                        }
                    }
                }
            }
        }
    }
}
