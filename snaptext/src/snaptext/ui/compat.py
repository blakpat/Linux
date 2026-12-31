"""Compatibility shims for older GTK / Libadwaita stacks.

SnapText targets GNOME 45+ (libadwaita ≥ 1.4, GTK ≥ 4.10), but can run on
Pop!_OS 22.04 / Ubuntu 22.04 (libadwaita 1.1, GTK 4.6). This module provides
minimal drop-in replacements for the widgets/APIs that are missing there.

Nothing here is wired into the normal (modern) path: on newer systems the
original app code keeps working, and the shims are only used by the UI modules
when the modern widgets are absent.
"""

from __future__ import annotations

import os

from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk


# ─────────────────────────────────────────────────────────────────────────────
# Toolbar shim (replaces Adw.ToolbarView, libadwaita ≥ 1.4)
# ─────────────────────────────────────────────────────────────────────────────

class ToolbarShim(Gtk.Box):
    """Vertical box with a header bar above a content child.

    Mirrors the small subset of Adw.ToolbarView used by main_window.py:
    ``add_top_bar(header)`` and ``set_content(child)``.
    """

    def __init__(self) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)

    def add_top_bar(self, header) -> None:
        self.append(header)

    def set_content(self, child) -> None:
        self.append(child)


# ─────────────────────────────────────────────────────────────────────────────
# Split view shim (replaces Adw.OverlaySplitView, libadwaita ≥ 1.4)
# ─────────────────────────────────────────────────────────────────────────────

class SimpleSplitView(Gtk.Box):
    """Simple sidebar + content split with a show/hide toggle."""

    show_sidebar = GObject.Property(
        type=bool,
        default=True,
        flags=GObject.ParamFlags.READABLE | GObject.ParamFlags.WRITABLE,
    )

    def __init__(self, sidebar_width: int = 280) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self._sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._sidebar.set_size_request(sidebar_width, -1)
        self._sidebar.set_vexpand(True)
        self._sidebar.set_hexpand(False)
        self._content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._content.set_vexpand(True)
        self._content.set_hexpand(True)
        self.append(self._sidebar)
        self.append(self._content)
        self.connect('notify::show-sidebar', self._apply_visibility)

    # API used by main_window.py
    def set_sidebar(self, widget) -> None:
        self._replace_child(self._sidebar, widget)

    def set_content(self, widget) -> None:
        self._replace_child(self._content, widget)

    def _replace_child(self, box, widget) -> None:
        old = box.get_first_child()
        if old is not None:
            old.unparent()
        box.append(widget)

    def get_sidebar(self):
        return self._sidebar.get_first_child()

    def get_content(self):
        return self._content.get_first_child()

    def set_min_sidebar_width(self, value: int) -> None:
        self._sidebar.set_size_request(value, -1)

    def set_max_sidebar_width(self, value: int) -> None:
        # Gtk.Box has no max-size-request API; keep as no-op for compatibility.
        _ = value

    def set_sidebar_width_fraction(self, fraction: float) -> None:
        pass  # fixed width; kept for API compat

    def set_collapsed(self, collapsed: bool) -> None:
        self.show_sidebar = not collapsed

    def get_collapsed(self) -> bool:
        return not self.show_sidebar

    def set_show_sidebar(self, value: bool) -> None:
        self.show_sidebar = bool(value)

    def get_show_sidebar(self) -> bool:
        return self.show_sidebar

    def _apply_visibility(self, *_args) -> None:
        self._sidebar.set_visible(self.show_sidebar)


# ─────────────────────────────────────────────────────────────────────────────
# Dialog shim (replaces Adw.Dialog, libadwaita ≥ 1.4)
# ─────────────────────────────────────────────────────────────────────────────

class DialogShim(Gtk.Window):
    """Modal window replacing Adw.Dialog."""

    def __init__(self, title: str | None = None, width: int | None = None, height: int | None = None) -> None:
        super().__init__()
        self.set_modal(True)
        self.set_resizable(False)
        if title:
            self.set_title(title)
        if width:
            self.set_default_size(width, -1)
        if height:
            self.set_default_size(-1, height)

    def set_content_width(self, value: int) -> None:
        self.set_default_size(value, -1)

    def set_content_height(self, value: int) -> None:
        self.set_default_size(-1, value)

    def present(self, parent=None) -> None:
        if parent is not None:
            self.set_transient_for(parent)
            self.set_modal(True)
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect('key-pressed', self._on_dialog_key_pressed)
        self.add_controller(key_ctrl)
        self.show()
        # make sure the recording-capable dialog receives keyboard focus
        GLib.idle_add(self.grab_focus)

    def _on_dialog_key_pressed(self, _controller, keyval, _keycode, _state) -> bool:
        if keyval == Gdk.Key.Escape:
            self.close()
            return True
        return False


