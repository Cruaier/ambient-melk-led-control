"""
CLI tool for the MELK LED Controller.

Communicates with the running daemon exclusively via D-Bus.
Does NOT interact with BLE directly.

Usage:
    melk-led scan
    melk-led connect [--auto-connect] <address>
    melk-led disconnect
    melk-led on
    melk-led off
    melk-led color <r> <g> <b>
    melk-led color "#ff5500"
    melk-led brightness <0-100>
    melk-led ambient
    melk-led ambient --stop
    melk-led status
"""

import sys

import click
from dasbus.connection import SessionMessageBus
from dasbus.error import DBusError

# D-Bus connection details
DBUS_BUS_NAME = "org.melkled.Controller"
DBUS_OBJECT_PATH = "/org/melkled/Controller"


def _get_proxy():
    """Get a D-Bus proxy to the MELK LED Controller daemon.

    Returns:
        D-Bus proxy object.

    Raises:
        click.ClickException: If the daemon is not running.
    """
    try:
        bus = SessionMessageBus()
        proxy = bus.get_proxy(DBUS_BUS_NAME, DBUS_OBJECT_PATH)
        return proxy
    except DBusError as exc:
        raise click.ClickException(
            f"Cannot connect to daemon. Is melk-led-daemon running?\n"
            f"  Start it with: systemctl --user start melk-led-daemon\n"
            f"  Error: {exc}"
        ) from exc


def _unwrap_variant(value):
    """Return the plain Python value from a D-Bus/GLib Variant."""
    return value.unpack() if hasattr(value, "unpack") else value


def _parse_hex_color(hex_str: str) -> tuple[int, int, int]:
    """Parse a hex color string like '#ff5500' or 'ff5500'.

    Returns:
        Tuple of (R, G, B) values.

    Raises:
        click.BadParameter: If the hex string is invalid.
    """
    hex_str = hex_str.lstrip("#")
    if len(hex_str) != 6:
        raise click.BadParameter(f"Invalid hex color: #{hex_str}")
    try:
        r = int(hex_str[0:2], 16)
        g = int(hex_str[2:4], 16)
        b = int(hex_str[4:6], 16)
        return r, g, b
    except ValueError as exc:
        raise click.BadParameter(f"Invalid hex color: #{hex_str}") from exc


@click.group()
@click.version_option(package_name="melk-led-control")
def cli():
    """MELK LED Controller — Control MELK-OA Bluetooth LED strips."""
    pass


@cli.command()
def scan():
    """Scan for nearby MELK-OA / ELK-BLEDOM devices."""
    proxy = _get_proxy()
    click.echo("Scanning for devices...")

    try:
        devices = proxy.Scan()
    except DBusError as exc:
        raise click.ClickException(f"Scan failed: {exc}") from exc

    if not devices:
        click.echo("No devices found.")
        return

    click.echo(f"\nFound {len(devices)} device(s):")
    for device in devices:
        click.echo(f"  • {device}")


@cli.command()
@click.argument("address")
@click.option(
    "--auto-connect",
    "auto_connect",
    is_flag=True,
    help="Save this device and connect to it automatically on daemon start.",
)
def connect(address: str, auto_connect: bool):
    """Connect to a MELK-OA device by BLE address."""
    proxy = _get_proxy()
    click.echo(f"Connecting to {address}...")

    try:
        result = proxy.Connect(address)
    except DBusError as exc:
        raise click.ClickException(f"Connection failed: {exc}") from exc

    if result:
        click.echo(click.style("✓ Connected", fg="green"))
        if auto_connect:
            try:
                saved = proxy.SetAutoConnectDevice(address)
            except DBusError as exc:
                raise click.ClickException(
                    f"Saving auto-connect device failed: {exc}"
                ) from exc
            if saved:
                click.echo("Auto-connect enabled for this device.")
            else:
                raise click.ClickException("Saving auto-connect device failed")
    else:
        click.echo(click.style("✗ Connection failed", fg="red"))
        try:
            last_error = _unwrap_variant(proxy.GetState().get("last_error", ""))
        except DBusError:
            last_error = ""
        if last_error:
            click.echo(f"  Reason: {last_error}")
        click.echo(
            "  Check daemon logs: journalctl --user -u melk-led-daemon -n 50 --no-pager"
        )
        sys.exit(1)


@cli.command()
def disconnect():
    """Disconnect from the current device."""
    proxy = _get_proxy()

    try:
        proxy.Disconnect()
    except DBusError as exc:
        raise click.ClickException(f"Disconnect failed: {exc}") from exc

    click.echo("Disconnected.")


@cli.command()
def on():
    """Turn the LEDs on."""
    proxy = _get_proxy()

    try:
        result = proxy.PowerOn()
    except DBusError as exc:
        raise click.ClickException(f"Power on failed: {exc}") from exc

    if result:
        click.echo(click.style("💡 LEDs on", fg="yellow"))
    else:
        click.echo(click.style("✗ Failed", fg="red"))
        sys.exit(1)


