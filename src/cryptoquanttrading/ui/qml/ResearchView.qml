import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: researchRoot
    required property var controller
    readonly property var researchCtrl: controller.research
    readonly property var theme: controller.themeTokens

    ColumnLayout {
        anchors.fill: parent
        spacing: theme.spacing_md

        // ---- Action Toolbar ----
        Rectangle {
            Layout.fillWidth: true
            height: 54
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
                    id: expNameField
                    objectName: "researchExpNameField"
                    Layout.preferredWidth: 160
                    text: "alpha-exp"
                    placeholderText: "Experiment name"
                    color: theme.text_primary
                    font.family: theme.mono_font_family
                    background: Rectangle { color: theme.background; border.color: theme.border; radius: 4 }
                }

                Button {
                    objectName: "archiveExperimentButton"
                    text: "Archive Backtest"
                    enabled: !controller.busy
                    onClicked: researchCtrl.archiveLatestBacktest(expNameField.text, "rule-v1", "prompt-v1")
                }

                TextField {
                    id: forecastIdField
                    objectName: "researchForecastIdField"
                    Layout.preferredWidth: 140
                    text: "fc-ui-001"
                    placeholderText: "Forecast ID"
                    color: theme.text_primary
                    font.family: theme.mono_font_family
                    background: Rectangle { color: theme.background; border.color: theme.border; radius: 4 }
                }

                Button {
                    objectName: "runThesisButton"
                    text: "Evaluate Thesis"
                    enabled: !controller.busy
                    onClicked: researchCtrl.runScenarioAnalysis(
                        forecastIdField.text,
                        "2026-01-05T00:00:00Z",
                        "BTCUSDT",
                        "bullish"
                    )
                }

                Button {
                    objectName: "exportReportsButton"
                    text: "Export JSON/CSV"
                    enabled: !controller.busy
                    onClicked: researchCtrl.exportLatestReports("", "report")
                }

                Item { Layout.fillWidth: true }

                Text {
                    objectName: "analystStatusText"
                    text: researchCtrl.analystStatusText
                    color: theme.accent
                    font.family: theme.mono_font_family
                    font.pixelSize: theme.mono_font_px
                    elide: Text.ElideRight
                    Layout.maximumWidth: 320
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: theme.spacing_md

            // ---- Left Pane: Saved Reproducible Experiments ----
            Rectangle {
                Layout.preferredWidth: 340
                Layout.fillHeight: true
                color: theme.surface
                border.color: theme.border
                border.width: 1
                radius: theme.radius_px

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: theme.spacing_sm
                    spacing: theme.spacing_sm

                    Text {
                        text: "Saved Experiments (" + researchCtrl.experiments.length + ")"
                        color: theme.text_primary
                        font.bold: true
                        font.pixelSize: theme.base_font_px
                    }

                    ListView {
                        objectName: "experimentsListView"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        spacing: 4
                        model: researchCtrl.experiments

                        delegate: Rectangle {
                            required property var modelData
                            width: ListView.view.width
                            height: 44
                            color: researchCtrl.activeExperimentId === modelData.experiment_id
                                   ? theme.surface_elevated
                                   : theme.background
                            border.color: researchCtrl.activeExperimentId === modelData.experiment_id
                                          ? theme.accent
                                          : theme.border
                            border.width: 1
                            radius: 4

                            MouseArea {
                                anchors.fill: parent
                                onClicked: researchCtrl.selectExperiment(modelData.experiment_id)
                            }

                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: 6
                                spacing: 2

                                Text {
                                    text: modelData.experiment_id + " · " + modelData.experiment_name
                                    color: theme.text_primary
                                    font.family: theme.mono_font_family
                                    font.pixelSize: theme.mono_font_px
                                    font.bold: true
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }
                                Text {
                                    text: "spec:" + String(modelData.spec_hash).slice(0, 12)
                                          + " · res:" + String(modelData.result_digest).slice(0, 12)
                                    color: theme.text_secondary
                                    font.family: theme.mono_font_family
                                    font.pixelSize: theme.mono_font_px - 1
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
                              ? ("Selected Digest: " + String(researchCtrl.activeExperimentDetail.result_digest).slice(0, 24))
                              : "Select or archive an experiment"
                        color: theme.text_secondary
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.mono_font_px
                        elide: Text.ElideRight
                    }
                }
            }

            // ---- Right Pane: Evidence Ledger, Scenarios & Revision Chain ----
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: theme.spacing_sm

                // Evidence Ledger (Admissible vs Excluded Rumors/Leaks)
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
                            text: "Point-in-Time Evidence Ledger (" + researchCtrl.evidenceRows.length + ")"
                            color: theme.text_primary
                            font.bold: true
                            font.pixelSize: theme.base_font_px
                        }

                        ListView {
                            objectName: "evidenceListView"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            spacing: 4
                            model: researchCtrl.evidenceRows

                            delegate: Rectangle {
                                required property var modelData
                                width: ListView.view.width
                                height: 38
                                color: theme.background
                                border.color: modelData.admissible ? theme.positive : theme.warning
                                border.width: 1
                                radius: 4

                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: 8
                                    anchors.rightMargin: 8
                                    spacing: 8

                                    Text {
                                        text: "[" + modelData.status_badge + "] " + modelData.evidence_id
                                        color: modelData.admissible ? theme.positive : theme.warning
                                        font.family: theme.mono_font_family
                                        font.pixelSize: theme.mono_font_px
                                        font.bold: true
                                    }
                                    Text {
                                        text: modelData.category + " · " + modelData.source_name
                                              + (modelData.exclusion_reason ? (" — " + modelData.exclusion_reason) : (" — " + modelData.summary))
                                        color: theme.text_primary
                                        font.family: theme.mono_font_family
                                        font.pixelSize: theme.mono_font_px
                                        elide: Text.ElideRight
                                        Layout.fillWidth: true
                                    }
                                }
                            }
                        }
                    }
                }

                // Scenarios Triad (Bull / Bear / Sideways)
                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 110
                    spacing: theme.spacing_sm

                    Repeater {
                        model: researchCtrl.scenarioTriadRows

                        Rectangle {
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            color: theme.surface
                            border.color: theme.border
                            border.width: 1
                            radius: theme.radius_px

                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: 8
                                spacing: 2

                                Text {
                                    text: String(modelData.name).toUpperCase() + " (" + modelData.implied_bias + ")"
                                    color: theme.accent
                                    font.bold: true
                                    font.pixelSize: theme.mono_font_px
                                }
                                Text {
                                    text: "Trigger: " + modelData.trigger_condition
                                    color: theme.text_primary
                                    font.pixelSize: theme.mono_font_px - 1
                                    wrapMode: Text.WordWrap
                                    Layout.fillWidth: true
                                }
                                Text {
                                    text: "Inv: " + modelData.invalidation
                                    color: theme.text_secondary
                                    font.pixelSize: theme.mono_font_px - 1
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }
                            }
                        }
                    }
                }

                // Immutable Forecast Revision History
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 130
                    color: theme.surface
                    border.color: theme.border
                    border.width: 1
                    radius: theme.radius_px

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: theme.spacing_sm
                        spacing: 4

                        Text {
                            objectName: "revisionChainHeaderText"
                            text: "Forecast Revision Chain (" + researchCtrl.revisionHistoryRows.length + " revisions)"
                            color: theme.text_primary
                            font.bold: true
                            font.pixelSize: theme.base_font_px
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
                                height: 28
                                color: theme.background
                                border.color: modelData.revised_after_expiry ? theme.warning : theme.border
                                border.width: 1

                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    anchors.left: parent.left
                                    anchors.leftMargin: 8
                                    anchors.right: parent.right
                                    anchors.rightMargin: 8
                                    text: "rev=" + modelData.revision
                                          + " | " + modelData.decision
                                          + " | digest=" + modelData.digest_short
                                          + " | prev=" + modelData.previous_digest_short
                                          + " | " + modelData.revision_reason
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
    }
}
