import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components" as Ui

Item {
    id: viewRoot
    required property var controller
    readonly property var catalogCtrl: controller.catalog
    readonly property var theme: controller.themeTokens

    function timeframeKoreanLabel(tf) {
        if (tf === "1m") return "1분봉 (1m)"
        if (tf === "5m") return "5분봉 (5m)"
        if (tf === "15m") return "15분봉 (15m)"
        if (tf === "1h") return "1시간봉 (1h)"
        if (tf === "4h") return "4시간봉 (4h)"
        if (tf === "1d") return "일봉 (1d)"
        return tf || "-"
    }

    function formatUtcMs(msVal) {
        var n = Number(msVal)
        if (!isFinite(n) || n <= 0)
            return String(msVal || "-")
        var d = new Date(n)
        var yyyy = d.getUTCFullYear()
        var mm = String(d.getUTCMonth() + 1).padStart(2, "0")
        var dd = String(d.getUTCDate()).padStart(2, "0")
        var hh = String(d.getUTCHours()).padStart(2, "0")
        var mi = String(d.getUTCMinutes()).padStart(2, "0")
        return yyyy + "-" + mm + "-" + dd + " " + hh + ":" + mi
    }

    function applyRangePreset(days) {
        var rng = catalogCtrl.presetUtcRange(days)
        if (rng && rng.start && rng.end) {
            startField.text = rng.start
            endField.text = rng.end
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: theme.spacing_md

        // ---- Data Collection & Quick Preset Bar ----
        Ui.CqtCard {
            Layout.fillWidth: true
            theme: viewRoot.theme
            title: "① 시세 데이터 수집 · 무결성 스냅샷"
            subtitle: "인기 코인과 기간을 고르면 거래소(Bybit 현물) 과거 캔들을 내려받아 결측 검증 후 고정 스냅샷으로 보관합니다."
            badgeText: "보유 스냅샷 " + catalogCtrl.snapshots.length + "개"
            badgeBg: theme.accent_soft
            badgeFg: theme.accent

            // Quick Preset Chips Row
            RowLayout {
                Layout.fillWidth: true
                spacing: theme.spacing_sm

                Text {
                    text: "빠른 종목:"
                    color: theme.text_secondary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.weak_font_px
                    font.bold: true
                }

                Ui.CqtStepFlowChip {
                    theme: viewRoot.theme
                    reduceMotion: controller.reduceMotion
                    selected: symbolField.text.toUpperCase() === "BTCUSDT"
                    text: "비트코인 (BTC)"
                    onClicked: symbolField.text = "BTCUSDT"
                }

                Ui.CqtStepFlowChip {
                    theme: viewRoot.theme
                    reduceMotion: controller.reduceMotion
                    selected: symbolField.text.toUpperCase() === "ETHUSDT"
                    text: "이더리움 (ETH)"
                    onClicked: symbolField.text = "ETHUSDT"
                }

                Ui.CqtStepFlowChip {
                    theme: viewRoot.theme
                    reduceMotion: controller.reduceMotion
                    selected: symbolField.text.toUpperCase() === "SOLUSDT"
                    text: "솔라나 (SOL)"
                    onClicked: symbolField.text = "SOLUSDT"
                }

                Rectangle { width: 1; height: 20; color: theme.border_soft }

                Text {
                    text: "빠른 기간:"
                    color: theme.text_secondary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.weak_font_px
                    font.bold: true
                }

                Ui.CqtStepFlowChip {
                    theme: viewRoot.theme
                    reduceMotion: controller.reduceMotion
                    text: "최근 7일"
                    helpText: "최근 7일간의 UTC 구간을 자동 입력합니다"
                    onClicked: viewRoot.applyRangePreset(7)
                }

                Ui.CqtStepFlowChip {
                    theme: viewRoot.theme
                    reduceMotion: controller.reduceMotion
                    text: "최근 30일"
                    helpText: "최근 30일간의 UTC 구간을 자동 입력합니다"
                    onClicked: viewRoot.applyRangePreset(30)
                }

                Ui.CqtStepFlowChip {
                    theme: viewRoot.theme
                    reduceMotion: controller.reduceMotion
                    text: "최근 90일"
                    helpText: "최근 90일간의 UTC 구간을 자동 입력합니다"
                    onClicked: viewRoot.applyRangePreset(90)
                }

                Item { Layout.fillWidth: true }
            }

            GridLayout {
                Layout.fillWidth: true
                columns: 4
                columnSpacing: theme.spacing_md
                rowSpacing: theme.spacing_xs

                Text {
                    text: "종목 티커"
                    color: theme.text_secondary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.help_font_px
                }
                Text {
                    text: "봉 간격 (캔들 단위)"
                    color: theme.text_secondary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.help_font_px
                }
                Text {
                    text: "시작 시각 (UTC)"
                    color: theme.text_secondary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.help_font_px
                }
                Text {
                    text: "종료 시각 (UTC)"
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
                    helpText: "거래소 현물 심볼을 입력하세요 (예: BTCUSDT, ETHUSDT)"
                }

                Ui.CqtComboBox {
                    id: timeframeBox
                    objectName: "catalogTimeframeBox"
                    Layout.fillWidth: true
                    theme: viewRoot.theme
                    model: ["1m", "5m", "15m", "1h", "4h", "1d"]
                    currentIndex: 3
                    displayText: viewRoot.timeframeKoreanLabel(currentText)
                    helpText: "캔들 1개가 나타내는 시간 단위입니다"
                }

                Ui.CqtTextField {
                    id: startField
                    objectName: "catalogStartField"
                    Layout.fillWidth: true
                    theme: viewRoot.theme
                    text: "2026-01-01T00:00:00Z"
                    helpText: "UTC 기준 시작 시간 (반드시 끝에 Z 포함)"
                }

                Ui.CqtTextField {
                    id: endField
                    objectName: "catalogEndField"
                    Layout.fillWidth: true
                    theme: viewRoot.theme
                    text: "2026-01-04T00:00:00Z"
                    helpText: "UTC 기준 종료 시간 (반드시 끝에 Z 포함)"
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
                    helpText: "거래소 시세를 내려받고 검증된 불변 스냅샷을 만듭니다"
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

        // ---- Resizable Malbit Split Master-Detail Workspace ----
        Ui.CqtSplitPane {
            Layout.fillWidth: true
            Layout.fillHeight: true
            theme: viewRoot.theme
            reduceMotion: controller.reduceMotion
            splitRatio: 0.41
            defaultRatio: 0.41
            minLeftWidth: 320
            minRightWidth: 420

            leftData: Ui.CqtCard {
                anchors.fill: parent
                theme: viewRoot.theme
                title: "저장된 스냅샷 목록"
                subtitle: "스냅샷을 고르면 오른쪽에서 캔들을 확인하고 바로 다음 단계로 보낼 수 있습니다."

                Ui.CqtEmptyState {
                    visible: catalogCtrl.snapshots.length === 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    theme: viewRoot.theme
                    reduceMotion: controller.reduceMotion
                    badgeSymbol: "①"
                    title: "아직 저장된 시세 데이터가 없습니다"
                    description: "인터넷 없이 바로 체험하려면 '샘플 데이터로 바로 시작하기'를 누르세요. 실제 시세는 위에서 기간을 고른 뒤 '시세 수집 · 스냅샷 생성'으로 받아옵니다."
                    actionText: "샘플 데이터로 바로 시작하기 ▶"
                    onActionClicked: catalogCtrl.createSampleSnapshot()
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
                        height: 68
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
                                          + "  ·  " + viewRoot.timeframeKoreanLabel(snapDelegate.modelData.timeframe)
                                          + "  ·  " + snapDelegate.modelData.row_count + "봉"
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
                    objectName: "catalogToBacktestButton"
                    visible: catalogCtrl.selectedSnapshotId.length > 0
                    Layout.fillWidth: true
                    theme: viewRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: "primary"
                    text: "② 이 데이터로 전략 백테스트 하기 →"
                    helpText: "선택한 스냅샷을 가지고 백테스트 탭으로 즉시 이동합니다"
                    onClicked: controller.navigateWithSnapshot(1, catalogCtrl.selectedSnapshotId)
                }

                RowLayout {
                    visible: catalogCtrl.selectedSnapshotId.length > 0
                    Layout.fillWidth: true
                    spacing: theme.spacing_xs
                    Ui.CqtButton {
                        objectName: "catalogToBlindButton"
                        Layout.fillWidth: true
                        theme: viewRoot.theme
                        reduceMotion: controller.reduceMotion
                        variant: "standard"
                        text: "⑤ 블라인드 훈련 →"
                        onClicked: controller.navigateWithSnapshot(4, catalogCtrl.selectedSnapshotId)
                    }
                    Ui.CqtButton {
                        objectName: "catalogToPaperButton"
                        Layout.fillWidth: true
                        theme: viewRoot.theme
                        reduceMotion: controller.reduceMotion
                        variant: "standard"
                        text: "⑥ 모의투자 →"
                        onClicked: controller.navigateWithSnapshot(5, catalogCtrl.selectedSnapshotId)
                    }
                }

                Ui.CqtButton {
                    objectName: "catalogSampleButton"
                    visible: catalogCtrl.snapshots.length > 0
                    Layout.fillWidth: true
                    theme: viewRoot.theme
                    reduceMotion: controller.reduceMotion
                    variant: "quiet"
                    text: "오프라인 샘플 데이터 추가 (SAMPLEUSDT)"
                    enabled: !controller.busy
                    onClicked: catalogCtrl.createSampleSnapshot()
                }
            }

            rightData: Ui.CqtCard {
                anchors.fill: parent
                theme: viewRoot.theme
                title: "품질 진단 · 저장된 캔들 미리보기"
                subtitle: "스냅샷 무결성(SHA-256) 검증 결과와 실제 OHLCV 시세를 확인합니다."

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

                        Text { text: "시각 (UTC)"; Layout.preferredWidth: 132; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                        Text { text: "시가"; Layout.preferredWidth: 1; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                        Text { text: "고가"; Layout.preferredWidth: 1; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                        Text { text: "저가"; Layout.preferredWidth: 1; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                        Text { text: "종가"; Layout.preferredWidth: 1; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
                        Text { text: "거래량"; Layout.preferredWidth: 1; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight; color: theme.text_secondary; font.family: theme.sans_font_family; font.pixelSize: theme.weak_font_px; font.bold: true }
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
                    description: "왼쪽 목록에서 스냅샷을 클릭하면 검증된 최근 캔들 시세를 표로 확인할 수 있습니다."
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

                            Text { text: viewRoot.formatUtcMs(modelData.open_ms); Layout.preferredWidth: 132; color: theme.text_secondary; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px; elide: Text.ElideRight }
                            Text { text: modelData.open; Layout.preferredWidth: 1; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight; color: theme.text_primary; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px; elide: Text.ElideRight }
                            Text { text: modelData.high; Layout.preferredWidth: 1; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight; color: theme.positive; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px; elide: Text.ElideRight }
                            Text { text: modelData.low; Layout.preferredWidth: 1; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight; color: theme.negative; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px; elide: Text.ElideRight }
                            Text { text: modelData.close; Layout.preferredWidth: 1; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight; color: theme.text_primary; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px; font.bold: true; elide: Text.ElideRight }
                            Text { text: modelData.volume; Layout.preferredWidth: 1; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight; color: theme.text_secondary; font.family: theme.mono_font_family; font.pixelSize: theme.weak_font_px; elide: Text.ElideRight }
                        }
                    }
                }
            }
        }
    }
}
