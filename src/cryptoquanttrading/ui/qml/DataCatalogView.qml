import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components" as Ui

Item {
    id: viewRoot
    required property var controller
    readonly property var catalogCtrl: controller.catalog
    readonly property var theme: controller.themeTokens

    ColumnLayout {
        anchors.fill: parent
        spacing: theme.spacing_md

        // ---- Data Collection & Quality Card ----
        Ui.CqtCard {
            Layout.fillWidth: true
            theme: viewRoot.theme
            title: "시세 수집 및 스냅샷 생성"
            subtitle: "거래소(Bybit 현물) 과거 캔들을 읽기 전용으로 내려받아 누락 봉 유무를 검증한 뒤 변경 불가능한 스냅샷으로 저장합니다."
            badgeText: "보유 스냅샷 " + catalogCtrl.snapshots.length + "개"
            badgeBg: theme.accent_soft
            badgeFg: theme.accent

            GridLayout {
                Layout.fillWidth: true
                columns: 4
                columnSpacing: theme.spacing_md
                rowSpacing: theme.spacing_xs

                Text {
                    text: "종목 심볼 (예: BTCUSDT)"
                    color: theme.text_secondary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.help_font_px
                }
                Text {
                    text: "봉 간격 (Timeframe)"
                    color: theme.text_secondary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.help_font_px
                }
                Text {
                    text: "시작 시각 (UTC ISO 형식)"
                    color: theme.text_secondary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.help_font_px
                }
                Text {
                    text: "종료 시각 (UTC ISO 형식)"
                    color: theme.text_secondary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.help_font_px
                }

                Ui.CqtTextField {
                    id: symbolField
                    objectName: "catalogSymbolField"
                    Layout.fillWidth: true
                    theme: viewRoot.theme
                    text: "BTCUSDT"
                    placeholderText: "BTCUSDT"
                    helpText: "조회할 거래소 현물 티커를 입력합니다 (예: BTCUSDT, ETHUSDT)"
                }

                Ui.CqtComboBox {
                    id: timeframeBox
                    objectName: "catalogTimeframeBox"
                    Layout.fillWidth: true
                    theme: viewRoot.theme
                    model: ["1m", "5m", "15m", "1h", "4h", "1d"]
                    currentIndex: 3
                    helpText: "캔들 1개가 나타내는 시간 단위입니다"
                }

                Ui.CqtTextField {
                    id: startField
                    objectName: "catalogStartField"
                    Layout.fillWidth: true
                    theme: viewRoot.theme
                    text: "2026-01-01T00:00:00Z"
                    helpText: "UTC 기준 시작 시간 (반드시 끝에 Z 또는 +00:00 포함)"
                }

                Ui.CqtTextField {
                    id: endField
                    objectName: "catalogEndField"
                    Layout.fillWidth: true
                    theme: viewRoot.theme
                    text: "2026-01-02T00:00:00Z"
                    helpText: "UTC 기준 종료 시간 (반드시 끝에 Z 또는 +00:00 포함)"
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: theme.spacing_xs
                spacing: theme.spacing_sm

                Ui.CqtCheckBox {
                    id: allowGapsCheck
                    theme: viewRoot.theme
                    checked: false
                    text: "누락된 봉(결측)이 있어도 스냅샷 생성 허용"
                    helpText: "끄면 거래소 데이터에 빈 시간이 있을 때 안전하게 생성을 중단합니다"
                }

                Item { Layout.fillWidth: true }

                Ui.CqtButton {
                    objectName: "catalogRefreshBtn"
                    theme: viewRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: "quiet"
                    text: "목록 새로고침"
                    helpText: "로컬 저장소에서 스냅샷 목록을 다시 읽습니다"
                    onClicked: catalogCtrl.refreshSnapshots()
                }

                Ui.CqtButton {
                    objectName: "catalogQualityBtn"
                    theme: viewRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: "standard"
                    text: "품질만 점검"
                    enabled: !controller.busy
                    helpText: "새 스냅샷을 만들지 않고 지정 구간의 누락 봉 개수만 검사합니다"
                    onClicked: catalogCtrl.inspectQuality(
                        symbolField.text,
                        timeframeBox.currentText,
                        startField.text,
                        endField.text
                    )
                }

                Ui.CqtButton {
                    objectName: "catalogCollectBtn"
                    theme: viewRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: "primary"
                    text: "시세 수집 · 스냅샷 생성"
                    enabled: !controller.busy
                    helpText: "거래소 시세를 내려받고 검증된 백테스트용 불변 스냅샷을 만듭니다"
                    onClicked: catalogCtrl.collectAndSnapshot(
                        symbolField.text,
                        timeframeBox.currentText,
                        startField.text,
                        endField.text,
                        allowGapsCheck.checked
                    )
                }
            }
        }

        // ---- Split Master-Detail Results ----
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: theme.spacing_md

            // Left Pane: Immutable Snapshots List
            Ui.CqtCard {
                Layout.preferredWidth: 460
                Layout.fillHeight: true
                theme: viewRoot.theme
                title: "저장된 스냅샷 목록"
                subtitle: "항목을 클릭하면 오른쪽에서 데이터를 미리 보고, 바로 백테스트로 보낼 수 있습니다."

                Ui.CqtEmptyState {
                    visible: catalogCtrl.snapshots.length === 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    theme: viewRoot.theme
                    reduceMotion: controller.reduceMotion
                    badgeSymbol: "D"
                    title: "저장된 스냅샷이 아직 없습니다"
                    description: "위 입력란에서 종목·간격·기간을 지정한 뒤 '시세 수집 · 스냅샷 생성' 버튼을 눌러 첫 데이터를 만들어 보세요."
                }

                ListView {
                    id: snapshotList
                    objectName: "snapshotListView"
                    visible: catalogCtrl.snapshots.length > 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 6
                    model: catalogCtrl.snapshots

                    delegate: Rectangle {
                        id: snapDelegate
                        required property var modelData
                        readonly property bool selected: catalogCtrl.selectedSnapshotId === modelData.snapshot_id

                        width: snapshotList.width
                        height: 66
                        radius: theme.radius_control
                        color: snapDelegate.selected
                               ? theme.selected_panel
                               : (snapHover.containsMouse ? theme.surface_hover : theme.surface_sunken)
                        border.color: snapDelegate.selected ? theme.accent : theme.border_soft
                        border.width: snapDelegate.selected ? 1.5 : 1

                        MouseArea {
                            id: snapHover
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: catalogCtrl.inspectSnapshot(snapDelegate.modelData.snapshot_id, 20)
                        }

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 12
                            anchors.rightMargin: 12
                            spacing: 10

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 3

                                Text {
                                    text: snapDelegate.modelData.symbol
                                          + "  ·  " + snapDelegate.modelData.timeframe
                                          + "  ·  총 " + snapDelegate.modelData.row_count + "봉"
                                    color: theme.text_primary
                                    font.family: theme.sans_font_family
                                    font.pixelSize: theme.description_font_px
                                    font.bold: true
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }

                                Text {
                                    text: snapDelegate.modelData.snapshot_id + "  [" + snapDelegate.modelData.short_hash + "]"
                                    color: theme.text_secondary
                                    font.family: theme.mono_font_family
                                    font.pixelSize: theme.weak_font_px
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }
                            }

                            Ui.CqtTag {
                                theme: viewRoot.theme
                                tone: snapDelegate.modelData.missing_count > 0 ? "warning" : "positive"
                                text: snapDelegate.modelData.missing_count > 0
                                      ? ("결측 " + snapDelegate.modelData.missing_count + "봉")
                                      : "결측 없음"
                            }
                        }
                    }
                }

                Ui.CqtButton {
                    visible: catalogCtrl.selectedSnapshotId.length > 0
                    Layout.fillWidth: true
                    theme: viewRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: "selected"
                    text: "선택한 스냅샷으로 백테스트 실행 →"
                    helpText: "선택된 스냅샷 ID를 그대로 가지고 전략 백테스트 화면으로 이동합니다"
                    onClicked: controller.selectTab(1)
                }
            }

            // Right Pane: Quality Summary & DuckDB OHLCV Preview
            Ui.CqtCard {
                Layout.fillWidth: true
                Layout.fillHeight: true
                theme: viewRoot.theme
                title: "품질 진단 · DuckDB 캔들 미리보기"
                subtitle: "Parquet 스냅샷의 SHA-256 무결성 검증과 실제 가격 행을 확인합니다."

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: qTxt.implicitHeight + 16
                    radius: theme.radius_control
                    color: theme.surface_sunken
                    border.color: theme.border_soft
                    border.width: 1

                    Text {
                        id: qTxt
                        objectName: "qualitySummaryText"
                        anchors.fill: parent
                        anchors.margins: 10
                        text: catalogCtrl.qualitySummaryText
                        color: theme.text_primary
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.help_font_px
                        wrapMode: Text.WordWrap
                    }
                }

                // Table Column Header
                Rectangle {
                    visible: catalogCtrl.previewRows.length > 0
                    Layout.fillWidth: true
                    height: 30
                    radius: 8
                    color: theme.surface_elevated

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 10
                        anchors.rightMargin: 10
                        spacing: 8

                        Text { text: "시각(UTC ms)"; Layout.preferredWidth: 120; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                        Text { text: "시가 (Open)"; Layout.fillWidth: true; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                        Text { text: "고가 (High)"; Layout.fillWidth: true; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                        Text { text: "저가 (Low)"; Layout.fillWidth: true; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                        Text { text: "종가 (Close)"; Layout.fillWidth: true; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                        Text { text: "거래량 (Vol)"; Layout.fillWidth: true; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                    }
                }

                Ui.CqtEmptyState {
                    visible: catalogCtrl.previewRows.length === 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    theme: viewRoot.theme
                    reduceMotion: controller.reduceMotion
                    badgeSymbol: "O"
                    title: "미리보기 데이터가 비어 있습니다"
                    description: "왼쪽 목록에서 스냅샷을 클릭하면 검증된 최근 캔들 데이터를 표 형태로 보여드립니다."
                }

                ListView {
                    id: previewRowsView
                    objectName: "snapshotPreviewList"
                    visible: catalogCtrl.previewRows.length > 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 4
                    model: catalogCtrl.previewRows

                    delegate: Rectangle {
                        required property var modelData
                        required property int index
                        width: previewRowsView.width
                        height: 30
                        radius: 8
                        color: (index % 2 === 0) ? theme.surface_sunken : "transparent"

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 10
                            anchors.rightMargin: 10
                            spacing: 8

                            Text { text: modelData.open_ms; Layout.preferredWidth: 120; color: theme.text_secondary; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px; elide: Text.ElideRight }
                            Text { text: modelData.open; Layout.fillWidth: true; color: theme.text_primary; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px; elide: Text.ElideRight }
                            Text { text: modelData.high; Layout.fillWidth: true; color: theme.positive; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px; elide: Text.ElideRight }
                            Text { text: modelData.low; Layout.fillWidth: true; color: theme.negative; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px; elide: Text.ElideRight }
                            Text { text: modelData.close; Layout.fillWidth: true; color: theme.text_primary; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px; font.bold: true; elide: Text.ElideRight }
                            Text { text: modelData.volume; Layout.fillWidth: true; color: theme.text_secondary; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px; elide: Text.ElideRight }
                        }
                    }
                }
            }
        }
    }
}
