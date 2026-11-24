import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components" as Ui

Item {
    id: paperRoot
    required property var controller
    readonly property var paperCtrl: controller.paper
    readonly property var catalogCtrl: controller.catalog
    readonly property var theme: controller.themeTokens

    function feedStatusLabel(statusText) {
        var s = String(statusText || "").toUpperCase()
        if (s === "OK") return "정상"
        if (s === "OFFLINE") return "연결 끊김"
        if (s === "TIMEOUT") return "응답 지연"
        if (s === "DEGRADED") return "저하됨"
        return statusText || "-"
    }

    function modeDescription(modeText) {
        if (modeText === "rule_only") return "규칙 전용: 검증된 정량 규칙만 사용 (가장 보수적)"
        if (modeText === "hybrid") return "규칙+AI 검수: 규칙 신호에 AI 안전 필터를 추가"
        if (modeText === "ai_advisory") return "AI 자문: AI 의견을 참고하되 3중 RiskGate 한도를 절대 준수"
        return modeText || "-"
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

    Ui.CqtSplitPane {
        anchors.fill: parent
        theme: paperRoot.theme
        reduceMotion: controller.reduceMotion
        splitRatio: 0.40
        defaultRatio: 0.40
        minLeftWidth: 350
        minRightWidth: 440

        // ---- Left Pane: Paper Wallet + AI Mode + Emergency Stop ----
        leftData: ColumnLayout {
            anchors.fill: parent
            spacing: theme.spacing_sm

            // Virtual Wallet Status Card
            Ui.CqtCard {
                Layout.fillWidth: true
                theme: paperRoot.theme
                title: "⑥ 모의 지갑 · 실거래 물리적 차단"
                subtitle: "거래소 주문 API가 연결되어 있지 않은 100% 가상 계좌입니다."

                RowLayout {
                    Layout.fillWidth: true
                    spacing: theme.spacing_sm

                    Rectangle {
                        radius: height / 2
                        color: paperCtrl.emergencyStopActive ? theme.danger_soft : theme.positive_soft
                        border.color: paperCtrl.emergencyStopActive ? theme.danger : theme.positive
                        border.width: 1
                        implicitHeight: 28
                        implicitWidth: badgeTxt.implicitWidth + 20

                        Text {
                            id: badgeTxt
                            objectName: "paperSafetyBadgeText"
                            anchors.centerIn: parent
                            text: paperCtrl.emergencyStopActive
                                  ? "비상 정지 활성 (신규 진입 차단)"
                                  : "모의투자 전용 · 실거래 주문 불가"
                            color: paperCtrl.emergencyStopActive ? theme.danger : theme.positive
                            font.family: theme.sans_font_family
                            font.pixelSize: theme.weak_font_px
                            font.bold: true
                        }
                    }

                    Item { Layout.fillWidth: true }
                }

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: walletMetrics.implicitHeight + 16
                    radius: theme.radius_control
                    color: theme.surface_sunken
                    border.color: theme.border_soft
                    border.width: 1

                    Text {
                        id: walletMetrics
                        objectName: "paperWalletMetricsText"
                        anchors.fill: parent
                        anchors.margins: 8
                        wrapMode: Text.WordWrap
                        text: "계좌 " + (paperCtrl.wallet.account_id || "paper-main")
                              + "  ·  " + (paperCtrl.wallet.symbol || "BTCUSDT") + " (" + (paperCtrl.wallet.timeframe || "1h") + ")"
                              + "\n현금 잔고: " + (paperCtrl.wallet.cash || "0") + " USDT  ·  보유 수량: " + (paperCtrl.wallet.position_qty || "0")
                              + "\n총 평가 자산(Equity): " + (paperCtrl.wallet.equity || "0") + " USDT  ·  누적 체결: " + (paperCtrl.wallet.history_count || 0) + "회"
                              + "\n누적 수수료: " + (paperCtrl.wallet.cumulative_fees || "0") + " USDT  ·  해시: " + (paperCtrl.wallet.state_digest || "-")
                        color: theme.text_primary
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.help_font_px
                        font.bold: true
                    }
                }
            }

            // Coordinator Mode, Snapshot Execution & Emergency Stop Card
            Ui.CqtCard {
                Layout.fillWidth: true
                Layout.fillHeight: true
                theme: paperRoot.theme
                title: "판단 모드 · 1봉 모의 실행 · 비상 제어"
                subtitle: paperRoot.modeDescription(paperCtrl.coordinatorMode)

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: theme.spacing_sm

                    Text {
                        text: "1) AI 판단 협력 모드"
                        color: theme.text_secondary
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.weak_font_px
                        font.bold: true
                    }

                    ColumnLayout {
                        objectName: "paperModeCards"
                        Layout.fillWidth: true
                        spacing: theme.spacing_xs

                        Repeater {
                            model: paperCtrl.modeCards

                            Rectangle {
                                required property var modelData
                                Layout.fillWidth: true
                                implicitHeight: modeCol.implicitHeight + 14
                                radius: theme.radius_control
                                color: modelData.selected ? theme.accent_soft : theme.surface_sunken
                                border.color: modelData.selected ? theme.accent : theme.border_soft
                                border.width: modelData.selected ? 2 : 1

                                ColumnLayout {
                                    id: modeCol
                                    anchors.fill: parent
                                    anchors.margins: 7
                                    spacing: 2
                                    Text {
                                        text: (modelData.selected ? "● " : "○ ") + modelData.title
                                        color: modelData.selected ? theme.accent : theme.text_primary
                                        font.family: theme.sans_font_family
                                        font.pixelSize: theme.help_font_px
                                        font.bold: true
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: modelData.description
                                        color: theme.text_secondary
                                        font.family: theme.sans_font_family
                                        font.pixelSize: theme.weak_font_px
                                        wrapMode: Text.WordWrap
                                    }
                                }

                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: paperCtrl.setCoordinatorMode(modelData.mode)
                                }
                            }
                        }
                    }

                    Rectangle { Layout.fillWidth: true; height: 1; color: theme.border_soft }

                    Text {
                        text: "2) 시세 스냅샷 선택 및 진행"
                        color: theme.text_secondary
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.weak_font_px
                        font.bold: true
                    }

                    Ui.CqtComboBox {
                        visible: catalogCtrl.snapshotChoices.length > 0
                        Layout.fillWidth: true
                        theme: paperRoot.theme
                        model: catalogCtrl.snapshotChoices
                        textRole: "display_label"
                        currentIndex: paperRoot.selectedSnapshotIndex()
                        displayText: currentIndex >= 0 && catalogCtrl.snapshotChoices[currentIndex]
                                     ? catalogCtrl.snapshotChoices[currentIndex].display_label
                                     : "스냅샷 선택..."
                        onActivated: function(idx) {
                            var row = catalogCtrl.snapshotChoices[idx]
                            if (row && row.snapshot_id) {
                                paperSnapField.text = row.snapshot_id
                                catalogCtrl.selectSnapshot(row.snapshot_id)
                            }
                        }
                    }

                    Ui.CqtButton {
                        visible: catalogCtrl.snapshotChoices.length === 0
                        Layout.fillWidth: true
                        theme: paperRoot.theme
                        reduceMotion: controller.reduceMotion
                        variant: "selected"
                        text: "스냅샷이 없습니다 · ① 데이터 탭으로 이동 →"
                        onClicked: controller.selectTab(0)
                    }

                    Ui.CqtTextField {
                        id: paperSnapField
                        objectName: "paperSnapshotField"
                        Layout.fillWidth: true
                        theme: paperRoot.theme
                        text: catalogCtrl.selectedSnapshotId
                        placeholderText: "스냅샷 ID (snap_...)"
                    }

                    Ui.CqtButton {
                        objectName: "stepPaperButton"
                        Layout.fillWidth: true
                        theme: paperRoot.theme
                        reduceMotion: controller.reduceMotion
                        variant: "primary"
                        text: "1봉 모의 진행 ▶"
                        enabled: !controller.busy
                        helpText: "스냅샷의 다음 1봉에 대해 3중 RiskGate 심사를 거쳐 모의 체결합니다"
                        onClicked: paperCtrl.stepSnapshot(paperSnapField.text, 1, 0)
                    }

                    Item { Layout.fillHeight: true }

                    Rectangle { Layout.fillWidth: true; height: 1; color: theme.border_soft }

                    Text {
                        text: "3) 긴급 위험 차단 (AI는 절대 해제 불가)"
                        color: theme.danger
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.weak_font_px
                        font.bold: true
                    }

                    Text {
                        objectName: "paperEmergencyStatusText"
                        Layout.fillWidth: true
                        text: paperCtrl.emergencyStatusText
                        color: paperCtrl.emergencyStopActive ? theme.danger : theme.positive
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.weak_font_px
                        wrapMode: Text.WordWrap
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: theme.spacing_sm

                        Ui.CqtButton {
                            objectName: "emergencyStopButton"
                            Layout.fillWidth: true
                            theme: paperRoot.theme
                            reduceMotion: controller.reduceMotion
                            variant: "danger"
                            text: "🛑 비상 정지"
                            enabled: !paperCtrl.emergencyStopActive
                            helpText: "모든 신규 포지션 진입을 즉시 차단합니다"
                            onClicked: paperCtrl.triggerEmergencyStop("관리자 RiskGate 수동 비상 정지")
                        }
                        Ui.CqtButton {
                            objectName: "clearEmergencyStopButton"
                            Layout.fillWidth: true
                            theme: paperRoot.theme
                            reduceMotion: controller.reduceMotion
                            variant: "standard"
                            text: "🔓 정지 해제 (담당자)"
                            enabled: paperCtrl.emergencyStopActive
                            helpText: "사람 담당자만 비상 정지를 해제할 수 있습니다 (AI는 해제 불가)"
                            onClicked: paperCtrl.clearEmergencyStop("human_risk_owner")
                        }
                    }

                    Ui.CqtButton {
                        objectName: "simulateOutageButton"
                        Layout.fillWidth: true
                        theme: paperRoot.theme
                        reduceMotion: controller.reduceMotion
                        variant: "quiet"
                        text: "통신 장애 상황 연습 (시세 피드 끊김 기록)"
                        helpText: "시세 피드 장애를 가상으로 기록해 RiskGate가 신규 진입을 막는지 확인합니다"
                        onClicked: paperCtrl.simulateOutage("exchange_feed", "사용자 장애 대응 연습")
                    }
                }
            }
        }

        // ---- Right Pane: Feed Health + RiskGate Decision Audit Ledger ----
        rightData: ColumnLayout {
            anchors.fill: parent
            spacing: theme.spacing_sm

            // Connection & Safety Health Banner
            Ui.CqtCard {
                Layout.fillWidth: true
                theme: paperRoot.theme
                title: "실시간 시세 피드 · 안전장치(RiskGate) 상태"

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: healthTxt.implicitHeight + 16
                    radius: theme.radius_control
                    color: (paperCtrl.health.exchange_feed_status !== "OK"
                            || paperCtrl.health.ai_coordinator_status !== "OK")
                           ? theme.warning_soft
                           : theme.positive_soft
                    border.color: (paperCtrl.health.exchange_feed_status !== "OK"
                                   || paperCtrl.health.ai_coordinator_status !== "OK")
                                  ? theme.warning
                                  : theme.positive
                    border.width: 1

                    Text {
                        id: healthTxt
                        objectName: "paperConnectionHealthText"
                        anchors.fill: parent
                        anchors.margins: 8
                        wrapMode: Text.WordWrap
                        text: "연결 상태  ·  시세 피드: " + paperRoot.feedStatusLabel(paperCtrl.health.exchange_feed_status)
                              + "  |  AI 분석기: " + paperRoot.feedStatusLabel(paperCtrl.health.ai_coordinator_status)
                              + "  |  지연: " + paperCtrl.health.staleness_seconds + "초"
                              + "  |  모드: " + paperRoot.modeDescription(paperCtrl.health.coordinator_mode).split(":")[0]
                              + "  |  정책: " + paperCtrl.health.policy_version
                              + (paperCtrl.wallet.restored_from_checkpoint ? "  |  SQLite 체크포인트에서 복구됨" : "")
                        color: (paperCtrl.health.exchange_feed_status !== "OK"
                                || paperCtrl.health.ai_coordinator_status !== "OK")
                               ? theme.warning
                               : theme.positive
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.help_font_px
                        font.bold: true
                    }
                }
            }

            // Decision History & RiskGate Audit Ledger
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
                    badgeSymbol: "⑥"
                    title: "아직 모의투자 의사결정 기록이 없습니다"
                    description: "왼쪽에서 스냅샷을 고르고 '1봉 모의 진행 ▶'을 누르면 판단 근거와 RiskGate 통과 여부가 쌓입니다."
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
                        height: 42
                        radius: theme.radius_control
                        color: modelData.fallback_wait ? theme.warning_soft : theme.surface_sunken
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
                                      + "  |  사유: " + modelData.reason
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
}
