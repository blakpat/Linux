"""Desktop notifications and clipboard helpers for MeetNote."""

from __future__ import annotations

import logging

import gi

gi.require_version("Gdk", "4.0")
from gi.repository import Gdk

log = logging.getLogger(__name__)

_notify_initialized = False


def send_notification(title: str, body: str = "", *, icon: str = "io.github.meetnote.App") -> None:
    """Send a best-effort desktop notification via libnotify."""
    global _notify_initialized
    try:
        gi.require_version("Notify", "0.7")
        from gi.repository import Notify

        if not _notify_initialized:
            Notify.init("MeetNote")
            _notify_initialized = True
        note = Notify.Notification.new(title, body, icon)
        note.set_timeout(4500)
        note.show()
    except Exception as exc:  # pragma: no cover - desktop notification optional
        log.debug("Notification failed: %s", exc)


def copy_to_clipboard(text: str) -> bool:
    """Copy plain text to the default GTK4 clipboard."""
    try:
        display = Gdk.Display.get_default()
        if display is None:
            return False
        clipboard = display.get_clipboard()
        clipboard.set(text)
        return True
    except Exception as exc:  # pragma: no cover - display optional in headless tests
        log.debug("Clipboard copy failed: %s", exc)
        return False

