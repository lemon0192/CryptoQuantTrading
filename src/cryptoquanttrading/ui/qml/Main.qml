import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: root
    objectName: "mainWindow"
    visible: false
    width: 1360
    height: 860
    minimumWidth: 960
    minimumHeight: 640
    title: "CryptoQuantTrading Research Workstation (Simulation Only)"
    color: theme.background

    readonly property var theme: appController.themeTokens

    // ---- Keyboard Navigation & Accessibility Shortcuts ----
    Shortcut { sequence: "Ctrl+1"; onActivated: appController.selectTab(0) }
    Shortcut { sequence: "Ctrl+2"; onActivated: appController.selectTab(1) }
    Shortcut { sequence: "Ctrl+3"; onActivated: appController.selectTab(2) }
    Shortcut { sequence: "Ctrl+4"; onActivated: appController.selectTab(3) }
    Shortcut { sequence: "Ctrl+5"; onActivated: appController.selectTab(4) }
    Shortcut { sequence: "Ctrl+6"; onActivated: appController.selectTab(5) }
    Shortcut { sequence: "Escape"; onActivated: appController.cancelActiveTask() }
    Shortcut { sequence: "Alt+H"; onActivated: appController.toggleHighContrast() }
    Shortcut { sequence: "Ctrl+="; onActivated: appController.adjustFontScale(0.1) }
    Shortcut { sequence: "Ctrl+-"; onActivated: appController.adjustFontScale(-0.1) }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ---- Top Safety & Accessibility Header ----
        Rectangle {
            Layout.fillWidth: true
            height: 52
            color: theme.surface
            border.color: theme.border
            border.width: 1

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: theme.spacing_md
                anchors.rightMargin: theme.spacing_md
                spacing: theme.spacing_md

                Text {
                    text: "CryptoQuantTrading"
                    color: theme.text_primary
                    font.family: theme.sans_font_family
                    font.pixelSize: theme.heading_font_px
                    font.bold: true
                    Accessible.role: Accessible.Heading
                    Accessible.name: "CryptoQuantTrading Research Workstation"
                }

                Rectangle {
                    id: simBadge
                    objectName: "simulationOnlyBadge"
                    radius: theme.radius_px
                    color: "#1B3B2B"
                    border.color: theme.positive
                    border.width: 1
                    implicitHeight: 28
                    implicitWidth: simBadgeLabel.implicitWidth + 16
                    Accessible.role: Accessible.StaticText
                    Accessible.name: appController.simulationBannerText

                    Text {
                        id: simBadgeLabel
                        anchors.centerIn: parent
                        text: appController.simulationBannerText
                        color: theme.positive
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.mono_font_px
                        font.bold: true
                    }
                }

                Item { Layout.fillWidth: true }

                Button {
                    objectName: "fontDecreaseButton"
                    text: "A-"
                    onClicked: appController.adjustFontScale(-0.1)
                    Accessible.role: Accessible.Button
                    Accessible.name: "Decrease font scale"
                    background: Rectangle {
                        color: theme.surface_elevated
                        border.color: parent.activeFocus ? theme.focus_ring : theme.border
                        border.width: parent.activeFocus ? 2 : 1
                        radius: theme.radius_px
                    }
                    contentItem: Text {
                        text: parent.text
                        color: theme.text_primary
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.mono_font_px
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        leftPadding: 10
                        rightPadding: 10
                    }
                }

                Button {
                    objectName: "fontIncreaseButton"
                    text: "A+"
                    onClicked: appController.adjustFontScale(0.1)
                    Accessible.role: Accessible.Button
                    Accessible.name: "Increase font scale"
                    background: Rectangle {
                        color: theme.surface_elevated
                        border.color: parent.activeFocus ? theme.focus_ring : theme.border
                        border.width: parent.activeFocus ? 2 : 1
                        radius: theme.radius_px
                    }
                    contentItem: Text {
                        text: parent.text
                        color: theme.text_primary
                        font.family: theme.mono_font_family
                        font.pixelSize: theme.mono_font_px
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        leftPadding: 10
                        rightPadding: 10
                    }
                }

                Button {
                    objectName: "highContrastButton"
                    text: appController.highContrast ? "High Contrast: ON" : "High Contrast: OFF"
                    onClicked: appController.toggleHighContrast()
                    Accessible.role: Accessible.Button
                    Accessible.name: "Toggle high contrast theme"
                    background: Rectangle {
                        color: appController.highContrast ? theme.accent : theme.surface_elevated
                        border.color: parent.activeFocus ? theme.focus_ring : theme.border
                        border.width: parent.activeFocus ? 2 : 1
                        radius: theme.radius_px
                    }
                    contentItem: Text {
                        text: parent.text
                        color: appController.highContrast ? "#000000" : theme.text_primary
                        font.family: theme.sans_font_family
                        font.pixelSize: theme.base_font_px
                        font.bold: true
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        leftPadding: 12
                        rightPadding: 12
                    }
                }
            }
        }

        // ---- Main Split Body: Accessible Navigation Rail + Workspace ----
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // Left Navigation Rail
            Rectangle {
                id: navRail
                objectName: "navigationRail"
                Layout.preferredWidth: appController.sidebarCollapsed ? 68 : 230
                Layout.fillHeight: true
                color: theme.surface
                border.color: theme.border
                border.width: 1

                Behavior on Layout.preferredWidth {
                    enabled: !appController.reduceMotion
                    NumberAnimation { duration: 140 }
                }

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: theme.spacing_sm
                    spacing: theme.spacing_sm

                    Repeater {
                        model: appController.workspaceTabs

                        Button {
                            id: navBtn
                            required property var modelData
                            readonly property bool selected: appController.activeTabIndex === modelData.index

                            Layout.fillWidth: true
                            implicitHeight: 44
                            text: appController.sidebarCollapsed
                                  ? (modelData.index + 1).toString()
                                  : modelData.label
                            onClicked: appController.selectTab(modelData.index)

                            Accessible.role: Accessible.PageTab
                            Accessible.name: modelData.label + " (" + modelData.shortcut + ")"
                            Accessible.description: modelData.description

                            background: Rectangle {
                                color: navBtn.selected ? theme.surface_elevated : "transparent"
                                border.color: navBtn.activeFocus
                                              ? theme.focus_ring
                                              : (navBtn.selected ? theme.accent : "transparent")
                                border.width: navBtn.activeFocus ? 2 : 1
                                radius: theme.radius_px
                            }

                            contentItem: RowLayout {
                                spacing: theme.spacing_sm
                                Text {
                                    Layout.fillWidth: true
                                    text: navBtn.text
                                    color: navBtn.selected ? theme.text_primary : theme.text_secondary
                                    font.family: theme.sans_font_family
                                    font.pixelSize: theme.base_font_px
                                    font.bold: navBtn.selected
                                    elide: Text.ElideRight
                                    verticalAlignment: Text.AlignVCenter
                                    leftPadding: 6
                                }
                                Text {
                                    visible: !appController.sidebarCollapsed
                                    text: navBtn.modelData.shortcut
                                    color: theme.text_secondary
                                    font.family: theme.mono_font_family
                                    font.pixelSize: theme.mono_font_px
                                    rightPadding: 6
                                }
                            }
                        }
                    }

                    Item { Layout.fillHeight: true }

                    CheckBox {
                        objectName: "reduceMotionCheck"
                        checked: appController.reduceMotion
                        text: appController.sidebarCollapsed ? "RM" : "Reduce Motion"
                        onToggled: appController.setReduceMotion(checked)
                        Accessible.role: Accessible.CheckBox
                        Accessible.name: "Reduce UI motion animations"
                        contentItem: Text {
                            text: parent.text
                            color: theme.text_secondary
                            font.family: theme.sans_font_family
                            font.pixelSize: theme.mono_font_px
                            leftPadding: parent.indicator.width + 6
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                }
            }

            // Central Workspace Column
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.margins: theme.spacing_md
                spacing: theme.spacing_md

                StateBanner {
                    objectName: "globalStateBanner"
                    Layout.fillWidth: true
                    controller: appController
                }

                StackLayout {
                    id: workspaceStack
                    objectName: "workspaceStack"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: appController.activeTabIndex

                    DataCatalogView {
                        objectName: "dataCatalogView"
                        controller: appController
                    }

                    BacktestView {
                        objectName: "backtestView"
                        controller: appController
                    }

                    ChartsView {
                        objectName: "chartsView"
                        controller: appController
                    }

                    ResearchView {
                        objectName: "researchView"
                        controller: appController
                    }

                    BlindReplayView {
                        objectName: "blindReplayView"
                        controller: appController
                    }

                    Repeater {
                        model: appController.workspaceTabs.slice(5)

                        Rectangle {
                            required property var modelData
                            color: theme.surface
                            border.color: theme.border
                            border.width: 1
                            radius: theme.radius_px

                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: theme.spacing_lg
                                spacing: theme.spacing_md

                                Text {
                                    text: modelData.label
                                    color: theme.text_primary
                                    font.family: theme.sans_font_family
                                    font.pixelSize: theme.heading_font_px
                                    font.bold: true
                                    Accessible.role: Accessible.Heading
                                    Accessible.name: modelData.label
                                }

                                Text {
                                    Layout.fillWidth: true
                                    text: modelData.description
                                    color: theme.text_secondary
                                    font.family: theme.sans_font_family
                                    font.pixelSize: theme.base_font_px
                                    wrapMode: Text.WordWrap
                                }

                                Rectangle {
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    color: theme.background
                                    border.color: theme.border
                                    border.width: 1
                                    radius: theme.radius_px

                                    Text {
                                        anchors.centerIn: parent
                                        text: "Workspace ready [" + modelData.id + "] · Non-blocking workers enabled"
                                        color: theme.text_secondary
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

        // ---- Bottom Keyboard Hints & Status Footer ----
        Rectangle {
            Layout.fillWidth: true
            height: 28
            color: theme.surface
            border.color: theme.border
            border.width: 1

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: theme.spacing_md
                anchors.rightMargin: theme.spacing_md
                spacing: theme.spacing_lg

                Text {
                    text: "Ctrl+1..6: Workspaces  |  Alt+H: High Contrast  |  Ctrl+=/Ctrl+-: Font Scale  |  Esc: Cancel Task"
                    color: theme.text_secondary
                    font.family: theme.mono_font_family
                    font.pixelSize: theme.mono_font_px
                }

                Item { Layout.fillWidth: true }

                Text {
                    text: "Scale: " + appController.fontScale.toFixed(1) + "x  |  Data: " + appController.dataDirPath
                    color: theme.text_secondary
                    font.family: theme.mono_font_family
                    font.pixelSize: theme.mono_font_px
                }
            }
        }
    }
}
