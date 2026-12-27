"""Main application window for SnapText (GTK4 + Libadwaita 1.5)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango

from snaptext import APP_NAME, OCR_LANGUAGES, VERSION, shortcuts
from snaptext.ocr import clean_whitespace, extract_urls, join_paragraph_lines
from snaptext.storage import CaptureRecord, HistoryStore
from snaptext.ui.shortcut_dialog import ShortcutDialog

_SOURCE_LABELS = {
    "portal": "Captura",
    "file": "Archivo",
    "clipboard": "Portapapeles",
    "watcher": "Auto-carpeta",
    "drop": "Arrastrado",
}

_LANG_SHORT = {code: label.split(" / ")[0] for code, label in OCR_LANGUAGES}


def _load_thumbnail_texture(path: Path, max_w: int, max_h: int) -> Gdk.Texture | None:
    """Load an image scaled to fit within (max_w, max_h) so Gtk.Picture keeps compact layout."""
    if not path.is_file():
        return None
    try:
        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), max_w, max_h, True)
        return Gdk.Texture.new_for_pixbuf(pixbuf)
    except Exception:
        return None


def _relative_time(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        diff = max(0, int((now - dt).total_seconds()))
        if diff < 60:
            return "Ahora mismo"
        if diff < 3600:
            mins = diff // 60
            return f"Hace {mins} min"
        if diff < 86400:
            hours = diff // 3600
            return f"Hace {hours} h"
        days = diff // 86400
        if days == 1:
            return "Ayer"
        if days < 7:
            return f"Hace {days} d"
        return dt.astimezone().strftime("%d/%m/%Y")
    except Exception:
        return ""


class MainWindow(Adw.ApplicationWindow):
    """Two-pane Libadwaita window: searchable history sidebar + OCR editor."""

    def __init__(
        self,
        application: Adw.Application,
        store: HistoryStore,
        *,
        on_capture_requested: Callable[[], None],
        on_file_requested: Callable[[str, str], None],
        on_clipboard_ocr_requested: Callable[[], None],
        on_reocr_requested: Callable[[int], None],
        on_copy_requested: Callable[[str], None],
        on_open_preferences: Callable[[], None],
        on_clear_history_requested: Callable[[], None],
        on_quit_requested: Callable[[], None],
        keep_in_background_getter: Callable[[], bool],
    ) -> None:
        super().__init__(application=application)
        self.set_title(APP_NAME)
        self.set_default_size(1040, 680)
        self.set_size_request(620, 460)

        self._store = store
        self._on_capture_requested = on_capture_requested
        self._on_file_requested = on_file_requested
        self._on_clipboard_ocr_requested = on_clipboard_ocr_requested
        self._on_reocr_requested = on_reocr_requested
        self._on_copy_requested = on_copy_requested
        self._on_open_preferences = on_open_preferences
        self._on_clear_history_requested = on_clear_history_requested
        self._on_quit_requested = on_quit_requested
        self._keep_in_background_getter = keep_in_background_getter

        self._current_record: CaptureRecord | None = None
        self._records_by_id: dict[int, CaptureRecord] = {}
        self._rows_by_id: dict[int, Gtk.ListBoxRow] = {}
        self._loading_buffer = False
        self._save_timer_id: int | None = None
        self._pinned_only = False
        self._search_query = ""
        self._preview_expanded = True

        self._build_ui()
        self._setup_drop_target()
        self._setup_shortcuts()
        self.connect("close-request", self._on_close_request)

        self.refresh_shortcut_pill()
        self.reload_history(select_first=True)

    def _build_ui(self) -> None:
        self._toast_overlay = Adw.ToastOverlay()

        self._split_view = Adw.OverlaySplitView()
        self._split_view.set_min_sidebar_width(240)
        self._split_view.set_max_sidebar_width(340)
        self._split_view.set_sidebar_width_fraction(0.30)

        # Collapse sidebar gracefully on narrow screens
        breakpoint_cond = Adw.Breakpoint.new(
            Adw.BreakpointCondition.parse("max-width: 720sp")
        )
        breakpoint_cond.add_setter(self._split_view, "collapsed", True)
        self.add_breakpoint(breakpoint_cond)

        self._split_view.set_sidebar(self._build_sidebar())
        self._split_view.set_content(self._build_content())

        self._toast_overlay.set_child(self._split_view)
        self.set_content(self._toast_overlay)

    def _build_sidebar(self) -> Gtk.Widget:
        sidebar_toolbar = Adw.ToolbarView()
        sidebar_toolbar.add_css_class("sidebar-pane")

        header = Adw.HeaderBar()
        header.set_title_widget(Adw.WindowTitle.new("Historial", ""))
        sidebar_toolbar.add_top_bar(header)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(6)

        search_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        search_row.set_margin_start(10)
        search_row.set_margin_end(10)

        self._search_entry = Gtk.SearchEntry()
        self._search_entry.set_placeholder_text("Buscar en capturas…")
        self._search_entry.set_hexpand(True)
        self._search_entry.connect("search-changed", self._on_search_changed)
        search_row.append(self._search_entry)

        self._pin_filter_btn = Gtk.ToggleButton()
        self._pin_filter_btn.set_icon_name("view-pin-symbolic")
        self._pin_filter_btn.set_tooltip_text("Mostrar solo fijadas")
        self._pin_filter_btn.connect("toggled", self._on_pin_filter_toggled)
        search_row.append(self._pin_filter_btn)

        box.append(search_row)

        self._sidebar_stack = Gtk.Stack()
        self._sidebar_stack.set_vexpand(True)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_vexpand(True)

        self._history_list = Gtk.ListBox()
        self._history_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._history_list.add_css_class("navigation-sidebar")
        self._history_list.add_css_class("history-list")
        self._history_list.connect("row-selected", self._on_history_row_selected)
        scrolled.set_child(self._history_list)
        self._sidebar_stack.add_named(scrolled, "list")

        empty_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        empty_box.set_valign(Gtk.Align.CENTER)
        empty_box.set_halign(Gtk.Align.CENTER)
        empty_box.set_margin_start(20)
        empty_box.set_margin_end(20)

        empty_icon = Gtk.Image.new_from_icon_name("edit-find-symbolic")
        empty_icon.set_pixel_size(32)
        empty_icon.add_css_class("dim-label")
        empty_box.append(empty_icon)

        self._sidebar_empty_label = Gtk.Label(
            label="Aún no hay capturas",
            wrap=True,
            justify=Gtk.Justification.CENTER,
        )
        self._sidebar_empty_label.add_css_class("dim-label")
        empty_box.append(self._sidebar_empty_label)
        self._sidebar_stack.add_named(empty_box, "empty")

        box.append(self._sidebar_stack)
        sidebar_toolbar.set_content(box)
        return sidebar_toolbar

    def _build_content(self) -> Gtk.Widget:
        content_toolbar = Adw.ToolbarView()

        header = Adw.HeaderBar()

        # Left side: sidebar toggle + primary Capture button
        sidebar_toggle = Gtk.ToggleButton()
        sidebar_toggle.set_icon_name("sidebar-show-symbolic")
        sidebar_toggle.set_tooltip_text("Mostrar u ocultar historial")
        sidebar_toggle.set_active(self._split_view.get_show_sidebar())
        sidebar_toggle.connect(
            "toggled",
            lambda btn: self._split_view.set_show_sidebar(btn.get_active()),
        )
        self._split_view.connect(
            "notify::show-sidebar",
            lambda sv, *_: sidebar_toggle.set_active(sv.get_show_sidebar()),
        )
        header.pack_start(sidebar_toggle)

        capture_btn = Gtk.Button()
        capture_btn.add_css_class("suggested-action")
        cap_content = Adw.ButtonContent()
        cap_content.set_icon_name("camera-photo-symbolic")
        cap_content.set_label("Capturar")
        capture_btn.set_child(cap_content)
        capture_btn.set_tooltip_text("Capturar área de pantalla y extraer texto (Ctrl+N)")
        capture_btn.connect("clicked", lambda *_: self._on_capture_requested())
        header.pack_start(capture_btn)

        # Title: live clickable global shortcut pill
        self._shortcut_pill_btn = Gtk.Button()
        self._shortcut_pill_btn.add_css_class("flat")
        self._shortcut_pill_btn.add_css_class("shortcut-pill")
        self._shortcut_pill_btn.set_tooltip_text("Configurar atajo global de captura (Ctrl+K)")
        pill_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        pill_icon = Gtk.Image.new_from_icon_name("input-keyboard-symbolic")
        pill_box.append(pill_icon)
        self._shortcut_pill_label = Gtk.Label(label="Configurar atajo")
        pill_box.append(self._shortcut_pill_label)
        self._shortcut_pill_btn.set_child(pill_box)
        self._shortcut_pill_btn.connect("clicked", lambda *_: self.open_shortcut_dialog())
        header.set_title_widget(self._shortcut_pill_btn)

        # Right side: open file, paste image, preferences, primary menu
        menu_btn = Gtk.MenuButton()
        menu_btn.set_icon_name("open-menu-symbolic")
        menu_btn.set_tooltip_text("Menú principal")
        menu_btn.set_menu_model(self._build_menu_model())
        header.pack_end(menu_btn)

        prefs_btn = Gtk.Button()
        prefs_btn.set_icon_name("preferences-system-symbolic")
        prefs_btn.set_tooltip_text("Preferencias (Ctrl+,)")
        prefs_btn.connect("clicked", lambda *_: self._on_open_preferences())
        header.pack_end(prefs_btn)

        paste_btn = Gtk.Button()
        paste_btn.set_icon_name("edit-paste-symbolic")
        paste_btn.set_tooltip_text("Extraer texto de imagen en el portapapeles (Ctrl+Shift+V)")
        paste_btn.connect("clicked", lambda *_: self._on_clipboard_ocr_requested())
        header.pack_end(paste_btn)

        open_btn = Gtk.Button()
        open_btn.set_icon_name("document-open-symbolic")
        open_btn.set_tooltip_text("Abrir imagen para extraer texto (Ctrl+O)")
        open_btn.connect("clicked", lambda *_: self._open_file_dialog())
        header.pack_end(open_btn)

        content_toolbar.add_top_bar(header)

        # Main vertical stack: processing banner on top of view stack
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        self._processing_revealer = Gtk.Revealer()
        self._processing_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        proc_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        proc_box.add_css_class("processing-banner")
        proc_box.set_halign(Gtk.Align.FILL)
        self._proc_spinner = Gtk.Spinner()
        proc_box.append(self._proc_spinner)
        self._proc_label = Gtk.Label(label="Extrayendo texto de la captura…", xalign=0)
        self._proc_label.set_hexpand(True)
        proc_box.append(self._proc_label)
        self._processing_revealer.set_child(proc_box)
        outer.append(self._processing_revealer)

        self._main_stack = Gtk.Stack()
        self._main_stack.set_vexpand(True)
        self._main_stack.set_hexpand(True)
        self._main_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)

        self._main_stack.add_named(self._build_welcome_view(), "welcome")
        self._main_stack.add_named(self._build_editor_view(), "editor")

        outer.append(self._main_stack)
        content_toolbar.set_content(outer)
        return content_toolbar

    def _build_menu_model(self) -> Gio.Menu:
        menu = Gio.Menu()
        sec1 = Gio.Menu()
        sec1.append("Configurar atajo global…", "win.open-shortcut-dialog")
        sec1.append("Preferencias", "win.open-preferences")
        menu.append_section(None, sec1)

        sec2 = Gio.Menu()
        sec2.append("Limpiar historial no fijado", "win.clear-history")
        menu.append_section(None, sec2)

        sec3 = Gio.Menu()
        sec3.append("Acerca de SnapText", "win.about")
        sec3.append("Salir", "win.quit")
        menu.append_section(None, sec3)
        return menu

    def _build_welcome_view(self) -> Gtk.Widget:
        status = Adw.StatusPage()
        status.set_icon_name("io.github.snaptext.App")
        status.set_title("Captura texto al instante")
        status.set_description(
            "Selecciona un área de la pantalla y SnapText extraerá el texto offline "
            "para copiarlo automáticamente al portapapeles."
        )

        actions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        actions.set_halign(Gtk.Align.CENTER)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        btn_row.set_halign(Gtk.Align.CENTER)

        cap_btn = Gtk.Button(label="Capturar pantalla")
        cap_btn.add_css_class("suggested-action")
        cap_btn.add_css_class("pill")
        cap_btn.connect("clicked", lambda *_: self._on_capture_requested())
        btn_row.append(cap_btn)

        sc_btn = Gtk.Button(label="Configurar atajo")
        sc_btn.add_css_class("pill")
        sc_btn.connect("clicked", lambda *_: self.open_shortcut_dialog())
        btn_row.append(sc_btn)

        file_btn = Gtk.Button(label="Abrir imagen")
        file_btn.add_css_class("pill")
        file_btn.connect("clicked", lambda *_: self._open_file_dialog())
        btn_row.append(file_btn)

        actions.append(btn_row)

        hint = Gtk.Label(
            label="También puedes arrastrar una imagen aquí o pegar una captura con Ctrl+Shift+V",
            wrap=True,
            justify=Gtk.Justification.CENTER,
        )
        hint.add_css_class("welcome-hint")
        actions.append(hint)

        status.set_child(actions)
        return status

    def _build_editor_view(self) -> Gtk.Widget:
        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        container.set_margin_top(12)
        container.set_margin_bottom(14)
        container.set_margin_start(16)
        container.set_margin_end(16)

        # Top preview card with metadata + toggle
        preview_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        preview_card.add_css_class("preview-card")

        self._preview_btn = Gtk.Button()
        self._preview_btn.add_css_class("flat")
        self._preview_btn.add_css_class("preview-image-frame")
        self._preview_btn.set_hexpand(False)
        self._preview_btn.set_halign(Gtk.Align.START)
        self._preview_btn.set_valign(Gtk.Align.CENTER)
        self._preview_btn.set_tooltip_text("Abrir imagen completa")
        self._preview_btn.connect("clicked", self._on_open_full_image)
        self._preview_picture = Gtk.Picture()
        self._preview_picture.set_can_shrink(True)
        self._preview_picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        self._preview_btn.set_child(self._preview_picture)
        preview_card.append(self._preview_btn)

        meta_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        meta_col.set_valign(Gtk.Align.CENTER)
        meta_col.set_hexpand(True)

        title_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._meta_title = Gtk.Label(label="Captura", xalign=0)
        self._meta_title.add_css_class("heading")
        self._meta_title.set_hexpand(True)
        title_row.append(self._meta_title)

        self._toggle_preview_btn = Gtk.Button()
        self._toggle_preview_btn.add_css_class("flat")
        self._toggle_preview_btn.set_icon_name("view-conceal-symbolic")
        self._toggle_preview_btn.set_tooltip_text("Ocultar vista previa")
        self._toggle_preview_btn.connect("clicked", self._on_toggle_preview)
        title_row.append(self._toggle_preview_btn)

        meta_col.append(title_row)

        badges = Gtk.FlowBox()
        badges.set_selection_mode(Gtk.SelectionMode.NONE)
        badges.set_row_spacing(6)
        badges.set_column_spacing(6)
        badges.set_min_children_per_line(3)
        badges.set_max_children_per_line(6)
        badges.set_homogeneous(False)
        badges.set_hexpand(True)
        badges.set_halign(Gtk.Align.FILL)

        self._badge_conf = self._make_badge("—", accent=True)
        self._badge_counts = self._make_badge("0 caracteres")
        self._badge_lang = self._make_badge("Español")
        self._badge_source = self._make_badge("Captura")
        self._badge_time = self._make_badge("Ahora")

        for b in (
            self._badge_conf,
            self._badge_counts,
            self._badge_lang,
            self._badge_source,
            self._badge_time,
        ):
            badges.append(b)
        meta_col.append(badges)

        preview_card.append(meta_col)
        container.append(preview_card)

        # Quick actions toolbar
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        toolbar.add_css_class("quick-toolbar")

        copy_btn = Gtk.Button()
        copy_btn.add_css_class("suggested-action")
        copy_content = Adw.ButtonContent()
        copy_content.set_icon_name("edit-copy-symbolic")
        copy_content.set_label("Copiar")
        copy_btn.set_child(copy_content)
        copy_btn.set_tooltip_text("Copiar texto al portapapeles")
        copy_btn.connect("clicked", self._on_copy_clicked)
        toolbar.append(copy_btn)

        join_btn = Gtk.Button(label="Unir líneas")
        join_btn.set_tooltip_text("Convertir saltos de línea en párrafos continuos")
        join_btn.connect("clicked", self._on_join_lines_clicked)
        toolbar.append(join_btn)

        clean_btn = Gtk.Button(label="Limpiar")
        clean_btn.set_tooltip_text("Eliminar espacios y líneas vacías sobrantes")
        clean_btn.connect("clicked", self._on_clean_clicked)
        toolbar.append(clean_btn)

        reocr_btn = Gtk.Button()
        reocr_btn.set_icon_name("view-refresh-symbolic")
        reocr_btn.set_tooltip_text("Re-escanear la imagen con el idioma actual")
        reocr_btn.connect("clicked", self._on_reocr_clicked)
        toolbar.append(reocr_btn)

        save_btn = Gtk.Button()
        save_btn.set_icon_name("document-save-as-symbolic")
        save_btn.set_tooltip_text("Guardar texto como archivo .txt")
        save_btn.connect("clicked", self._on_save_txt_clicked)
        toolbar.append(save_btn)

        self._url_btn = Gtk.Button()
        self._url_btn.add_css_class("accent")
        url_content = Adw.ButtonContent()
        url_content.set_icon_name("external-link-symbolic")
        url_content.set_label("Abrir enlace")
        self._url_btn.set_child(url_content)
        self._url_btn.set_visible(False)
        self._url_btn.connect("clicked", self._on_open_url_clicked)
        toolbar.append(self._url_btn)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        toolbar.append(spacer)

        self._pin_btn = Gtk.ToggleButton()
        self._pin_btn.set_icon_name("view-pin-symbolic")
        self._pin_btn.set_tooltip_text("Fijar captura")
        self._pin_btn.connect("toggled", self._on_pin_toggled)
        toolbar.append(self._pin_btn)

        del_btn = Gtk.Button()
        del_btn.add_css_class("flat")
        del_btn.set_icon_name("user-trash-symbolic")
        del_btn.set_tooltip_text("Eliminar captura del historial")
        del_btn.connect("clicked", self._on_delete_clicked)
        toolbar.append(del_btn)

        container.append(toolbar)

        # Editable text area
        editor_scroll = Gtk.ScrolledWindow()
        editor_scroll.set_vexpand(True)
        editor_scroll.set_hexpand(True)
        editor_scroll.add_css_class("ocr-editor-card")

        self._text_view = Gtk.TextView()
        self._text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._text_view.set_accepts_tab(True)
        self._text_view.add_css_class("ocr-editor")
        self._text_buffer = self._text_view.get_buffer()
        self._text_buffer.connect("changed", self._on_buffer_changed)

        editor_scroll.set_child(self._text_view)
        container.append(editor_scroll)
        return container

    @staticmethod
    def _make_badge(text: str, *, accent: bool = False) -> Gtk.Label:
        lbl = Gtk.Label(label=text)
        lbl.add_css_class("meta-badge")
        if accent:
            lbl.add_css_class("meta-badge-accent")
        return lbl

    def _setup_drop_target(self) -> None:
        drop_target = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop_target.set_gtypes([Gdk.FileList, Gio.File])
        drop_target.connect("enter", self._on_drag_enter)
        drop_target.connect("leave", self._on_drag_leave)
        drop_target.connect("drop", self._on_drop)
        self._toast_overlay.add_controller(drop_target)

    def _on_drag_enter(self, *_args) -> Gdk.DragAction:
        self._toast_overlay.add_css_class("drop-highlight")
        return Gdk.DragAction.COPY

    def _on_drag_leave(self, *_args) -> None:
        self._toast_overlay.remove_css_class("drop-highlight")

    def _on_drop(self, _target: Gtk.DropTarget, value, _x: float, _y: float) -> bool:
        self._toast_overlay.remove_css_class("drop-highlight")
        files: list[Gio.File] = []
        if isinstance(value, Gdk.FileList):
            files = list(value.get_files())
        elif isinstance(value, Gio.File):
            files = [value]

        valid_exts = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif"}
        accepted = False
        for gfile in files:
            path = gfile.get_path()
            if path and Path(path).suffix.lower() in valid_exts:
                self._on_file_requested(path, "drop")
                accepted = True
        if not accepted:
            self.show_toast("Arrastra un archivo de imagen válido (.png, .jpg, .webp).")
        return accepted

    def _setup_shortcuts(self) -> None:
        def _add_action(name: str, callback: Callable[[], None], accels: list[str] | None = None):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda *_: callback())
            self.add_action(action)
            if accels:
                app = self.get_application()
                if app:
                    app.set_accels_for_action(f"win.{name}", accels)

        _add_action("capture", self._on_capture_requested, ["<Control>n"])
        _add_action("open-file", self._open_file_dialog, ["<Control>o"])
        _add_action("paste-image", self._on_clipboard_ocr_requested, ["<Control><Shift>v"])
        _add_action("open-shortcut-dialog", self.open_shortcut_dialog, ["<Control>k"])
        _add_action("open-preferences", self._on_open_preferences, ["<Control>comma"])
        _add_action("focus-search", self._focus_search, ["<Control>f"])
        _add_action("clear-history", self._confirm_clear_history)
        _add_action("about", self._show_about)
        _add_action("quit", self._on_quit_requested, ["<Control>q"])

    def _focus_search(self) -> None:
        self._split_view.set_show_sidebar(True)
        self._search_entry.grab_focus()

    # ── Public API used by Application ───────────────────────────────────────

    def show_toast(self, message: str, timeout: int = 3) -> None:
        toast = Adw.Toast.new(message)
        toast.set_timeout(timeout)
        self._toast_overlay.add_toast(toast)

    def set_processing(self, active: bool, message: str = "Extrayendo texto de la captura…") -> None:
        self._proc_label.set_label(message)
        self._processing_revealer.set_reveal_child(active)
        if active:
            self._proc_spinner.start()
        else:
            self._proc_spinner.stop()

    def refresh_shortcut_pill(self) -> None:
        accel = shortcuts.get_shortcut()
        if accel:
            self._shortcut_pill_label.set_label(shortcuts.format_accel_label(accel))
            self._shortcut_pill_btn.remove_css_class("shortcut-pill-unset")
        else:
            self._shortcut_pill_label.set_label("Configurar atajo")
            self._shortcut_pill_btn.add_css_class("shortcut-pill-unset")

    def open_shortcut_dialog(self) -> None:
        def _on_changed(new_accel: str) -> None:
            self.refresh_shortcut_pill()
            if new_accel:
                self.show_toast(f"Atajo global activo: {shortcuts.format_accel_label(new_accel)}")
            else:
                self.show_toast("Atajo global desactivado.")

        dialog = ShortcutDialog(on_changed=_on_changed)
        dialog.present(self)

    def reload_history(
        self,
        *,
        select_id: int | None = None,
        select_first: bool = False,
    ) -> None:
        # Flush any pending edit before reloading rows
        self._flush_pending_save()

        target_id = select_id
        if target_id is None and self._current_record is not None and not select_first:
            target_id = self._current_record.id

        records = self._store.list_captures(
            query=self._search_query,
            pinned_only=self._pinned_only,
        )
        self._records_by_id = {r.id: r for r in records}
        self._rows_by_id.clear()

        while True:
            row = self._history_list.get_first_child()
            if row is None:
                break
            self._history_list.remove(row)

        if not records:
            if self._search_query:
                self._sidebar_empty_label.set_label("No hay capturas que coincidan con la búsqueda.")
            elif self._pinned_only:
                self._sidebar_empty_label.set_label("No tienes capturas fijadas todavía.")
            else:
                self._sidebar_empty_label.set_label("Aún no hay capturas.\nPulsa «Capturar» para empezar.")
            self._sidebar_stack.set_visible_child_name("empty")
            if not self._search_query and not self._pinned_only:
                self._current_record = None
                self._main_stack.set_visible_child_name("welcome")
            return

        self._sidebar_stack.set_visible_child_name("list")
        for rec in records:
            row = self._create_history_row(rec)
            self._history_list.append(row)
            self._rows_by_id[rec.id] = row

        chosen_row: Gtk.ListBoxRow | None = None
        if target_id is not None and target_id in self._rows_by_id:
            chosen_row = self._rows_by_id[target_id]
        elif select_first and records:
            chosen_row = self._rows_by_id.get(records[0].id)

        if chosen_row is not None:
            self._history_list.select_row(chosen_row)
            row_id = getattr(chosen_row, "_capture_id", None)
            if row_id in self._records_by_id:
                self._display_record(self._records_by_id[row_id])

    def select_capture(self, capture_id: int) -> None:
        self.reload_history(select_id=capture_id)
        rec = self._store.get_capture(capture_id)
        if rec:
            self._display_record(rec)

    def _create_history_row(self, rec: CaptureRecord) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        row.add_css_class("history-row")
        row._capture_id = rec.id  # type: ignore[attr-defined]

        hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        hbox.set_margin_top(2)
        hbox.set_margin_bottom(2)

        thumb_frame = Gtk.Box()
        thumb_frame.set_size_request(56, 44)
        thumb_frame.set_hexpand(False)
        thumb_frame.set_vexpand(False)
        thumb_frame.set_halign(Gtk.Align.START)
        thumb_frame.set_valign(Gtk.Align.CENTER)
        thumb_frame.set_overflow(Gtk.Overflow.HIDDEN)
        thumb_frame.add_css_class("history-thumb")

        thumb = Gtk.Picture()
        thumb.set_size_request(56, 44)
        thumb.set_can_shrink(True)
        thumb.set_content_fit(Gtk.ContentFit.COVER)
        tex = _load_thumbnail_texture(Path(rec.image_path), 112, 88)
        if tex is not None:
            thumb.set_paintable(tex)
        thumb_frame.append(thumb)
        hbox.append(thumb_frame)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        vbox.set_hexpand(True)
        vbox.set_valign(Gtk.Align.CENTER)

        snippet_raw = rec.display_text.strip().replace("\n", " ")
        snippet_text = snippet_raw[:90] if snippet_raw else "(Sin texto detectado)"
        snippet = Gtk.Label(label=snippet_text, xalign=0)
        snippet.set_ellipsize(Pango.EllipsizeMode.END)
        snippet.set_lines(2)
        snippet.set_wrap(True)
        snippet.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        snippet.add_css_class("history-snippet")
        if not snippet_raw:
            snippet.add_css_class("dim-label")
        vbox.append(snippet)

        meta_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        meta_text = f"{_relative_time(rec.created_at)} · {len(rec.display_text)} car."
        meta = Gtk.Label(label=meta_text, xalign=0)
        meta.add_css_class("history-meta")
        meta.set_hexpand(True)
        meta_row.append(meta)

        if rec.pinned:
            pin_icon = Gtk.Image.new_from_icon_name("view-pin-symbolic")
            pin_icon.set_pixel_size(12)
            pin_icon.add_css_class("accent")
            meta_row.append(pin_icon)

        vbox.append(meta_row)
        hbox.append(vbox)
        row.set_child(hbox)
        return row

    def _display_record(self, rec: CaptureRecord) -> None:
        self._current_record = rec
        self._main_stack.set_visible_child_name("editor")

        img_path = Path(rec.image_path)
        tex = _load_thumbnail_texture(img_path, 250, 96)
        self._preview_picture.set_paintable(tex)
        if tex is not None:
            self._preview_picture.set_size_request(min(250, tex.get_width()), min(96, tex.get_height()))
        self._preview_btn.set_visible(self._preview_expanded and tex is not None)

        source_label = _SOURCE_LABELS.get(rec.source, rec.source)
        self._meta_title.set_label(f"{source_label} #{rec.id}")
        self._badge_source.set_label(source_label)
        self._badge_lang.set_label(_LANG_SHORT.get(rec.language, rec.language))
        self._badge_time.set_label(_relative_time(rec.created_at))

        if rec.confidence > 0:
            self._badge_conf.set_label(f"{rec.confidence * 100:.0f}% precisión")
            self._badge_conf.set_visible(True)
        else:
            self._badge_conf.set_visible(False)

        self._pin_btn.set_active(rec.pinned)

        self._loading_buffer = True
        try:
            self._text_buffer.set_text(rec.display_text)
        finally:
            self._loading_buffer = False

        self._update_text_derived_ui(rec.display_text)

    def _update_text_derived_ui(self, text: str) -> None:
        char_count = len(text)
        word_count = len(text.split()) if text.strip() else 0
        self._badge_counts.set_label(f"{char_count} car. · {word_count} pal.")

        urls = extract_urls(text)
        self._url_btn.set_visible(bool(urls))
        if urls:
            self._url_btn.set_tooltip_text(urls[0])

    def _get_editor_text(self) -> str:
        start, end = self._text_buffer.get_bounds()
        return self._text_buffer.get_text(start, end, True)

    def _set_editor_text(self, text: str) -> None:
        self._text_buffer.set_text(text)

    # ── UI callbacks ─────────────────────────────────────────────────────────

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        self._search_query = entry.get_text().strip()
        self.reload_history(select_first=False)

    def _on_pin_filter_toggled(self, button: Gtk.ToggleButton) -> None:
        self._pinned_only = button.get_active()
        self.reload_history(select_first=False)

    def _on_history_row_selected(
        self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow | None
    ) -> None:
        if row is None:
            return
        self._flush_pending_save()
        cap_id = getattr(row, "_capture_id", None)
        if cap_id is not None and cap_id in self._records_by_id:
            self._display_record(self._records_by_id[cap_id])

    def _on_buffer_changed(self, _buf: Gtk.TextBuffer) -> None:
        if self._loading_buffer or self._current_record is None:
            return
        text = self._get_editor_text()
        self._update_text_derived_ui(text)
        if self._save_timer_id is not None:
            GLib.source_remove(self._save_timer_id)
        self._save_timer_id = GLib.timeout_add(400, self._commit_editor_save)

    def _commit_editor_save(self) -> bool:
        self._save_timer_id = None
        if self._current_record is None:
            return False
        text = self._get_editor_text()
        updated = self._store.update_text(self._current_record.id, text)
        if updated:
            self._current_record = updated
            self._records_by_id[updated.id] = updated
            row = self._rows_by_id.get(updated.id)
            if row is not None:
                self.reload_history(select_id=updated.id)
        return False

    def _flush_pending_save(self) -> None:
        if self._save_timer_id is not None:
            GLib.source_remove(self._save_timer_id)
            self._save_timer_id = None
            if self._current_record is not None:
                text = self._get_editor_text()
                updated = self._store.update_text(self._current_record.id, text)
                if updated:
                    self._current_record = updated
                    self._records_by_id[updated.id] = updated

    def _on_copy_clicked(self, _button: Gtk.Button) -> None:
        text = self._get_editor_text()
        if not text.strip():
            self.show_toast("No hay texto para copiar.")
            return
        self._on_copy_requested(text)
        self.show_toast("Copiado al portapapeles")

    def _on_join_lines_clicked(self, _button: Gtk.Button) -> None:
        current = self._get_editor_text()
        joined = join_paragraph_lines(current)
        if joined != current:
            self._set_editor_text(joined)
            self.show_toast("Líneas unidas en párrafos.")

    def _on_clean_clicked(self, _button: Gtk.Button) -> None:
        current = self._get_editor_text()
        cleaned = clean_whitespace(current)
        if cleaned != current:
            self._set_editor_text(cleaned)
            self.show_toast("Espacios limpiados.")

    def _on_reocr_clicked(self, _button: Gtk.Button) -> None:
        if self._current_record is not None:
            self._on_reocr_requested(self._current_record.id)

    def _on_open_url_clicked(self, _button: Gtk.Button) -> None:
        urls = extract_urls(self._get_editor_text())
        if not urls:
            return
        launcher = Gtk.UriLauncher.new(urls[0])
        launcher.launch(self, None, None)

    def _on_toggle_preview(self, _button: Gtk.Button) -> None:
        self._preview_expanded = not self._preview_expanded
        if self._preview_expanded:
            self._toggle_preview_btn.set_icon_name("view-conceal-symbolic")
            self._toggle_preview_btn.set_tooltip_text("Ocultar vista previa")
            self._preview_btn.set_visible(
                self._current_record is not None and Path(self._current_record.image_path).is_file()
            )
        else:
            self._toggle_preview_btn.set_icon_name("view-reveal-symbolic")
            self._toggle_preview_btn.set_tooltip_text("Mostrar vista previa")
            self._preview_btn.set_visible(False)

    def _on_open_full_image(self, _button: Gtk.Button) -> None:
        if self._current_record is None:
            return
        path = Path(self._current_record.image_path)
        if not path.is_file():
            self.show_toast("No se encontró el archivo de imagen.")
            return
        launcher = Gtk.FileLauncher.new(Gio.File.new_for_path(str(path)))
        launcher.launch(self, None, None)

    def _on_pin_toggled(self, button: Gtk.ToggleButton) -> None:
        if self._current_record is None:
            return
        if button.get_active() == self._current_record.pinned:
            return
        updated = self._store.toggle_pin(self._current_record.id)
        if updated:
            self._current_record = updated
            self.reload_history(select_id=updated.id)
            self.show_toast("Captura fijada." if updated.pinned else "Captura desfijada.")

    def _on_delete_clicked(self, _button: Gtk.Button) -> None:
        if self._current_record is None:
            return
        self._flush_pending_save()
        cap_id = self._current_record.id
        if self._store.delete_capture(cap_id):
            self._current_record = None
            self.reload_history(select_first=True)
            self.show_toast("Captura eliminada.")

    def _open_file_dialog(self) -> None:
        dialog = Gtk.FileDialog()
        dialog.set_title("Seleccionar imagen para OCR")
        flt = Gtk.FileFilter()
        flt.set_name("Imágenes")
        for mime in ("image/png", "image/jpeg", "image/webp", "image/bmp", "image/tiff"):
            flt.add_mime_type(mime)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(flt)
        dialog.set_filters(filters)

        def _on_done(dlg: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                gfile = dlg.open_finish(res)
            except GLib.Error:
                return
            path = gfile.get_path() if gfile else None
            if path:
                self._on_file_requested(path, "file")

        dialog.open(self, None, _on_done)

    def _on_save_txt_clicked(self, _button: Gtk.Button) -> None:
        text = self._get_editor_text()
        if not text:
            self.show_toast("No hay texto para guardar.")
            return
        dialog = Gtk.FileDialog()
        dialog.set_title("Guardar texto extraído")
        suffix = self._current_record.id if self._current_record else "captura"
        dialog.set_initial_name(f"snaptext-{suffix}.txt")

        def _on_done(dlg: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                gfile = dlg.save_finish(res)
            except GLib.Error:
                return
            path = gfile.get_path() if gfile else None
            if path:
                try:
                    Path(path).write_text(text, encoding="utf-8")
                    self.show_toast(f"Guardado en {Path(path).name}")
                except OSError as exc:
                    self.show_toast(f"Error al guardar: {exc}")

        dialog.save(self, None, _on_done)

    def _confirm_clear_history(self) -> None:
        dialog = Adw.AlertDialog.new(
            "¿Limpiar historial no fijado?",
            "Se eliminarán todas las capturas que no estén fijadas junto con sus imágenes guardadas.",
        )
        dialog.add_response("cancel", "Cancelar")
        dialog.add_response("clear", "Limpiar")
        dialog.set_response_appearance("clear", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")

        def _on_response(_dlg: Adw.AlertDialog, response: str) -> None:
            if response == "clear":
                self._on_clear_history_requested()

        dialog.connect("response", _on_response)
        dialog.present(self)

    def _show_about(self) -> None:
        about = Adw.AboutDialog()
        about.set_application_name(APP_NAME)
        about.set_application_icon("io.github.snaptext.App")
        about.set_version(VERSION)
        about.set_comments(
            "Aplicación nativa de Linux para capturar áreas de pantalla y extraer texto "
            "automáticamente con RapidOCR offline."
        )
        about.set_website("https://github.com/RapidAI/RapidOCR")
        about.set_license_type(Gtk.License.MIT_X11)
        about.present(self)

    def _on_close_request(self, _window: Gtk.Window) -> bool:
        self._flush_pending_save()
        if self._keep_in_background_getter():
            self.set_visible(False)
            return True
        return False
