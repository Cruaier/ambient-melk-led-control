"""
xdg-desktop-portal ScreenCast negotiation for whole-monitor capture.

The `pipewire-capture` library only exposes a hardcoded single-*window*
picker. Ambient lighting wants entire *monitors* (and ideally all of them at
once), so we drive the portal's ScreenCast interface directly here and hand
the resulting PipeWire node(s) to `pipewire_capture.CaptureStream` for the
actual frame grabbing.

A restore token is persisted so the permission dialog only appears once.
"""

import json
import logging
import os
import secrets
import subprocess
import time

from gi.repository import Gio, GLib

logger = logging.getLogger(__name__)

_PORTAL_BUS = "org.freedesktop.portal.Desktop"
_PORTAL_PATH = "/org/freedesktop/portal/desktop"
_SCREENCAST_IFACE = "org.freedesktop.portal.ScreenCast"
_REQUEST_IFACE = "org.freedesktop.portal.Request"
_SESSION_IFACE = "org.freedesktop.portal.Session"

# SourceType bitmask (portal spec)
_SOURCE_MONITOR = 1
# CursorMode
_CURSOR_HIDDEN = 1
# PersistMode: 2 == persistent (survives restarts, yields a restore token)
_PERSIST_PERSISTENT = 2

# Where the restore token is cached so we only prompt once.
_TOKEN_PATH = os.path.join(
    os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share")),
    "melk-led",
    "screencast.token",
)

# The portal picker is interactive; give the user time to click.
_RESPONSE_TIMEOUT_S = 120


class PortalError(Exception):
    """Raised when the ScreenCast portal negotiation fails."""


def _load_restore_token() -> str | None:
    try:
        with open(_TOKEN_PATH, encoding="utf-8") as fh:
            token = fh.read().strip()
            return token or None
    except OSError:
        return None