# ─────────────────────────────────────────────────────────────────────────────
# Preferences dialog shim (replaces Adw.PreferencesDialog, libadwaita ≥ 1.4)
# ─────────────────────────────────────────────────────────────────────────────

class PreferencesDialog(Gtk.Window):
    """Window hosting a preferences page/group tree with a native close header bar."""

    def __init__(self, title: str = 'Preferencias', width: int = 560, height: int = 620) -> None:
        self._close_callbacks: list = []
        super().__init__()
        self.set_modal(True)
        self.set_resizable(True)
        self.set_title(title)
        self.set_default_size(width, height)

        header = Adw.HeaderBar()
        header.set_show_end_title_buttons(True)
        header.set_title_widget(Adw.WindowTitle.new(title, ''))
        close_btn = Gtk.Button(label='Cerrar')
        close_btn.connect('clicked', lambda *_: self.close())
        header.pack_start(close_btn)
        self.set_titlebar(header)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect('key-pressed', self._on_key_pressed)
        self.add_controller(key_ctrl)

        self.connect('close-request', self._on_close_request)

    def add(self, page) -> None:
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_vexpand(True)
        scroller.set_child(page)
        self.set_child(scroller)

    def _on_key_pressed(self, _controller, keyval, _keycode, _state) -> bool:
        if keyval == Gdk.Key.Escape:
            self.close()
            return True
        return False

    def present(self, parent=None) -> None:
        if parent is not None:
            self.set_transient_for(parent)
            self.set_modal(True)
        self.show()

    def get_root(self):
        return self.get_transient_for() or self

    def connect(self, detailed_signal, callback, *args):
        # allow the app code to keep using dialog.connect("closed", cb)
        if detailed_signal == 'closed':
            self._close_callbacks.append(callback)
            return 0
        return super().connect(detailed_signal, callback, *args)

    def _on_close_request(self, *_args):
        for cb in self._close_callbacks:
            cb()
        return False  # let the window close normally


# ─────────────────────────────────────────────────────────────────────────────
# Switch row shim (replaces Adw.SwitchRow, libadwaita ≥ 1.4)
# ─────────────────────────────────────────────────────────────────────────────

class SwitchRow(Adw.ActionRow):
    """Action row with a toggle switch suffix."""

    active = GObject.Property(
        type=bool,
        default=False,
        flags=GObject.ParamFlags.READABLE | GObject.ParamFlags.WRITABLE,
    )

    def __init__(self, title: str = '', subtitle: str = '') -> None:
        super().__init__()
        self._switch = Gtk.Switch()
        self._switch.set_valign(Gtk.Align.CENTER)
        self._switch.connect('notify::active', self._on_switch_notify)
        self.add_suffix(self._switch)
        self.set_activatable_widget(self._switch)
        if title:
            self.set_title(title)
        if subtitle:
            self.set_subtitle(subtitle)
        self._applying = False

    def _on_switch_notify(self, *_args) -> None:
        if self._applying:
            return
        # user toggled the switch -> emit notify::active on the row itself
        self.active = bool(self._switch.get_active())

    def get_active(self) -> bool:
        return bool(self.active)

    def set_active(self, value: bool) -> None:
        value = bool(value)
        if bool(self._switch.get_active()) == value and bool(self.active) == value:
            return
        self._applying = True
        try:
            self._switch.set_active(value)
        finally:
            self._applying = False
        self.active = value

    def set_subtitle_lines(self, lines: int) -> None:
        self._switch.set_valign(Gtk.Align.CENTER)


# ─────────────────────────────────────────────────────────────────────────────
# Alert dialog shim (replaces Adw.AlertDialog, libadwaita ≥ 1.4)
# ─────────────────────────────────────────────────────────────────────────────

