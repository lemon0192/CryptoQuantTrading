import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components" as Ui

Item {
    id: paperRoot
    required property var controller
    readonly property var paperCtrl: controller.paper
    readonly property var theme: controller.themeTokens

    function feedStatusLabel(statusCode) {
        if (statusCode === "OK") return "연결 정상"
        if (statusCode === "OFFLINE") return "연결 끊김"
        if (statusCode === "STALE") return "데이터 지연"
        return String(statusCode || "-")
    }

    function modeDescription(modeCode) {
        if (modeCode === "rule_only") return "규칙 기반 전략 신호만 사용해 모의 체결합니다 (AI 개입 없음)."
        if (modeCode === "hybrid") return "규칙 전략과 AI 근거 분석을 결합하되 RiskGate 한도를 엄격히 적용합니다."
        if (modeCode === "ai_advisory") return "AI 자문 신호를 참고하되 모든 주문은 RiskGate와 인간 비상 정지 통제를 받습니다."
        return ""
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: theme.spacing_md

        // ---- Simulation Wallet & Safety Status Card ----
        Ui.CqtCard {
            Layout.fillWidth: true
            theme: paperRoot.theme

            RowLayout {
                Layout.fillWidth: true
                spacing: theme.spacing_md

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 4

                    Text {
                        objectName: "paperWalletTitleText"
                        text: "모의투자 가상 지갑 [" + paperCtrl.wallet.account_id + "]  ·  "
                              + paperCtrl.wallet.symbol + " (" + paperCtrl.wallet.timeframe + ")"
                        color: theme.text_primary
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.section_title_px
                        font.bold: true
                    }

                    Text {
                        objectName: "paperWalletMetricsText"
                        text: "현금 " + paperCtrl.wallet.cash
                              + "  ·  보유 수량 " + paperCtrl.wallet.position_qty
                              + "  ·  총 평가 자산 " + paperCtrl.wallet.equity
                              + "  ·  누적 수수료 " + paperCtrl.wallet.cumulative_fees
                              + "  ·  상태 해시 " + paperCtrl.wallet.state_digest
                        color: theme.accent
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.help_font_px
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }
                }

                Rectangle {
                    radius: height / 2
                    color: paperCtrl.health.emergency_stop_active ? theme.danger_soft : theme.positive_soft
                    border.color: paperCtrl.health.emergency_stop_active ? theme.danger : theme.positive
                    border.width: 1.5
                    implicitWidth: simBadgeTxt.implicitWidth + 24
                    implicitHeight: 34

                    Text {
                        id: simBadgeTxt
                        objectName: "paperSafetyBadgeText"
                        anchors.centerIn: parent
                        text: paperCtrl.health.emergency_stop_active
                              ? "비상 정지 활성 · 모의 주문 0건 차단 중"
                              : "모의투자 전용 · 실거래소 연결 없음"
                        color: paperCtrl.health.emergency_stop_active ? theme.danger : theme.positive
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.help_font_px
                        font.bold: true
                    }
                }
            }
        }

        // ---- Coordinator Mode, Health Monitor & Human Emergency Controls ----
        Ui.CqtCard {
            Layout.fillWidth: true
            theme: paperRoot.theme
            title: "코디네이터 모드 · RiskGate 안전 제어"
            subtitle: paperRoot.modeDescription(paperCtrl.coordinatorMode)

            RowLayout {
                Layout.fillWidth: true
                spacing: theme.spacing_sm

                Text {
                    text: "판단 모드:"
                    color: theme.text_secondary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.help_font_px
                    font.bold: true
                }

                Ui.CqtButton {
                    theme: paperRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: paperCtrl.coordinatorMode === "rule_only" ? "selected" : "standard"
                    text: "규칙 전용"
                    helpText: "등록된 정량 규칙만으로 모의 매매를 판단합니다 (rule_only)"
                    onClicked: paperCtrl.setCoordinatorMode("rule_only")
                }
                Ui.CqtButton {
                    theme: paperRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: paperCtrl.coordinatorMode === "hybrid" ? "selected" : "standard"
                    text: "하이브리드"
                    helpText: "규칙 + AI 검증을 함께 적용합니다 (hybrid)"
                    onClicked: paperCtrl.setCoordinatorMode("hybrid")
                }
                Ui.CqtButton {
                    theme: paperRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: paperCtrl.coordinatorMode === "ai_advisory" ? "selected" : "standard"
                    text: "AI 자문"
                    helpText: "AI 자문 중심 판단 (RiskGate 한도 및 비상 정지는 항상 최우선)"
                    onClicked: paperCtrl.setCoordinatorMode("ai_advisory")
                }

                Rectangle { width: 1; height: 24; color: theme.border_soft }

                Ui.CqtTextField {
                    id: paperSnapField
                    objectName: "paperSnapshotField"
                    Layout.preferredWidth: 160
                    theme: paperRoot.theme
                    text: controller.catalog.selectedSnapshotId
                    placeholderText: "스냅샷 ID (snap_...)"
                }

                Ui.CqtComboBox {
                    visible: controller.catalog.snapshots.length > 0
                    Layout.preferredWidth: 118
                    theme: paperRoot.theme
                    model: controller.catalog.snapshots
                    textRole: "symbol"
                    displayText: currentIndex >= 0 && controller.catalog.snapshots[currentIndex]
                                 ? (controller.catalog.snapshots[currentIndex].symbol + " (" + controller.catalog.snapshots[currentIndex].timeframe + ")")
                                 : "스냅샷 선택"
                    onActivated: function(idx) {
                        var row = controller.catalog.snapshots[idx]
                        if (row && row.snapshot_id) {
                            paperSnapField.text = row.snapshot_id
                            controller.catalog.selectSnapshot(row.snapshot_id)
                        }
                    }
                }

                Ui.CqtButton {
                    objectName: "stepPaperButton"
                    theme: paperRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: "primary"
                    text: "1봉 모의 진행 ▶"
                    enabled: !controller.busy
                    helpText: "스냅샷의 다음 1개 봉에 대해 RiskGate 심사를 거쳐 모의 체결을 시뮬레이션합니다"
                    onClicked: paperCtrl.stepSnapshot(paperSnapField.text, 1, 0)
                }

                Item { Layout.fillWidth: true }

                Ui.CqtButton {
                    objectName: "emergencyStopButton"
                    theme: paperRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: "danger"
                    text: "비상 정지"
                    helpText: "모든 신규 포지션 진입을 즉시 차단합니다 (AI는 해제 불가)"
                    onClicked: paperCtrl.triggerEmergencyStop("관리자 RiskGate 수동 비상 정지")
                }
                Ui.CqtButton {
                    objectName: "clearEmergencyStopButton"
                    theme: paperRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: "standard"
                    text: "정지 해제 (관리자)"
                    enabled: paperCtrl.emergencyStopActive
                    helpText: "사람 관리자(human_risk_owner)만 비상 정지를 해제할 수 있습니다"
                    onClicked: paperCtrl.clearEmergencyStop("human_risk_owner")
                }
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: healthTxt.implicitHeight + 14
                radius: theme.radius_control
                color: theme.surface_sunken

                Text {
                    id: healthTxt
                    objectName: "paperConnectionHealthText"
                    anchors.fill: parent
                    anchors.margins: 8
                    text: "연결 상태  ·  시세 피드: " + paperRoot.feedStatusLabel(paperCtrl.health.exchange_feed_status)
                          + "  |  AI 분석기: " + paperRoot.feedStatusLabel(paperCtrl.health.ai_coordinator_status)
                          + "  |  지연: " + paperCtrl.health.staleness_seconds + "초"
                          + "  |  모드: " + paperCtrl.health.coordinator_mode
                          + "  |  정책: " + paperCtrl.health.policy_version
                          + (paperCtrl.wallet.restored_from_checkpoint ? "  |  SQLite 체크포인트에서 복구됨" : "")
                    color: (paperCtrl.health.exchange_feed_status !== "OK"
                            || paperCtrl.health.ai_coordinator_status !== "OK")
                           ? theme.warning
                           : theme.positive
                    font.family: theme.mono_font_family
                    font.pixelSize: theme.help_font_px
                }
            }
        }

        // ---- Decision History & RiskGate Audit Ledger ----
        Ui.CqtCard {
            Layout.fillWidth: true
            Layout.fillHeight: true
            theme: paperRoot.theme
            title: "의사결정 · 위험 통제(RiskGate) 감사 로그 (" + paperCtrl.decisionHistory.length + "건)"
            subtitle: "프롬프트 인젝션·데이터 지연·정책 우회 시도가 감지되면 즉시 안전 대기(WAIT)로 차단하고 기록합니다."

            Ui.CqtEmptyState {
                visible: paperCtrl.decisionHistory.length === 0
                Layout.fillWidth: true
                Layout.fillHeight: true
                theme: paperRoot.theme
                reduceMotion: controller.reduceMotion
                badgeSymbol: "S"
                title: "아직 모의투자 의사결정 기록이 없습니다"
                description: "위에서 스냅샷을 고른 뒤 '1봉 모의 진행'을 누르면 판단 근거와 RiskGate 통과 여부가 여기에 쌓입니다."
            }

            ListView {
                objectName: "paperAuditListView"
                visible: paperCtrl.decisionHistory.length > 0
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 6
                model: paperCtrl.decisionHistory

                delegate: Rectangle {
                    required property var modelData
                    width: ListView.view.width
                    height: 38
                    radius: theme.radius_control
                    color: theme.surface_sunken
                    border.color: modelData.fallback_wait ? theme.warning : theme.border_soft
                    border.width: 1

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 10
                        anchors.rightMargin: 10
                        spacing: 10

                        Ui.CqtTag {
                            theme: paperRoot.theme
                            tone: modelData.fallback_wait ? "warning" : "positive"
                            text: modelData.fallback_wait ? "안전 대기(WAIT)" : "승인됨"
                        }

                        Text {
                            text: modelData.cycle_id
                                  + " [" + modelData.mode + "] "
                                  + modelData.decision_kind
                                  + " (전략 " + modelData.strategy_id + " · 비중 " + modelData.approved_weight + ")"
                                  + "  |  리스크: " + modelData.risk_status
                                  + "  |  실패유형: " + modelData.failure_category
                                  + "  |  " + modelData.reason
                            color: modelData.fallback_wait ? theme.warning : theme.text_primary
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
