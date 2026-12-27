"""Wayland-native screen capture via org.freedesktop.portal.Screenshot."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from urllib.parse import unquote, urlparse

from gi.repository import Gio, GLib

PORTAL_BUS_NAME = "org.freedesktop.portal.Desktop"
PORTAL_OBJECT_PATH = "/org/freedesktop/portal/desktop"
PORTAL_SCREENSHOT_IFACE = "org.freedesktop.portal.Screenshot"
PORTAL_REQUEST_IFACE = "org.freedesktop.portal.Request"


class ScreenshotPortal:
    """Invokes the XDG Desktop Screenshot Portal without signal race conditions."""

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
