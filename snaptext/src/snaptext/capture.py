"""Screen capture backend: prefers direct area tools (gnome-screenshot) with XDG Portal fallback."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
import uuid
from collections.abc import Callable
from pathlib import Path
from urllib.parse import unquote, urlparse

from gi.repository import Gio, GLib

PORTAL_BUS_NAME = "org.freedesktop.portal.Desktop"
PORTAL_OBJECT_PATH = "/org/freedesktop/portal/desktop"
PORTAL_SCREENSHOT_IFACE = "org.freedesktop.portal.Screenshot"
PORTAL_REQUEST_IFACE = "org.freedesktop.portal.Request"


class ScreenshotPortal:
    """Captures screen area/window/fullscreen directly via gnome-screenshot when available,
    falling back to org.freedesktop.portal.Screenshot (Wayland & sandboxed desktops).
    """

    def __init__(self) -> None:
        self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self._active_subscriptions: set[int] = set()

    def capture(
        self,
        *,
        on_success: Callable[[str], None],
        on_cancel: Callable[[], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        interactive: bool = True,
        mode: str = "area",
        parent_window: str = "",
    ) -> None:
        gnome_shot = shutil.which("gnome-screenshot")
        if gnome_shot and mode in ("area", "window", "fullscreen"):
            self._capture_with_gnome_screenshot(
                gnome_shot,
                mode=mode,
                on_success=on_success,
                on_cancel=on_cancel,
                on_error=on_error,
            )
            return

        portal_interactive = (mode != "fullscreen") if mode != "portal" else True
        self._capture_via_portal(
            on_success=on_success,
            on_cancel=on_cancel,
            on_error=on_error,
            interactive=(portal_interactive and interactive),
            parent_window=parent_window,
        )

    def _capture_with_gnome_screenshot(
        self,
        binary: str,
        *,
        mode: str,
        on_success: Callable[[str], None],
        on_cancel: Callable[[], None] | None,
        on_error: Callable[[str], None] | None,
    ) -> None:
        fd, tmp_path = tempfile.mkstemp(prefix="snaptext_shot_", suffix=".png")
        os.close(fd)
        Path(tmp_path).unlink(missing_ok=True)

        cmd = [binary, "-f", tmp_path]
        if mode == "area":
            cmd.append("-a")
        elif mode == "window":
            cmd.append("-w")

        def _worker() -> None:
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
                out = Path(tmp_path)
                if proc.returncode == 0 and out.is_file() and out.stat().st_size > 0:
                    GLib.idle_add(lambda: (on_success(tmp_path), False)[1])
                elif not out.is_file() or out.stat().st_size == 0:
                    out.unlink(missing_ok=True)
                    if on_cancel:
                        GLib.idle_add(lambda: (on_cancel(), False)[1])
                else:
                    out.unlink(missing_ok=True)
                    msg = (proc.stderr or "No se pudo capturar la pantalla.").strip()
                    if on_error:
                        GLib.idle_add(lambda m=msg: (on_error(m), False)[1])
            except Exception as exc:
                Path(tmp_path).unlink(missing_ok=True)
                if on_error:
                    GLib.idle_add(lambda e=exc: (on_error(f"Error al capturar: {e}"), False)[1])

        threading.Thread(target=_worker, daemon=True).start()

    def _capture_via_portal(
        self,
        *,
        on_success: Callable[[str], None],
        on_cancel: Callable[[], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        interactive: bool = True,
        parent_window: str = "",
    ) -> None:
        unique_name = self._bus.get_unique_name()
        if not unique_name:
            if on_error:
                on_error("No se pudo obtener la conexión D-Bus de la sesión.")
            return

        sender_clean = unique_name.lstrip(":").replace(".", "_")
        token = f"snaptext_{uuid.uuid4().hex[:16]}"
        expected_path = f"/org/freedesktop/portal/desktop/request/{sender_clean}/{token}"

        finished = {"done": False}
        sub_holder: dict[str, int] = {"id": 0}

        def _cleanup() -> None:
            sub_id = sub_holder["id"]
            if sub_id:
                try:
                    self._bus.signal_unsubscribe(sub_id)
                except Exception:
                    pass
                self._active_subscriptions.discard(sub_id)
                sub_holder["id"] = 0

        def _on_response(
            _connection: Gio.DBusConnection,
            _sender: str,
            _object_path: str,
            _interface_name: str,
            _signal_name: str,
            parameters: GLib.Variant,
        ) -> None:
            if finished["done"]:
                return
            finished["done"] = True
            _cleanup()

            response_code, results = parameters.unpack()
            if response_code == 0:
                uri = results.get("uri", "")
                if uri:
                    parsed = urlparse(uri)
                    local_path = unquote(parsed.path) if parsed.scheme == "file" else uri
                    on_success(local_path)
                    return
                if on_error:
                    on_error("El portal de capturas no devolvió la ruta de la imagen.")
            elif response_code == 1:
                if on_cancel:
                    on_cancel()
            else:
                if on_error:
                    on_error("La captura fue cancelada o falló en el portal de escritorio.")

        sub_id = self._bus.signal_subscribe(
            PORTAL_BUS_NAME,
            PORTAL_REQUEST_IFACE,
            "Response",
            expected_path,
            None,
            Gio.DBusSignalFlags.NO_MATCH_RULE,
            _on_response,
        )
        sub_holder["id"] = sub_id
        self._active_subscriptions.add(sub_id)

        options = {
            "handle_token": GLib.Variant("s", token),
            "interactive": GLib.Variant("b", interactive),
        }
        params = GLib.Variant("(sa{sv})", (parent_window, options))

        def _on_call_done(source: Gio.DBusConnection, res: Gio.AsyncResult) -> None:
            try:
                source.call_finish(res)
            except GLib.Error as exc:
                if not finished["done"]:
                    finished["done"] = True
                    _cleanup()
                    if on_error:
                        on_error(f"Error al abrir la captura de pantalla: {exc.message}")

        self._bus.call(
            PORTAL_BUS_NAME,
            PORTAL_OBJECT_PATH,
            PORTAL_SCREENSHOT_IFACE,
            "Screenshot",
            params,
            GLib.VariantType("(o)"),
            Gio.DBusCallFlags.NONE,
            -1,
            None,
            _on_call_done,
        )