class AlertDialog(Gtk.Window):
    """Minimal modal confirm dialog."""

    def __init__(self, title: str = '', body: str = '') -> None:
        super().__init__()
        self.set_modal(True)
        self.set_resizable(False)
        self.set_default_size(420, -1)
        self._title = title
        self._body = body
        self._responses: list[tuple[str, str]] = []
        self._buttons: dict[str, Gtk.Button] = {}
        self._close_response = None
        self._default_response = None
        self._close_callbacks: list = []

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.set_margin_top(20)
        root.set_margin_bottom(20)
        root.set_margin_start(22)
        root.set_margin_end(22)

        if self._title:
            title_label = Gtk.Label(label=self._title, wrap=True, justify=Gtk.Justification.CENTER, xalign=0.5)
            title_label.add_css_class('heading')
            title_label.set_margin_top(6)
            root.append(title_label)

        if self._body:
            body_label = Gtk.Label(label=self._body, wrap=True, justify=Gtk.Justification.CENTER, xalign=0.5)
            body_label.add_css_class('dim-label')
            root.append(body_label)

        self._buttons_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self._buttons_box.set_halign(Gtk.Align.CENTER)
        root.append(self._buttons_box)

        self.set_child(root)

    # API mirror
    @classmethod
    def new(cls, title, body):
        return cls(title=title, body=body)

    def add_response(self, response_id: str, label: str) -> None:
        self._responses.append((response_id, label))
        btn = Gtk.Button(label=label)
        btn.connect('clicked', lambda *_: self._respond(response_id))
        self._buttons[response_id] = btn
        self._buttons_box.append(btn)

    def set_response_appearance(self, response_id: str, appearance=None) -> None:
        # appearance is an Adw.ResponseAppearance; treat any destructive mark as a red button
        btn = self._buttons.get(response_id)
        if btn is not None:
            btn.add_css_class('destructive-action')

    def set_default_response(self, response_id: str) -> None:
        self._default_response = response_id

    def set_close_response(self, response_id: str) -> None:
        self._close_response = response_id

    def connect(self, detailed_signal, callback, *args):
        if detailed_signal == 'response':
            self._close_callbacks.append(callback)
            return 0
        return super().connect(detailed_signal, callback, *args)

    def _respond(self, response_id: str) -> None:
        for cb in self._close_callbacks:
            cb(self, response_id)
        self.destroy()

    def present(self, parent=None) -> None:
        if parent is not None:
            self.set_transient_for(parent)
            self.set_modal(True)
        controller = Gtk.EventControllerKey()
        controller.connect('key-pressed', self._on_key_pressed)
        self.add_controller(controller)
        self.show()

    def _on_key_pressed(self, _controller, keyval, _keycode, state) -> bool:
        if keyval == Gdk.Key.Escape:
            if self._close_response:
                self._respond(self._close_response)
            else:
                self.destroy()
            return True
        return False


# ─────────────────────────────────────────────────────────────────────────────
# About dialog shim (replaces Adw.AboutDialog, libadwaita ≥ 1.4)
# ─────────────────────────────────────────────────────────────────────────────

class AboutDialog(Gtk.Window):
    """Minimal about window."""

    def __init__(self) -> None:
        super().__init__()
        self.set_modal(True)
        self.set_resizable(False)
        self.set_title('Acerca de SnapText')
        self.set_default_size(440, 360)
        self._website_url = ''

        header = Adw.HeaderBar()
        header.set_show_end_title_buttons(True)
        header.set_title_widget(Adw.WindowTitle.new('Acerca de SnapText', ''))
        self.set_titlebar(header)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect('key-pressed', lambda _c, kv, _kc, _st: (self.close(), True)[1] if kv == Gdk.Key.Escape else False)
        self.add_controller(key_ctrl)

        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        col.set_halign(Gtk.Align.CENTER)
        col.set_valign(Gtk.Align.CENTER)
        col.set_margin_top(28)
        col.set_margin_bottom(28)
        col.set_margin_start(24)
        col.set_margin_end(24)

        self._icon_img = Gtk.Image()
        self._icon_img.set_pixel_size(64)
        col.append(self._icon_img)

        self._name_label = Gtk.Label(label='')
        self._name_label.add_css_class('heading')
        col.append(self._name_label)

        self._version_label = Gtk.Label(label='')
        self._version_label.add_css_class('dim-label')
        col.append(self._version_label)

        self._comments_label = Gtk.Label(label='', wrap=True, justify=Gtk.Justification.CENTER, xalign=0.5)
        col.append(self._comments_label)

        self._license_label = Gtk.Label(label='')
        self._license_label.add_css_class('dim-label')
        col.append(self._license_label)

        self._website_btn = Gtk.Button(label='Sitio web')
        self._website_btn.add_css_class('flat')
        self._website_btn.connect('clicked', self._on_website_clicked)
        self._website_btn.set_visible(False)
        col.append(self._website_btn)

        self.set_child(col)

    def set_application_icon(self, icon_name: str) -> None:
        self._icon_img.set_from_icon_name(icon_name)

    def set_application_name(self, name: str) -> None:
        self._name_label.set_label(name)

    def set_version(self, version: str) -> None:
        self._version_label.set_label(f'v{version}' if version else '')

    def set_comments(self, comments: str) -> None:
        self._comments_label.set_label(comments)

    def set_website(self, url: str) -> None:
        self._website_url = url
        if url:
            self._website_btn.set_visible(True)
        else:
            self._website_btn.set_visible(False)

    def set_license_type(self, _license=None) -> None:
        self._license_label.set_label('Licencia: MIT')

    def _on_website_clicked(self, _button) -> None:
        if self._website_url:
            open_target(self._website_url)

    def present(self, parent=None) -> None:
        if parent is not None:
            self.set_transient_for(parent)
            self.set_modal(True)
        self.show()