def _save_restore_token(token: str | None) -> None:
    if not token:
        return
    try:
        os.makedirs(os.path.dirname(_TOKEN_PATH), mode=0o700, exist_ok=True)
        fd = os.open(_TOKEN_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(token)
        os.chmod(_TOKEN_PATH, 0o600)
    except OSError as exc:
        logger.warning("Could not persist screencast restore token: %s", exc)


class ScreenCastSession:
    """A live portal ScreenCast session covering one or more monitors.

    Holds the PipeWire streams (fd, node_id, width, height) and keeps the
    portal session alive until :meth:`close` is called.
    """

    def __init__(self, conn, session_handle, streams, description: str):
        self._conn = conn
        self._session_handle = session_handle
        self.streams = streams  # list[(fd, node_id, width, height)]
        self.description = description

    def close(self) -> None:
        """Close the portal session, tearing down the PipeWire streams."""
        if self._session_handle is None:
            return
        try:
            self._conn.call_sync(
                _PORTAL_BUS,
                self._session_handle,
                _SESSION_IFACE,
                "Close",
                None,
                None,
                Gio.DBusCallFlags.NONE,
                -1,
                None,
            )
        except GLib.Error as exc:
            logger.debug("Session close failed (already gone?): %s", exc)
        self._session_handle = None


class _Portal:
    """One-shot driver for the CreateSession -> SelectSources -> Start flow."""

    def __init__(self, conn, ctx):
        self._conn = conn
        self._ctx = ctx
        self._unique = conn.get_unique_name()[1:].replace(".", "_")

    def _request_path(self, token: str) -> str:
        return f"/org/freedesktop/portal/desktop/request/{self._unique}/{token}"

    def _call_request(
        self, method: str, param_types: str, params: tuple, options: dict
    ):
        """Invoke a request-based portal method and wait for its Response signal.

        Returns the a{sv} results dict from the Response signal.
        """
        token = "melk" + secrets.token_hex(8)
        options = dict(options)
        options["handle_token"] = GLib.Variant("s", token)
        req_path = self._request_path(token)

        state: dict = {}

        def on_response(_conn, _sender, _path, _iface, _signal, response):
            code, results = response.unpack()
            state["code"] = code
            state["results"] = results

        sub_id = self._conn.signal_subscribe(
            _PORTAL_BUS,
            _REQUEST_IFACE,
            "Response",
            req_path,
            None,
            Gio.DBusSignalFlags.NONE,
            on_response,
        )
        try:
            full_params = GLib.Variant(param_types, (*params, options))
            self._conn.call_sync(
                _PORTAL_BUS,
                _PORTAL_PATH,
                _SCREENCAST_IFACE,
                method,
                full_params,
                GLib.VariantType.new("(o)"),
                Gio.DBusCallFlags.NONE,
                -1,
                None,
            )
            deadline = time.monotonic() + _RESPONSE_TIMEOUT_S
            while "code" not in state:
                if time.monotonic() > deadline:
                    raise PortalError(f"{method} timed out waiting for portal response")
                self._ctx.iteration(True)
        finally:
            self._conn.signal_unsubscribe(sub_id)

        code = state["code"]
        if code == 1:
            raise PortalError("Screen capture cancelled by user")
        if code != 0:
            raise PortalError(f"{method} failed (portal response code {code})")
        return state["results"]

    def open_pipewire_fd(self, session_handle: str) -> int:
        """Open a fresh PipeWire remote fd for the session."""
        reply, fd_list = self._conn.call_with_unix_fd_list_sync(
            _PORTAL_BUS,
            _PORTAL_PATH,
            _SCREENCAST_IFACE,
            "OpenPipeWireRemote",
            GLib.Variant("(oa{sv})", (session_handle, {})),
            GLib.VariantType.new("(h)"),
            Gio.DBusCallFlags.NONE,
            -1,
            None,
            None,
        )
        index = reply.unpack()[0]
        return fd_list.get(index)


def _kscreen_outputs() -> list[dict]:
    try:
        result = subprocess.run(
            ["kscreen-doctor", "-j"],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
        return json.loads(result.stdout).get("outputs", [])
    except (FileNotFoundError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        logger.debug("Could not read KDE monitor names: %s", exc)
        return []


def _monitor_name(props: dict, outputs: list[dict]) -> str:
    source_id = str(props.get("id", "")).strip()
    for output in outputs:
        if output.get("enabled") and output.get("name") == source_id:
            return source_id

    position = props.get("position")
    if position:
        for output in outputs:
            pos = output.get("pos", {})
            if output.get("enabled") and tuple(position) == (
                pos.get("x"),
                pos.get("y"),
            ):
                return str(output["name"])

    width, height = props.get("size", (0, 0))
    matches = []
    for output in outputs:
        size = output.get("size", {})
        scale = output.get("scale") or 1
        logical_size = (
            round(size.get("width", 0) / scale),
            round(size.get("height", 0) / scale),
        )
        if output.get("enabled") and all(
            abs(actual - expected) <= 1
            for actual, expected in zip((width, height), logical_size)
        ):
            matches.append(str(output["name"]))
    return matches[0] if len(matches) == 1 else "Unknown monitor"


def _describe_streams(raw_streams, outputs: list[dict] | None = None) -> str:
    outputs = _kscreen_outputs() if outputs is None else outputs
    return ", ".join(_monitor_name(props, outputs) for _node_id, props in raw_streams)


def open_monitors(
    all_monitors: bool = True, force_prompt: bool = False
) -> ScreenCastSession:
    """Negotiate a ScreenCast session capturing whole monitors.

    Args:
        all_monitors: Allow selecting multiple monitors at once.
        force_prompt: Ignore the restore token and show the source picker.

    Returns:
        A :class:`ScreenCastSession` with one or more PipeWire streams.

    Raises:
        PortalError: if the portal is unavailable, times out, or is cancelled.
    """
    # Run on a private main context so we can iterate it from a worker thread
    # without disturbing the daemon's main GLib loop.
    ctx = GLib.MainContext.new()
    ctx.push_thread_default()
    try:
        try:
            conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error as exc:
            raise PortalError(f"No session bus: {exc}") from exc

        portal = _Portal(conn, ctx)

        # 1. CreateSession
        create = portal._call_request(
            "CreateSession",
            "(a{sv})",
            (),
            {"session_handle_token": GLib.Variant("s", "melk" + secrets.token_hex(8))},
        )
        session_handle = create["session_handle"]

        # 2. SelectSources (monitors, optionally multiple, reuse restore token)
        options = {
            "types": GLib.Variant("u", _SOURCE_MONITOR),
            "multiple": GLib.Variant("b", bool(all_monitors)),
            "cursor_mode": GLib.Variant("u", _CURSOR_HIDDEN),
            "persist_mode": GLib.Variant("u", _PERSIST_PERSISTENT),
        }
        restore_token = None if force_prompt else _load_restore_token()
        if restore_token:
            options["restore_token"] = GLib.Variant("s", restore_token)
        portal._call_request("SelectSources", "(oa{sv})", (session_handle,), options)

        # 3. Start -> shows the picker (unless a valid restore token skips it)
        start = portal._call_request("Start", "(osa{sv})", (session_handle, ""), {})
        _save_restore_token(start.get("restore_token"))

        raw_streams = start.get("streams") or []
        if not raw_streams:
            raise PortalError("Portal returned no monitor streams")

        # 4. One PipeWire fd per node so each CaptureStream owns its own fd.
        streams = []
        for node_id, props in raw_streams:
            width, height = props.get("size", (0, 0))
            fd = portal.open_pipewire_fd(session_handle)
            streams.append((fd, int(node_id), int(width), int(height)))

        logger.info("ScreenCast portal opened %d monitor stream(s)", len(streams))
        return ScreenCastSession(
            conn, session_handle, streams, _describe_streams(raw_streams)
        )
    finally:
        ctx.pop_thread_default()
