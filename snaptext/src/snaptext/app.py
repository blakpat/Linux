"""SnapText Adw.Application lifecycle, CLI handling, and background OCR orchestration."""

from __future__ import annotations

import os
import tempfile
import threading
from pathlib import Path

# RapidOCR's ONNX models must be initialized BEFORE GTK is imported in this
# process. Loading GTK first corrupts the recognition model (empty output).
# Warm the engine for the user's configured language here; the app reuses
# this same engine instance later via the OcrEngine cache.
from snaptext.config import ConfigManager as _ConfigManager
from snaptext.ocr import OcrEngine as _OcrEngine

_APP_OCR = _OcrEngine()
_APP_OCR._get_engine(_ConfigManager().load().ocr_language)

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from snaptext import APP_ID, APP_NAME
from snaptext.capture import ScreenshotPortal
from snaptext.clipboard_notify import (
    copy_to_clipboard,
    read_clipboard_image,
    send_notification,
    shutdown_clipboard_helper,
)
from snaptext.config import ConfigManager
from snaptext.storage import HistoryStore
from snaptext.ui.main_window import MainWindow
from snaptext.ui.preferences_dialog import PreferencesDialog
from snaptext.watcher import ScreenshotWatcher

_CSS_PATH = Path(__file__).parent / "ui" / "style.css"


