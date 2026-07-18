/*
 * MELK LED Controller — Plasma 6 Widget
 * Main entry point with compact and full representations.
 */
import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as P5Support
import org.kde.kirigami as Kirigami

PlasmoidItem {
    id: root

    // Widget properties
    readonly property string serviceName: "org.melkled.Controller"
    readonly property string objectPath: "/org/melkled/Controller"
    readonly property string interfaceName: "org.melkled.Controller1"

    // State properties
    property bool isPowered: false
    property string currentMode: "off"
    property int colorR: 255
    property int colorG: 255
    property int colorB: 255
    property int brightness: 100
    property string connectedDevice: ""
    property bool isConnected: false
    property string captureScreen: ""
    property string lastError: ""

    // Scan state
    property bool isScanning: false
    property bool isConnecting: false
    property string scanError: ""

    // Discovered devices model
    ListModel {
        id: discoveredDevices
    }

    // Determine preferred size
    switchWidth: Kirigami.Units.gridUnit * 18
    switchHeight: Kirigami.Units.gridUnit * 24

    compactRepresentation: CompactRepresentation {}
    fullRepresentation: FullRepresentation {}

    toolTipMainText: "MELK LED Controller"
    toolTipSubText: {
        if (!isConnected) return "Not connected"
        if (!isPowered) return connectedDevice + " — OFF"
        if (currentMode === "ambient") return connectedDevice + " — Ambient"
        return connectedDevice + " — RGB(" + colorR + ", " + colorG + ", " + colorB + ")"
    }

    // ── D-Bus command infrastructure ─────────────────────────

    // Map of pending command → callback
    property var pendingCallbacks: ({})

    function isAllowedDBusMethod(method) {
        return [
            "PowerOn", "PowerOff", "SetColor", "SetBrightness",
            "StartAmbient", "StopAmbient", "ReselectCaptureScreen", "GetState", "Scan",
            "Connect", "SetAutoConnectDevice", "Disconnect"
        ].indexOf(method) !== -1
    }

    function isValidDeviceAddress(address) {
        return /^[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}$/.test(address)
    }

    function buildDBusCmd(method, args) {
        var cmd = "gdbus call --session"
        if (method === "StartAmbient" || method === "ReselectCaptureScreen") {
            cmd += " --timeout 130"
        }
        cmd += " --dest " + serviceName
            + " --object-path " + objectPath
            + " --method " + interfaceName + "." + method

        if (args) {
            cmd += " " + args
        }
        return cmd
    }

    function callDBus(method, args, callback) {
        if (!isAllowedDBusMethod(method)) {
            console.warn("Blocked unknown D-Bus method: " + method)
            return
        }

        var cmd = buildDBusCmd(method, args)

        if (callback) {
            pendingCallbacks[cmd] = callback
        }

        executable.exec(cmd)
    }

    // DataSource for running shell commands (part of Plasma 6 workspace)
    P5Support.DataSource {
        id: executable
        engine: "executable"
        connectedSources: []

        function exec(cmd) {
            connectSource(cmd)
        }

        onNewData: function(source, data) {
            disconnectSource(source)

            var stdout = data["stdout"] || ""
            var stderr = data["stderr"] || ""
            var exitCode = data["exit code"] || 0

            // Check if there's a pending callback for this command
            if (root.pendingCallbacks[source]) {
                var cb = root.pendingCallbacks[source]
                delete root.pendingCallbacks[source]
                cb(stdout.trim(), stderr.trim(), exitCode)
            }
        }
    }

    // ── D-Bus response parsers ────────────────────────────────

    // Parse gdbus output for Scan: (['MELK-OA [AA:BB:CC:DD:EE:FF] (-55 dBm)', ...],)
    function parseScanResult(stdout) {
        var devices = []

        // Extract each quoted string (supports both single and double quotes)
        var re = /['"]([^'"]*)['"]/g
        var m
        while ((m = re.exec(stdout)) !== null) {
            var entry = m[1]
            // Parse "DeviceName [AA:BB:CC:DD:EE:FF] (-55 dBm)"
            var parts = entry.match(/^(.+?)\s+\[([A-Fa-f0-9:]+)\](?:\s+\((-?\d+)\s*dBm\))?/)
            if (parts && isValidDeviceAddress(parts[2])) {
                devices.push({
                    name: parts[1].trim(),
                    address: parts[2],
                    rssi: parts[3] ? parseInt(parts[3]) : null
                })
            } else if (isValidDeviceAddress(entry)) {
                // Fallback: only accept plain MAC-like addresses.
                devices.push({
                    name: entry,
                    address: entry,
                    rssi: null
                })
            }
        }

        return devices
    }

    function dbusReturnedFalse(stdout) {
        return stdout.indexOf("false") >= 0
    }

    // ── D-Bus API Methods ─────────────────────────────────────

    function powerOn() {
        callDBus("PowerOn", "")
        isPowered = true
        currentMode = "direct"
    }

    function powerOff() {
        callDBus("PowerOff", "")
        isPowered = false
        currentMode = "off"
    }

    function setColor(r, g, b) {
        callDBus("SetColor", r + " " + g + " " + b)
        colorR = r
        colorG = g
        colorB = b
        currentMode = "direct"
    }

    function setBrightness(level) {
        callDBus("SetBrightness", level.toString())
        brightness = level
    }


    function startAmbient(forcePrompt) {
        scanError = ""
        lastError = ""
        var method = forcePrompt ? "ReselectCaptureScreen" : "StartAmbient"
        callDBus(method, "", function(stdout, stderr, exitCode) {
            if (exitCode !== 0 || stderr.indexOf("Error") >= 0 || dbusReturnedFalse(stdout)) {
                callDBus("GetState", "", function(stateStdout, stateStderr, stateExitCode) {
                    var reason = stderr || "screen capture unavailable"
                    if (stateExitCode === 0 && stateStdout.length > 0) {
                        var state = parseStateResult(stateStdout)
                        reason = state["last_error"] || reason
                    }
                    lastError = reason
                    scanError = "Starting ambient mode failed: " + reason
                    refreshState()
                })
                return
            }
            currentMode = "ambient"
            isPowered = true
            refreshState()
        })
    }

    function reselectCaptureScreen() {
        startAmbient(true)
    }

    function stopAmbient() {
        callDBus("StopAmbient", "", function(stdout, stderr, exitCode) {
            if (exitCode !== 0 || stderr.indexOf("Error") >= 0 || dbusReturnedFalse(stdout)) {
                refreshState()
                return
            }
            currentMode = "direct"
        })
    }

    function scanDevices() {
        isScanning = true
        scanError = ""
        discoveredDevices.clear()

        callDBus("Scan", "", function(stdout, stderr, exitCode) {
            isScanning = false

            if (exitCode !== 0 || stderr.indexOf("Error") >= 0) {
                scanError = stderr || "Scan failed"
                return
            }

            var devices = parseScanResult(stdout)
            for (var i = 0; i < devices.length; i++) {
                discoveredDevices.append(devices[i])
            }

            if (devices.length === 0) {
                scanError = "No devices found"
            }
        })
    }

    function connectDevice(address, autoConnect) {
        if (!isValidDeviceAddress(address)) {
            scanError = "Invalid device address"
            return
        }

        isConnecting = true

        callDBus("Connect", '"' + address + '"', function(stdout, stderr, exitCode) {
            isConnecting = false

            if (exitCode !== 0 || stderr.indexOf("Error") >= 0 || dbusReturnedFalse(stdout)) {
                scanError = "Connection failed: " + (stderr || "unknown error")
                return
            }

            connectedDevice = address
            isConnected = true

            if (autoConnect) {
                callDBus("SetAutoConnectDevice", '"' + address + '"', function(saveStdout, saveStderr, saveExitCode) {
                    if (saveExitCode !== 0 || saveStderr.indexOf("Error") >= 0 || dbusReturnedFalse(saveStdout)) {
                        scanError = "Connected, but saving auto-connect failed: " + (saveStderr || "unknown error")
                    }
                })
            }
        })
    }

    function disconnectDevice() {
        callDBus("Disconnect", "")
        connectedDevice = ""
        isConnected = false
        isPowered = false
        currentMode = "off"
    }

    // Parse gdbus GetState output: ({'key': <value>, ...},)
    // GLib Variant format uses <> for typed values
    function parseStateResult(stdout) {
        var state = {}
        // Match 'key': <value> pairs
        var re = /'([^']+)':\s*<([^>]*)>/g
        var m
        while ((m = re.exec(stdout)) !== null) {
            var key = m[1]
            var val = m[2]

            // Strip quotes from string values
            if (val.charAt(0) === "'" && val.charAt(val.length - 1) === "'") {
                state[key] = val.substring(1, val.length - 1)
            } else if (val === "true") {
                state[key] = true
            } else if (val === "false") {
                state[key] = false
            } else {
                // gdbus prints typed numeric variants like "uint32 30" or
                // "double 0.3". Strip the leading type token before parsing,
                // otherwise the value stays a string and colors/brightness
                // never update from GetState.
                var typed = val.match(/^(?:byte|int16|uint16|int32|uint32|int64|uint64|handle|double)\s+(.+)$/)
                var raw = typed ? typed[1] : val
                var num = Number(raw)
                state[key] = isNaN(num) ? raw : num
            }
        }
        return state
    }

    function refreshState() {
        callDBus("GetState", "", function(stdout, stderr, exitCode) {
            if (exitCode !== 0 || stdout.length === 0) {
                // Daemon not reachable or error — mark as disconnected
                if (isConnected) {
                    isConnected = false
                    isPowered = false
                    currentMode = "off"
                    connectedDevice = ""
                }
                return
            }

            var state = parseStateResult(stdout)

            if (state.hasOwnProperty("connected_device")) {
                connectedDevice = state["connected_device"]
                isConnected = connectedDevice.length > 0
            }
            if (state.hasOwnProperty("is_powered")) {
                isPowered = state["is_powered"]
            }
            if (state.hasOwnProperty("mode")) {
                currentMode = state["mode"]
            }
            if (state.hasOwnProperty("color_r")) {
                colorR = state["color_r"]
            }
            if (state.hasOwnProperty("color_g")) {
                colorG = state["color_g"]
            }
            if (state.hasOwnProperty("color_b")) {
                colorB = state["color_b"]
            }
            if (state.hasOwnProperty("brightness")) {
                brightness = state["brightness"]
            }

            if (state.hasOwnProperty("capture_screen")) {
                captureScreen = state["capture_screen"]
            }
            if (state.hasOwnProperty("last_error")) {
                lastError = state["last_error"]
            }
        })
    }

    // Poll daemon state periodically to detect disconnections and, while
    // ambient mode is active, to reflect the live capture color. Ambient
    // colors update every frame server-side, so poll faster in that mode.
    Timer {
        id: statePoller
        interval: root.currentMode === "ambient" ? 500 : 10000
        running: true
        repeat: true
        onTriggered: refreshState()
    }

    // Refresh state on load
    Component.onCompleted: {
        refreshState()
    }
}
