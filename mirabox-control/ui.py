#!/usr/bin/env python3
"""MiraBox Control — GTK4 + libadwaita frontend.

Thin UI layer over core.py (profile IO, rendering, device connection and the
physical-key event queue). All UI state transitions happen on the main thread;
background threads only touch the device and push events to a queue that the
main thread drains every 120 ms.
"""
from __future__ import annotations

import json
import logging
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

try:
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Gtk, Adw, Gdk, Gio, GLib, GObject
except (ImportError, ValueError) as exc:
    raise ImportError("requisitos faltantes: gir1.2-gtk-4.0, gir1.2-adw-1") from exc

try:
    import core
except Exception as exc:
    raise ImportError(f"No se pudo importar core.py: {exc}") from exc

ASSET_DIR = core.ASSET_DIR
KEYS = core.KEYS
FUNCTIONS = core.FUNCTIONS
CATALOG = core.CATALOG
PRESETS = core.PRESETS
PRESET_ICONS = core.PRESET_ICONS

DEVICE_LABEL = "MiraBox HSV293S"
DEVICE_SUBTITLE = "HSV293S · VID 5548 / PID 6670"
STATUS_FOOT = "MiraBox HSV293S · 15 teclas"
TEENA_URL = "https://space.mirabox.net/"
GUIDE_URL = "https://mirabox.net/blogs/tutorial/beginner-s-guide-introduction-to-the-streamdock-software-interface"
STATUS_GREEN = "#77c77b"
STATUS_GOLD = "#d0a956"
STATUS_RED = "#e01b24"
NO_VALUE_KINDS = {
    "none", "page_prev", "page_next", "brightness_up", "brightness_down",
    "media_play", "media_next", "media_prev", "volume_up", "volume_down",
    "mute", "mic_mute",
}

CSS_TEXT = """
* { font-family: 'Cantarell', 'Inter', 'Segoe UI', 'Helvetica Neue', sans-serif; }
window { background-color: #181a1d; color: #e4e6e8; font-size: 13px; }

.toolbar { background-color: #25282b; border-bottom: 1px solid #34383d; min-height: 56px; padding: 0 16px; }
.logo-dot { background-color: #54a9e8; border-radius: 50%; }
.toolbar-title { font-size: 17px; font-weight: 700; color: #f2f2f2; }
.device-chip { background-color: #272a2e; color: #9ba1a8; border-radius: 999px; padding: 5px 13px; font-size: 12px; font-weight: 600; }
.status-pill { background-color: #202327; border: 1px solid #34383d; border-radius: 999px; padding: 4px 12px; font-size: 11px; font-weight: 600; color: #9ba1a8; }
.status-dot.green { color: #77c77b; } .status-dot.gold { color: #d0a956; } .status-dot.red { color: #e01b24; }
.status-dot { font-size: 11px; font-weight: 700; }
.ghost-btn { background-color: transparent; color: #9ba1a8; border: none; border-radius: 9px; padding: 7px 12px; font-size: 12px; font-weight: 600; }
.ghost-btn:hover { background-color: #272a2e; color: #e4e6e8; }

.panel { background-color: #202327; border: 1px solid #34383d; border-radius: 16px; padding: 14px; }
.section-label { font-size: 10px; font-weight: 700; color: #7f8991; letter-spacing: 0.11em; }
.page-chip { background-color: #272a2e; color: #9ba1a8; border-radius: 999px; padding: 3px 11px; font-size: 10px; font-weight: 700; }
.chip-usb { background-color: #31506a; color: #cfe4ff; border-radius: 999px; padding: 3px 10px; font-size: 9px; font-weight: 700; letter-spacing: 0.06em; }
.device-card { background-color: #272a2e; border: 1px solid #34383d; border-radius: 12px; padding: 10px 12px; }
.tile-title { color: #f2f2f2; font-size: 12px; font-weight: 700; letter-spacing: 0; }
.settings-check { color: #e4e6e8; font-size: 13px; }
.pill { background-color: #272a2e; color: #9ba1a8; border-radius: 999px; padding: 3px 10px; font-size: 10px; font-weight: 600; min-width: 22px; min-height: 22px; }
.pill.active { background-color: #54a9e8; color: #0c1b2a; }
.primary { background-color: #54a9e8; color: #0c1b2a; border: none; border-radius: 9px; padding: 9px 16px; font-weight: 700; font-size: 12px; }
.primary:hover { background-color: #6cb7ef; }
.primary:disabled { background-color: #2c3e50; color: #7f8991; }
.tonal { background-color: #2f353c; color: #e4e6e8; border-radius: 9px; border: 1px solid #3e444b; padding: 8px 14px; font-weight: 600; font-size: 12px; }
.tonal:hover { background-color: #3a4149; }
.danger { background-color: transparent; color: #e01b24; border: 1px solid #4c2a2e; border-radius: 9px; padding: 8px 14px; font-weight: 600; font-size: 12px; }
.danger:hover { background-color: #2a1a1e; }
.round-btn { background-color: #272a2e; color: #e4e6e8; border: 1px solid #3e444b; border-radius: 999px; min-width: 30px; min-height: 30px; padding: 0 10px; font-size: 14px; font-weight: 700; }
.round-btn:hover { background-color: #3a4149; }

.scene-row { background-color: transparent; border-radius: 10px; padding: 10px 12px; font-size: 12px; font-weight: 600; color: #9ba1a8; border: 1px solid transparent; }
.scene-row:hover { background-color: #272a2e; }
.scene-row:selected { background-color: rgba(84,169,232,0.17); border-color: rgba(84,169,232,0.45); color: #54a9e8; }
.scene-dot { color: #54a9e8; font-size: 10px; }
.scene-check { color: #54a9e8; font-size: 12px; font-weight: 700; }

.tile-btn { background-color: #151719; border: 2px solid #44494d; border-radius: 12px; padding: 2px; min-height: 85px; }
.tile-btn:hover { border-color: #6a7076; }
.tile-btn.selected { border-color: #54a9e8; box-shadow: 0 0 0 2px rgba(84,169,232,0.35); }
.tile-btn image { border-radius: 11px; min-width: 85px; min-height: 85px; }

.lib-row { background-color: transparent; border-radius: 10px; padding: 8px 11px; border: 1px solid transparent; }
.lib-row:hover { background-color: #272a2e; }
.lib-row:selected { background-color: rgba(84,169,232,0.16); border-color: rgba(84,169,232,0.40); }
.lib-group { color: #7f8991; font-size: 9px; font-weight: 700; letter-spacing: 0.09em; }
.lib-label { color: #e4e6e8; font-size: 13px; font-weight: 600; }

.prop-card { background-color: #202327; border: 1px solid #34383d; border-radius: 14px; padding: 14px; }
.field-label { font-size: 10px; font-weight: 700; letter-spacing: 0.08em; color: #7f8991; }
.panel-heading { color: #9ba1a8; font-size: 10px; font-weight: 700; letter-spacing: 0.08em; }
entry { background-color: #272a2e; color: #e4e6e8; border: 1px solid #34383d; border-radius: 8px; padding: 8px 12px; font-size: 13px; }
entry:focus { border-color: #54a9e8; }
entry:disabled { color: #626970; background-color: #1f2225; }
label { color: #e4e6e8; }
drop-down { background-color: #272a2e; border: 1px solid #34383d; border-radius: 8px; padding: 8px 12px; }
drop-down:focus { border-color: #54a9e8; }
.status-bar { background-color: #222528; border-top: 1px solid #34383d; }
.status-text { color: #9ba1a8; font-size: 11px; }
.scene-heading, .win-title { color: #f2f2f2; font-size: 17px; font-weight: 700; }
.help-caption { color: #7f8991; font-size: 9px; font-style: italic; }

.config-path { color: #e4e6e8; font-size: 11px; font-family: monospace; background-color: #272a2e; border-radius: 8px; padding: 8px 10px; }
.settings-note { color: #7f8991; font-size: 11px; font-style: italic; }
.flow-text { background-color: #272a2e; color: #e4e6e8; border: 1px solid #34383d; border-radius: 10px; }
.flow-text textview { background-color: #272a2e; color: #e4e6e8; font-family: monospace; font-size: 12px; padding: 10px; }
.preview-cell { background-color: #101214; border: 1px solid #40464b; border-radius: 14px; }
.preview-num { color: #7f8991; font-size: 7px; font-weight: 700; }
.preview-label { color: #e4e6e8; font-size: 10px; font-weight: 600; }
.preset-row { border-radius: 10px; padding: 10px 12px; border: 1px solid transparent; }
.preset-row:hover { background-color: #272a2e; }
.preset-row:selected { background-color: rgba(84,169,232,0.17); border-color: rgba(84,169,232,0.45); }
.preset-name { color: #f2f2f2; font-size: 12px; font-weight: 700; }
.preset-desc { color: #7f8991; font-size: 10px; }
.req-chip { background-color: #272a2e; border: 1px solid #3e444b; color: #b9c9d6; border-radius: 999px; padding: 3px 11px; font-size: 10px; font-weight: 600; }
button { border-radius: 9px; }
toolbarbutton { background: transparent; border: 1px solid transparent; border-radius: 8px; color: #9ba1a8; padding: 7px 12px; font-size: 12px; font-weight: 600; }
toolbarbutton:hover { background-color: #272a2e; color: #e4e6e8; }
.win-btn { background: transparent; border: none; border-radius: 8px; padding: 7px 10px; color: #9ba1a8; }
.win-btn:hover { background-color: #272a2e; color: #e4e6e8; }
.win-btn.close:hover { background-color: #e01b24; color: #ffffff; }
.win-sep { background-color: #34383d; min-width: 1px; min-height: 22px; }
.update-banner { background-color: #1c2f40; border-bottom: 1px solid #31506a; padding: 6px 16px; }
.update-text { color: #cfe4ff; font-size: 12px; font-weight: 600; }
"""

PLAIN_FONT = "Cantarell, Inter, 'Segoe UI', sans-serif"


def add_css():
    provider = Gtk.CssProvider()
    if hasattr(provider, "load_from_string"):
        provider.load_from_string(CSS_TEXT)
    else:
        provider.load_from_data(CSS_TEXT.encode("utf-8"))
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )


def set_dark_theme():
    try:
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
    except Exception:
        pass


def _label(text, cls=None):
    label = Gtk.Label(label=text)
    if cls:
        label.add_css_class(cls)
    return label


def _heading_caps(text):
    label = _label(text, cls="section-label")
    label.set_xalign(0.0)
    return label


