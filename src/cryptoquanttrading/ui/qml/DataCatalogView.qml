import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: viewRoot
    required property var controller
    readonly property var catalogCtrl: controller.catalog
    readonly property var theme: controller.themeTokens

    ColumnLayout {
        anchors.fill: parent
        spacing: theme.spacing_md

        // ---- Header & Collection / Quality Form ----
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: formCol.implicitHeight + theme.spacing_md * 2
            color: theme.surface
            border.color: theme.border
            border.width: 1
            radius: theme.radius_px

            ColumnLayout {
                id: formCol
                anchors.fill: parent
                anchors.margins: theme.spacing_md
                spacing: theme.spacing_sm

                RowLayout {
                    Layout.fillWidth: true
                    spacing: theme.spacing_md

                    Text {
                        text: "Data Catalog & Immutable Snapshots"
                        color: theme.text_primary
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.heading_font_px
                        font.bold: true
                        Accessible.role: Accessible.Heading
                        Accessible.name: "Data Catalog and Immutable Snapshots"
                    }

                    Item { Layout.fillWidth: true }

                    Text {
                        text: "Count: " + catalogCtrl.snapshots.length
                        color: theme.text_secondary
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.mono_font_px
                    }
                }

                GridLayout {
                    Layout.fillWidth: true
                    columns: 4
                    columnSpacing: theme.spacing_sm
                    rowSpacing: theme.spacing_sm

                    Text {
                        text: "Symbol"
                        color: theme.text_secondary
                        font.pixelSize: theme.mono_font_px
                    }
                    Text {
                        text: "Timeframe"
                        color: theme.text_secondary
                        font.pixelSize: theme.mono_font_px
                    }
                    Text {
                        text: "Start (UTC ISO)"
                        color: theme.text_secondary
                        font.pixelSize: theme.mono_font_px
                    }
                    Text {
                        text: "End (UTC ISO)"
                        color: theme.text_secondary
                        font.pixelSize: theme.mono_font_px
                    }

                    TextField {
                        id: symbolField
                        objectName: "catalogSymbolField"
                        Layout.fillWidth: true
                        text: "BTCUSDT"
                        color: theme.text_primary
                        font.family: theme.mono_font_family
                        background: Rectangle {
                            color: theme.background
                            border.color: symbolField.activeFocus ? theme.focus_ring : theme.border
                            border.width: 1
                            radius: theme.radius_px
                        }
                    }

                    ComboBox {
                        id: timeframeBox
                        objectName: "catalogTimeframeBox"
                        Layout.fillWidth: true
                        model: ["1m", "5m", "15m", "1h", "4h", "1d"]
                        currentIndex: 3
                    }

                    TextField {
                        id: startField
                        objectName: "catalogStartField"
                        Layout.fillWidth: true
                        text: "2026-01-01T00:00:00Z"
                        color: theme.text_primary
                        font.family: theme.mono_font_family
                        background: Rectangle {
                            color: theme.background
                            border.color: startField.activeFocus ? theme.focus_ring : theme.border
                            border.width: 1
                            radius: theme.radius_px
                        }
                    }

                    TextField {
                        id: endField
                        objectName: "catalogEndField"
                        Layout.fillWidth: true
                        text: "2026-01-02T00:00:00Z"
                        color: theme.text_primary
                        font.family: theme.mono_font_family
                        background: Rectangle {
                            color: theme.background
                            border.color: endField.activeFocus ? theme.focus_ring : theme.border
                            border.width: 1
                            radius: theme.radius_px
                        }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: theme.spacing_sm

                    CheckBox {
                        id: allowGapsCheck
                        checked: false
                        text: "Allow Gaps in Snapshot"
                        contentItem: Text {
                            text: parent.text
                            color: theme.text_secondary
                            font.pixelSize: theme.mono_font_px
                            leftPadding: parent.indicator.width + 6
                            verticalAlignment: Text.AlignVCenter
                        }
                    }

                    Item { Layout.fillWidth: true }

                    Button {
                        objectName: "catalogQualityBtn"
                        text: "Inspect Quality"
                        enabled: !controller.busy
                        onClicked: catalogCtrl.inspectQuality(
                            symbolField.text,
                            timeframeBox.currentText,
                            startField.text,
                            endField.text
                        )
                    }

                    Button {
                        objectName: "catalogCollectBtn"
                        text: "Collect & Create Snapshot"
                        enabled: !controller.busy
                        onClicked: catalogCtrl.collectAndSnapshot(
                            symbolField.text,
                            timeframeBox.currentText,
                            startField.text,
                            endField.text,
                            allowGapsCheck.checked
                        )
                    }

                    Button {
                        objectName: "catalogRefreshBtn"
                        text: "Refresh"
                        onClicked: catalogCtrl.refreshSnapshots()
                    }
                }
            }
        }

        // ---- Split Results: Left Snapshot List, Right Quality / DuckDB Preview ----
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: theme.spacing_md

            Rectangle {
                Layout.preferredWidth: 480
                Layout.fillHeight: true
                color: theme.surface
                border.color: theme.border
                border.width: 1
                radius: theme.radius_px

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: theme.spacing_md
                    spacing: theme.spacing_sm

                    Text {
                        text: "Verified Snapshots"
                        color: theme.text_primary
                        font.bold: true
                        font.pixelSize: theme.base_font_px
                    }

                    Text {
                        visible: catalogCtrl.snapshots.length === 0
                        text: "No snapshots created yet. Collect read-only candles or create a snapshot."
                        color: theme.text_secondary
                        font.pixelSize: theme.mono_font_px
                        wrapMode: Text.WordWrap
                        Layout.fillWidth: true
                    }

                    ListView {
                        id: snapshotList
                        objectName: "snapshotListView"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        spacing: 6
                        model: catalogCtrl.snapshots

                        delegate: Rectangle {
                            required property var modelData
                            width: snapshotList.width
                            height: 62
                            radius: theme.radius_px
                            color: catalogCtrl.selectedSnapshotId === modelData.snapshot_id
                                   ? theme.surface_elevated
                                   : theme.background
                            border.color: catalogCtrl.selectedSnapshotId === modelData.snapshot_id
                                          ? theme.accent
                                          : theme.border
                            border.width: 1

                            MouseArea {
                                anchors.fill: parent
                                onClicked: catalogCtrl.inspectSnapshot(modelData.snapshot_id, 20)
                            }

                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: 8
                                spacing: 2
                                Text {
                                    text: modelData.symbol + " · " + modelData.timeframe + " · " + modelData.row_count + " bars"
                                    color: theme.text_primary
                                    font.family: theme.mono_font_family
                                    font.pixelSize: theme.base_font_px
                                    font.bold: true
                                }
                                Text {
                                    text: modelData.snapshot_id + "  [" + modelData.short_hash + "]  missing=" + modelData.missing_count
                                    color: modelData.missing_count > 0 ? theme.warning : theme.text_secondary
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

            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                color: theme.surface
                border.color: theme.border
                border.width: 1
                radius: theme.radius_px

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: theme.spacing_md
                    spacing: theme.spacing_sm

                    Text {
                        text: "Quality Report & DuckDB Preview"
                        color: theme.text_primary
                        font.bold: true
                        font.pixelSize: theme.base_font_px
                    }

                    Text {
                        objectName: "qualitySummaryText"
                        Layout.fillWidth: true
                        text: catalogCtrl.qualitySummaryText
                        color: theme.text_secondary
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.mono_font_px
                        wrapMode: Text.WordWrap
                    }

                    ListView {
                        id: previewRowsView
                        objectName: "snapshotPreviewList"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        spacing: 4
                        model: catalogCtrl.previewRows

                        delegate: Rectangle {
                            required property var modelData
                            width: previewRowsView.width
                            height: 26
                            color: theme.background
                            border.color: theme.border
                            border.width: 1
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                anchors.left: parent.left
                                anchors.leftMargin: 8
                                text: "ms=" + modelData.open_ms
                                      + "  O=" + modelData.open
                                      + "  H=" + modelData.high
                                      + "  L=" + modelData.low
                                      + "  C=" + modelData.close
                                      + "  V=" + modelData.volume
                                color: theme.text_primary
                                font.family: theme.mono_font_family
                                font.pixelSize: theme.mono_font_px
                            }
                        }
                    }
                }
            }
        }
    }
}
