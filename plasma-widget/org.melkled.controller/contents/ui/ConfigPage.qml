/*
 * ConfigPage — Widget configuration page for the MELK LED Controller.
 *
 * Allows setting:
 *   - Default device address
 *   - Auto-connect on load
 *   - Default mode (direct/ambient)
 *   - Ambient FPS default
 */
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.FormLayout {
    id: configPage

    property alias cfg_deviceAddress: addressField.text
    property alias cfg_autoConnect: autoConnectCheck.checked
    property alias cfg_defaultMode: modeCombo.currentIndex
    property alias cfg_ambientFps: fpsSpinBox.value

    TextField {
        id: addressField
        Kirigami.FormData.label: "Device address:"
        placeholderText: "AA:BB:CC:DD:EE:FF"
    }

    CheckBox {
        id: autoConnectCheck
        Kirigami.FormData.label: "Auto-connect:"
        text: "Connect automatically when widget loads"
        checked: true
    }

    ComboBox {
        id: modeCombo
        Kirigami.FormData.label: "Default mode:"
        model: ["Direct", "Ambient"]
    }

    SpinBox {
        id: fpsSpinBox
        Kirigami.FormData.label: "Ambient FPS:"
        from: 1
        to: 30
        value: 10
    }
}