# ─────────────────────────────────────────────────────────────────────────────
# File dialog helpers (replaces Gtk.FileDialog, GTK ≥ 4.10)
# ─────────────────────────────────────────────────────────────────────────────

def open_target(target: str) -> None:
    """Launch a URL or file via xdg-open (compatible with older GTK)."""
    import subprocess
    import shutil
    if shutil.which('xdg-open'):
        try:
            subprocess.Popen(['xdg-open', target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except OSError:
            pass
    print(f"Opening {target} (xdg-open unavailable)")


def open_image_dialog(parent, on_done) -> None:
    """Open an image file picker. ``on_done`` is called with the chosen path."""
    dialog = Gtk.FileChooserDialog(
        modal=True,
        title='Seleccionar imagen para OCR',
        action=Gtk.FileChooserAction.OPEN,
        transient_for=parent,
    )
    dialog.add_button('Cancelar', Gtk.ResponseType.CANCEL)
    dialog.add_button('Abrir', Gtk.ResponseType.ACCEPT)
    filter = Gtk.FileFilter()
    filter.set_name('Imágenes')
    for mime in ('image/png', 'image/jpeg', 'image/webp', 'image/bmp', 'image/tiff'):
        filter.add_mime_type(mime)
    dialog.add_filter(filter)
    dialog.connect('response', lambda dlg, resp: _close_file_dialog(dlg, resp, on_done))
    dialog.show()


def save_text_file_dialog(parent, on_done, initial_name: str | None = None) -> None:
    """Save a text file. ``on_done`` is called with the chosen path."""
    dialog = Gtk.FileChooserDialog(
        modal=True,
        title='Guardar texto extraído',
        action=Gtk.FileChooserAction.SAVE,
        transient_for=parent,
    )
    dialog.add_button('Cancelar', Gtk.ResponseType.CANCEL)
    dialog.add_button('Guardar', Gtk.ResponseType.ACCEPT)
    if initial_name is not None:
        # Gtk.FileChooserDialog (GTK 4.6) has no set_initial_name; set current name instead
        try:
            dialog.set_current_name(initial_name)
        except Exception:
            pass
    dialog.connect('response', lambda dlg, resp: _close_file_dialog(dlg, resp, on_done))
    dialog.show()


def select_folder_dialog(parent, on_done, current_dir: str | None = None) -> None:
    """Select a folder. ``on_done`` is called with the chosen path."""
    dialog = Gtk.FileChooserDialog(
        modal=True,
        title='Seleccionar carpeta de capturas',
        action=Gtk.FileChooserAction.SELECT_FOLDER,
        transient_for=parent,
    )
    dialog.add_button('Cancelar', Gtk.ResponseType.CANCEL)
    dialog.add_button('Seleccionar', Gtk.ResponseType.ACCEPT)
    if current_dir and os.path.isdir(current_dir):
        try:
            dialog.set_current_folder(Gio.File.new_for_path(current_dir))
        except Exception:
            pass
    dialog.connect('response', lambda dlg, resp: _close_file_dialog(dlg, resp, on_done))
    dialog.show()


def _close_file_dialog(dialog, response_id: Gtk.ResponseType, on_done) -> None:
    path = None
    if response_id == Gtk.ResponseType.ACCEPT:
        try:
            gfile = dialog.get_file()
            path = gfile.get_path() if gfile is not None else None
        except Exception:
            path = None
    dialog.destroy()
    if path:
        on_done(path)


# ─────────────────────────────────────────────────────────────────────────────
# Info banner shim (replaces Adw.Banner, libadwaita ≥ 1.4)
# ─────────────────────────────────────────────────────────────────────────────

class InfoBanner(Gtk.Box):
    """Simple inline info row with icon."""

    def __init__(self, text: str, icon: str = 'dialog-warning-symbolic') -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        super().add_css_class('info-banner')
        image = Gtk.Image.new_from_icon_name(icon)
        image.set_pixel_size(18)
        image.add_css_class('dim-label')
        self.append(image)
        label = Gtk.Label(label=text, wrap=True, xalign=0, justify=Gtk.Justification.LEFT)
        label.add_css_class('dim-label')
        self.append(label)

    def set_revealed(self, revealed: bool = True) -> None:
        self.set_visible(revealed)

