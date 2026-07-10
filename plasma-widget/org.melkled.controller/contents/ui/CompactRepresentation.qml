/*
 * CompactRepresentation — Panel icon for the MELK LED Controller widget.
 *
 * Shows a lightbulb icon tinted with the current LED color,
 * with a small indicator dot showing on/off state.
 */
import QtQuick
import QtQuick.Layouts
import org.kde.plasma.core as PlasmaCore
import org.kde.kirigami as Kirigami

MouseArea {
    id: compactRoot

    readonly property bool isPowered: root.isPowered
    readonly property color ledColor: Qt.rgba(
        root.colorR / 255.0,
        root.colorG / 255.0,
        root.colorB / 255.0,
        1.0
    )

    hoverEnabled: true
    onClicked: root.expanded = !root.expanded

    // Icon
    Kirigami.Icon {
        id: icon
        anchors.fill: parent
        source: "preferences-desktop-color"
        active: compactRoot.containsMouse

        // Tint the icon with the current color when powered on
        color: isPowered ? ledColor : Kirigami.Theme.textColor
        opacity: isPowered ? 1.0 : 0.6
    }

    // Status indicator dot
    Rectangle {
        id: statusDot
        width: Kirigami.Units.smallSpacing * 2
        height: width
        radius: width / 2
        anchors {
            right: parent.right
            bottom: parent.bottom
            margins: Kirigami.Units.smallSpacing / 2
        }

        color: {
            if (!root.isConnected) return "#888888"
            if (!isPowered) return "#cc4444"
            if (root.currentMode === "ambient") return "#aa44ff"
            return "#44cc44"
        }

        // Subtle pulse animation for ambient mode
        SequentialAnimation on opacity {
            running: root.currentMode === "ambient"
            loops: Animation.Infinite
            NumberAnimation { to: 0.4; duration: 1000; easing.type: Easing.InOutSine }
            NumberAnimation { to: 1.0; duration: 1000; easing.type: Easing.InOutSine }
        }
    }
}
