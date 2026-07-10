/*
 * FullRepresentation — Expanded popup for the MELK LED Controller widget.
 *
 * Contains:
 *   - Power toggle
 *   - Mode tabs (Direct / Ambient)
 *   - Direct mode: color picker and brightness slider
 *   - Ambient mode: start/stop, live color preview
 *   - Device connection controls
 */
import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.components as PlasmaComponents
import org.kde.plasma.extras as PlasmaExtras
import org.kde.kirigami as Kirigami

ColumnLayout {
    id: fullRoot
    spacing: Kirigami.Units.largeSpacing

    Layout.preferredWidth: Kirigami.Units.gridUnit * 19
    Layout.preferredHeight: implicitHeight
    Layout.minimumWidth: Kirigami.Units.gridUnit * 15

    function colorComponentHex(value) {
        return ("0" + Math.max(0, Math.min(255, Math.round(value))).toString(16)).slice(-2)
    }

    function currentColorHex() {
        return "#" + colorComponentHex(root.colorR)
             + colorComponentHex(root.colorG)
             + colorComponentHex(root.colorB)
    }

    function currentColorRgb() {
        return "RGB(" + Math.round(root.colorR) + ", "
             + Math.round(root.colorG) + ", "
             + Math.round(root.colorB) + ")"
    }

    function clampColor(value) {
        return Math.max(0, Math.min(255, Math.round(value)))
    }

    function colorFromText(text) {
        var value = text.trim()
        var hex = value.match(/^#?([0-9a-fA-F]{6})$/)
        if (hex) {
            return [
                parseInt(hex[1].slice(0, 2), 16),
                parseInt(hex[1].slice(2, 4), 16),
                parseInt(hex[1].slice(4, 6), 16)
            ]
        }

        var rgb = value.match(/^(?:rgb\s*\()?\s*(\d{1,3})\s*[, ]\s*(\d{1,3})\s*[, ]\s*(\d{1,3})\s*\)?$/i)
        if (!rgb) return null

        var color = [parseInt(rgb[1]), parseInt(rgb[2]), parseInt(rgb[3])]
        return color[0] <= 255 && color[1] <= 255 && color[2] <= 255 ? color : null
    }

    function applyColor(r, g, b) {
        root.setColor(clampColor(r), clampColor(g), clampColor(b))
        colorInput.text = currentColorHex()
    }

    function applyColorInput() {
        var color = colorFromText(colorInput.text)
        if (!color) {
            colorInput.text = currentColorHex()
            return
        }
        applyColor(color[0], color[1], color[2])
    }

    // ── Header ────────────────────────────────────────────────

    PlasmaExtras.Heading {
        level: 2
        text: "MELK LED Controller"
        Layout.fillWidth: true
    }

    // Connection status
    RowLayout {
        Layout.fillWidth: true
        spacing: Kirigami.Units.smallSpacing

        Rectangle {
            width: Kirigami.Units.smallSpacing * 2
            height: width
            radius: width / 2
            color: root.isConnected ? "#44cc44" : "#cc4444"
        }

        PlasmaComponents.Label {
            text: root.isConnected ? root.connectedDevice : "Not connected"
            opacity: 0.7
            font.pointSize: Kirigami.Theme.smallFont.pointSize
        }

        Item { Layout.fillWidth: true }

        PlasmaComponents.ToolButton {
            icon.name: root.isConnected ? "network-disconnect" : "network-connect"
            onClicked: {
                if (root.isConnected) {
                    root.disconnectDevice()
                } else {
                    devicePanel.visible = !devicePanel.visible
                }
            }
            PlasmaComponents.ToolTip { text: root.isConnected ? "Disconnect" : "Connect" }
        }
    }

    // ── Device Connection Panel (inline, not a dialog) ────────

    ColumnLayout {
        id: devicePanel
        visible: !root.isConnected
        Layout.fillWidth: true
        spacing: Kirigami.Units.smallSpacing

        Kirigami.Separator { Layout.fillWidth: true }

        // Scan controls
        RowLayout {
            Layout.fillWidth: true
            spacing: Kirigami.Units.smallSpacing

            PlasmaComponents.Button {
                text: root.isScanning ? "Scanning…" : "Scan for Devices"
                icon.name: root.isScanning ? "process-working" : "view-refresh"
                enabled: !root.isScanning
                Layout.fillWidth: true
                onClicked: root.scanDevices()
            }
        }

        // Scanning indicator
        PlasmaComponents.BusyIndicator {
            Layout.alignment: Qt.AlignHCenter
            running: root.isScanning
            visible: root.isScanning
            Layout.preferredWidth: Kirigami.Units.gridUnit * 2
            Layout.preferredHeight: Kirigami.Units.gridUnit * 2
        }

        // Scan status/error message
        PlasmaComponents.Label {
            visible: root.scanError.length > 0 && !root.isScanning
            text: root.scanError
            opacity: 0.7
            font.pointSize: Kirigami.Theme.smallFont.pointSize
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            color: root.scanError === "No devices found"
                   ? Kirigami.Theme.textColor
                   : Kirigami.Theme.negativeTextColor
        }

        PlasmaComponents.CheckBox {
            id: autoConnectCheck
            text: "Auto-connect this device next time"
            checked: false
            enabled: !root.isConnecting
            Layout.fillWidth: true
        }

        // Discovered devices list
        Column {
            Layout.fillWidth: true
            spacing: Kirigami.Units.smallSpacing
            visible: discoveredDevices.count > 0

            Repeater {
                model: discoveredDevices

                delegate: Rectangle {
                    id: deviceDelegate
                    readonly property int rssiVal: model.rssi !== undefined && model.rssi !== null ? model.rssi : -90

                    width: parent.width
                    height: Kirigami.Units.gridUnit * 2.5
                    radius: Kirigami.Units.smallSpacing
                    color: deviceMouseArea.containsMouse
                           ? Qt.rgba(Kirigami.Theme.highlightColor.r,
                                     Kirigami.Theme.highlightColor.g,
                                     Kirigami.Theme.highlightColor.b, 0.15)
                           : "transparent"
                    border.color: deviceMouseArea.containsMouse
                                  ? Kirigami.Theme.highlightColor
                                  : Qt.rgba(Kirigami.Theme.textColor.r,
                                            Kirigami.Theme.textColor.g,
                                            Kirigami.Theme.textColor.b, 0.15)
                    border.width: 1

                    MouseArea {
                        id: deviceMouseArea
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            root.connectDevice(model.address, autoConnectCheck.checked)
                        }
                    }

                    RowLayout {
                        id: deviceRow
                        anchors {
                            left: parent.left
                            right: parent.right
                            verticalCenter: parent.verticalCenter
                            margins: Kirigami.Units.smallSpacing
                        }
                        spacing: Kirigami.Units.smallSpacing

                        Kirigami.Icon {
                            source: "preferences-desktop-color"
                            Layout.preferredWidth: Kirigami.Units.iconSizes.small
                            Layout.preferredHeight: Kirigami.Units.iconSizes.small
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 0

                            PlasmaComponents.Label {
                                text: model.name
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }

                            PlasmaComponents.Label {
                                text: model.address + (model.rssi !== null
                                    ? " (" + model.rssi + " dBm)" : "")
                                opacity: 0.6
                                font.pointSize: Kirigami.Theme.smallFont.pointSize
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }
                        }

                        // Signal strength indicator
                        Row {
                            visible: model.rssi !== null
                            spacing: 1
                            Repeater {
                                model: 4
                                Rectangle {
                                    width: 3
                                    height: Kirigami.Units.smallSpacing * (index + 1)
                                    anchors.bottom: parent.bottom
                                    radius: 1
                                    color: {
                                        var strength = Math.max(0, Math.min(4,
                                            Math.floor((deviceDelegate.rssiVal + 90) / 15)))
                                        return index < strength
                                            ? Kirigami.Theme.positiveTextColor
                                            : Qt.rgba(Kirigami.Theme.textColor.r,
                                                      Kirigami.Theme.textColor.g,
                                                      Kirigami.Theme.textColor.b, 0.2)
                                    }
                                }
                            }
                        }

                        PlasmaComponents.ToolButton {
                            icon.name: "network-connect"
                            enabled: !root.isConnecting
                            onClicked: root.connectDevice(model.address, autoConnectCheck.checked)
                            PlasmaComponents.ToolTip { text: "Connect" }
                        }
                    }
                }
            }
        }

        // Connecting indicator
        RowLayout {
            visible: root.isConnecting
            Layout.fillWidth: true
            spacing: Kirigami.Units.smallSpacing
            Layout.alignment: Qt.AlignHCenter

            PlasmaComponents.BusyIndicator {
                running: root.isConnecting
                Layout.preferredWidth: Kirigami.Units.iconSizes.small
                Layout.preferredHeight: Kirigami.Units.iconSizes.small
            }

            PlasmaComponents.Label {
                text: "Connecting…"
                opacity: 0.7
            }
        }

        // Manual address entry
        RowLayout {
            Layout.fillWidth: true
            spacing: Kirigami.Units.smallSpacing

            PlasmaComponents.TextField {
                id: addressField
                Layout.fillWidth: true
                placeholderText: "AA:BB:CC:DD:EE:FF"
                inputMethodHints: Qt.ImhUppercaseOnly
                enabled: !root.isConnecting
            }

            PlasmaComponents.Button {
                text: "Connect"
                icon.name: "network-connect"
                enabled: addressField.text.length > 0 && !root.isConnecting
                onClicked: root.connectDevice(addressField.text, autoConnectCheck.checked)
            }
        }

        Kirigami.Separator { Layout.fillWidth: true }
    }

    // ── Power Toggle ──────────────────────────────────────────

    RowLayout {
        Layout.fillWidth: true
        spacing: Kirigami.Units.largeSpacing
        visible: root.isConnected

        PlasmaComponents.Label {
            text: "Power"
            font.bold: true
        }

        Item { Layout.fillWidth: true }

        PlasmaComponents.Switch {
            id: powerSwitch
            checked: root.isPowered
            enabled: root.isConnected
            onToggled: {
                if (checked) {
                    root.powerOn()
                } else {
                    root.powerOff()
                }
            }
        }
    }

    Kirigami.Separator {
        Layout.fillWidth: true
        visible: root.isConnected
    }

    // ── Mode Tabs ─────────────────────────────────────────────

    PlasmaComponents.TabBar {
        id: modeTabBar
        Layout.fillWidth: true
        enabled: root.isPowered && root.isConnected
        visible: root.isConnected

        PlasmaComponents.TabButton {
            text: "Direct"
            icon.name: "color-picker"
        }
        PlasmaComponents.TabButton {
            text: "Ambient"
            icon.name: "video-display"
        }
    }

    StackLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: modeTabBar.currentIndex === 0 ? directPanel.implicitHeight : ambientPanel.implicitHeight
        currentIndex: modeTabBar.currentIndex
        visible: root.isConnected

        // ── Direct Mode Panel ─────────────────────────────────

        ColumnLayout {
            id: directPanel
            spacing: Kirigami.Units.largeSpacing
            enabled: root.isPowered && root.isConnected

            // Color picker
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: Kirigami.Units.gridUnit * 3
                radius: Kirigami.Units.smallSpacing
                color: Qt.rgba(root.colorR / 255.0, root.colorG / 255.0, root.colorB / 255.0, 1.0)
                border.color: Kirigami.Theme.textColor
                border.width: 1
                opacity: root.brightness / 100.0

                PlasmaComponents.Label {
                    anchors.centerIn: parent
                    text: currentColorHex()
                    color: (root.colorR * 0.299 + root.colorG * 0.587 + root.colorB * 0.114) > 128
                           ? "black" : "white"
                    font.family: "monospace"
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Kirigami.Units.smallSpacing

                PlasmaComponents.Button {
                    text: "Pick color…"
                    icon.name: "color-picker"
                    onClicked: {
                        colorDialog.selectedColor = Qt.rgba(root.colorR / 255.0, root.colorG / 255.0, root.colorB / 255.0, 1.0)
                        colorDialog.open()
                    }
                }

                PlasmaComponents.TextField {
                    id: colorInput
                    Layout.fillWidth: true
                    placeholderText: "#ff8800 or 255, 136, 0"
                    Component.onCompleted: text = currentColorHex()
                    onAccepted: applyColorInput()
                    onEditingFinished: applyColorInput()
                }
            }

            ColorDialog {
                id: colorDialog
                title: "Choose LED color"
                onAccepted: applyColor(selectedColor.r * 255, selectedColor.g * 255, selectedColor.b * 255)
            }

            Connections {
                target: root
                function onColorRChanged() { if (!colorInput.activeFocus) colorInput.text = currentColorHex() }
                function onColorGChanged() { if (!colorInput.activeFocus) colorInput.text = currentColorHex() }
                function onColorBChanged() { if (!colorInput.activeFocus) colorInput.text = currentColorHex() }
            }

            // Brightness
            RowLayout {
                Layout.fillWidth: true
                Kirigami.Icon {
                    source: "brightness-low"
                    Layout.preferredWidth: Kirigami.Units.iconSizes.small
                    Layout.preferredHeight: Kirigami.Units.iconSizes.small
                }
                Slider {
                    id: brightnessSlider
                    Layout.fillWidth: true
                    from: 0; to: 100; stepSize: 5
                    snapMode: Slider.SnapAlways
                    value: root.brightness
                    onMoved: root.setBrightness(Math.round(value / 5) * 5)
                }
                Kirigami.Icon {
                    source: "brightness-high"
                    Layout.preferredWidth: Kirigami.Units.iconSizes.small
                    Layout.preferredHeight: Kirigami.Units.iconSizes.small
                }
                PlasmaComponents.Label {
                    text: Math.round(brightnessSlider.value) + "%"
                    Layout.preferredWidth: Kirigami.Units.gridUnit * 2.5
                }
            }


        }

        // ── Ambient Mode Panel ────────────────────────────────

        ColumnLayout {
            id: ambientPanel
            spacing: Kirigami.Units.largeSpacing
            enabled: root.isPowered && root.isConnected

            // Current ambient color preview
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: Kirigami.Units.gridUnit * 4
                radius: Kirigami.Units.smallSpacing
                color: Qt.rgba(
                    root.colorR / 255.0,
                    root.colorG / 255.0,
                    root.colorB / 255.0,
                    1.0
                )
                border.color: Kirigami.Theme.textColor
                border.width: 1
                visible: root.currentMode === "ambient"

                ColumnLayout {
                    anchors.centerIn: parent
                    spacing: 0

                    PlasmaComponents.Label {
                        Layout.alignment: Qt.AlignHCenter
                        text: "Live ambient color"
                        color: (root.colorR * 0.299 + root.colorG * 0.587 + root.colorB * 0.114) > 128
                               ? "black" : "white"
                        opacity: 0.8
                    }

                    PlasmaComponents.Label {
                        Layout.alignment: Qt.AlignHCenter
                        text: currentColorRgb()
                        color: (root.colorR * 0.299 + root.colorG * 0.587 + root.colorB * 0.114) > 128
                               ? "black" : "white"
                        font.family: "monospace"
                    }

                    PlasmaComponents.Label {
                        Layout.alignment: Qt.AlignHCenter
                        text: currentColorHex()
                        color: (root.colorR * 0.299 + root.colorG * 0.587 + root.colorB * 0.114) > 128
                               ? "black" : "white"
                        font.family: "monospace"
                    }
                }
            }

            // Start/Stop button
            PlasmaComponents.Button {
                Layout.fillWidth: true
                Layout.preferredHeight: Kirigami.Units.gridUnit * 3
                text: root.currentMode === "ambient" ? "⏹ Stop Ambient" : "🌈 Start Ambient"
                highlighted: root.currentMode === "ambient"
                onClicked: {
                    if (root.currentMode === "ambient") {
                        root.stopAmbient()
                    } else {
                        root.startAmbient()
                    }
                }
            }

            PlasmaComponents.Label {
                Layout.fillWidth: true
                visible: root.lastError.length > 0
                text: root.lastError
                color: Kirigami.Theme.negativeTextColor
                wrapMode: Text.WordWrap
                horizontalAlignment: Text.AlignHCenter
            }

            // Info text
            PlasmaComponents.Label {
                Layout.fillWidth: true
                text: root.currentMode === "ambient"
                    ? "Ambient mode is active.\nLED color follows your screen content."
                    : "Start ambient mode to sync LED\ncolor with your screen content."
                opacity: 0.6
                wrapMode: Text.WordWrap
                horizontalAlignment: Text.AlignHCenter
            }

        }
    }
}
