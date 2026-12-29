"""Preferences dialog for SnapText."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from gi.repository import Adw, Gio, GLib, Gtk

from snaptext import CAPTURE_MODES, OCR_LANGUAGES, shortcuts
from snaptext.config import ConfigManager
from snaptext.ui.compat import PreferencesDialog as PreferencesDialogShim
from snaptext.ui.compat import SwitchRow, select_folder_dialog


class PreferencesDialog(PreferencesDialogShim):
    """Configures shortcuts, OCR language, formatting, clipboard, and folder watching."""

    def __init__(
        self,
        config_manager: ConfigManager,
        *,
        on_config_changed: Callable[[], None],
        on_open_shortcut_dialog: Callable[[], None],
    ) -> None:
        super().__init__()
        self.set_title("Preferencias")
        self._cfg_mgr = config_manager
        self._on_config_changed = on_config_changed
        self._on_open_shortcut_dialog = on_open_shortcut_dialog

        self._build_ui()

    def _build_ui(self) -> None:
        cfg = self._cfg_mgr.config
        page = Adw.PreferencesPage()
        page.set_title("General")
        try:
            page.set_icon_name("preferences-system-symbolic")
        except AttributeError:
            pass

        # Group 1: Global shortcut & window behavior
        shortcut_group = Adw.PreferencesGroup()
        shortcut_group.set_title("Atajo global y ventana")

        self._shortcut_row = Adw.ActionRow()
        self._shortcut_row.set_title("Atajo de captura en GNOME")
        self.refresh_shortcut_label()

        change_btn = Gtk.Button(label="Cambiar")
        change_btn.set_valign(Gtk.Align.CENTER)
        change_btn.connect("clicked", lambda *_: self._on_open_shortcut_dialog())
        self._shortcut_row.add_suffix(change_btn)
        self._shortcut_row.set_activatable_widget(change_btn)
        shortcut_group.add(self._shortcut_row)

        show_row = SwitchRow()
        show_row.set_title("Mostrar ventana tras capturar")
        show_row.set_subtitle("Recomendado en Wayland para garantizar que el portapapeles se actualice.")
        show_row.set_active(cfg.show_window_after_capture)
        show_row.connect("notify::active", self._bind_switch("show_window_after_capture"))
        shortcut_group.add(show_row)

        mode_row = Adw.ComboRow()
        mode_row.set_title("Modo de captura")
        mode_row.set_subtitle("Elige selección directa o mostrar el diálogo de opciones del sistema.")
        mode_row.set_model(Gtk.StringList.new([label for _, label in CAPTURE_MODES]))
        mode_idx = next(
            (idx for idx, (code, _) in enumerate(CAPTURE_MODES) if code == cfg.capture_mode),
            0,
        )
        mode_row.set_selected(mode_idx)
        mode_row.connect("notify::selected", self._on_capture_mode_selected)
        shortcut_group.add(mode_row)

        bg_row = SwitchRow()
        bg_row.set_title("Mantener en segundo plano al cerrar")
        bg_row.set_subtitle("Mantiene el modelo OCR cargado y la vigilancia de capturas activa.")
        bg_row.set_active(cfg.keep_in_background)
        bg_row.connect("notify::active", self._bind_switch("keep_in_background"))
        shortcut_group.add(bg_row)

        page.add(shortcut_group)

        # Group 2: OCR and text formatting
        ocr_group = Adw.PreferencesGroup()
        ocr_group.set_title("OCR y formato de texto")

        lang_row = Adw.ComboRow()
        lang_row.set_title("Idioma de reconocimiento")
        lang_row.set_subtitle("El modelo se guarda localmente y funciona sin internet.")
        lang_model = Gtk.StringList.new([label for _, label in OCR_LANGUAGES])
        lang_row.set_model(lang_model)
        current_idx = next(
            (idx for idx, (code, _) in enumerate(OCR_LANGUAGES) if code == cfg.ocr_language),
            0,
        )
        lang_row.set_selected(current_idx)
        lang_row.connect("notify::selected", self._on_language_selected)
        ocr_group.add(lang_row)

        auto_copy_row = SwitchRow()
        auto_copy_row.set_title("Copiar automáticamente al portapapeles")
        auto_copy_row.set_subtitle("Copia el texto extraído en cuanto termina el OCR.")
        auto_copy_row.set_active(cfg.auto_copy)
        auto_copy_row.connect("notify::active", self._bind_switch("auto_copy"))
        ocr_group.add(auto_copy_row)

        notify_row = SwitchRow()
        notify_row.set_title("Mostrar notificación del sistema")
        notify_row.set_subtitle("Muestra una vista previa rápida del texto copiado.")
        notify_row.set_active(cfg.notify_on_capture)
        notify_row.connect("notify::active", self._bind_switch("notify_on_capture"))
        ocr_group.add(notify_row)

        join_row = SwitchRow()
        join_row.set_title("Unir líneas en párrafos automáticamente")
        join_row.set_subtitle("Convierte saltos de línea duros en texto fluido al extraer.")
        join_row.set_active(cfg.join_lines)
        join_row.connect("notify::active", self._bind_switch("join_lines"))
        ocr_group.add(join_row)

        strip_row = SwitchRow()
        strip_row.set_title("Limpiar espacios sobrantes")
        strip_row.set_subtitle("Elimina espacios duplicados y líneas vacías excesivas.")
        strip_row.set_active(cfg.strip_whitespace)
        strip_row.connect("notify::active", self._bind_switch("strip_whitespace"))
        ocr_group.add(strip_row)

        page.add(ocr_group)

        # Group 3: Folder watcher automation
        watch_group = Adw.PreferencesGroup()
        watch_group.set_title("Automatización (carpeta de capturas)")

        watch_row = SwitchRow()
        watch_row.set_title("Detectar capturas nuevas automáticamente")
        watch_row.set_subtitle("Extrae texto cada vez que uses ImprPant y guardes una captura.")
        watch_row.set_active(cfg.watch_screenshots_dir)
        watch_row.connect("notify::active", self._bind_switch("watch_screenshots_dir"))
        watch_group.add(watch_row)

        self._dir_row = Adw.ActionRow()
        self._dir_row.set_title("Carpeta vigilada")
        self._dir_row.set_subtitle(cfg.watched_dir)
        self._dir_row.set_subtitle_lines(1)

        pick_btn = Gtk.Button(label="Elegir…")
        pick_btn.set_valign(Gtk.Align.CENTER)
        pick_btn.connect("clicked", self._on_pick_folder)
        self._dir_row.add_suffix(pick_btn)
        self._dir_row.set_activatable_widget(pick_btn)
        watch_group.add(self._dir_row)

        page.add(watch_group)
        self.add(page)

    def refresh_shortcut_label(self) -> None:
        accel = shortcuts.get_shortcut()
        if accel:
            self._shortcut_row.set_subtitle(shortcuts.format_accel_label(accel))
        else:
            self._shortcut_row.set_subtitle("Sin configurar")

    def _bind_switch(self, field_name: str):
        def _handler(row: SwitchRow, _pspec) -> None:
            self._cfg_mgr.update(**{field_name: row.get_active()})
            self._on_config_changed()

        return _handler

    def _on_language_selected(self, row: Adw.ComboRow, _pspec) -> None:
        idx = row.get_selected()
        if 0 <= idx < len(OCR_LANGUAGES):
            code = OCR_LANGUAGES[idx][0]
            self._cfg_mgr.update(ocr_language=code)
            self._on_config_changed()

    def _on_capture_mode_selected(self, row: Adw.ComboRow, _pspec) -> None:
        idx = row.get_selected()
        if 0 <= idx < len(CAPTURE_MODES):
            code = CAPTURE_MODES[idx][0]
            self._cfg_mgr.update(capture_mode=code)
            self._on_config_changed()

    def _on_pick_folder(self, _button: Gtk.Button) -> None:
        root = self.get_root()
        parent = root if isinstance(root, Gtk.Window) else None
        current = self._cfg_mgr.config.watched_dir or None

        def _on_done(path: str) -> None:
            self._cfg_mgr.update(watched_dir=path)
            self._dir_row.set_subtitle(path)
            self._on_config_changed()

        select_folder_dialog(parent, _on_done, current_dir=current)
