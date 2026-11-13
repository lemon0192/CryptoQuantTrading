import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: paperRoot
    required property var controller
    readonly property var paperCtrl: controller.paper
    readonly property var theme: controller.themeTokens

    ColumnLayout {
        anchors.fill: parent
        spacing: theme.spacing_sm

        // ---- Simulation-Only Wallet & Digest Summary ----
        Rectangle {
            Layout.fillWidth: true
            height: 60
            color: theme.surface
            border.color: theme.border
            border.width: 1
            radius: theme.radius_px

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: theme.spacing_md
                anchors.rightMargin: theme.spacing_md
                spacing: theme.spacing_md

                ColumnLayout {
                    spacing: 2
                    Text {
                        objectName: "paperWalletTitleText"
                        text: "Paper Wallet [" + paperCtrl.wallet.account_id + "] · "
                              + paperCtrl.wallet.symbol + " (" + paperCtrl.wallet.timeframe + ")"
                        color: theme.text_primary
                        font.bold: true
                        font.pixelSize: theme.base_font_px
                    }
                    Text {
                        objectName: "paperWalletMetricsText"
                        text: "Cash=" + paperCtrl.wallet.cash
                              + "  |  Qty=" + paperCtrl.wallet.position_qty
                              + "  |  Equity=" + paperCtrl.wallet.equity
                              + "  |  Fees=" + paperCtrl.wallet.cumulative_fees
                              + "  |  Digest=" + paperCtrl.wallet.state_digest
                        color: theme.accent
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.mono_font_px
                    }
                }

                Item { Layout.fillWidth: true }

                Rectangle {
                    radius: 4
                    color: paperCtrl.health.emergency_stop_active ? theme.negative : theme.positive
                    implicitWidth: simBadgeTxt.implicitWidth + 16
                    implicitHeight: 28

                    Text {
                        id: simBadgeTxt
                        objectName: "paperSafetyBadgeText"
                        anchors.centerIn: parent
                        text: paperCtrl.health.emergency_stop_active
                              ? "EMERGENCY STOP ACTIVE · 0 LIVE ORDERS"
                              : "SIMULATION ONLY · NO LIVE EXCHANGE"
                        color: theme.background
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.mono_font_px
                        font.bold: true
                    }
                }
            }
        }

        // ---- Coordinator Mode, Health Monitor & Human Emergency Controls ----
        Rectangle {
            Layout.fillWidth: true
            height: 92
            color: theme.surface
            border.color: theme.border
            border.width: 1
            radius: theme.radius_px

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: theme.spacing_sm
                spacing: 6

                RowLayout {
                    Layout.fillWidth: true
                    spacing: theme.spacing_sm

                    Text {
                        text: "Coordinator Mode:"
                        color: theme.text_secondary
                        font.pixelSize: theme.mono_font_px
                    }
                    Button {
                        text: "rule_only"
                        highlighted: paperCtrl.coordinatorMode === "rule_only"
                        onClicked: paperCtrl.setCoordinatorMode("rule_only")
                    }
                    Button {
                        text: "hybrid"
                        highlighted: paperCtrl.coordinatorMode === "hybrid"
                        onClicked: paperCtrl.setCoordinatorMode("hybrid")
                    }
                    Button {
                        text: "ai_advisory"
                        highlighted: paperCtrl.coordinatorMode === "ai_advisory"
                        onClicked: paperCtrl.setCoordinatorMode("ai_advisory")
                    }

                    TextField {
                        id: paperSnapField
                        objectName: "paperSnapshotField"
                        Layout.preferredWidth: 160
                        placeholderText: "Snapshot ID"
                        color: theme.text_primary
                        font.family: theme.mono_font_family
                        background: Rectangle { color: theme.background; border.color: theme.border; radius: 4 }
                    }

                    Button {
                        objectName: "stepPaperButton"
                        text: "Step Bar (RiskGate)"
                        enabled: !controller.busy
                        onClicked: paperCtrl.stepSnapshot(paperSnapField.text, 1, 0)
                    }

                    Item { Layout.fillWidth: true }

                    Button {
                        objectName: "emergencyStopButton"
                        text: "Emergency Stop"
                        onClicked: paperCtrl.triggerEmergencyStop("Manual RiskGate operator halt")
                    }
                    Button {
                        objectName: "clearEmergencyStopButton"
                        text: "Clear Stop (Human)"
                        enabled: paperCtrl.emergencyStopActive
                        onClicked: paperCtrl.clearEmergencyStop("human_risk_owner")
                    }
                }

                Text {
                    objectName: "paperConnectionHealthText"
                    Layout.fillWidth: true
                    text: "Health · Feed=" + paperCtrl.health.exchange_feed_status
                          + "  |  AI=" + paperCtrl.health.ai_coordinator_status
                          + "  |  Lag=" + paperCtrl.health.staleness_seconds + "s"
                          + "  |  Mode=" + paperCtrl.health.coordinator_mode
                          + "  |  Policy=" + paperCtrl.health.policy_version
                          + (paperCtrl.wallet.restored_from_checkpoint ? "  |  RESTORED FROM SQLITE" : "")
                    color: (paperCtrl.health.exchange_feed_status !== "OK"
                            || paperCtrl.health.ai_coordinator_status !== "OK")
                           ? theme.warning
                           : theme.positive
                    font.family: theme.mono_font_family
                    font.pixelSize: theme.mono_font_px
                }
            }
        }

        // ---- Decision History & RiskGate Rejection Audit Feed ----
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: theme.surface
            border.color: theme.border
            border.width: 1
            radius: theme.radius_px

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: theme.spacing_sm
                spacing: 4

                Text {
                    text: "Coordinator & RiskGate Audit Ledger (" + paperCtrl.decisionHistory.length + " events)"
                    color: theme.text_primary
                    font.bold: true
                    font.pixelSize: theme.base_font_px
                }

                ListView {
                    objectName: "paperAuditListView"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 4
                    model: paperCtrl.decisionHistory

                    delegate: Rectangle {
                        required property var modelData
                        width: ListView.view.width
                        height: 32
                        color: theme.background
                        border.color: modelData.fallback_wait ? theme.warning : theme.border
                        border.width: 1

                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.left: parent.left
                            anchors.leftMargin: 8
                            anchors.right: parent.right
                            anchors.rightMargin: 8
                            text: modelData.cycle_id
                                  + " [" + modelData.mode + "] "
                                  + modelData.decision_kind
                                  + " (" + modelData.strategy_id + " w=" + modelData.approved_weight + ")"
                                  + " | risk=" + modelData.risk_status
                                  + " | fail=" + modelData.failure_category
                                  + " | " + modelData.reason
                            color: modelData.fallback_wait ? theme.warning : theme.text_primary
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
