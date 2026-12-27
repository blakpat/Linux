"""Clipboard and desktop notification helpers for GTK4/Wayland."""

from __future__ import annotations

import atexit
import json
import os
import shutil
import subprocess
import sys
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("Notify", "0.7")
from gi.repository import Adw, Gdk, Gio, GLib, Notify

# Tiny headless XWayland clipboard holder used when running on Wayland without
# wl-copy. GNOME Mutter ignores programmatic wl_data_device.set_selection calls
# that lack a fresh user input serial (e.g., right after screenshot portal OCR),
# whereas XWayland accepts them and Mutter bridges the selection to Wayland.
_X11_HOLDER_SCRIPT = r"""
import json, sys, threading
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk

app = Gtk.Application(application_id="io.github.snaptext.ClipHelper")
state = {"cb": None}

def apply_text(text):
    cb = state["cb"]
    if cb is None:
        return False
    provider = Gdk.ContentProvider.new_for_bytes(
        "text/plain;charset=utf-8",
        GLib.Bytes.new(text.encode("utf-8")),
    )
    cb.set_content(provider)
    return False

def reader():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        if msg.get("cmd") == "quit":
            GLib.idle_add(lambda: (app.release(), app.quit(), False)[1])
            return
        if "text" in msg:
            GLib.idle_add(apply_text, str(msg["text"]))
    GLib.idle_add(lambda: (app.release(), app.quit(), False)[1])

def on_activate(a):
    disp = Gdk.Display.get_default()
    if disp is None:
        a.quit()
        return
    state["cb"] = disp.get_clipboard()
    a.hold()
    threading.Thread(target=reader, daemon=True).start()
    print("READY", flush=True)

app.connect("activate", on_activate)
app.run([])
"""

_helper_lock = threading.Lock()
_helper_proc: subprocess.Popen[str] | None = None


def _is_wayland_display() -> bool:
    display = Gdk.Display.get_default()
    if display is not None:
        return "wayland" in type(display).__name__.lower()
    return os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"


def _copy_via_wl_copy(text: str) -> bool:
    wl_copy = shutil.which("wl-copy")
    if not wl_copy:
        return False
    try:
        subprocess.run(
            [wl_copy, "--type", "text/plain;charset=utf-8"],
            input=text.encode("utf-8"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=2,
            check=True,
        )
        return True
    except Exception:
        return False


def _ensure_x11_helper() -> subprocess.Popen[str] | None:
    global _helper_proc
    if _helper_proc is not None and _helper_proc.poll() is None and _helper_proc.stdin is not None:
        return _helper_proc

    if not os.environ.get("DISPLAY"):
        return None

    env = os.environ.copy()
    env["GDK_BACKEND"] = "x11"
    try:
        proc = subprocess.Popen(
            [sys.executable, "-c", _X11_HOLDER_SCRIPT],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            env=env,
        )
        # Wait briefly for READY so the helper claims the clipboard right away.
        ready = proc.stdout.readline().strip() if proc.stdout is not None else ""
        if ready == "READY" and proc.poll() is None:
            _helper_proc = proc
            return proc
        proc.terminate()
    except Exception:
        pass
    return None


def _copy_via_x11_helper(text: str) -> bool:
    with _helper_lock:
        proc = _ensure_x11_helper()
        if proc is None or proc.stdin is None:
            return False
        try:
            proc.stdin.write(json.dumps({"text": text}, ensure_ascii=False) + "\n")
            proc.stdin.flush()
            return True
        except Exception:
            shutdown_clipboard_helper()
            return False


def shutdown_clipboard_helper() -> None:
    """Terminate the persistent XWayland clipboard helper if running."""
    global _helper_proc
    proc = _helper_proc
    _helper_proc = None
    if proc is None or proc.poll() is not None:
        return
    try:
        if proc.stdin is not None:
            proc.stdin.write(json.dumps({"cmd": "quit"}) + "\n")
            proc.stdin.flush()
            proc.stdin.close()
    except Exception:
        pass
    try:
        proc.terminate()
        proc.wait(timeout=1.5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


atexit.register(shutdown_clipboard_helper)


def copy_to_clipboard(text: str) -> bool:
    """Copy plain text reliably on both Wayland (GNOME Mutter) and X11.

    When running on Wayland, programmatic copies (e.g., right after screenshot
    portal OCR) cannot claim the selection via GTK4 alone because Mutter drops
    set_selection calls without a recent input serial. We prefer ``wl-copy`` if
    installed and otherwise delegate to a lightweight headless XWayland helper
    whose selection Mutter bridges seamlessly to all Wayland & X11 apps.
    """
    if not text:
        return False

    if _is_wayland_display():
        if _copy_via_wl_copy(text):
            return True
        if _copy_via_x11_helper(text):
            return True

    display = Gdk.Display.get_default()
    if display is None:
        return False
    try:
        cb = display.get_clipboard()
        provider = Gdk.ContentProvider.new_for_bytes(
            "text/plain;charset=utf-8",
            GLib.Bytes.new(text.encode("utf-8")),
        )
        return bool(cb.set_content(provider))
    except Exception:
        try:
            display.get_clipboard().set(text)
            return True
        except Exception:
            return False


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