def _box(horizontal=False, spacing=0):
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL if horizontal else Gtk.Orientation.VERTICAL, spacing=spacing)
    return box


def _button(text, on_click, cls="tonal"):
    btn = Gtk.Button(label=text)
    btn.add_css_class(cls)
    btn.connect("clicked", lambda *_a: on_click())
    return btn


class MiraBoxApp:
    def __init__(self, app):
        self.app = app
        self.events = queue.Queue()
        self.tracker = core.KeyEventTracker(debounce=0.25)
        self.data = core.load_profile()
        self.selected_key = 1
        self._loading_props = False
        self.device = None
        self._running = False
        self._upload_timer = None
        self._clipboard_key = None
        self._drag_function = None
        self.win = None
        self.tiles = {}
        self._scene_rows = []
        self._scene_row_names = []
        self.visible_functions = []
        self._last_active_scene = None
        self._preset_cells = []
        self._preset_icons = []
        self._preset_index = 0
        self._preset_title_widget = None
        self._preset_desc_widget = None
        self._preset_req_widget = None
        self._status_text = "Listo"
        self._pending_update = None
        self._update_busy = False
        self._update_banner = None
        self._update_label = None
        self._update_action_btn = None
        self._update_notes_btn = None
        self._active_file_dialog = None

    # ------------------------------------------------------------------
    # application lifecycle
    # ------------------------------------------------------------------
    def start(self):
        if self.win is not None:
            self.win.present()
            return
        add_css()
        set_dark_theme()
        self._running = True
        self._build_window()
        self._refresh_all()
        self.win.present()
        GLib.timeout_add(120, self._drain_events)
        GLib.timeout_add(300, self._maybe_minimize)
        GLib.timeout_add(500, self._start_connect)
        GLib.timeout_add(3000, self._maybe_check_updates)
        GLib.timeout_add(5000, self._check_app_scene)
        GLib.timeout_add_seconds(6 * 3600, self._periodic_update_check)

    def _maybe_minimize(self):
        if self.win is not None and self.data["settings"].get("start_minimized"):
            try:
                self.win.minimize()
            except Exception:
                pass
        return False

    def _start_connect(self):
        threading.Thread(target=self._connect, daemon=True).start()
        return False

    def _on_shutdown(self):
        self._running = False
        self._close_device()

    # ------------------------------------------------------------------
    # window construction
    # ------------------------------------------------------------------
    def _build_window(self):
        win = Adw.Window(application=self.app, title=core.APP_NAME)
        win.set_default_size(1360, 820)
        win.set_size_request(980, 620)
        win.set_title(core.APP_NAME)
        self.win = win

        root = _box()
        root.set_hexpand(True)
        root.set_vexpand(True)
        win.set_content(root)

        handle = Gtk.WindowHandle()
        handle.set_child(self._build_toolbar())
        root.append(handle)
        root.append(self._build_update_banner())
        root.append(self._build_body())
        root.append(self._build_status_bar())

        win.connect("close-request", self._on_close)

    def _build_update_banner(self):
        banner = _box(horizontal=True, spacing=10)
        banner.add_css_class("update-banner")
        banner.set_visible(False)

        self._update_label = _label("", cls="update-text")
        self._update_label.set_halign(Gtk.Align.START)
        self._update_label.set_hexpand(True)
        self._update_label.set_valign(Gtk.Align.CENTER)
        banner.append(self._update_label)

        self._update_notes_btn = _button("Ver cambios", self._open_update_url, cls="ghost-btn")
        banner.append(self._update_notes_btn)

        self._update_action_btn = _button("Actualizar", self._apply_pending_update, cls="primary")
        banner.append(self._update_action_btn)

        dismiss_btn = Gtk.Button(icon_name="window-close-symbolic")
        dismiss_btn.set_tooltip_text("Ocultar")
        dismiss_btn.add_css_class("win-btn")
        dismiss_btn.connect("clicked", lambda _b: self._update_banner.set_visible(False))
        banner.append(dismiss_btn)

        self._update_banner = banner
        return banner

    def _build_toolbar(self):
        bar = _box(horizontal=True, spacing=14)
        bar.add_css_class("toolbar")
        bar.set_margin_top(0)
        bar.set_margin_bottom(0)

        dot = Gtk.Box()
        dot.add_css_class("logo-dot")
        dot.set_size_request(11, 11)
        dot.set_valign(Gtk.Align.CENTER)
        bar.append(dot)

        bar.append(_label(core.APP_NAME, cls="toolbar-title"))
        bar.append(_label(DEVICE_LABEL + " ▾", cls="device-chip"))

        pill = _box(horizontal=True, spacing=6)
        pill.add_css_class("status-pill")
        self.pill_dot = _label("⏳", cls="status-dot gold")
        self.pill_text = _label("Buscando")
        self.pill_text.set_valign(Gtk.Align.CENTER)
        pill.append(self.pill_dot)
        pill.append(self.pill_text)
        pill.set_halign(Gtk.Align.CENTER)
        bar.append(pill)

        spacer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        spacer.set_hexpand(True)
        bar.append(spacer)

        bar.append(_button("Tienda / recursos", lambda: webbrowser.open(TEENA_URL), cls="ghost-btn"))
        bar.append(_button("Guía", lambda: webbrowser.open(GUIDE_URL), cls="ghost-btn"))
        bar.append(_button("Reconectar", self._on_reconnect, cls="ghost-btn"))
        bar.append(_button("⚙ Ajustes", self._open_settings, cls="ghost-btn"))

        bar.append(self._build_win_controls())
        return bar

    def _build_win_controls(self):
        controls = _box(horizontal=True, spacing=2)
        controls.set_valign(Gtk.Align.CENTER)

        sep = Gtk.Box()
        sep.add_css_class("win-sep")
        sep.set_valign(Gtk.Align.CENTER)
        controls.append(sep)

        min_btn = Gtk.Button(icon_name="window-minimize-symbolic")
        min_btn.set_tooltip_text("Minimizar")
        min_btn.add_css_class("win-btn")
        min_btn.connect("clicked", lambda _b: self.win.minimize())
        controls.append(min_btn)

        self._max_btn = Gtk.Button(icon_name="window-maximize-symbolic")
        self._max_btn.set_tooltip_text("Maximizar")
        self._max_btn.add_css_class("win-btn")
        self._max_btn.connect("clicked", self._on_maximize_clicked)
        controls.append(self._max_btn)

        close_btn = Gtk.Button(icon_name="window-close-symbolic")
        close_btn.set_tooltip_text("Cerrar")
        close_btn.add_css_class("win-btn")
        close_btn.add_css_class("close")
        close_btn.connect("clicked", lambda _b: self.win.close())
        controls.append(close_btn)

        self.win.connect("notify::maximized", self._update_max_icon)
        return controls

    def _on_maximize_clicked(self, _btn):
        win = self.win
        if win.is_maximized():
            win.unmaximize()
        else:
            win.maximize()

    def _update_max_icon(self, _win, _prop):
        if self.win.is_maximized():
            self._max_btn.set_icon_name("window-restore-symbolic")
            self._max_btn.set_tooltip_text("Restaurar")
        else:
            self._max_btn.set_icon_name("window-maximize-symbolic")
            self._max_btn.set_tooltip_text("Maximizar")

    def _build_status_bar(self):
        bar = _box(horizontal=True, spacing=0)
        bar.add_css_class("status-bar")
        bar.set_size_request(-1, 30)
        bar.set_valign(Gtk.Align.CENTER)

        self.status_label = Gtk.Label(label="Listo")
        self.status_label.add_css_class("status-text")
        self.status_label.set_halign(Gtk.Align.START)
        self.status_label.set_hexpand(True)
        self.status_label.set_margin_start(14)
        self.status_label.set_margin_end(14)
        self.status_label.set_ellipsize(3)
        self.status_label.set_hexpand(True)
        self.status_label.set_valign(Gtk.Align.CENTER)
        bar.append(self.status_label)

        right = _label(STATUS_FOOT, cls="status-text")
        right.set_margin_end(14)
        right.set_valign(Gtk.Align.CENTER)
        bar.append(right)
        return bar

    def _build_body(self):
        body = _box(horizontal=True, spacing=10)
        body.set_margin_start(10)
        body.set_margin_end(10)
        body.set_margin_top(10)
        body.set_margin_bottom(10)
        body.set_vexpand(True)
        body.set_hexpand(True)

        self.left_panel = self._build_scenes_panel()
        self.left_panel.set_size_request(230, -1)
        self.left_panel.set_hexpand(False)
        self.left_panel.set_vexpand(True)

        self.center_panel = self._build_center()
        self.center_panel.set_hexpand(True)
        self.center_panel.set_vexpand(True)

        self.right_panel = self._build_library_panel()
        self.right_panel.set_size_request(280, -1)
        self.right_panel.set_hexpand(False)
        self.right_panel.set_vexpand(True)

        body.append(self.left_panel)
        body.append(self.center_panel)
        body.append(self.right_panel)
        return body

    # ------------------------------------------------------------------
    # scenes panel
    # ------------------------------------------------------------------
    def _build_scenes_panel(self):
        panel = _box(spacing=10)
        panel.add_css_class("panel")
        panel.set_hexpand(False)
        panel.set_vexpand(True)

        head = _box(horizontal=True, spacing=10)
        head.append(_heading_caps("ESCENAS"))
        head.append(_label("0", cls="pill"))
        self.scene_count = head.get_last_child()
        sp = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        sp.set_hexpand(True)
        head.append(sp)
        panel.append(head)

        self.scene_list = Gtk.ListBox()
        self.scene_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.scene_list.set_hexpand(True)
        self.scene_list.set_vexpand(True)
        self.scene_list.connect("selected-rows-changed", self._on_scene_rows_changed)
        scene_scroll = Gtk.ScrolledWindow()
        scene_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scene_scroll.set_vexpand(True)
        scene_scroll.set_hexpand(True)
        scene_scroll.set_child(self.scene_list)
        panel.append(scene_scroll)

        controls = _box(horizontal=True, spacing=4)
        controls.set_margin_bottom(10)
        add_btn = _button("+", self._add_scene, cls="primary")
        add_btn.set_size_request(34, -1)
        controls.append(add_btn)
        controls.append(_button("Duplicar", self._duplicate_scene, cls="tonal"))
        controls.append(self._build_scene_menu())
        panel.append(controls)

        panel.append(_button("Presets populares…", self._open_presets, cls="tonal"))

        panel.append(_heading_caps("DISPOSITIVO"))
        device_card = _box(spacing=4)
        device_card.add_css_class("device-card")
        t = _label("MiraBox 293S", cls="tile-title")
        t.set_xalign(0.0)
        device_card.append(t)
        sub = _label(DEVICE_SUBTITLE, cls="help-caption")
        sub.set_xalign(0.0)
        device_card.append(sub)
        usb_chip = _label("USB", cls="chip-usb")
        usb_chip.set_halign(Gtk.Align.START)
        device_card.append(usb_chip)
        panel.append(device_card)

        panel.append(_heading_caps("CAMBIO AUTOMÁTICO"))
        self.link_entry = Gtk.Entry()
        self.link_entry.set_margin_top(6)
        self.link_entry.set_margin_bottom(6)
        self.link_entry.set_placeholder_text("Proceso de la app (ej. obs)")
        panel.append(self.link_entry)
        panel.append(_button("Guardar vínculo", self._save_scene_link, cls="tonal"))

        footer = _label("Gestiona escenas y vincúlalas\na aplicaciones de escritorio.", cls="help-caption")
        footer.set_xalign(0.0)
        footer.set_margin_top(12)
        footer.set_valign(Gtk.Align.END)
        panel.append(footer)
        return panel

    def _build_scene_menu(self):
        popover = Gtk.Popover()
        popover.set_has_arrow(False)
        content = _box(spacing=4)
        content.set_margin_top(8)
        content.set_margin_bottom(8)
        content.set_margin_start(8)
        content.set_margin_end(8)
        for text, handler in (
            ("Renombrar escena", self._rename_scene),
            ("Duplicar escena", self._duplicate_scene),
            ("Eliminar escena", self._delete_scene),
            ("Exportar escena…", self._export_scene),
            ("Importar escena…", self._import_scene),
        ):
            button = Gtk.Button(label=text)
            button.add_css_class("ghost-btn")
            button.set_halign(Gtk.Align.FILL)
            button.connect("clicked", lambda *_a, h=handler, p=popover: self._menu_action(p, h))
            content.append(button)
        popover.set_child(content)
        menu_btn = Gtk.MenuButton(popover=popover)
        menu_btn.set_label("⋯")
        menu_btn.add_css_class("ghost-btn")
        menu_btn.set_tooltip_text("Acciones de escena")
        menu_btn.set_size_request(34, -1)
        return menu_btn

    def _menu_action(self, popover, handler):
        try:
            popover.popdown()
        except Exception:
            pass
        handler()

    # ------------------------------------------------------------------
    # center deck
    # ------------------------------------------------------------------
    def _build_center(self):
        panel = _box(spacing=8)
        panel.set_hexpand(True)
        panel.set_vexpand(True)
        panel.set_margin_bottom(0)

        header = _box(horizontal=True, spacing=12)
        self.scene_heading = _label("Default", cls="scene-heading")
        self.scene_heading.set_margin_top(2)
        self.page_chip = _label("Página 1", cls="page-chip")
        self.page_chip.set_valign(Gtk.Align.CENTER)
        header.append(self.scene_heading)
        header.append(self.page_chip)

        spacer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        spacer.set_hexpand(True)
        header.append(spacer)
        header.append(_button("＋ Página", self._add_page, cls="tonal"))
        header.append(_button("Renombrar", self._rename_page, cls="tonal"))
        panel.append(header)

        # deck
        deck_panel = _box(spacing=6)
        deck_panel.add_css_class("panel")
        deck_panel.set_hexpand(True)
        deck_panel.set_vexpand(True)
        self.deck = deck_panel

        inner = _box(spacing=8)
        inner.set_margin_start(8)
        inner.set_margin_end(8)
        inner.set_margin_top(8)
        inner.set_margin_bottom(8)
        inner.set_vexpand(True)
        inner.set_hexpand(False)
        inner.set_halign(Gtk.Align.CENTER)
        inner.set_valign(Gtk.Align.CENTER)

        self.tile_grid = Gtk.Grid()
        self.tile_grid.set_column_spacing(7)
        self.tile_grid.set_row_spacing(7)
        inner.append(self.tile_grid)
        self._build_tiles()

        deck_panel.append(inner)
        panel.append(deck_panel)

        # drop target on the whole deck
        drop = Gtk.DropTarget(actions=Gdk.DragAction.COPY)
        drop.connect("drop", lambda *_a: self._drop_on_deck())
        deck_panel.add_controller(drop)

        # page row
        page_row = _box(horizontal=True, spacing=6)
        page_row.set_margin_top(2)
        page_row.set_margin_bottom(10)
        self.prev_page = _button("‹", lambda: self._change_page(-1), cls="round-btn")
        self.next_page = _button("›", lambda: self._change_page(1), cls="round-btn")
        page_row.append(self.prev_page)
        self.page_pills = _box(horizontal=True, spacing=4)
        self.page_pills.set_hexpand(True)
        self.page_pills.set_halign(Gtk.Align.CENTER)
        page_row.append(self.page_pills)
        page_row.append(self.next_page)
        page_row.append(_button("Exportar escena", self._export_scene, cls="tonal"))
        panel.append(page_row)

        # properties card
        self.props_card = _box(spacing=10)
        self.props_card.add_css_class("prop-card")

        head = _box(horizontal=True, spacing=10)
        self.props_title = Gtk.Label(label="PROPIEDADES · TECLA 1")
        self.props_title.add_css_class("panel-heading")
        self.props_title.set_halign(Gtk.Align.START)
        self.props_key_chip = _label("Tecla 1", cls="pill")
        self.props_key_chip.set_valign(Gtk.Align.CENTER)
        head.append(self.props_title)
        sp = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        sp.set_hexpand(True)
        head.append(sp)
        head.append(self.props_key_chip)
        self.props_card.append(head)

        inner2 = _box(horizontal=True, spacing=14)
        inner2.set_margin_top(4)

        grid = Gtk.Grid()
        grid.set_row_spacing(10)
        grid.set_column_spacing(12)
        grid.set_hexpand(True)

        self.title_label = _label("TÍTULO", cls="field-label")
        self.title_entry = Gtk.Entry()
        self.title_entry.set_placeholder_text("Etiqueta de la tecla")
        self.title_entry.set_hexpand(True)
        grid.attach(self.title_label, 0, 0, 1, 1)
        grid.attach(self.title_entry, 1, 0, 1, 1)
        self.title_entry.connect("changed", lambda *_a: self._property_changed())

        self.function_store = Gio.ListStore.new(Gtk.StringObject)
        for _g, label, _kind in FUNCTIONS:
            self.function_store.append(Gtk.StringObject.new(label))
        self.function_dropdown = Gtk.DropDown(model=self.function_store)
        self.function_dropdown.set_hexpand(True)
        self.function_dropdown.connect("notify::selected", self._on_kind_changed)

        self.function_label = _label("FUNCIÓN", cls="field-label")
        grid.attach(self.function_label, 0, 1, 1, 1)
        grid.attach(self.function_dropdown, 1, 1, 1, 1)

        self.value_label = _label("VALOR", cls="field-label")
        self.value_entry = Gtk.Entry()
        self.value_entry.set_placeholder_text("Valor de la acción")
        self.value_entry.set_hexpand(True)
        grid.attach(self.value_label, 0, 2, 1, 1)
        grid.attach(self.value_entry, 1, 2, 1, 1)
        self.value_entry.connect("changed", lambda *_a: self._property_changed())

        inner2.append(grid)

        buttons = _box(spacing=6)
        buttons.set_size_request(150, -1)
        buttons.set_valign(Gtk.Align.START)
        self.icon_button = _button("Elegir icono…", self._choose_icon, cls="tonal")
        self.icon_button.set_hexpand(True)
        self.flow_button = _button("Editar Operation Flow…", self._open_flow_dialog, cls="tonal")
        self.flow_button.set_hexpand(True)
        self.copy_button = _button("Copiar", self._copy_key, cls="tonal")
        self.copy_button.set_hexpand(True)
        self.paste_button = _button("Pegar", self._paste_key, cls="tonal")
        self.paste_button.set_hexpand(True)
        self.delete_button = _button("Eliminar", self._delete_key, cls="danger")
        self.delete_button.set_hexpand(True)
        for b in (self.icon_button, self.flow_button, self.copy_button, self.paste_button, self.delete_button):
            buttons.append(b)

        inner2.append(buttons)
        self.props_card.append(inner2)
        panel.append(self.props_card)
        return panel

    def _build_tiles(self):
        for i in range(1, KEYS + 1):
            tile = Gtk.Button()
            tile.add_css_class("tile-btn")
            tile.set_size_request(85, 85)
            tile.set_halign(Gtk.Align.CENTER)
            tile.connect("clicked", lambda *_a, n=i: self._select_key(n))
            self.tile_grid.attach(tile, (i - 1) % 5, (i - 1) // 5, 1, 1)
            self.tiles[i] = tile

    def _drop_on_deck(self):
        function = self._drag_function
        self._drag_function = None
        if function is None:
            return True
        self._assign_function(*function)
        return True

    # ------------------------------------------------------------------
    # library panel
    # ------------------------------------------------------------------
    def _build_library_panel(self):
        panel = _box(spacing=10)
        panel.add_css_class("panel")
        panel.set_hexpand(False)
        panel.set_vexpand(True)

        panel.append(_heading_caps("BIBLIOTECA DE FUNCIONES"))

        self.function_search = Gtk.Entry()
        self.function_search.set_placeholder_text("Buscar función…")
        self.function_search.connect("changed", lambda *_a: self._fill_library())
        panel.append(self.function_search)

        categories = ["Todas", "Stream Dock", "Toolbox", "Multimedia", "Device"]
        self.category_store = Gio.ListStore.new(Gtk.StringObject)
        for cat in categories:
            self.category_store.append(Gtk.StringObject.new(cat))
        self.category_dropdown = Gtk.DropDown(model=self.category_store)
        self.category_dropdown.connect("notify::selected", lambda *_a: self._fill_library())
        self.category_dropdown.set_selected(0)
        panel.append(self.category_dropdown)

        self.library_list = Gtk.ListBox()
        self.library_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.library_list.set_hexpand(True)
        self.library_list.set_vexpand(True)
        self.library_list.connect("row-activated", lambda *_a: self._assign_selected_row())
        lib_scroll = Gtk.ScrolledWindow()
        lib_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        lib_scroll.set_vexpand(True)
        lib_scroll.set_hexpand(True)
        lib_scroll.set_child(self.library_list)
        panel.append(lib_scroll)

        caption = _label("Haz doble clic en una función\npara asignarla a la tecla seleccionada.", cls="help-caption")
        caption.set_xalign(0.0)
        panel.append(caption)
        panel.append(_button("Añadir a tecla seleccionada", self._assign_selected_row, cls="primary"))
        return panel

    def _fill_library(self):
        # rebuild rows each time — keeps selection/search state simple
        row = self.library_list.get_first_child()
        rows = []
        while row is not None:
            rows.append(row)
            row = row.get_next_sibling()
        for row in rows:
            try:
                self.library_list.remove(row)
            except Exception:
                pass
        category = "Todas"
        if self.category_dropdown.get_selected() >= 0:
            item = self.category_dropdown.get_selected_item()
            if item is not None:
                category = item.get_string()
        query = self.function_search.get_text().strip().casefold()
        self.visible_functions = []
        for group, label, kind in FUNCTIONS:
            if category != "Todas" and category != group:
                continue
            if query and query not in f"{group} {label}".casefold():
                continue
            self.visible_functions.append((group, label, kind))
            row = Gtk.ListBoxRow()
            row.add_css_class("lib-row")
            content = _box(spacing=2)
            glabel = _label(group.upper(), cls="lib-group")
            label_widget = _label(label, cls="lib-label")
            label_widget.set_hexpand(True)
            label_widget.set_xalign(0.0)
            content.append(glabel)
            content.append(label_widget)
            row.set_child(content)
            row.set_tooltip_text(label)
            drag = Gtk.DragSource(actions=Gdk.DragAction.COPY)
            drag.connect("prepare", lambda *_a, g=group, l=label, k=kind: self._on_library_drag(g, l, k))
            row.add_controller(drag)
            self.library_list.append(row)

    def _on_library_drag(self, group, label, kind):
        self._drag_function = (group, label, kind)
        return Gdk.ContentProvider.new_union([])

    # ------------------------------------------------------------------
    # property / device logic
    # ------------------------------------------------------------------
    @property
    def scene(self):
        return self.data["scenes"][self.data["selected_scene"]]

    @property
    def page(self):
        scene = self.scene
        scene["page"] = max(0, min(scene["page"], len(scene["pages"]) - 1))
        return scene["pages"][scene["page"]]

    @property
    def keys(self):
        return self.page["keys"]

    # ------------------------------------------------------------------
    # refresh
    # ------------------------------------------------------------------
    def _refresh_all(self):
        self._refresh_scenes_panel()
        self._refresh_page_pills()
        self._refresh_keys()
        self._refresh_properties()
        self._fill_library()
        self.scene_heading.set_text(self.data["selected_scene"])
        self.page_chip.set_text(f"Página {self.scene['page'] + 1}")
        self.link_entry.set_text(self.scene.get("linked_app", ""))
        self._schedule_upload()

    def _refresh_scenes_panel(self):
        for row in list(self._scene_rows):
            try:
                self.scene_list.remove(row)
            except Exception:
                pass
        try:
            self._scene_rows = []
            self._scene_row_names = []
            names = list(self.data["scenes"].keys())
            selected = self.data["selected_scene"]
            for name in names:
                row = Gtk.ListBoxRow()
                row.add_css_class("scene-row")
                content = _box(horizontal=True, spacing=8)
                dot = _label("●", cls="scene-dot")
                text = _label(name)
                text.set_hexpand(True)
                text.set_xalign(0.0)
                check = _label("✓", cls="scene-check")
                is_selected = name == selected
                dot.set_visible(is_selected)
                check.set_visible(is_selected)
                content.append(dot)
                content.append(text)
                content.append(check)
                row.set_child(content)
                self.scene_list.append(row)
                self._scene_rows.append(row)
                self._scene_row_names.append(name)
            self.scene_count.set_text(str(len(names)))
            try:
                idx = names.index(selected)
                self.scene_list.select_row(self._scene_rows[idx])
            except (ValueError, IndexError):
                pass
        except Exception:
            self._scene_rows = []

    def _on_scene_rows_changed(self, listbox, *_args):
        selected = listbox.get_selected_row()
        if selected is None:
            return
        try:
            idx = list(self._scene_rows).index(selected)
        except ValueError:
            return
        if idx >= len(self._scene_row_names):
            return
        name = self._scene_row_names[idx]
        if name != self.data["selected_scene"]:
            self.data["selected_scene"] = name
            core.save_profile(self.data)
            self._refresh_all()

    def _refresh_page_pills(self):
        pills = []
        child = self.page_pills.get_first_child()
        while child is not None:
            pills.append(child)
            child = child.get_next_sibling()
        for c in pills:
            try:
                c.unparent()
            except Exception:
                pass
        for idx, page in enumerate(self.scene["pages"]):
            pill = Gtk.Button(label=str(idx + 1))
            pill.add_css_class("pill")
            if idx == self.scene["page"]:
                pill.add_css_class("active")
            pill.set_hexpand(False)
            pill.connect("clicked", lambda *_a, n=idx: self._goto_page(n))
            self.page_pills.append(pill)

    def _refresh_keys(self):
        for i, tile in self.tiles.items():
            tile.remove_css_class("selected")
            if i == self.selected_key:
                tile.add_css_class("selected")
            item = self.keys[str(i)]
            image = Gtk.Image()
            image.set_size_request(85, 85)
            tile.set_child(image)
            try:
                path = core.render_key(i, item, self.data["settings"])
                image.set_from_file(str(path))
            except Exception:
                pass

    def _refresh_properties(self):
        self._loading_props = True
        try:
            item = self.keys[str(self.selected_key)]
            kind = item.get("kind", "none")
            self.props_title.set_text(f"PROPIEDADES · TECLA {self.selected_key}")
            self.props_key_chip.set_text(f"Tecla {self.selected_key}")
            self.title_entry.set_text(item.get("label", ""))
            self.value_entry.set_text(item.get("value", ""))
            labels = [label for _g, label, _k in FUNCTIONS]
            mapping = {kind: label for _g, label, kind in FUNCTIONS}
            label = mapping.get(kind)
            if label in labels:
                self.function_dropdown.set_selected(labels.index(label))
            else:
                try:
                    self.function_dropdown.set_selected(-1)
                except Exception:
                    pass
            self.flow_button.set_visible(kind == "sequence")
            self.value_entry.set_sensitive(kind not in NO_VALUE_KINDS)
        finally:
            self._loading_props = False

    def _fill_library_selection(self):
        # nothing needed; ListBox selection styling is automatic
        pass

    # ------------------------------------------------------------------
    # geometry / status
    # ------------------------------------------------------------------
    def _set_status(self, text):
        self._status_text = text
        if self.status_label is not None:
            self.status_label.set_text(text)

    def _set_pill(self, state):
        for cls in ("green", "gold", "red"):
            self.pill_dot.remove_css_class(cls)
        if state == "connected":
            self.pill_dot.add_css_class("green")
            self.pill_dot.set_text("●")
            self.pill_text.set_text("Conectado")
        elif state == "searching":
            self.pill_dot.add_css_class("gold")
            self.pill_dot.set_text("⏳")
            self.pill_text.set_text("Buscando")
        else:
            self.pill_dot.add_css_class("red")
            self.pill_dot.set_text("⚠")
            self.pill_text.set_text("Sin dispositivo")

    # ------------------------------------------------------------------
    # device
    # ------------------------------------------------------------------
    def _close_device(self):
        device = self.device
        self.device = None
        if device is not None:
            try:
                device.close()
            except Exception:
                pass

    def _dispatcher(self, device, event):
        try:
            core.handle_device_event(
                event,
                tracker=self.tracker,
                callback=lambda key: self.events.put(("run", key)),
            )
        except Exception:
            pass

    def _connect(self):
        try:
            self._close_device()
            device = core.connect(callback=self._dispatcher, settings=self.data["settings"])
            if device is None:
                self.events.put(("status", "No se detectó HSV293S (5548:6670)."))
                return
            self.device = device
            errors, uploaded = core.upload_device_keys(
                device, lambda: self.page["keys"], self.data["settings"]
            )
            if errors:
                self.events.put(("status", f"No se pudieron cargar las teclas: {', '.join(map(str, errors))}"))
            if uploaded:
                self.events.put(("status", f"Pantalla actualizada · {len(uploaded)} teclas"))
            self.events.put(("connected", f"Conectado · firmware {device.firmware_version or 'HSV293S'}"))
        except Exception as exc:
            self.events.put(("status", str(exc)))

    def _on_reconnect(self):
        self._set_pill("searching")
        self._set_status("Reconectando…")
        threading.Thread(target=self._connect, daemon=True).start()

    def _upload_once(self):
        self._upload_timer = None
        device = self.device
        if not device:
            return False
        try:
            errors, uploaded = core.upload_device_keys(
                device, lambda: self.page["keys"], self.data["settings"]
            )
            if errors:
                self._set_status(f"No se pudieron cargar las teclas: {', '.join(map(str, errors))}")
            elif uploaded:
                self._set_status(f"Pantalla actualizada · {len(uploaded)} teclas")
        except Exception as exc:
            self.events.put(("status", f"No se pudo refrescar el MiraBox: {exc}"))
        return False

    def _schedule_upload(self):
        if self._upload_timer is not None:
            try:
                GLib.source_remove(self._upload_timer)
            except Exception:
                pass
        self._upload_timer = GLib.timeout_add(500, self._upload_once)

    # ------------------------------------------------------------------
    # event drain
    # ------------------------------------------------------------------
    def _drain_events(self):
        if not self._running:
            return False
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "run":
                    self.run_action(payload)
                elif kind == "connected":
                    self._set_pill("connected")
                    self._set_status(payload)
                elif kind == "status":
                    self._set_pill("offline")
                    self._set_status(payload)
                elif kind == "update_available":
                    self._show_update_banner(payload)
                elif kind == "update_manual_none":
                    self._set_status(f"MiraBox Control v{core.get_app_version()} está al día")
                    self._show_info("Sin actualizaciones", f"Ya tienes la última versión (v{core.get_app_version()}).")
                elif kind == "update_progress":
                    self._set_status(payload)
                    if self._update_label is not None:
                        self._update_label.set_text(payload)
                elif kind == "update_installed":
                    self._update_busy = False
                    if self._update_action_btn is not None:
                        self._update_action_btn.set_sensitive(True)
                    if self._update_banner is not None:
                        self._update_banner.set_visible(False)
                    self._set_status("Actualización instalada · reinicia para aplicar")
                    self._confirm(
                        "Actualización instalada",
                        "La nueva versión se ha instalado correctamente. ¿Quieres reiniciar MiraBox Control ahora?",
                        self._relaunch_app,
                        ok_text="Reiniciar ahora",
                    )
                elif kind == "update_error":
                    self._update_busy = False
                    if self._update_action_btn is not None:
                        self._update_action_btn.set_sensitive(True)
                    self._set_status(payload)
                    if self._pending_update is not None and self._update_label is not None:
                        self._show_update_banner(self._pending_update)
                    self._show_info("Actualización", payload)
        except queue.Empty:
            pass
        return True

    # ------------------------------------------------------------------
    # auto-updater
    # ------------------------------------------------------------------
    def _maybe_check_updates(self):
        if self.data["settings"].get("auto_check_updates", True):
            self._start_update_check(manual=False)
        return False

    def _periodic_update_check(self):
        if not self._running:
            return False
        if self.data["settings"].get("auto_check_updates", True):
            self._start_update_check(manual=False)
        return True

    def _start_update_check(self, manual=False):
        if self._update_busy:
            return
        if manual:
            self._set_status("Buscando actualizaciones…")

        def worker():
            try:
                info = core.check_for_updates()
            except Exception as exc:
                if manual:
                    self.events.put(("update_error", f"No se pudo comprobar si hay actualizaciones: {exc}"))
                return
            if info is not None:
                self.events.put(("update_available", info))
            elif manual:
                self.events.put(("update_manual_none", None))

        threading.Thread(target=worker, daemon=True).start()

    def _show_update_banner(self, info):
        self._pending_update = info
        if self._update_banner is None:
            return
        if info.get("mode") == "git":
            self._update_label.set_text(
                f"Hay {info['latest']} nuevos en el repositorio Git."
            )
            self._update_action_btn.set_label("Actualizar (git pull)")
        else:
            self._update_label.set_text(
                f"Nueva versión disponible: {info['latest']} (tienes v{info['current']})."
            )
            self._update_action_btn.set_label("Actualizar")
        self._update_action_btn.set_sensitive(not self._update_busy)
        self._update_banner.set_visible(True)

    def _open_update_url(self):
        url = (self._pending_update or {}).get("url") or core.RELEASES_URL
        webbrowser.open(url)

    def _apply_pending_update(self):
        info = self._pending_update
        if not info or self._update_busy:
            return
        self._update_busy = True
        if self._update_action_btn is not None:
            self._update_action_btn.set_sensitive(False)

        def worker():
            try:
                core.install_update(
                    info,
                    progress_cb=lambda msg: self.events.put(("update_progress", msg)),
                )
                self.events.put(("update_installed", info))
            except Exception as exc:
                self.events.put(("update_error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _relaunch_app(self):
        self._close_device()
        if core.is_git_checkout():
            cmd = [sys.executable, str(core.APP_ROOT / "app.py")]
        else:
            cmd = [shutil.which("mirabox-control") or sys.executable]
            if cmd[0] == sys.executable:
                cmd.append(str(core.APP_ROOT / "app.py"))
        try:
            subprocess.Popen(cmd, start_new_session=True)
        except Exception as exc:
            self._show_info("No se pudo reiniciar", f"Cierra y vuelve a abrir MiraBox Control ({exc}).")
            return
        if self.app is not None:
            self.app.quit()

    # ------------------------------------------------------------------
    # physical key actions
    # ------------------------------------------------------------------
    def run_action(self, key):
        item = self.keys[str(key)]
        kind = item.get("kind", "none")
        value = item.get("value", "")
        try:
            logging.info("Run key=%s label=%r kind=%s", key, item.get("label", ""), kind)
            if kind == "app":
                core.open_app(value)
            elif kind == "url":
                core.open_url(value)
            elif kind == "text":
                core.type_text(value)
            elif kind == "hotkey":
                core.press_hotkey(value)
            elif kind == "sequence":
                core.run_sequence(value)
            elif kind == "page_prev":
                self._change_page(-1)
            elif kind == "page_next":
                self._change_page(1)
            elif kind == "page_go":
                self._goto_page(max(0, int(value or "1") - 1))
            elif kind == "scene" and value in self.data["scenes"]:
                self._select_scene_value(value)
            elif kind == "folder" and value in self.data["scenes"]:
                self._select_scene_value(value)
                self.scene["page"] = 0
                core.save_profile(self.data)
                self._refresh_all()
            elif kind == "back_scene" and value in self.data["scenes"]:
                self._select_scene_value(value)
            elif kind in ("media_play", "media_next", "media_prev"):
                core.media_action(kind)
            elif kind in ("volume_up", "volume_down", "mute", "mic_mute"):
                core.audio_action(kind)
            elif kind == "brightness_up" or kind == "brightness_down":
                current = int(self.data["settings"].get("brightness", 80))
                delta = 10 if kind == "brightness_up" else -10
                self.set_brightness(core.change_brightness(current, delta))
            self._set_status(f"Tecla {key} · {item.get('label', '')}")
        except Exception as exc:
            logging.exception("Action failed for key %s", key)
            self._set_status(f"No se pudo ejecutar tecla {key}: {exc}")

    def _select_scene_value(self, value):
        if value in self.data["scenes"]:
            self.data["selected_scene"] = value
            core.save_profile(self.data)
            self._refresh_all()

    def set_brightness(self, n):
        n = max(0, min(100, int(n)))
        self.data["settings"]["brightness"] = n
        core.save_profile(self.data)
        if self.device:
            try:
                self.device.set_brightness(n)
            except Exception:
                pass
        self._set_status(f"Brillo de teclas: {n}%")

    def _check_app_scene(self):
        if not self._running:
            return False
        if shutil.which("xdotool") and shutil.which("ps"):
            try:
                pid = subprocess.check_output(
                    ["xdotool", "getwindowfocus", "getwindowpid"],
                    stderr=subprocess.DEVNULL, timeout=2,
                ).decode().strip()
                proc = Path(f"/proc/{pid}/comm").read_text().strip().casefold()
                for name, scene in self.data["scenes"].items():
                    linked = scene.get("linked_app", "")
                    if linked and linked.casefold() in proc and name != self.data["selected_scene"]:
                        self.data["selected_scene"] = name
                        core.save_profile(self.data)
                        self._refresh_all()
                        break
            except Exception:
                pass
        return True

    # ------------------------------------------------------------------
    # properties actions
    # ------------------------------------------------------------------
    def _select_key(self, i):
        self.selected_key = i
        self._refresh_keys()
        self._refresh_properties()
        self._set_status(f"Tecla {i} seleccionada")

    def _property_changed(self):
        if self._loading_props:
            return
        item = self.keys[str(self.selected_key)]
        item["label"] = self.title_entry.get_text()[:30]
        item["value"] = self.value_entry.get_text()
        core.save_profile(self.data)
        self._refresh_keys()
        self._schedule_upload()
        self._set_status(f"Tecla {self.selected_key} · {item.get('label', '')}")

    def _on_kind_changed(self, *_args):
        if self._loading_props:
            return
        idx = self.function_dropdown.get_selected()
        labels = [label for _g, label, _k in FUNCTIONS]
        if idx is None or idx < 0 or idx >= len(labels):
            return
        label = labels[idx]
        kind = CATALOG.get(label, "none")
        item = self.keys[str(self.selected_key)]
        item["kind"] = kind
        self._refresh_properties()
        core.save_profile(self.data)
        self._refresh_keys()
        self._schedule_upload()
        if kind == "sequence":
            self._open_flow_dialog()
        if kind in ("app", "url", "hotkey", "text", "page_go", "scene"):
            self.value_entry.grab_focus()

    def _make_file_filters(self, name, patterns):
        store = Gio.ListStore.new(Gtk.FileFilter)
        primary = Gtk.FileFilter()
        primary.set_name(name)
        for pat in patterns:
            primary.add_pattern(pat)
        store.append(primary)
        all_files = Gtk.FileFilter()
        all_files.set_name("Todos los archivos")
        all_files.add_pattern("*")
        store.append(all_files)
        return store, primary

    def _open_file_dialog(self, title, on_path, filter_name=None, patterns=None, initial_dir=None):
        if hasattr(Gtk, "FileDialog"):
            dlg = Gtk.FileDialog(title=title, modal=True)
            if filter_name and patterns:
                filters, default_filter = self._make_file_filters(filter_name, patterns)
                dlg.set_filters(filters)
                dlg.set_default_filter(default_filter)
            if initial_dir and Path(initial_dir).is_dir():
                dlg.set_initial_folder(Gio.File.new_for_path(str(initial_dir)))
            self._active_file_dialog = dlg

            def finish(dialog, result):
                self._active_file_dialog = None
                try:
                    file = dialog.open_finish(result)
                    if file is not None:
                        path = file.get_path()
                        if path:
                            on_path(path)
                except GLib.Error:
                    # User cancelled the dialog.
                    pass
                except Exception as exc:
                    logging.exception("File open failed: %s", exc)
                    self._show_info("No se pudo abrir el archivo", str(exc))

            dlg.open(self.win, None, finish)
            return

        dlg = Gtk.FileChooserNative(action=Gtk.FileChooserAction.OPEN)
        dlg.set_title(title)
        dlg.set_modal(True)
        dlg.set_transient_for(self.win)
        self._active_file_dialog = dlg

        def respond(widget, response):
            self._active_file_dialog = None
            if response != Gtk.ResponseType.ACCEPT:
                return
            try:
                file = widget.get_file()
                if file is not None:
                    path = file.get_path()
                    if path:
                        on_path(path)
            except Exception as exc:
                logging.exception("File open failed: %s", exc)

        dlg.connect("response", respond)
        dlg.show()

    def _save_file_dialog(self, title, on_path, initial_name=None, filter_name=None, patterns=None):
        if hasattr(Gtk, "FileDialog"):
            dlg = Gtk.FileDialog(title=title, modal=True)
            if initial_name:
                dlg.set_initial_name(initial_name)
            if filter_name and patterns:
                filters, default_filter = self._make_file_filters(filter_name, patterns)
                dlg.set_filters(filters)
                dlg.set_default_filter(default_filter)
            self._active_file_dialog = dlg

            def finish(dialog, result):
                self._active_file_dialog = None
                try:
                    file = dialog.save_finish(result)
                    if file is not None:
                        path = file.get_path()
                        if path:
                            on_path(path)
                except GLib.Error:
                    # User cancelled the dialog.
                    pass
                except Exception as exc:
                    logging.exception("File save failed: %s", exc)
                    self._show_info("No se pudo guardar el archivo", str(exc))

            dlg.save(self.win, None, finish)
            return

        dlg = Gtk.FileChooserNative(action=Gtk.FileChooserAction.SAVE)
        dlg.set_title(title)
        dlg.set_modal(True)
        dlg.set_transient_for(self.win)
        self._active_file_dialog = dlg

        def respond(widget, response):
            self._active_file_dialog = None
            if response != Gtk.ResponseType.ACCEPT:
                return
            try:
                file = widget.get_file()
                if file is not None:
                    path = file.get_path()
                    if path:
                        on_path(path)
            except Exception as exc:
                logging.exception("File save failed: %s", exc)

        dlg.connect("response", respond)
        dlg.show()

    def _choose_icon(self):
        def apply_icon(path):
            self.keys[str(self.selected_key)]["icon"] = path
            core.save_profile(self.data)
            self._refresh_keys()
            self._schedule_upload()
            self._set_status(f"Icono asignado · tecla {self.selected_key}")

        self._open_file_dialog(
            "Seleccionar icono",
            apply_icon,
            filter_name="Imágenes (PNG, JPG, WebP, GIF, BMP)",
            patterns=["*.png", "*.PNG", "*.jpg", "*.JPG", "*.jpeg", "*.JPEG", "*.webp", "*.WEBP", "*.gif", "*.GIF", "*.bmp", "*.BMP"],
            initial_dir=ASSET_DIR,
        )

    def _copy_key(self):
        self._clipboard_key = json.loads(json.dumps(self.keys[str(self.selected_key)]))
        self._set_status("Configuración copiada")

    def _paste_key(self):
        if self._clipboard_key is not None:
            self.keys[str(self.selected_key)] = json.loads(json.dumps(self._clipboard_key))
            core.save_profile(self.data)
            self._refresh_keys()
            self._refresh_properties()
            self._schedule_upload()
            self._set_status("Configuración pegada")

    def _delete_key(self):
        self.keys[str(self.selected_key)] = core.key_default(self.selected_key)
        core.save_profile(self.data)
        self._refresh_all()
        self._set_status("Tecla reiniciada")

    # ------------------------------------------------------------------
    # scene operations
    # ------------------------------------------------------------------
    def _add_scene(self):
        self._prompt("Nueva escena", "Nombre de la escena:", "", "Añadir", self._do_add_scene)

    def _do_add_scene(self, name):
        name = name.strip()
        if not name:
            return
        if name in self.data["scenes"]:
            self._show_info("Escena existente", "Ya hay una escena con ese nombre.")
            return
        self.data["scenes"][name] = core.blank_scene(name)
        self.data["selected_scene"] = name
        core.save_profile(self.data)
        self._refresh_all()

    def _duplicate_scene(self):
        self._prompt("Duplicar escena", "Nombre de la copia:", self.data["selected_scene"], "Duplicar", self._do_duplicate_scene)

    def _do_duplicate_scene(self, name):
        name = name.strip()
        if not name:
            return
        if name in self.data["scenes"]:
            self._show_info("Escena existente", "Ya hay una escena con ese nombre.")
            return
        clone = json.loads(json.dumps(self.scene))
        clone["name"] = name
        self.data["scenes"][name] = clone
        self.data["selected_scene"] = name
        core.save_profile(self.data)
        self._refresh_all()

    def _rename_scene(self):
        old = self.data["selected_scene"]
        self._prompt("Renombrar escena", "Nuevo nombre:", old, "Renombrar",
                     lambda name: self._do_rename_scene(old, name))

    def _do_rename_scene(self, old, name):
        name = name.strip()
        if not name or name == old:
            return
        if name in self.data["scenes"]:
            self._show_info("Escena existente", "Ya hay una escena con ese nombre.")
            return
        scene = self.data["scenes"].pop(old)
        scene["name"] = name
        self.data["scenes"][name] = scene
        self.data["selected_scene"] = name
        core.save_profile(self.data)
        self._refresh_all()

    def _delete_scene(self):
        if len(self.data["scenes"]) < 2:
            self._show_info("Escena principal", "Debe quedar al menos una escena.")
            return
        name = self.data["selected_scene"]
        self._confirm("Eliminar escena", f"¿Eliminar «{name}»?", self._do_delete_scene, ok_text="Eliminar", destructive=True)

    def _do_delete_scene(self):
        name = self.data["selected_scene"]
        del self.data["scenes"][name]
        self.data["selected_scene"] = next(iter(self.data["scenes"]))
        core.save_profile(self.data)
        self._refresh_all()

    def _add_page(self):
        n = len(self.scene["pages"]) + 1
        self.scene["pages"].append(
            {"name": f"Page {n}", "keys": {str(i): core.key_default(i) for i in range(1, KEYS + 1)}}
        )
        self._goto_page(len(self.scene["pages"]) - 1)
        self._set_status(f"Página {n} creada")

    def _rename_page(self):
        page = self.page
        self._prompt("Renombrar página", "Nombre:", page["name"], "Renombrar", self._do_rename_page)

    def _do_rename_page(self, name):
        name = name.strip()
        if not name:
            return
        self.page["name"] = name
        core.save_profile(self.data)
        self._refresh_all()

    def _goto_page(self, n):
        scene = self.scene
        scene["page"] = max(0, min(n, len(scene["pages"]) - 1))
        core.save_profile(self.data)
        self._refresh_all()

    def _change_page(self, delta):
        num_pages = len(self.scene["pages"])
        self._goto_page((self.scene["page"] + delta) % num_pages)

    def _save_scene_link(self):
        self.scene["linked_app"] = self.link_entry.get_text().strip()
        core.save_profile(self.data)
        self._set_status("Vínculo de aplicación guardado")

    # ------------------------------------------------------------------
    # export / import / reset
    # ------------------------------------------------------------------
    def _export_scene(self):
        def do_export(path):
            try:
                scene = self.scene
                Path(path).write_text(json.dumps(scene, ensure_ascii=False, indent=2), encoding="utf-8")
                self._set_status("Escena exportada")
            except Exception as exc:
                self._show_info("No se pudo exportar", str(exc))

        safe_name = "".join(c if c.isalnum() or c in "-_ " else "_" for c in self.data["selected_scene"]).strip() or "escena"
        self._save_file_dialog(
            "Exportar escena",
            do_export,
            initial_name=f"{safe_name}.json",
            filter_name="Archivos JSON",
            patterns=["*.json", "*.JSON"],
        )

    def _import_scene(self):
        def do_import(path):
            try:
                scene = json.loads(Path(path).read_text(encoding="utf-8"))
                name = scene.get("name", Path(path).stem)
                scene = core.normalize({"selected_scene": name, "scenes": {name: scene}})["scenes"][name]
                if name in self.data["scenes"]:
                    name = name + " (importada)"
                    scene["name"] = name
                self.data["scenes"][name] = scene
                self.data["selected_scene"] = name
                core.save_profile(self.data)
                self._refresh_all()
            except Exception as exc:
                self._show_info("No se pudo importar", str(exc))

        self._open_file_dialog(
            "Importar escena",
            do_import,
            filter_name="Archivos JSON",
            patterns=["*.json", "*.JSON"],
        )

    def _reset_scene(self):
        name = self.data["selected_scene"]
        self._confirm("Restablecer escena", f"¿Borrar páginas y teclas de «{name}»?", self._do_reset_scene, ok_text="Restablecer", destructive=True)

    def _do_reset_scene(self):
        name = self.data["selected_scene"]
        old = self.scene
        fresh = core.blank_scene(name)
        fresh["linked_app"] = old.get("linked_app", "")
        fresh["parent"] = old.get("parent", "")
        self.data["scenes"][name] = fresh
        core.save_profile(self.data)
        self._refresh_all()
        self._set_status("Escena restablecida")

    def _reset_all(self):
        self._confirm("Restablecer todo", "¿Borrar todas las escenas y configuraciones guardadas?", self._do_reset_all, ok_text="Restablecer todo", destructive=True)

    def _do_reset_all(self):
        self.data = core.defaults()
        self._set_autostart(False)
        core.save_profile(self.data)
        self._refresh_all()
        self._set_status("Todo restablecido")

    def _open_profile(self):
        core.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(["xdg-open", str(core.CONFIG_DIR)])

    def _set_autostart(self, enabled):
        path = Path.home() / ".config" / "autostart" / "mirabox-control.desktop"
        if enabled:
            path.parent.mkdir(parents=True, exist_ok=True)
            parent = Path(__file__).resolve().parent
            command = shutil.which("mirabox-control") or f'"{sys.executable}" "{parent}/app.py"'
            path.write_text(
                "[Desktop Entry]\nType=Application\nName=MiraBox Control\nExec=" + command + "\nX-GNOME-Autostart-enabled=true\n",
                encoding="utf-8",
            )
        else:
            try:
                path.unlink(missing_ok=True)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # config lifecycle / settings
    # ------------------------------------------------------------------
    def _make_dialog_window(self, title, width, height, min_w=None, min_h=None):
        win = Adw.Window(title=title)
        win.set_default_size(width, height)
        if min_w is not None and min_h is not None:
            win.set_size_request(min_w, min_h)
        win.set_transient_for(self.win)
        win.set_modal(True)
        outer = _box()
        header = Adw.HeaderBar()
        header.set_title_widget(Adw.WindowTitle(title=title, subtitle=""))
        outer.append(header)
        win.set_content(outer)
        return win, outer

    def _open_settings(self):
        settings = self.data["settings"]
        win, outer = self._make_dialog_window(f"{core.APP_NAME} · Ajustes", 540, 560, 480, 460)

        shell = _box(spacing=14)
        shell.set_margin_top(16)
        shell.set_margin_bottom(16)
        shell.set_margin_start(18)
        shell.set_margin_end(18)

        # === GENERAL ===
        shell.append(_heading_caps("GENERAL"))
        start_on_login = Gtk.CheckButton(active=bool(settings.get("start_on_login", False)))
        start_on_login.set_label("Iniciar al entrar en Ubuntu")
        start_on_login.add_css_class("settings-check")
        shell.append(start_on_login)
        start_minimized = Gtk.CheckButton(active=bool(settings.get("start_minimized", False)))
        start_minimized.set_label("Iniciar minimizada")
        start_minimized.add_css_class("settings-check")
        shell.append(start_minimized)

        shell.append(_heading_caps("CARPETA DE CONFIGURACIÓN"))
        config_path = _label(str(core.CONFIG_DIR), cls="config-path")
        config_path.set_xalign(0.0)
        config_path.set_wrap(True)
        shell.append(config_path)
        actions = _box(horizontal=True, spacing=6)
        actions.append(_button("Abrir perfil", self._open_profile, cls="tonal"))
        shell.append(actions)
        rest = _box(horizontal=True, spacing=6)
        rest.append(_button("Restablecer escena", lambda: self._reset_scene(), cls="tonal"))
        rest.append(_button("Restablecer todo", lambda: self._reset_all(), cls="danger"))
        shell.append(rest)

        # === DISPOSITIVO ===
        shell.append(_heading_caps("DISPOSITIVO"))
        firmware = "—"
        serial = "—"
        if self.device:
            try:
                firmware = getattr(self.device, "firmware_version", None) or "—"
                serial = getattr(self.device, "serial_number", None) or "—"
            except Exception:
                pass
        device_row = _box(horizontal=True, spacing=10)
        device_row.append(_label("MiraBox 293S", cls="scene-heading"))
        device_row.append(_label(DEVICE_SUBTITLE, cls="help-caption"))
        shell.append(device_row)

        info_line = _label(f"Firmware: {firmware}" if self.device else "No conectado", cls="settings-note")
        info_line.set_xalign(0.0)
        shell.append(info_line)
        serial_line = _label(f"Número de serie: {serial}" if self.device else "—", cls="settings-note")
        serial_line.set_xalign(0.0)
        shell.append(serial_line)

        brightness_row = _box(horizontal=True, spacing=12)
        brightness_row.append(_label("Brillo LCD", cls="field-label"))
        brightness_adj = Gtk.Adjustment.new(
            float(settings.get("brightness", 80)), 0, 100, 1, 10, 10
        )
        brightness_scale = Gtk.Scale(adjustment=brightness_adj, draw_value=True)
        brightness_scale.set_hexpand(True)
        brightness_scale.set_valign(Gtk.Align.CENTER)
        brightness_scale.connect("value-changed", lambda *_a: self.set_brightness(brightness_scale.get_value()))
        brightness_row.append(brightness_scale)
        shell.append(brightness_row)
        shell.append(_button("Cambiar logo de arranque…", self._change_boot_logo, cls="tonal"))

        note = _label("Este modelo no tiene panel táctil. El SDK no incluye actualización de firmware ni apagado temporizado.", cls="settings-note")
        note.set_xalign(0.0)
        note.set_wrap(True)
        shell.append(note)

        # === ESTILO ===
        shell.append(_heading_caps("ESTILO"))
        show_titles = Gtk.CheckButton(active=bool(settings.get("show_titles", True)))
        show_titles.set_label("Mostrar títulos sobre iconos")
        show_titles.add_css_class("settings-check")
        shell.append(show_titles)

        shell.append(_label("Posición del título", cls="field-label"))
        pos_store = Gio.ListStore.new(Gtk.StringObject)
        pos_store.append(Gtk.StringObject.new("Top"))
        pos_store.append(Gtk.StringObject.new("Bottom"))
        pos_dropdown = Gtk.DropDown(model=pos_store)
        pos_dropdown.set_selected(0 if settings.get("title_position", "Bottom") == "Top" else 1)
        shell.append(pos_dropdown)

        shell.append(_label("Tamaño de letra (8–18)", cls="field-label"))
        font_adj = Gtk.Adjustment.new(float(settings.get("font_size", 11)), 8, 18, 1, 1, 1)
        font_spin = Gtk.SpinButton(adjustment=font_adj, digits=0)
        font_spin.set_size_request(110, -1)
        shell.append(font_spin)

        # === ACTUALIZACIONES ===
        shell.append(_heading_caps("ACTUALIZACIONES"))
        mode_label = "código fuente (Git)" if core.is_git_checkout() else "paquete .deb (GitHub Releases)"
        ver_line = _label(f"Versión actual: v{core.get_app_version()} · {mode_label}", cls="settings-note")
        ver_line.set_xalign(0.0)
        shell.append(ver_line)
        auto_updates = Gtk.CheckButton(active=bool(settings.get("auto_check_updates", True)))
        auto_updates.set_label("Buscar actualizaciones automáticamente")
        auto_updates.add_css_class("settings-check")
        shell.append(auto_updates)
        upd_row = _box(horizontal=True, spacing=6)
        upd_row.append(_button("Buscar actualizaciones ahora", lambda: self._start_update_check(manual=True), cls="tonal"))
        upd_row.append(_button("Ver releases", lambda: webbrowser.open(core.RELEASES_URL), cls="ghost-btn"))
        shell.append(upd_row)

        # === SAVE ===
        spacer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        spacer.set_vexpand(True)
        shell.append(spacer)
        save_button = _button("Guardar ajustes", lambda: self._save_settings(
            start_on_login.get_active(),
            start_minimized.get_active(),
            show_titles.get_active(),
            pos_dropdown.get_selected_item().get_string() if pos_dropdown.get_selected() >= 0 else "Bottom",
            int(font_spin.get_value()),
            auto_updates.get_active(),
            win,
        ), cls="primary")
        save_button.set_halign(Gtk.Align.END)
        shell.append(save_button)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_vexpand(True)
        scrolled.set_hexpand(True)
        scrolled.set_child(shell)
        outer.append(scrolled)
        win.present()

    def _save_settings(self, start_on_login, start_minimized, show_titles, title_position, font_size, auto_check_updates, win):
        self.data["settings"]["start_on_login"] = start_on_login
        self.data["settings"]["start_minimized"] = start_minimized
        self.data["settings"]["show_titles"] = show_titles
        self.data["settings"]["title_position"] = title_position
        self.data["settings"]["font_size"] = max(8, min(18, font_size))
        self.data["settings"]["auto_check_updates"] = auto_check_updates
        self._set_autostart(start_on_login)
        core.save_profile(self.data)
        self._refresh_keys()
        self._schedule_upload()
        self._set_status("Ajustes guardados")
        try:
            win.destroy()
        except Exception:
            pass

    def _change_boot_logo(self):
        if not self.device:
            self._show_info("Dispositivo desconectado", "Conecta el MiraBox antes de cambiar el logo.")
            return

        def on_pick(path):
            self._confirm(
                "Escribir logo en el MiraBox",
                "El logo se guarda en la memoria del dispositivo. Usa una imagen fija. ¿Continuar?",
                lambda: self._write_boot_logo(path),
                ok_text="Escribir logo",
            )

        self._open_file_dialog(
            "Seleccionar logo de arranque",
            on_pick,
            filter_name="Imágenes (PNG, JPG, WebP, BMP)",
            patterns=["*.png", "*.PNG", "*.jpg", "*.JPG", "*.jpeg", "*.JPEG", "*.webp", "*.WEBP", "*.bmp", "*.BMP"],
        )

    def _write_boot_logo(self, path):
        if not self.device:
            self._show_info("Dispositivo desconectado", "Conecta el MiraBox antes de cambiar el logo.")
            return
        try:
            if core.boot_logo(self.device, path):
                self._set_status("Logo de arranque actualizado")
            else:
                self._show_info("No se pudo actualizar", "El dispositivo no confirmó el logo.")
        except Exception as exc:
            self._show_info("No se pudo actualizar", str(exc))

    # ------------------------------------------------------------------
    # presets dialog
    # ------------------------------------------------------------------
    def _open_presets(self):
        win, outer = self._make_dialog_window("Presets populares", 880, 620, 740, 500)

        shell = _box(spacing=10)
        shell.set_margin_top(14)
        shell.set_margin_bottom(14)
        shell.set_margin_start(16)
        shell.set_margin_end(16)
        shell.set_hexpand(True)
        shell.set_vexpand(True)

        desc_top = _label(
            "Elige una distribución de teclas. Se creará como una escena nueva y podrás editar cada acción después.",
            cls="help-caption",
        )
        desc_top.set_xalign(0.0)
        shell.append(desc_top)

        content = _box(horizontal=True, spacing=12)
        content.set_hexpand(True)
        content.set_vexpand(True)

        left = _box(spacing=6)
        left.add_css_class("panel")
        left.set_size_request(280, -1)
        left.set_hexpand(False)
        left.set_vexpand(True)
        left.append(_heading_caps("CONFIGURACIONES"))

        preset_list = Gtk.ListBox()
        preset_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        preset_list.set_hexpand(True)
        preset_list.set_vexpand(True)
        preset_scroll = Gtk.ScrolledWindow()
        preset_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        preset_scroll.set_hexpand(True)
        preset_scroll.set_vexpand(True)
        preset_scroll.set_child(preset_list)
        left.append(preset_scroll)

        right = _box(spacing=8)
        right.add_css_class("panel")
        right.set_hexpand(True)
        right.set_vexpand(True)

        self._preset_title_widget = _label("", cls="win-title")
        self._preset_title_widget.set_xalign(0.0)
        right.append(self._preset_title_widget)

        self._preset_desc_widget = _label("", cls="preset-desc")
        self._preset_desc_widget.set_xalign(0.0)
        self._preset_desc_widget.set_wrap(True)
        right.append(self._preset_desc_widget)

        self._preset_req_widget = _label("", cls="req-chip")
        self._preset_req_widget.set_halign(Gtk.Align.START)
        self._preset_req_widget.set_xalign(0.0)
        right.append(self._preset_req_widget)

        right.append(_heading_caps("VISTA PREVIA · 5 × 3"))

        preview = Gtk.Grid()
        preview.set_column_spacing(4)
        preview.set_row_spacing(4)
        preview.set_margin_top(4)
        right.append(preview)

        self._preset_cells = []
        self._preset_icons = []
        for i in range(1, KEYS + 1):
            cell = _box(spacing=2)
            cell.add_css_class("preview-cell")
            cell.set_size_request(96, 72)
            cell.set_margin_top(4)
            cell.set_margin_bottom(4)

            num = _label(f"{i:02d}", cls="preview-num")
            num.set_halign(Gtk.Align.START)
            icon = Gtk.Image()
            icon.set_size_request(28, 28)
            cell.append(num)
            cell.append(icon)
            label_widget = _label("", cls="preview-label")
            label_widget.set_wrap(True)
            label_widget.set_halign(Gtk.Align.CENTER)
            label_widget.set_xalign(0.5)
            cell.append(label_widget)

            preview.attach(cell, (i - 1) % 5, (i - 1) // 5, 1, 1)
            self._preset_icons.append(icon)
            self._preset_cells.append(label_widget)

        # fill the cells with a preview effect before selection
        content.append(left)
        content.append(right)
        shell.append(content)

        buttons = _box(horizontal=True, spacing=8)
        buttons.set_margin_top(10)
        buttons.append(_button("Cancelar", win.destroy, cls="tonal"))
        sp = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        sp.set_hexpand(True)
        buttons.append(sp)
        buttons.append(_button("Crear escena con este preset", lambda: self._apply_preset(self._preset_index, win), cls="primary"))
        shell.append(buttons)

        for index, item in enumerate(PRESETS):
            row = Gtk.ListBoxRow()
            row.add_css_class("preset-row")
            content_row = _box(spacing=2)
            content_row.append(_label(item["name"], cls="preset-name"))
            desc = _label(item["description"], cls="preset-desc")
            desc.set_wrap(True)
            content_row.append(desc)
            row.set_child(content_row)
            drag = Gtk.DragSource(actions=Gdk.DragAction.COPY)
            drag.connect("prepare", lambda *_a, i=index: self._on_preset_drag(i))
            row.add_controller(drag)
            preset_list.append(row)

        preset_list.connect("selected-rows-changed", lambda *_a: self._on_preset_selected(preset_list))
        if len(PRESETS):
            self._select_preset(0, preset_list)
        self._refresh_preset_view(0)

        outer.append(shell)
        win.present()

    def _select_preset(self, index, listbox):
        for i, row in enumerate(list(self._iter_children(listbox))):
            if i == index:
                try:
                    listbox.select_row(row)
                except Exception:
                    pass
                break
        self._preset_index = index
        self._refresh_preset_view(index)

    def _iter_children(self, listbox):
        child = listbox.get_first_child()
        while child is not None:
            yield child
            child = child.get_next_sibling()

    def _on_preset_drag(self, index):
        self._preset_index = index
        return Gdk.ContentProvider.new_union([])

    def _on_preset_selected(self, listbox):
        selected = listbox.get_selected_row()
        if selected is None:
            return
        index = None
        for i, row in enumerate(list(self._iter_children(listbox))):
            if row is selected:
                index = i
                break
        if index is None:
            return
        self._preset_index = index
        self._refresh_preset_view(index)

    def _refresh_preset_view(self, index):
        item = PRESETS[index]
        self._preset_title_widget.set_text(item["name"])
        self._preset_desc_widget.set_text(item["description"])
        self._preset_req_widget.set_text("Aplicaciones: " + item["requirements"])
        actions = item["actions"]
        for i, cell_label in enumerate(self._preset_cells, start=1):
            action = actions.get(i)
            if action:
                cell_label.set_text(action[0])
                icon_key = PRESET_ICONS.get(action[0].casefold(), "")
                icon_path = ASSET_DIR / f"{icon_key}.png" if icon_key else None
                if icon_path and icon_path.is_file():
                    self._preset_icons[i - 1].set_from_file(str(icon_path))
                    self._preset_icons[i - 1].set_visible(True)
                else:
                    self._preset_icons[i - 1].set_visible(False)
            else:
                cell_label.set_text("—")
                self._preset_icons[i - 1].set_visible(False)

    def _apply_preset(self, index, win):
        template = PRESETS[index]
        base = template["name"]
        name = base
        suffix = 2
        while name in self.data["scenes"]:
            name = f"{base} ({suffix})"
            suffix += 1
        scene = core.blank_scene(name)
        for key, (label, kind, value) in template["actions"].items():
            icon_name = PRESET_ICONS.get(label.casefold(), "")
            icon_path = ASSET_DIR / f"{icon_name}.png" if icon_name else None
            scene["pages"][0]["keys"][str(key)] = {
                "label": label,
                "kind": kind,
                "value": value,
                "icon": str(icon_path) if icon_path and icon_path.is_file() else "",
            }
        scene["preset"] = template["name"]
        self.data["scenes"][name] = scene
        self.data["selected_scene"] = name
        core.save_profile(self.data)
        self._refresh_all()
        self._set_status(f"Preset creado: {name}")
        try:
            win.destroy()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Operation Flow dialog
    # ------------------------------------------------------------------
    def _open_flow_dialog(self):
        item = self.keys[str(self.selected_key)]
        win, outer = self._make_dialog_window("Operation Flow", 560, 420)

        shell = _box(spacing=10)
        shell.set_margin_top(16)
        shell.set_margin_bottom(16)
        shell.set_margin_start(18)
        shell.set_margin_end(18)
        shell.set_hexpand(True)
        shell.set_vexpand(True)

        hint = _label("Una acción por línea: app:comando · url:https://… · hotkey:ctrl+s · text:mensaje", cls="help-caption")
        hint.set_xalign(0.0)
        shell.append(hint)

        buffer = Gtk.TextBuffer()
        buffer.set_text(item.get("value", ""))
        text_view = Gtk.TextView(buffer=buffer)
        text_view.add_css_class("flow-text")
        text_view.set_hexpand(True)
        text_view.set_vexpand(True)
        shell.append(text_view)

        buttons = _box(horizontal=True, spacing=8)
        buttons.append(_button("Cancelar", win.destroy, cls="tonal"))
        sp = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        sp.set_hexpand(True)
        buttons.append(sp)
        buttons.append(_button("Guardar flujo", lambda: self._save_flow(buffer, win), cls="primary"))
        shell.append(buttons)

        outer.append(shell)
        win.present()

    def _save_flow(self, buffer, win):
        value = buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter())
        self.keys[str(self.selected_key)]["value"] = value
        core.save_profile(self.data)
        self._refresh_properties()
        self._refresh_keys()
        self._schedule_upload()
        self._set_status("Operation Flow guardado")
        try:
            win.destroy()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # modal dialogs
    # ------------------------------------------------------------------
    def _show_info(self, title, text):
        win, outer = self._make_dialog_window(title, 380, 180)

        shell = _box(spacing=14)
        shell.set_margin_top(16)
        shell.set_margin_bottom(16)
        shell.set_margin_start(18)
        shell.set_margin_end(18)
        shell.set_vexpand(True)

        msg = _label(text, cls="settings-note")
        msg.set_wrap(True)
        msg.set_xalign(0.0)
        msg.set_vexpand(True)
        shell.append(msg)

        ok_button = _button("Aceptar", win.destroy, cls="primary")
        ok_button.set_halign(Gtk.Align.END)
        shell.append(ok_button)
        outer.append(shell)
        win.present()

    def _confirm(self, title, text, on_ok, ok_text="Confirmar", destructive=False):
        win, outer = self._make_dialog_window(title, 400, 190)

        shell = _box(spacing=14)
        shell.set_margin_top(16)
        shell.set_margin_bottom(16)
        shell.set_margin_start(18)
        shell.set_margin_end(18)
        shell.set_vexpand(True)

        msg = _label(text, cls="settings-note")
        msg.set_wrap(True)
        msg.set_xalign(0.0)
        msg.set_vexpand(True)
        shell.append(msg)

        buttons = _box(horizontal=True, spacing=8)
        buttons.append(_button("Cancelar", win.destroy, cls="tonal"))
        sp = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        sp.set_hexpand(True)
        buttons.append(sp)

        ok = _button(ok_text, lambda: None, cls="danger" if destructive else "primary")

        def do_ok():
            try:
                on_ok()
            except Exception:
                pass
            try:
                win.destroy()
            except Exception:
                pass

        ok.connect("clicked", lambda *_a: do_ok())
        buttons.append(ok)
        shell.append(buttons)
        outer.append(shell)
        win.present()

    def _prompt(self, title, placeholder, initial, ok_text, on_ok):
        win, outer = self._make_dialog_window(title, 380, 180)

        shell = _box(spacing=12)
        shell.set_margin_top(16)
        shell.set_margin_bottom(16)
        shell.set_margin_start(18)
        shell.set_margin_end(18)
        shell.set_vexpand(True)

        entry = Gtk.Entry()
        entry.set_placeholder_text(placeholder)
        entry.set_text(initial or "")
        shell.append(entry)

        buttons = _box(horizontal=True, spacing=8)
        buttons.append(_button("Cancelar", win.destroy, cls="tonal"))
        sp = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        sp.set_hexpand(True)
        buttons.append(sp)

        ok_button = _button(ok_text, lambda: None, cls="primary")

        def do_ok():
            value = entry.get_text().strip()
            try:
                win.destroy()
            except Exception:
                pass
            try:
                on_ok(value)
            except Exception:
                pass

        ok_button.connect("clicked", lambda *_a: do_ok())
        buttons.append(ok_button)
        shell.append(buttons)

        entry.connect("activate", lambda *_a: do_ok())

        outer.append(shell)
        win.present()
        GLib.timeout_add(100, lambda: entry.grab_focus() and False)

    # ------------------------------------------------------------------
    # library assignment
    # ------------------------------------------------------------------
    def _assign_selected_row(self):
        selected = self.library_list.get_selected_row()
        if selected is None:
            return
        index = None
        for i, row in enumerate(list(self._iter_children(self.library_list))):
            if row is selected:
                index = i
                break
        if index is None or index >= len(self.visible_functions):
            return
        self._assign_function(*self.visible_functions[index])

    def _assign_function(self, group, label, kind):
        item = self.keys[str(self.selected_key)]
        item["kind"] = kind
        if kind == "folder":
            self._prompt("Crear carpeta", "Nombre de la carpeta:", "", "Crear",
                         lambda name: self._finalize_folder(name, item, label))
            return
        elif kind == "back_scene":
            item["value"] = self.scene.get("parent", "")
        core.save_profile(self.data)
        self._refresh_properties()
        self._refresh_keys()
        self._schedule_upload()
        self._set_status(f"{label} asignada a tecla {self.selected_key}")
        if kind == "sequence":
            self._open_flow_dialog()
        if kind in ("app", "url", "hotkey", "text", "page_go", "scene"):
            self.value_entry.grab_focus()

    def _finalize_folder(self, name, item, label):
        name = name.strip()
        if not name:
            item["kind"] = "none"
            core.save_profile(self.data)
            self._refresh_properties()
            return
        if name in self.data["scenes"]:
            self._show_info("Nombre ocupado", "Ya hay una escena o carpeta con ese nombre.")
            item["kind"] = "none"
            core.save_profile(self.data)
            self._refresh_properties()
            return
        folder = core.blank_scene(name)
        folder["parent"] = self.data["selected_scene"]
        self.data["scenes"][name] = folder
        item["value"] = name
        core.save_profile(self.data)
        self._refresh_properties()
        self._refresh_keys()
        self._schedule_upload()
        self._set_status(f"{label} asignada a tecla {self.selected_key}")

    # ------------------------------------------------------------------
    # close / shutdown
    # ------------------------------------------------------------------
    def _on_close(self, *_args):
        self._close_device()
        return False


def main():
    app = Adw.Application(application_id="com.mirabox.control")
    ui = MiraBoxApp(app)
    app.connect("activate", lambda _a: ui.start())
    app.connect("shutdown", lambda _a: ui._on_shutdown())
    return app.run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