class SnapTextApplication(Adw.Application):
    """Single-instance GTK4/Libadwaita app handling shortcuts, portal captures, and OCR."""

    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        GLib.set_application_name(APP_NAME)
        GLib.set_prgname(APP_ID)

        self.config_manager = ConfigManager()
        self.store = HistoryStore()
        self.ocr_engine = _APP_OCR
        self.portal = ScreenshotPortal()
        self.watcher = ScreenshotWatcher(self._on_watcher_image)
        self.window: MainWindow | None = None
        self._prefs_dialog: PreferencesDialog | None = None
        self._hold_guard = False

        self.add_main_option(
            "capture",
            ord("c"),
            GLib.OptionFlags.NONE,
            GLib.OptionArg.NONE,
            "Capturar un área de la pantalla y extraer su texto",
            None,
        )
        self.add_main_option(
            "file",
            ord("f"),
            GLib.OptionFlags.NONE,
            GLib.OptionArg.STRING,
            "Extraer texto de un archivo de imagen",
            "RUTA",
        )
        self.add_main_option(
            "background",
            ord("b"),
            GLib.OptionFlags.NONE,
            GLib.OptionArg.NONE,
            "Iniciar en segundo plano sin mostrar la ventana",
            None,
        )

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        # GTK calls setlocale(LC_ALL, ""), switching LC_NUMERIC to comma locales (e.g. es_ES.UTF-8),
        # which breaks RapidOCR / OpenCV numeric parsing and causes empty OCR results.
        import locale
        try:
            locale.setlocale(locale.LC_NUMERIC, "C")
        except locale.Error:
            pass
        self._load_css()
        self._register_app_actions()
        self._sync_watcher()
        # Keep the single-instance process alive when window is hidden in background.
        if not self._hold_guard:
            self.hold()
            self._hold_guard = True

    def do_activate(self) -> None:
        win = self._ensure_window()
        win.present()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        options = command_line.get_options_dict()
        want_capture = options.contains("capture")
        want_background = options.contains("background")
        file_variant = options.lookup_value("file", GLib.VariantType.new("s"))
        file_path = file_variant.get_string() if file_variant is not None else None

        if file_path:
            # Resolve relative paths against caller's working directory
            p = Path(file_path)
            if not p.is_absolute():
                cwd = command_line.get_cwd()
                if cwd:
                    p = Path(cwd) / p
            if not want_background:
                self._ensure_window().present()
            self.process_image_file(str(p), source="file")
            return 0

        if want_capture:
            self._ensure_window()
            # Trigger screenshot portal without forcing the main window on top of what the user wants to capture.
            self.trigger_capture()
            return 0

        if want_background:
            self._ensure_window()
            return 0

        self.activate()
        return 0

    def _load_css(self) -> None:
        if not _CSS_PATH.is_file():
            return
        display = Gdk.Display.get_default()
        if display is None:
            return
        provider = Gtk.CssProvider()
        provider.load_from_path(str(_CSS_PATH))
        Gtk.StyleContext.add_provider_for_display(
            display,
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def _register_app_actions(self) -> None:
        show_action = Gio.SimpleAction.new("show-window", None)
        show_action.connect("activate", lambda *_: self.activate())
        self.add_action(show_action)

        open_cap = Gio.SimpleAction.new("open-capture", GLib.VariantType.new("i"))
        open_cap.connect("activate", self._on_open_capture_action)
        self.add_action(open_cap)

    def _on_open_capture_action(self, _action: Gio.SimpleAction, param: GLib.Variant) -> None:
        cap_id = param.get_int32()
        win = self._ensure_window()
        win.present()
        win.select_capture(cap_id)

    def _ensure_window(self) -> MainWindow:
        if self.window is None:
            self.window = MainWindow(
                self,
                self.store,
                on_capture_requested=self.trigger_capture,
                on_file_requested=self.process_image_file,
                on_clipboard_ocr_requested=self.process_clipboard_image,
                on_reocr_requested=self.reocr_capture,
                on_copy_requested=self._copy_text,
                on_open_preferences=self.open_preferences,
                on_clear_history_requested=self._clear_unpinned_history,
                on_quit_requested=self.quit_cleanly,
                keep_in_background_getter=lambda: self.config_manager.config.keep_in_background,
            )
        return self.window

    def _sync_watcher(self) -> None:
        cfg = self.config_manager.config
        if cfg.watch_screenshots_dir and cfg.watched_dir:
            self.watcher.start(cfg.watched_dir)
        else:
            self.watcher.stop()

    def _on_config_changed(self) -> None:
        self._sync_watcher()
        if self.window is not None:
            self.window.refresh_shortcut_pill()
        if self._prefs_dialog is not None:
            self._prefs_dialog.refresh_shortcut_label()

    def open_preferences(self) -> None:
        win = self._ensure_window()

        def _open_sc() -> None:
            win.open_shortcut_dialog()

        dialog = PreferencesDialog(
            self.config_manager,
            on_config_changed=self._on_config_changed,
            on_open_shortcut_dialog=_open_sc,
        )
        dialog.connect("closed", lambda *_: setattr(self, "_prefs_dialog", None))
        self._prefs_dialog = dialog
        dialog.present(win)

    def _copy_text(self, text: str) -> None:
        copy_to_clipboard(text)

    def _clear_unpinned_history(self) -> None:
        removed = self.store.clear_unpinned()
        if self.window is not None:
            self.window.reload_history(select_first=True)
            self.window.show_toast(
                f"Se eliminaron {removed} capturas." if removed else "No había capturas por limpiar."
            )

    def quit_cleanly(self) -> None:
        self.watcher.stop()
        shutdown_clipboard_helper()
        if self._hold_guard:
            self.release()
            self._hold_guard = False
        self.quit()

    # ── Capture & OCR flows ──────────────────────────────────────────────────

    def trigger_capture(self) -> None:
        win = self._ensure_window()
        was_visible = win.get_visible()
        if was_visible:
            win.set_visible(False)

        def _start_portal() -> bool:
            cfg = self.config_manager.config

            def _on_success(image_path: str) -> None:
                self.watcher.mark_seen(image_path)
                is_temp = image_path.startswith(tempfile.gettempdir())
                self.process_image_file(
                    image_path,
                    source="portal",
                    cleanup_temp=is_temp,
                    from_capture=True,
                )

            def _on_cancel() -> None:
                if was_visible:
                    win.present()
                    win.show_toast("Captura cancelada.")

            def _on_error(msg: str) -> None:
                win.present()
                win.show_toast(msg)

            self.portal.capture(
                on_success=_on_success,
                on_cancel=_on_cancel,
                on_error=_on_error,
                interactive=True,
                mode=cfg.capture_mode,
                parent_window="",
            )
            return False

        # Brief delay so GNOME finishes hiding SnapText before taking the screenshot.
        delay_ms = 220 if was_visible else 40
        GLib.timeout_add(delay_ms, _start_portal)

    def _on_watcher_image(self, image_path: str) -> None:
        self.process_image_file(image_path, source="watcher", from_capture=True)

    def process_clipboard_image(self) -> None:
        win = self._ensure_window()

        def _on_texture(texture: Gdk.Texture | None) -> None:
            if texture is None:
                win.show_toast("No hay ninguna imagen en el portapapeles.")
                return
            fd, tmp_path = tempfile.mkstemp(prefix="snaptext_cb_", suffix=".png")
            os.close(fd)
            try:
                texture.save_to_png(tmp_path)
            except Exception as exc:
                Path(tmp_path).unlink(missing_ok=True)
                win.show_toast(f"No se pudo leer la imagen: {exc}")
                return
            self.process_image_file(tmp_path, source="clipboard", cleanup_temp=True)

        read_clipboard_image(_on_texture)

    def process_image_file(
        self,
        image_path: str,
        *,
        source: str = "file",
        cleanup_temp: bool = False,
        from_capture: bool = False,
    ) -> None:
        path = Path(image_path)
        if not path.is_file():
            if self.window is not None:
                self.window.show_toast(f"No se encontró la imagen: {image_path}")
            return

        cfg = self.config_manager.config
        win = self._ensure_window()
        win.set_processing(True, "Extrayendo texto con RapidOCR…")

        if from_capture and cfg.show_window_after_capture:
            win.present()

        def _worker() -> None:
            try:
                res = self.ocr_engine.extract_text(
                    path,
                    language=cfg.ocr_language,
                    join_lines=cfg.join_lines,
                    strip_whitespace=cfg.strip_whitespace,
                )
                record = self.store.add_capture(
                    path,
                    res.raw_text,
                    res.formatted_text,
                    source=source,
                    language=cfg.ocr_language,
                    confidence=res.confidence,
                    max_history=cfg.max_history,
                )
                GLib.idle_add(self._on_ocr_success, record, res.formatted_text, from_capture)
            except Exception as exc:
                GLib.idle_add(self._on_ocr_error, str(exc))
            finally:
                if cleanup_temp:
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        pass

        threading.Thread(target=_worker, daemon=True).start()

    def reocr_capture(self, capture_id: int) -> None:
        record = self.store.get_capture(capture_id)
        if record is None:
            return
        path = Path(record.image_path)
        if not path.is_file():
            if self.window is not None:
                self.window.show_toast("La imagen original ya no está disponible.")
            return

        cfg = self.config_manager.config
        win = self._ensure_window()
        win.set_processing(True, "Re-escaneando imagen…")

        def _worker() -> None:
            try:
                res = self.ocr_engine.extract_text(
                    path,
                    language=cfg.ocr_language,
                    join_lines=cfg.join_lines,
                    strip_whitespace=cfg.strip_whitespace,
                )
                updated = self.store.update_ocr_result(
                    capture_id,
                    res.raw_text,
                    res.formatted_text,
                    cfg.ocr_language,
                    res.confidence,
                )
                if updated is not None:
                    GLib.idle_add(self._on_reocr_success, updated, res.formatted_text)
                else:
                    GLib.idle_add(self._on_ocr_error, "La captura fue eliminada.")
            except Exception as exc:
                GLib.idle_add(self._on_ocr_error, str(exc))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_ocr_success(self, record, formatted_text: str, from_capture: bool) -> bool:
        cfg = self.config_manager.config
        win = self._ensure_window()
        win.set_processing(False)

        if from_capture and cfg.show_window_after_capture:
            win.present()

        win.select_capture(record.id)

        if formatted_text.strip():
            if cfg.auto_copy:
                copy_to_clipboard(formatted_text)
                win.show_toast("Texto extraído y copiado al portapapeles")
                if cfg.notify_on_capture:
                    send_notification(
                        self,
                        "Texto copiado al portapapeles",
                        formatted_text,
                        capture_id=record.id,
                    )
            else:
                win.show_toast("Texto extraído correctamente")
                if cfg.notify_on_capture:
                    send_notification(
                        self,
                        "Texto extraído",
                        formatted_text,
                        capture_id=record.id,
                    )
        else:
            win.show_toast("No se detectó texto en la captura.")
            if cfg.notify_on_capture:
                send_notification(
                    self,
                    "Sin texto detectado",
                    "La captura se guardó en el historial.",
                    capture_id=record.id,
                )
        return False

    def _on_reocr_success(self, record, formatted_text: str) -> bool:
        cfg = self.config_manager.config
        win = self._ensure_window()
        win.set_processing(False)
        win.select_capture(record.id)
        if formatted_text.strip() and cfg.auto_copy:
            copy_to_clipboard(formatted_text)
            win.show_toast("Re-escaneo listo y copiado al portapapeles")
        else:
            win.show_toast("Re-escaneo completado.")
        return False

    def _on_ocr_error(self, message: str) -> bool:
        win = self._ensure_window()
        win.set_processing(False)
        win.present()
        win.show_toast(f"Error OCR: {message}", timeout=5)
        return False
