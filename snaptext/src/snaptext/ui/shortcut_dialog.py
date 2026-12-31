"""Interactive dialog to configure SnapText's GNOME global keyboard shortcut."""

from __future__ import annotations

from collections.abc import Callable

from gi.repository import Adw, Gdk, Gtk

from snaptext import shortcuts
from snaptext.ui.compat import DialogShim, InfoBanner


class ShortcutDialog(DialogShim):
    """Lets the user record, choose a preset, or clear the GNOME global shortcut."""

    def __init__(
        self,
        on_changed: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__()
        self.set_title("Atajo global de captura")
        self.set_content_width(490)
        self.set_content_height(680)

        self._on_changed = on_changed
        self._recording = False
        self._current_accel = shortcuts.get_shortcut()
        self._supported = shortcuts.is_gnome_shortcut_supported()

        self._build_ui()
        self._setup_key_controller()
        self._refresh_state()

    def _build_ui(self) -> None:
        header = Adw.HeaderBar()
        header.set_show_end_title_buttons(True)
        header.set_title_widget(Adw.WindowTitle.new("Atajo global de captura", ""))
        close_btn = Gtk.Button(label="Cerrar")
        close_btn.connect("clicked", lambda *_: self.close())
        header.pack_start(close_btn)
        self.set_titlebar(header)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(450)
        clamp.set_margin_top(10)
        clamp.set_margin_bottom(14)
        clamp.set_margin_start(18)
        clamp.set_margin_end(18)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        intro = Gtk.Label(
            label="Pulsa una combinación desde cualquier aplicación de Ubuntu/GNOME para capturar un área y copiar su texto automáticamente.",
            wrap=True,
            xalign=0,
        )
        intro.add_css_class("dim-label")
        root.append(intro)

        # Prominent keycap card
        self._keycap_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._keycap_box.add_css_class("shortcut-keycap-box")
        self._keycap_box.set_halign(Gtk.Align.FILL)

        self._keycap_caption = Gtk.Label(label="ATAJO ACTUAL")
        self._keycap_caption.add_css_class("caption-heading")
        self._keycap_caption.add_css_class("dim-label")
        self._keycap_box.append(self._keycap_caption)

        self._keycap_label = Gtk.Label(label="Sin atajo")
        self._keycap_label.add_css_class("shortcut-keycap-label")
        self._keycap_label.set_selectable(False)
        self._keycap_box.append(self._keycap_label)

        self._status_label = Gtk.Label(label="", wrap=True)
        self._status_label.add_css_class("caption")
        self._status_label.set_visible(False)
        self._keycap_box.append(self._status_label)

        root.append(self._keycap_box)

        # Record + clear action buttons
        actions_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        actions_row.set_halign(Gtk.Align.CENTER)

        self._record_btn = Gtk.ToggleButton()
        self._record_btn.add_css_class("suggested-action")
        self._record_btn.add_css_class("pill")
        rec_content = Adw.ButtonContent()
        rec_content.set_icon_name("input-keyboard-symbolic")
        rec_content.set_label("Grabar combinación")
        self._record_btn.set_child(rec_content)
        self._record_btn.connect("toggled", self._on_record_toggled)
        self._record_btn.set_sensitive(self._supported)
        actions_row.append(self._record_btn)

        self._clear_btn = Gtk.Button(label="Quitar atajo")
        self._clear_btn.add_css_class("destructive-action")
        self._clear_btn.add_css_class("flat")
        self._clear_btn.connect("clicked", self._on_clear_clicked)
        actions_row.append(self._clear_btn)

        root.append(actions_row)

        # Suggested presets group
        presets_group = Adw.PreferencesGroup()
        presets_group.set_title("Atajos rápidos sugeridos")
        presets_group.set_description("Haz clic en uno para activarlo inmediatamente en GNOME.")

        for accel, desc in shortcuts.PRESET_SHORTCUTS:
            row = Adw.ActionRow()
            row.set_title(shortcuts.format_accel_label(accel))
            row.set_subtitle(desc)

            use_btn = Gtk.Button(label="Usar")
            use_btn.set_valign(Gtk.Align.CENTER)
            use_btn.set_sensitive(self._supported)
            use_btn.connect("clicked", self._on_preset_clicked, accel)
            row.add_suffix(use_btn)
            row.set_activatable_widget(use_btn)
            presets_group.add(row)

        root.append(presets_group)

        if not self._supported:
            warn = InfoBanner("Atajos globales de GNOME no disponibles en esta sesión.")
            root.append(warn)
        else:
            note = Gtk.Label(
                label="Consejo: si el atajo coincide con uno del sistema (como Super+Shift+S), GNOME dará prioridad al atajo del sistema. Prueba Super+Shift+T o Ctrl+Alt+O.",
                wrap=True,
                xalign=0,
            )
            note.add_css_class("caption")
            note.add_css_class("dim-label")
            root.append(note)

        clamp.set_child(root)
        scrolled.set_child(clamp)
        self.set_child(scrolled)

    def _setup_key_controller(self) -> None:
        controller = Gtk.EventControllerKey()
        controller.connect("key-pressed", self._on_key_pressed)
        self.add_controller(controller)

    def _refresh_state(self) -> None:
        if self._recording:
            self._keycap_box.add_css_class("shortcut-recording")
            self._keycap_caption.set_label("ESCUCHANDO TECLAS…")
            self._keycap_label.set_label("Pulsa tu atajo (Esc para cancelar)")
            btn_content = self._record_btn.get_child()
            if isinstance(btn_content, Adw.ButtonContent):
                btn_content.set_label("Cancelar grabación")
        else:
            self._keycap_box.remove_css_class("shortcut-recording")
            self._keycap_caption.set_label("ATAJO ACTUAL")
            if self._current_accel:
                self._keycap_label.set_label(shortcuts.format_accel_label(self._current_accel))
            else:
                self._keycap_label.set_label("Sin atajo configurado")
            btn_content = self._record_btn.get_child()
            if isinstance(btn_content, Adw.ButtonContent):
                btn_content.set_label("Grabar combinación")

        self._clear_btn.set_sensitive(self._supported and bool(self._current_accel) and not self._recording)

    def _set_status(self, message: str, *, is_error: bool = False) -> None:
        self._status_label.set_label(message)
        self._status_label.set_visible(bool(message))
        self._status_label.remove_css_class("error")
        self._status_label.remove_css_class("success")
        if message:
            self._status_label.add_css_class("error" if is_error else "success")

    def _on_record_toggled(self, button: Gtk.ToggleButton) -> None:
        self._recording = button.get_active()
        if self._recording:
            self._set_status("Ejemplo: Super + Shift + T o Ctrl + Alt + O")
        self._refresh_state()

    def _apply_accel(self, accel: str) -> None:
        ok, message = shortcuts.set_shortcut(accel)
        if ok:
            self._current_accel = accel
            self._set_status(f"✓ {message}", is_error=False)
            if self._on_changed:
                self._on_changed(self._current_accel)
        else:
            self._set_status(message, is_error=True)

        if self._recording:
            self._recording = False
            self._record_btn.set_active(False)
        self._refresh_state()

    def _on_preset_clicked(self, _button: Gtk.Button, accel: str) -> None:
        self._apply_accel(accel)

    def _on_clear_clicked(self, _button: Gtk.Button) -> None:
        ok, message = shortcuts.clear_shortcut()
        if ok:
            self._current_accel = ""
            self._set_status(message, is_error=False)
            if self._on_changed:
                self._on_changed("")
        else:
            self._set_status(message, is_error=True)
        self._refresh_state()

    def _on_key_pressed(
        self,
        _controller: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        if not self._recording:
            return False

        accel, err = shortcuts.gdk_event_to_gnome_accel(keyval, state)
        if err == "cancel":
            self._recording = False
            self._record_btn.set_active(False)
            self._set_status("Grabación cancelada.", is_error=False)
            self._refresh_state()
            return True

        if accel is None and err is None:
            # Pure modifier key held down; keep waiting.
            return True

        if err is not None:
            self._set_status(err, is_error=True)
            return True

        assert accel is not None
        self._apply_accel(accel)
        return True