@cli.command()
def off():
    """Turn the LEDs off."""
    proxy = _get_proxy()

    try:
        result = proxy.PowerOff()
    except DBusError as exc:
        raise click.ClickException(f"Power off failed: {exc}") from exc

    if result:
        click.echo("LEDs off")
    else:
        click.echo(click.style("✗ Failed", fg="red"))
        sys.exit(1)


@cli.command()
@click.argument("values", nargs=-1, required=True)
def color(values: tuple[str, ...]):
    """Set LED color. Accepts RGB values or hex string.

    Examples:

        melk-led color 255 0 128

        melk-led color "#ff0080"
    """
    if len(values) == 1:
        # Hex color
        r, g, b = _parse_hex_color(values[0])
    elif len(values) == 3:
        # RGB values
        try:
            r, g, b = int(values[0]), int(values[1]), int(values[2])
        except ValueError as exc:
            raise click.BadParameter("RGB values must be integers 0-255") from exc
    else:
        raise click.UsageError("Provide either 3 RGB values or 1 hex color string")

    proxy = _get_proxy()

    try:
        result = proxy.SetColor(r, g, b)
    except DBusError as exc:
        raise click.ClickException(f"Set color failed: {exc}") from exc

    if result:
        # Show a colored block
        click.echo(click.style(f"● Color set to RGB({r}, {g}, {b})", fg="cyan"))
    else:
        click.echo(click.style("✗ Failed", fg="red"))
        sys.exit(1)


@cli.command()
@click.argument("level", type=click.IntRange(0, 100))
def brightness(level: int):
    """Set brightness level (0-100)."""
    proxy = _get_proxy()

    try:
        result = proxy.SetBrightness(level)
    except DBusError as exc:
        raise click.ClickException(f"Set brightness failed: {exc}") from exc

    if result:
        bar = "█" * (level // 5) + "░" * (20 - level // 5)
        click.echo(f"Brightness: {bar} {level}%")
    else:
        click.echo(click.style("✗ Failed", fg="red"))
        sys.exit(1)


@cli.command()
@click.option(
    "--stop", "stop_ambient", is_flag=True, default=False, help="Stop ambient mode"
)
def ambient(stop_ambient: bool):
    """Start or stop ambient lighting mode.

    Captures your monitor(s) and sets LED color to match. The first run
    shows a system dialog to grant screen-capture access.
    """
    proxy = _get_proxy()

    if stop_ambient:
        try:
            proxy.StopAmbient()
        except DBusError as exc:
            raise click.ClickException(f"Stop ambient failed: {exc}") from exc
        click.echo("Ambient mode stopped.")
        return

    try:
        result = proxy.StartAmbient()
    except DBusError as exc:
        raise click.ClickException(f"Start ambient failed: {exc}") from exc

    if result:
        click.echo(click.style("🌈 Ambient mode active", fg="magenta"))
        click.echo("   Stop with: melk-led ambient --stop")
    else:
        try:
            last_error = _unwrap_variant(proxy.GetState().get("last_error", ""))
        except DBusError:
            last_error = ""
        click.echo(click.style("✗ Failed to start ambient mode", fg="red"))
        if last_error:
            click.echo(f"  Reason: {last_error}")
        sys.exit(1)


@cli.command()
def status():
    """Show current controller state."""
    proxy = _get_proxy()

    try:
        state = proxy.GetState()
    except DBusError as exc:
        raise click.ClickException(f"Get status failed: {exc}") from exc

    # Format the state nicely
    connected = _unwrap_variant(state.get("connected_device", ""))
    powered = _unwrap_variant(state.get("is_powered", False))
    mode = _unwrap_variant(state.get("mode", "off"))
    r = _unwrap_variant(state.get("color_r", 0))
    g = _unwrap_variant(state.get("color_g", 0))
    b = _unwrap_variant(state.get("color_b", 0))
    bright = _unwrap_variant(state.get("brightness", 0))

    click.echo("╭─ MELK LED Controller Status ───────────────╮")

    if connected:
        click.echo(f"│ Device:     {click.style(connected, fg='green')}")
    else:
        click.echo(f"│ Device:     {click.style('Not connected', fg='red')}")

    power_str = (
        click.style("ON", fg="yellow") if powered else click.style("OFF", fg="white")
    )
    click.echo(f"│ Power:      {power_str}")
    click.echo(f"│ Mode:       {mode}")
    click.echo(f"│ Color:      RGB({r}, {g}, {b})")

    bar = "█" * (bright // 5) + "░" * (20 - bright // 5)
    click.echo(f"│ Brightness: {bar} {bright}%")

    click.echo("╰────────────────────────────────────────────╯")


if __name__ == "__main__":
    cli()
