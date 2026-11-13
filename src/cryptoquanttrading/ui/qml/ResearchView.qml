import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components" as Ui

Item {
    id: researchRoot
    required property var controller
    readonly property var researchCtrl: controller.research
    readonly property var theme: controller.themeTokens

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

    ColumnLayout {
        anchors.fill: parent
        spacing: theme.spacing_md

        // ---- Action Toolbar Card ----
        Ui.CqtCard {
            Layout.fillWidth: true
            theme: researchRoot.theme
            title: "실험 보관 · AI 근거 검증 · 분석 보고서 내보내기"
            subtitle: "① 방금 돌린 백테스트를 해시와 함께 저장하거나, ② 특정 시점(as_of) 기준 팩트만 추려 3가지 시장 시나리오를 생성합니다."
            badgeText: researchCtrl.analystStatusText
            badgeBg: theme.accent_soft
            badgeFg: theme.accent

            RowLayout {
                Layout.fillWidth: true
                spacing: theme.spacing_sm

                ColumnLayout {
                    spacing: 2
                    Text { text: "실험 이름 (저장용)"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px }
                    Ui.CqtTextField {
                        id: expNameField
                        objectName: "researchExpNameField"
                        Layout.preferredWidth: 160
                        theme: researchRoot.theme
                        text: "alpha-exp"
                        placeholderText: "예: btc-sma-v1"
                        helpText: "재현 가능한 실험 아카이브에 붙일 이름입니다"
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
                    helpText: "가장 최근에 완료된 백테스트 결과와 파라미터 해시를 영구 실험 목록에 저장합니다"
                    onClicked: researchCtrl.archiveLatestBacktest(expNameField.text, "rule-v1", "prompt-v1")
                }

                Rectangle { width: 1; height: 34; Layout.alignment: Qt.AlignBottom; color: theme.border_soft }

                ColumnLayout {
                    spacing: 2
                    Text { text: "예측 ID (분석용)"; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px }
                    Ui.CqtTextField {
                        id: forecastIdField
                        objectName: "researchForecastIdField"
                        Layout.preferredWidth: 138
                        theme: researchRoot.theme
                        text: "fc-ui-001"
                        placeholderText: "fc-ui-001"
                        helpText: "생성할 예측 체인의 고유 식별자입니다"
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
                    helpText: "확인되지 않은 루머와 미래 시점 데이터를 걸러낸 뒤 상승/하락/횡보 시나리오를 생성합니다"
                    onClicked: researchCtrl.runScenarioAnalysis(
                        forecastIdField.text,
                        "2026-01-05T00:00:00Z",
                        "BTCUSDT",
                        "bullish"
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
                    helpText: "요약 지표, 자산 곡선, 매매 내역, 스트레스 테스트 결과를 파일로 저장합니다"
                    onClicked: researchCtrl.exportLatestReports("", "report")
                }

                Item { Layout.fillWidth: true }

                Text {
                    objectName: "analystStatusText"
                    text: researchCtrl.analystStatusText
                    color: theme.accent
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.help_font_px
                    font.bold: true
                    elide: Text.ElideRight
                    Layout.alignment: Qt.AlignBottom
                    Layout.maximumWidth: 280
                }
            }
        }

        // ---- Split Master-Detail Area ----
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: theme.spacing_md

            // Left Pane: Saved Reproducible Experiments
            Ui.CqtCard {
                Layout.preferredWidth: 340
                Layout.fillHeight: true
                theme: researchRoot.theme
                title: "저장된 재현 실험 (" + researchCtrl.experiments.length + "건)"
                subtitle: "백테스트 설정 해시와 결과 해시가 함께 기록됩니다."

                Ui.CqtEmptyState {
                    visible: researchCtrl.experiments.length === 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    theme: researchRoot.theme
                    reduceMotion: controller.reduceMotion
                    badgeSymbol: "R"
                    title: "저장된 실험이 없습니다"
                    description: "백테스트를 한 번 실행한 뒤 위의 '최신 백테스트 저장'을 누르면 여기에 기록됩니다."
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
                        height: 56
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
                            spacing: 2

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
                                text: "설정 해시: " + String(modelData.spec_hash).slice(0, 10)
                                      + "  ·  결과 해시: " + String(modelData.result_digest).slice(0, 10)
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
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: theme.spacing_sm

                // Evidence Ledger
                Ui.CqtCard {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    theme: researchRoot.theme
                    title: "시점 기준 근거 원장 (" + researchCtrl.evidenceRows.length + "건)"
                    subtitle: "확인된 팩트(채택)와 미확인 루머·미래 시점 정보(제외)를 엄격히 분리해 표시합니다."

                    Ui.CqtEmptyState {
                        visible: researchCtrl.evidenceRows.length === 0
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        theme: researchRoot.theme
                        reduceMotion: controller.reduceMotion
                        badgeSymbol: "E"
                        title: "아직 분류된 근거 항목이 없습니다"
                        description: "위의 'AI 근거·시나리오 분석' 버튼을 누르면 등록된 근거들을 팩트와 루머로 자동 판정합니다."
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
                            height: 44
                            radius: theme.radius_control
                            color: theme.surface_sunken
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
                                    text: modelData.admissible ? "채택됨" : "제외됨"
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
                    Layout.preferredHeight: 118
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
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }
                            }
                        }
                    }
                }

                // Immutable Forecast Revision History
                Ui.CqtCard {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 136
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
