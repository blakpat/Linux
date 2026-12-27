"""Clipboard and desktop notification helpers for GTK4/Wayland."""

from __future__ import annotations

import gi

gi.require_version("Notify", "0.7")
from gi.repository import Adw, Gdk, Gio, GLib, Notify


def copy_to_clipboard(text: str) -> bool:
    """Copy plain text to the default Wayland/X11 clipboard."""
    display = Gdk.Display.get_default()
    if display is None:
        return False
    clipboard = display.get_clipboard()
    clipboard.set(text)
    return True


def read_clipboard_image(callback) -> None:
    """Read an image texture from the clipboard asynchronously.

    Calls callback(texture_or_none).
    """
    display = Gdk.Display.get_default()
    if display is None:
        callback(None)
        return
    clipboard = display.get_clipboard()

    def _on_done(cb: Gdk.Clipboard, res: Gio.AsyncResult) -> None:
        try:
            texture = cb.read_texture_finish(res)
            callback(texture)
        except GLib.Error:
            callback(None)

    clipboard.read_texture_async(None, _on_done)


def send_notification(
    app: Adw.Application,
    title: str,
    body: str,
    *,
    capture_id: int | None = None,
) -> None:
    """Send a desktop notification via Gio.Notification with Notify fallback."""
    snippet = body.strip().replace("\n", " ")
    if len(snippet) > 140:
        snippet = snippet[:137] + "..."

    try:
        notif = Gio.Notification.new(title)
        notif.set_body(snippet)
        notif.set_icon(Gio.ThemedIcon.new("io.github.snaptext.App"))
        if capture_id is not None:
            notif.set_default_action_and_target(
                "app.open-capture",
                GLib.Variant("i", int(capture_id)),
            )
        else:
            notif.set_default_action("app.show-window")
        app.send_notification("snaptext-capture", notif)
        return
    except Exception:
        pass

    try:
        if not Notify.is_initted():
            Notify.init("SnapText")
        n = Notify.Notification.new(title, snippet, "io.github.snaptext.App")
        n.show()
    except Exception:
        pass
