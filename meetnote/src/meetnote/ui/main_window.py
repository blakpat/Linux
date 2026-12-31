"""Main application window for MeetNote (GTK4 + Libadwaita 1.1+ compatible)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango

from meetnote import (
    APP_NAME,
    CAPTURE_MODES,
    SUPPORTED_AUDIO_EXTENSIONS,
    TRANSCRIPTION_LANGUAGES,
    WHISPER_MODELS,
)
from meetnote.exporter import format_timestamp
from meetnote.live_preview import LivePreviewLine
from meetnote.storage import MeetingMarker, MeetingRecord, MeetingStore, TranscriptSegment

_PARTICIPANT_CLASSES = ["speaker-p1", "speaker-p2", "speaker-p3", "speaker-p4", "speaker-p5"]

_STATUS_LABELS = {
    "pending": ("Sin transcribir", "status-chip"),
    "transcribing": ("Transcribiendo…", "status-chip status-chip-working"),
    "done": ("Transcrito", "status-chip status-chip-done"),
    "error": ("Error", "status-chip status-chip-error"),
}

_MODE_BADGES = {
    "both": "Mic + Sistema",
    "mic": "Solo mic",
    "system": "Solo sistema",
    "import": "Importado",
}


def _relative_time(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        diff = max(0, int((datetime.now(timezone.utc) - dt).total_seconds()))
        if diff < 60:
            return "Ahora mismo"
        if diff < 3600:
            return f"Hace {diff // 60} min"
        if diff < 86400:
            return f"Hace {diff // 3600} h"
        days = diff // 86400
        if days == 1:
            return "Ayer"
        if days < 7:
            return f"Hace {days} d"
        return dt.astimezone().strftime("%d/%m/%Y")
    except Exception:
        return ""


class MainWindow(Adw.ApplicationWindow):
    """Two-pane meeting recorder, audio player, and offline transcript workspace."""

    def __init__(
        self,
        application: Adw.Application,
        store: MeetingStore,
        *,
        get_settings: Callable[[], object],
        update_settings: Callable[..., None],
        on_start_recording: Callable[[str], None],
        on_pause_toggle: Callable[[], None],
        on_stop_recording: Callable[[bool], None],
        on_add_live_marker: Callable[[str], None],
        on_live_preview_toggled: Callable[[bool], None],
        on_import_file: Callable[[Path], None],
        on_transcribe_requested: Callable[[int], None],
        on_cancel_transcription: Callable[[int], None],
        on_rename_speaker: Callable[[int, str, str], None],
        on_reassign_segment_speaker: Callable[[int, int, str], None],
        on_copy_text: Callable[[str, str], None],
        on_export_requested: Callable[[int, str], None],
        on_open_folder: Callable[[int], None],
        on_open_preferences: Callable[[], None],
        on_player_load: Callable[[str], None],
        on_player_toggle: Callable[[], None],
        on_player_seek: Callable[[float], None],
        on_player_stop: Callable[[], None],
        on_quit_requested: Callable[[], None],
    ) -> None:
        super().__init__(application=application)
        self.set_title(APP_NAME)
        settings = get_settings()
        self.set_default_size(
            int(getattr(settings, "window_width", 1120)),
            int(getattr(settings, "window_height", 720)),
        )
        self.set_size_request(760, 500)

        self._store = store
        self._get_settings = get_settings
        self._update_settings = update_settings
        self._on_start_recording = on_start_recording
        self._on_pause_toggle = on_pause_toggle
        self._on_stop_recording = on_stop_recording
        self._on_add_live_marker = on_add_live_marker
        self._on_live_preview_toggled = on_live_preview_toggled
        self._on_import_file = on_import_file
        self._on_transcribe_requested = on_transcribe_requested
        self._on_cancel_transcription = on_cancel_transcription
        self._on_rename_speaker = on_rename_speaker
        self._on_reassign_segment_speaker = on_reassign_segment_speaker
        self._on_copy_text = on_copy_text
        self._on_export_requested = on_export_requested
        self._on_open_folder = on_open_folder
        self._on_open_preferences = on_open_preferences
        self._on_player_load = on_player_load
        self._on_player_toggle = on_player_toggle
        self._on_player_seek = on_player_seek
        self._on_player_stop = on_player_stop
        self._on_quit_requested = on_quit_requested

        self._current_record: MeetingRecord | None = None
        self._records_by_id: dict[int, MeetingRecord] = {}
        self._rows_by_id: dict[int, Gtk.ListBoxRow] = {}
        self._search_query = ""
        self._pinned_only = False
        self._is_recording = False
        self._is_paused = False
        self._updating_ui = False
        self._save_timer_id: int | None = None
        self._notes_timer_id: int | None = None
        self._title_timer_id: int | None = None
        self._pulse_timer_id: int | None = None
        self._pulse_state = False
        self._seeking = False
        self._player_duration = 0.0
        self._active_transcribe_id: int | None = None
        self._live_segments: list[TranscriptSegment] = []
        self._speaker_color_map: dict[str, str] = {}
        self._live_preview_count = 0

        self._build_ui()
        self._setup_drop_target()
        self._setup_shortcuts()
        self.connect("close-request", self._on_close_request)
        self.reload_meetings(select_first=True)

    # ── UI Construction ──────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        self._toast_overlay = Adw.ToastOverlay()

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root.append(self._build_header_bar())

        self._paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self._paned.set_vexpand(True)
        self._paned.set_hexpand(True)
        self._paned.set_shrink_start_child(False)
        self._paned.set_shrink_end_child(False)
        self._paned.set_resize_start_child(False)
        self._paned.set_resize_end_child(True)
        self._paned.set_position(300)

        self._paned.set_start_child(self._build_sidebar())
        self._paned.set_end_child(self._build_content_stack())

        root.append(self._paned)
        self._toast_overlay.set_child(root)
        self.set_content(self._toast_overlay)

    def _build_header_bar(self) -> Adw.HeaderBar:
        header = Adw.HeaderBar()
        title_widget = Adw.WindowTitle(title=APP_NAME, subtitle="Grabación y transcripción offline")
        header.set_title_widget(title_widget)

        self._header_rec_btn = Gtk.Button()
        rec_box = Gtk.Box(spacing=6)
        rec_box.append(Gtk.Image.new_from_icon_name("media-record-symbolic"))
        self._header_rec_lbl = Gtk.Label(label="Grabar")
        rec_box.append(self._header_rec_lbl)
        self._header_rec_btn.set_child(rec_box)
        self._header_rec_btn.add_css_class("suggested-action")
        self._header_rec_btn.set_tooltip_text("Iniciar o detener grabación (Ctrl+R)")
        self._header_rec_btn.connect("clicked", self._on_header_record_clicked)
        header.pack_start(self._header_rec_btn)

        import_btn = Gtk.Button(icon_name="document-open-symbolic")
        import_btn.set_tooltip_text("Importar audio o vídeo (Ctrl+O)")
        import_btn.connect("clicked", lambda _b: self.open_import_dialog())
        header.pack_start(import_btn)

        menu = Gio.Menu()
        menu.append("Preferencias", "app.preferences")
        menu.append("Acerca de MeetNote", "app.about")
        menu.append("Salir", "app.quit")
        menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu)
        header.pack_end(menu_btn)

        prefs_btn = Gtk.Button(icon_name="emblem-system-symbolic")
        prefs_btn.set_tooltip_text("Preferencias (Ctrl+,)")
        prefs_btn.connect("clicked", lambda _b: self._on_open_preferences())
        header.pack_end(prefs_btn)

        return header

    def _build_sidebar(self) -> Gtk.Widget:
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sidebar.set_size_request(250, -1)
        sidebar.add_css_class("sidebar-pane")

        search_row = Gtk.Box(spacing=6, margin_start=10, margin_end=10, margin_top=10)
        self._search_entry = Gtk.SearchEntry(placeholder_text="Buscar reuniones…", hexpand=True)
        self._search_entry.connect("search-changed", self._on_search_changed)
        search_row.append(self._search_entry)

        self._pin_filter_btn = Gtk.ToggleButton(icon_name="view-pin-symbolic")
        self._pin_filter_btn.set_tooltip_text("Solo fijadas")
        self._pin_filter_btn.connect("toggled", self._on_pin_filter_toggled)
        search_row.append(self._pin_filter_btn)
        sidebar.append(search_row)

        scrolled = Gtk.ScrolledWindow(vexpand=True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        self._list_box = Gtk.ListBox()
        self._list_box.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._list_box.add_css_class("meeting-list")
        self._list_box.connect("row-selected", self._on_row_selected)
        scrolled.set_child(self._list_box)
        sidebar.append(scrolled)

        self._sidebar_empty_lbl = Gtk.Label(
            label="Sin reuniones guardadas",
            margin_top=12,
            margin_bottom=12,
        )
        self._sidebar_empty_lbl.add_css_class("dim-label")
        self._sidebar_empty_lbl.set_visible(False)
        sidebar.append(self._sidebar_empty_lbl)

        return sidebar

    def _build_content_stack(self) -> Gtk.Widget:
        self._stack = Gtk.Stack()
        self._stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._stack.set_transition_duration(140)
        self._stack.add_named(self._build_welcome_page(), "welcome")
        self._stack.add_named(self._build_recording_page(), "recording")
        self._stack.add_named(self._build_detail_page(), "detail")
        self._stack.set_visible_child_name("welcome")
        return self._stack

    def _build_welcome_page(self) -> Gtk.Widget:
        scroller = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=14,
            valign=Gtk.Align.CENTER,
            halign=Gtk.Align.CENTER,
            margin_start=32,
            margin_end=32,
            margin_top=24,
            margin_bottom=24,
        )

        icon = Gtk.Image.new_from_icon_name("io.github.meetnote.App")
        icon.set_pixel_size(96)
        box.append(icon)

        title = Gtk.Label(label="Graba y transcribe tus reuniones", wrap=True, justify=Gtk.Justification.CENTER)
        title.add_css_class("title-1")
        box.append(title)

        desc = Gtk.Label(
            label=(
                "Captura tu micrófono y el audio de Teams, Meet o Zoom al mismo tiempo.\n"
                "Todo se transcribe 100% offline en tu equipo con Whisper."
            ),
            wrap=True,
            justify=Gtk.Justification.CENTER,
        )
        desc.add_css_class("dim-label")
        box.append(desc)

        mode_row = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER, margin_top=6)
        mode_row.append(Gtk.Label(label="Modo:"))
        self._welcome_mode_dd = Gtk.DropDown.new_from_strings([label for _, label in CAPTURE_MODES])
        cur_mode = getattr(self._get_settings(), "capture_mode", "both")
        idx = next((i for i, (c, _) in enumerate(CAPTURE_MODES) if c == cur_mode), 0)
        self._welcome_mode_dd.set_selected(idx)
        mode_row.append(self._welcome_mode_dd)
        box.append(mode_row)

        btn_row = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER, margin_top=4)
        start_btn = Gtk.Button(label="Iniciar grabación")
        start_btn.add_css_class("suggested-action")
        start_btn.add_css_class("pill")
        start_btn.connect("clicked", self._on_welcome_start_clicked)
        btn_row.append(start_btn)

        imp_btn = Gtk.Button(label="Importar audio / vídeo")
        imp_btn.add_css_class("pill")
        imp_btn.connect("clicked", lambda _b: self.open_import_dialog())
        btn_row.append(imp_btn)
        box.append(btn_row)

        hint = Gtk.Label(
            label="También puedes arrastrar un archivo .mp3, .m4a, .wav, .ogg, .flac o .mp4 aquí",
            wrap=True,
            justify=Gtk.Justification.CENTER,
            margin_top=6,
        )
        hint.add_css_class("welcome-hint")
        box.append(hint)

        scroller.set_child(box)
        return scroller

    def _build_recording_page(self) -> Gtk.Widget:
        scroller = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        outer = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=18,
            halign=Gtk.Align.CENTER,
            valign=Gtk.Align.CENTER,
            margin_top=28,
            margin_bottom=28,
            margin_start=28,
            margin_end=28,
        )
        outer.set_size_request(460, -1)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        card.add_css_class("record-card")

        top_status = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER)
        self._rec_dot = Gtk.Box()
        self._rec_dot.set_valign(Gtk.Align.CENTER)
        self._rec_dot.add_css_class("record-dot")
        top_status.append(self._rec_dot)
        self._rec_state_lbl = Gtk.Label(label="Grabando reunión…")
        self._rec_state_lbl.add_css_class("heading")
        top_status.append(self._rec_state_lbl)
        card.append(top_status)

        self._rec_timer_lbl = Gtk.Label(label="00:00", halign=Gtk.Align.CENTER)
        self._rec_timer_lbl.add_css_class("record-timer")
        card.append(self._rec_timer_lbl)

        self._rec_mode_lbl = Gtk.Label(label="", halign=Gtk.Align.CENTER)
        self._rec_mode_lbl.add_css_class("dim-label")
        card.append(self._rec_mode_lbl)

        meters = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=4)

        self._mic_meter_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._mic_meter_box.append(Gtk.Label(label="Micrófono (Tú)", xalign=0.0))
        self._mic_meter = Gtk.ProgressBar()
        self._mic_meter.add_css_class("vu-meter")
        self._mic_meter_box.append(self._mic_meter)
        meters.append(self._mic_meter_box)

        self._sys_meter_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._sys_meter_box.append(Gtk.Label(label="Audio del sistema (Reunión)", xalign=0.0))
        self._sys_meter = Gtk.ProgressBar()
        self._sys_meter.add_css_class("vu-meter")
        self._sys_meter.add_css_class("vu-meter-sys")
        self._sys_meter_box.append(self._sys_meter)
        meters.append(self._sys_meter_box)
        card.append(meters)

        btn_row = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER, margin_top=8)
        self._pause_btn = Gtk.Button(label="Pausar")
        self._pause_btn.add_css_class("pill")
        self._pause_btn.connect("clicked", lambda _b: self._on_pause_toggle())
        btn_row.append(self._pause_btn)

        stop_transcribe_btn = Gtk.Button(label="Detener y transcribir")
        stop_transcribe_btn.add_css_class("destructive-action")
        stop_transcribe_btn.add_css_class("pill")
        stop_transcribe_btn.connect("clicked", lambda _b: self._on_stop_recording(True))
        btn_row.append(stop_transcribe_btn)

        stop_only_btn = Gtk.Button(label="Solo guardar")
        stop_only_btn.add_css_class("pill")
        stop_only_btn.connect("clicked", lambda _b: self._on_stop_recording(False))
        btn_row.append(stop_only_btn)
        card.append(btn_row)

        outer.append(card)

        # Live transcript preview during recording
        lp_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        lp_card.add_css_class("record-card")
        lp_hdr = Gtk.Box(spacing=8)
        lp_title = Gtk.Label(label="Vista previa en vivo", xalign=0.0, hexpand=True)
        lp_title.add_css_class("heading")
        lp_hdr.append(lp_title)
        self._lp_status_lbl = Gtk.Label(label="Listo")
        self._lp_status_lbl.add_css_class("live-preview-status")
        lp_hdr.append(self._lp_status_lbl)
        self._lp_switch = Gtk.Switch(
            active=bool(getattr(self._get_settings(), "live_preview_enabled", True)),
            valign=Gtk.Align.CENTER,
        )
        self._lp_switch.set_tooltip_text("Activar/desactivar transcripción provisional en vivo")
        self._lp_switch.connect("notify::active", self._on_lp_switch_toggled)
        lp_hdr.append(self._lp_switch)
        lp_card.append(lp_hdr)

        self._lp_scroll = Gtk.ScrolledWindow()
        self._lp_scroll.add_css_class("live-preview-scroll")
        self._lp_scroll.set_min_content_height(110)
        self._lp_scroll.set_max_content_height(210)
        self._lp_scroll.set_propagate_natural_height(True)
        self._lp_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._lp_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._lp_empty_lbl = Gtk.Label(
            label="El texto aparecerá aquí cada pocos segundos mientras hablas…",
            xalign=0.0,
            wrap=True,
        )
        self._lp_empty_lbl.add_css_class("dim-label")
        self._lp_box.append(self._lp_empty_lbl)
        self._lp_scroll.set_child(self._lp_box)
        lp_card.append(self._lp_scroll)
        outer.append(lp_card)

        # Quick timestamped marker capture during live call
        marker_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        marker_card.add_css_class("record-card")
        marker_card.append(Gtk.Label(label="Marcador rápido durante la llamada (Ctrl+M)", xalign=0.0))

        m_row = Gtk.Box(spacing=8)
        self._live_marker_entry = Gtk.Entry(
            placeholder_text="Ej: Decisión: aprobar despliegue el viernes…",
            hexpand=True,
        )
        self._live_marker_entry.connect("activate", self._on_submit_live_marker)
        m_row.append(self._live_marker_entry)
        add_m_btn = Gtk.Button(label="Añadir")
        add_m_btn.connect("clicked", self._on_submit_live_marker)
        m_row.append(add_m_btn)
        marker_card.append(m_row)

        self._live_markers_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        marker_card.append(self._live_markers_box)
        outer.append(marker_card)

        scroller.set_child(outer)
        return scroller

    def _build_detail_page(self) -> Gtk.Widget:
        page = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=12,
            margin_start=18,
            margin_end=18,
            margin_top=14,
            margin_bottom=14,
        )

        # Title + pin + actions
        title_row = Gtk.Box(spacing=8)
        self._title_entry = Gtk.Entry(hexpand=True)
        self._title_entry.add_css_class("title-entry")
        self._title_entry.connect("changed", self._on_title_changed)
        title_row.append(self._title_entry)

        self._pin_btn = Gtk.ToggleButton(icon_name="view-pin-symbolic")
        self._pin_btn.set_tooltip_text("Fijar reunión")
        self._pin_btn.connect("toggled", self._on_pin_toggled)
        title_row.append(self._pin_btn)

        self._transcribe_btn = Gtk.Button(label="Transcribir")
        self._transcribe_btn.add_css_class("suggested-action")
        self._transcribe_btn.connect("clicked", self._on_transcribe_clicked)
        title_row.append(self._transcribe_btn)

        copy_btn = Gtk.Button(icon_name="edit-copy-symbolic")
        copy_btn.set_tooltip_text("Copiar transcripción")
        copy_btn.connect("clicked", self._on_copy_clicked)
        title_row.append(copy_btn)

        export_menu = Gio.Menu()
        export_menu.append("Exportar Markdown (.md)", "win.export-md")
        export_menu.append("Exportar texto plano (.txt)", "win.export-txt")
        export_menu.append("Exportar subtítulos (.srt)", "win.export-srt")
        export_menu.append("Exportar subtítulos (.vtt)", "win.export-vtt")
        export_menu.append("Copiar prompt de resumen (IA)", "win.copy-summary-prompt")
        export_menu.append("Abrir carpeta del audio", "win.open-folder")
        export_btn = Gtk.MenuButton(label="Exportar", menu_model=export_menu)
        title_row.append(export_btn)

        del_btn = Gtk.Button(icon_name="user-trash-symbolic")
        del_btn.add_css_class("destructive-action")
        del_btn.set_tooltip_text("Eliminar reunión")
        del_btn.connect("clicked", self._on_delete_clicked)
        title_row.append(del_btn)
        page.append(title_row)

        # Metadata badges
        self._meta_box = Gtk.Box(spacing=6)
        self._meta_box.set_halign(Gtk.Align.START)
        page.append(self._meta_box)

        # Transcription progress banner
        self._progress_banner = Gtk.Box(spacing=10)
        self._progress_banner.add_css_class("progress-banner")
        self._progress_banner.set_visible(False)

        self._progress_spinner = Gtk.Spinner()
        self._progress_banner.append(self._progress_spinner)

        p_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        self._progress_lbl = Gtk.Label(label="Preparando transcripción…", xalign=0.0)
        p_col.append(self._progress_lbl)
        self._progress_bar = Gtk.ProgressBar()
        p_col.append(self._progress_bar)
        self._progress_banner.append(p_col)

        cancel_btn = Gtk.Button(label="Cancelar")
        cancel_btn.connect("clicked", self._on_cancel_transcribe_clicked)
        self._progress_banner.append(cancel_btn)
        page.append(self._progress_banner)

        # Error banner
        self._error_banner = Gtk.Label(xalign=0.0, wrap=True)
        self._error_banner.add_css_class("error")
        self._error_banner.set_visible(False)
        page.append(self._error_banner)

        # Audio player bar
        self._player_card = Gtk.Box(spacing=10)
        self._player_card.add_css_class("player-card")
        self._play_btn = Gtk.Button(icon_name="media-playback-start-symbolic")
        self._play_btn.add_css_class("circular")
        self._play_btn.set_tooltip_text("Reproducir / Pausar")
        self._play_btn.connect("clicked", lambda _b: self._on_player_toggle())
        self._player_card.append(self._play_btn)

        self._seek_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 1.0, 0.5)
        self._seek_scale.set_draw_value(False)
        self._seek_scale.set_hexpand(True)
        self._seek_scale.connect("change-value", self._on_seek_change_value)
        self._player_card.append(self._seek_scale)

        self._player_time_lbl = Gtk.Label(label="00:00 / 00:00")
        self._player_time_lbl.add_css_class("player-time")
        self._player_card.append(self._player_time_lbl)
        page.append(self._player_card)

        # Content tabs
        self._detail_stack = Gtk.Stack()
        self._detail_stack.set_vexpand(True)
        self._detail_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)

        switcher = Gtk.StackSwitcher()
        switcher.set_stack(self._detail_stack)

        tab_bar = Gtk.Box(spacing=10)
        tab_bar.append(switcher)
        spacer = Gtk.Box(hexpand=True)
        tab_bar.append(spacer)

        self._seg_mode_btn = Gtk.ToggleButton(label="Segmentos", active=True)
        self._txt_mode_btn = Gtk.ToggleButton(label="Texto editable")
        self._txt_mode_btn.set_group(self._seg_mode_btn)
        self._seg_mode_btn.connect("toggled", self._on_view_mode_toggled)

        view_toggle_box = Gtk.Box(spacing=0)
        view_toggle_box.add_css_class("linked")
        view_toggle_box.append(self._seg_mode_btn)
        view_toggle_box.append(self._txt_mode_btn)
        self._view_toggle_box = view_toggle_box
        tab_bar.append(view_toggle_box)
        page.append(tab_bar)

        # Tab 1: Transcript
        self._transcript_stack = Gtk.Stack()
        self._transcript_stack.set_vexpand(True)

        # 1a: Segments list
        seg_scroll = Gtk.ScrolledWindow(vexpand=True)
        seg_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._segments_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._segments_box.set_margin_top(4)
        self._segments_box.set_margin_bottom(8)
        seg_scroll.set_child(self._segments_box)
        self._transcript_stack.add_named(seg_scroll, "segments")

        # 1b: Editable plain text
        ed_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        ed_frame.add_css_class("editor-card")
        ed_scroll = Gtk.ScrolledWindow(vexpand=True)
        self._transcript_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self._transcript_view.add_css_class("editor-text")
        self._transcript_buf = self._transcript_view.get_buffer()
        self._transcript_buf.connect("changed", self._on_transcript_buffer_changed)
        ed_scroll.set_child(self._transcript_view)
        ed_frame.append(ed_scroll)
        self._transcript_stack.add_named(ed_frame, "text")

        # 1c: Empty / untranscribed CTA
        cta_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=12,
            halign=Gtk.Align.CENTER,
            valign=Gtk.Align.CENTER,
        )
        cta_icon = Gtk.Image.new_from_icon_name("audio-x-generic-symbolic")
        cta_icon.set_pixel_size(48)
        cta_icon.add_css_class("dim-label")
        cta_box.append(cta_icon)
        cta_title = Gtk.Label(label="Esta reunión aún no está transcrita")
        cta_title.add_css_class("title-3")
        cta_box.append(cta_title)

        opt_row = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER)
        self._cta_model_dd = Gtk.DropDown.new_from_strings([f"{l} ({s})" for _, l, s in WHISPER_MODELS])
        self._cta_lang_dd = Gtk.DropDown.new_from_strings([l for _, l in TRANSCRIPTION_LANGUAGES])
        self._sync_cta_dropdowns()
        self._cta_model_dd.connect("notify::selected", self._on_cta_model_changed)
        self._cta_lang_dd.connect("notify::selected", self._on_cta_lang_changed)
        opt_row.append(self._cta_model_dd)
        opt_row.append(self._cta_lang_dd)
        cta_box.append(opt_row)

        cta_btn = Gtk.Button(label="Transcribir ahora con Whisper offline")
        cta_btn.add_css_class("suggested-action")
        cta_btn.add_css_class("pill")
        cta_btn.connect("clicked", self._on_transcribe_clicked)
        cta_box.append(cta_btn)
        self._transcript_stack.add_named(cta_box, "empty")

        self._detail_stack.add_titled(self._transcript_stack, "transcript", "Transcripción")

        # Tab 2: Notes & Markers
        notes_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=4)

        m_hdr = Gtk.Box(spacing=8)
        m_hdr.append(Gtk.Label(label="Marcadores de la reunión", xalign=0.0, hexpand=True))
        self._detail_marker_entry = Gtk.Entry(
            placeholder_text="Añadir marcador en la posición actual…",
            hexpand=True,
        )
        self._detail_marker_entry.connect("activate", self._on_add_detail_marker)
        m_hdr.append(self._detail_marker_entry)
        dm_btn = Gtk.Button(label="Añadir")
        dm_btn.connect("clicked", self._on_add_detail_marker)
        m_hdr.append(dm_btn)
        notes_box.append(m_hdr)

        self._detail_markers_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        notes_box.append(self._detail_markers_box)

        notes_box.append(Gtk.Label(label="Notas libres", xalign=0.0))
        notes_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        notes_card.add_css_class("editor-card")
        notes_scroll = Gtk.ScrolledWindow(vexpand=True)
        self._notes_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self._notes_view.add_css_class("editor-text")
        self._notes_buf = self._notes_view.get_buffer()
        self._notes_buf.connect("changed", self._on_notes_buffer_changed)
        notes_scroll.set_child(self._notes_view)
        notes_card.append(notes_scroll)
        notes_box.append(notes_card)

        self._detail_stack.add_titled(notes_box, "notes", "Notas y marcadores")
        page.append(self._detail_stack)

        self._register_window_actions()
        return page

    def _register_window_actions(self) -> None:
        for name, fmt in (
            ("export-md", "md"),
            ("export-txt", "txt"),
            ("export-srt", "srt"),
            ("export-vtt", "vtt"),
        ):
            act = Gio.SimpleAction.new(name, None)
            act.connect("activate", lambda _a, _p, f=fmt: self._trigger_export(f))
            self.add_action(act)

        prompt_act = Gio.SimpleAction.new("copy-summary-prompt", None)
        prompt_act.connect("activate", lambda _a, _p: self._trigger_export("prompt"))
        self.add_action(prompt_act)

        folder_act = Gio.SimpleAction.new("open-folder", None)
        folder_act.connect("activate", lambda _a, _p: self._trigger_open_folder())
        self.add_action(folder_act)

    def _setup_drop_target(self) -> None:
        drop = Gtk.DropTarget.new(Gio.File, Gdk.DragAction.COPY)
        drop.connect("enter", self._on_drop_enter)
        drop.connect("leave", self._on_drop_leave)
        drop.connect("drop", self._on_drop_file)
        self._toast_overlay.add_controller(drop)

    def _setup_shortcuts(self) -> None:
        controller = Gtk.ShortcutController()
        controller.set_scope(Gtk.ShortcutScope.MANAGED)
        shortcuts = [
            ("<Control>r", lambda: self._on_header_record_clicked(None)),
            ("<Control>o", self.open_import_dialog),
            ("<Control>f", lambda: self._search_entry.grab_focus()),
            ("<Control>comma", self._on_open_preferences),
            ("<Control>m", self._focus_marker_input),
            ("<Control>q", self._on_quit_requested),
        ]
        for accel, cb in shortcuts:
            trigger = Gtk.ShortcutTrigger.parse_string(accel)
            action = Gtk.CallbackAction.new(lambda _w, _d, fn=cb: (fn(), True)[1])
            controller.add_shortcut(Gtk.Shortcut.new(trigger, action))
        self.add_controller(controller)

    # ── Public State Updates ─────────────────────────────────────────────────

    def show_toast(self, message: str) -> None:
        self._toast_overlay.add_toast(Adw.Toast.new(message))

    def sync_preferences(self) -> None:
        self._sync_cta_dropdowns()
        s = self._get_settings()
        cur_mode = getattr(s, "capture_mode", "both")
        idx = next((i for i, (c, _) in enumerate(CAPTURE_MODES) if c == cur_mode), 0)
        self._welcome_mode_dd.set_selected(idx)
        lp_enabled = bool(getattr(s, "live_preview_enabled", True))
        self._updating_ui = True
        self._lp_switch.set_active(lp_enabled)
        self._updating_ui = False
        self._lp_scroll.set_visible(lp_enabled)

    def reload_meetings(self, *, select_id: int | None = None, select_first: bool = False) -> None:
        meetings = self._store.list(search=self._search_query, pinned_only=self._pinned_only)
        target_id = select_id
        if target_id is None and not select_first and self._current_record is not None:
            target_id = self._current_record.id

        self._records_by_id = {m.id: m for m in meetings}
        self._rows_by_id = {}

        child = self._list_box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._list_box.remove(child)
            child = nxt

        for m in meetings:
            row = self._build_meeting_row(m)
            self._list_box.append(row)
            self._rows_by_id[m.id] = row

        self._sidebar_empty_lbl.set_visible(len(meetings) == 0)

        if self._is_recording:
            return

        if not meetings:
            self._current_record = None
            self._on_player_stop()
            self._stack.set_visible_child_name("welcome")
            return

        chosen = None
        if target_id is not None and target_id in self._rows_by_id:
            chosen = self._rows_by_id[target_id]
        elif select_first or self._current_record is None:
            chosen = self._rows_by_id[meetings[0].id]

        if chosen is not None:
            self._list_box.select_row(chosen)
            rec = self._records_by_id[chosen.meeting_id]  # type: ignore[attr-defined]
            self._display_record(rec)

    def set_recording_state(self, recording: bool, *, paused: bool = False, capture_mode: str = "both") -> None:
        self._is_recording = recording
        self._is_paused = paused
        if recording:
            self._on_player_stop()
            self._header_rec_lbl.set_text("Detener")
            self._header_rec_btn.remove_css_class("suggested-action")
            self._header_rec_btn.add_css_class("destructive-action")
            self._rec_mode_lbl.set_text(_MODE_BADGES.get(capture_mode, capture_mode))
            self._mic_meter_box.set_visible(capture_mode in ("both", "mic"))
            self._sys_meter_box.set_visible(capture_mode in ("both", "system"))
            self._pause_btn.set_label("Reanudar" if paused else "Pausar")
            self._rec_state_lbl.set_text("Grabación en pausa" if paused else "Grabando reunión…")
            self._rec_dot.remove_css_class("record-dot-paused")
            self._rec_dot.remove_css_class("record-dot-dim")
            if paused:
                self._rec_dot.add_css_class("record-dot-paused")
            lp_enabled = bool(getattr(self._get_settings(), "live_preview_enabled", True))
            self._updating_ui = True
            self._lp_switch.set_active(lp_enabled)
            self._updating_ui = False
            self._lp_scroll.set_visible(lp_enabled)
            if paused:
                self._lp_status_lbl.set_text("En pausa")
            self._stack.set_visible_child_name("recording")
            self._start_pulse()
        else:
            self._stop_pulse()
            self._header_rec_lbl.set_text("Grabar")
            self._header_rec_btn.remove_css_class("destructive-action")
            self._header_rec_btn.add_css_class("suggested-action")
            self._mic_meter.set_fraction(0.0)
            self._sys_meter.set_fraction(0.0)
            self._clear_box(self._live_markers_box)
            self._live_marker_entry.set_text("")
            self.reset_live_preview()

    def reset_live_preview(self) -> None:
        self._live_preview_count = 0
        self._clear_box(self._lp_box)
        self._lp_empty_lbl = Gtk.Label(
            label="El texto aparecerá aquí cada pocos segundos mientras hablas…",
            xalign=0.0,
            wrap=True,
        )
        self._lp_empty_lbl.add_css_class("dim-label")
        self._lp_box.append(self._lp_empty_lbl)
        self._lp_status_lbl.set_text("Listo")

    def set_live_preview_status(self, text: str) -> None:
        self._lp_status_lbl.set_text(text)

    def append_live_preview_line(self, line: LivePreviewLine) -> None:
        if self._live_preview_count == 0:
            self._clear_box(self._lp_box)
        self._live_preview_count += 1
        # Keep last 40 preview lines so recording view stays snappy
        if self._live_preview_count > 40:
            first = self._lp_box.get_first_child()
            if first is not None:
                self._lp_box.remove(first)

        row = Gtk.Box(spacing=8)
        row.add_css_class("live-preview-line")
        ts = Gtk.Label(label=format_timestamp(line.time_sec), valign=Gtk.Align.START)
        ts.add_css_class("segment-ts")
        row.append(ts)

        sp = Gtk.Label(label=line.speaker, valign=Gtk.Align.START)
        sp.add_css_class("speaker-pill")
        sp.add_css_class(self._speaker_css_class(line.speaker))
        row.append(sp)

        txt = Gtk.Label(label=line.text, xalign=0.0, wrap=True, hexpand=True)
        row.append(txt)
        self._lp_box.append(row)

        def _scroll_bottom() -> bool:
            vadj = self._lp_scroll.get_vadjustment()
            vadj.set_value(max(0.0, vadj.get_upper() - vadj.get_page_size()))
            return False

        GLib.idle_add(_scroll_bottom)

    def update_recording_timer(self, elapsed_sec: float) -> None:
        self._rec_timer_lbl.set_text(format_timestamp(elapsed_sec))

    def update_recording_levels(self, mic_level: float, sys_level: float) -> None:
        self._mic_meter.set_fraction(max(0.0, min(1.0, mic_level)))
        self._sys_meter.set_fraction(max(0.0, min(1.0, sys_level)))

    def update_live_markers(self, markers: list[MeetingMarker]) -> None:
        self._clear_box(self._live_markers_box)
        for m in reversed(markers[-6:]):
            row = Gtk.Box(spacing=8)
            row.add_css_class("marker-card")
            ts = Gtk.Label(label=format_timestamp(m.time_sec))
            ts.add_css_class("segment-ts")
            row.append(ts)
            lbl = Gtk.Label(label=m.text, xalign=0.0, wrap=True, hexpand=True)
            row.append(lbl)
            self._live_markers_box.append(row)

    def set_transcription_progress(self, meeting_id: int, fraction: float, message: str) -> None:
        self._active_transcribe_id = meeting_id
        if self._current_record and self._current_record.id == meeting_id:
            self._progress_banner.set_visible(True)
            self._progress_spinner.start()
            self._progress_bar.set_fraction(max(0.0, min(1.0, fraction)))
            self._progress_lbl.set_text(f"{message} ({int(fraction * 100)}%)")
            self._transcribe_btn.set_sensitive(False)

    def append_live_segment(self, meeting_id: int, seg: TranscriptSegment) -> None:
        if self._current_record and self._current_record.id == meeting_id:
            self._live_segments.append(seg)
            if self._transcript_stack.get_visible_child_name() != "segments":
                self._transcript_stack.set_visible_child_name("segments")
                self._seg_mode_btn.set_active(True)
            self._segments_box.append(self._build_segment_row(seg))

    def finish_transcription(self, meeting_id: int) -> None:
        if self._active_transcribe_id == meeting_id:
            self._active_transcribe_id = None
        self._live_segments = []
        self._progress_spinner.stop()
        self._progress_banner.set_visible(False)
        self._transcribe_btn.set_sensitive(True)
        self.reload_meetings(select_id=meeting_id)

    def update_player_position(self, pos_sec: float, dur_sec: float) -> None:
        if dur_sec > 0:
            self._player_duration = dur_sec
            self._seek_scale.set_range(0.0, dur_sec)
        if not self._seeking:
            self._seek_scale.set_value(min(pos_sec, max(1.0, self._player_duration)))
        self._player_time_lbl.set_text(
            f"{format_timestamp(pos_sec)} / {format_timestamp(self._player_duration)}"
        )

    def update_player_state(self, playing: bool) -> None:
        self._play_btn.set_icon_name(
            "media-playback-pause-symbolic" if playing else "media-playback-start-symbolic"
        )

    def open_import_dialog(self) -> None:
        chooser = Gtk.FileChooserNative.new(
            "Importar audio o vídeo de reunión",
            self,
            Gtk.FileChooserAction.OPEN,
            "Importar",
            "Cancelar",
        )
        flt = Gtk.FileFilter()
        flt.set_name("Audio y vídeo")
        for ext in sorted(SUPPORTED_AUDIO_EXTENSIONS):
            flt.add_pattern(f"*{ext}")
            flt.add_pattern(f"*{ext.upper()}")
        chooser.add_filter(flt)

        def _on_response(dialog: Gtk.FileChooserNative, response: int) -> None:
            if response == Gtk.ResponseType.ACCEPT:
                gfile = dialog.get_file()
                if gfile and gfile.get_path():
                    self._on_import_file(Path(gfile.get_path()))
            dialog.destroy()

        chooser.connect("response", _on_response)
        chooser.show()

    def ask_save_export_path(self, default_name: str, ext: str, callback: Callable[[Path], None]) -> None:
        chooser = Gtk.FileChooserNative.new(
            f"Exportar como .{ext}",
            self,
            Gtk.FileChooserAction.SAVE,
            "Guardar",
            "Cancelar",
        )
        chooser.set_current_name(default_name)

        def _on_response(dialog: Gtk.FileChooserNative, response: int) -> None:
            if response == Gtk.ResponseType.ACCEPT:
                gfile = dialog.get_file()
                if gfile and gfile.get_path():
                    callback(Path(gfile.get_path()))
            dialog.destroy()

        chooser.connect("response", _on_response)
        chooser.show()

    # ── Internal Helpers ─────────────────────────────────────────────────────

    def _build_meeting_row(self, m: MeetingRecord) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        row.meeting_id = m.id  # type: ignore[attr-defined]
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.add_css_class("meeting-row")

        top = Gtk.Box(spacing=6)
        if m.pinned:
            pin_icon = Gtk.Image.new_from_icon_name("view-pin-symbolic")
            pin_icon.set_pixel_size(13)
            top.append(pin_icon)
        title = Gtk.Label(label=m.title, xalign=0.0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        title.add_css_class("meeting-row-title")
        row.title_label = title  # type: ignore[attr-defined]
        top.append(title)
        box.append(top)

        meta = Gtk.Box(spacing=6)
        when = _relative_time(m.created_at)
        dur = format_timestamp(m.duration_sec) if m.duration_sec > 0 else "--:--"
        meta_lbl = Gtk.Label(label=f"{when} · {dur}", xalign=0.0, hexpand=True)
        meta_lbl.add_css_class("meeting-row-meta")
        meta.append(meta_lbl)

        st_text, st_cls = _STATUS_LABELS.get(m.status, (m.status, "status-chip"))
        chip = Gtk.Label(label=st_text)
        for cls in st_cls.split():
            chip.add_css_class(cls)
        meta.append(chip)
        box.append(meta)

        row.set_child(box)
        return row

    def _display_record(self, rec: MeetingRecord) -> None:
        self._flush_pending_saves()
        self._updating_ui = True
        try:
            self._current_record = rec
            self._stack.set_visible_child_name("detail")

            self._title_entry.set_text(rec.title)
            self._pin_btn.set_active(rec.pinned)

            # Meta badges
            self._clear_box(self._meta_box)
            self._add_badge(self._meta_box, format_timestamp(rec.duration_sec), accent=True)
            self._add_badge(self._meta_box, _MODE_BADGES.get(rec.capture_mode, rec.capture_mode))
            if rec.detected_language or rec.language:
                self._add_badge(self._meta_box, (rec.detected_language or rec.language).upper())
            if rec.model:
                self._add_badge(self._meta_box, f"Whisper {rec.model}")
            if rec.mic_path and rec.system_path:
                self._add_badge(self._meta_box, "Dual-Track")
            unique_speakers = {s.speaker for s in rec.segments if s.speaker}
            if len(unique_speakers) >= 2:
                self._add_badge(self._meta_box, f"{len(unique_speakers)} personas")

            # Transcription state
            is_working = rec.status == "transcribing" or self._active_transcribe_id == rec.id
            self._progress_banner.set_visible(is_working)
            self._transcribe_btn.set_sensitive(not is_working)
            self._transcribe_btn.set_label("Re-transcribir" if rec.segments or rec.transcript_text else "Transcribir")
            if is_working:
                self._progress_spinner.start()
            else:
                self._progress_spinner.stop()

            self._error_banner.set_visible(rec.status == "error" and bool(rec.error_message))
            self._error_banner.set_text(rec.error_message)

            # Player
            has_audio = bool(rec.audio_path) and Path(rec.audio_path).is_file()
            self._player_card.set_visible(has_audio)
            self._player_duration = rec.duration_sec
            if has_audio:
                self._on_player_load(rec.audio_path)
                self._seek_scale.set_range(0.0, max(1.0, rec.duration_sec))
                self._player_time_lbl.set_text(f"00:00 / {format_timestamp(rec.duration_sec)}")
            else:
                self._on_player_stop()

            # Transcript view
            self._speaker_color_map = {}
            self._transcript_buf.set_text(rec.transcript_text)
            self._clear_box(self._segments_box)
            if rec.segments:
                all_speakers = sorted({s.speaker for s in rec.segments if s.speaker})
                for idx, seg in enumerate(rec.segments):
                    self._segments_box.append(
                        self._build_segment_row(seg, segment_index=idx, all_speakers=all_speakers)
                    )
                self._view_toggle_box.set_visible(True)
                self._transcript_stack.set_visible_child_name(
                    "segments" if self._seg_mode_btn.get_active() else "text"
                )
            elif rec.transcript_text.strip():
                self._view_toggle_box.set_visible(True)
                self._txt_mode_btn.set_active(True)
                self._transcript_stack.set_visible_child_name("text")
            elif is_working:
                self._view_toggle_box.set_visible(False)
                self._transcript_stack.set_visible_child_name("segments")
                for seg in self._live_segments:
                    self._segments_box.append(self._build_segment_row(seg))
            else:
                self._view_toggle_box.set_visible(False)
                self._transcript_stack.set_visible_child_name("empty")

            # Notes & markers
            self._notes_buf.set_text(rec.notes)
            self._render_detail_markers(rec)
        finally:
            self._updating_ui = False

    def _speaker_css_class(self, speaker: str) -> str:
        settings = self._get_settings()
        mic_lbl = getattr(settings, "speaker_mic_label", "Tú")
        sys_lbl = getattr(settings, "speaker_system_label", "Reunión")
        if speaker == mic_lbl:
            return "speaker-mic"
        if speaker == sys_lbl:
            return "speaker-system"
        if speaker not in self._speaker_color_map:
            slot = len(self._speaker_color_map) % len(_PARTICIPANT_CLASSES)
            self._speaker_color_map[speaker] = _PARTICIPANT_CLASSES[slot]
        return self._speaker_color_map[speaker]

    def _build_segment_row(
        self,
        seg: TranscriptSegment,
        *,
        segment_index: int | None = None,
        all_speakers: list[str] | None = None,
    ) -> Gtk.Widget:
        row = Gtk.Box(spacing=10)
        row.add_css_class("segment-row")

        ts_btn = Gtk.Button(label=format_timestamp(seg.start), valign=Gtk.Align.START)
        ts_btn.add_css_class("flat")
        ts_btn.add_css_class("segment-ts")
        ts_btn.set_tooltip_text("Saltar a este momento en el audio")
        ts_btn.connect("clicked", lambda _b, t=seg.start: self._on_player_seek(t))
        row.append(ts_btn)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        if seg.speaker:
            sp_btn = Gtk.MenuButton(halign=Gtk.Align.START)
            sp_btn.set_has_frame(False)
            sp_btn.add_css_class("speaker-btn")
            sp_lbl = Gtk.Label(label=seg.speaker)
            sp_lbl.add_css_class("speaker-pill")
            sp_lbl.add_css_class(self._speaker_css_class(seg.speaker))
            sp_btn.set_child(sp_lbl)
            sp_btn.set_tooltip_text("Clic para renombrar o cambiar hablante")
            if segment_index is not None and self._current_record is not None:
                sp_btn.set_popover(
                    self._build_speaker_popover(
                        meeting_id=self._current_record.id,
                        segment_index=segment_index,
                        current_speaker=seg.speaker,
                        all_speakers=all_speakers or [seg.speaker],
                        btn=sp_btn,
                    )
                )
            body.append(sp_btn)

        text_lbl = Gtk.Label(label=seg.text, xalign=0.0, wrap=True, selectable=True)
        body.append(text_lbl)
        row.append(body)
        return row

    def _build_speaker_popover(
        self,
        *,
        meeting_id: int,
        segment_index: int,
        current_speaker: str,
        all_speakers: list[str],
        btn: Gtk.MenuButton,
    ) -> Gtk.Popover:
        pop = Gtk.Popover()
        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=8,
            margin_start=10,
            margin_end=10,
            margin_top=10,
            margin_bottom=10,
        )
        box.append(Gtk.Label(label=f"Renombrar «{current_speaker}» en toda la reunión:", xalign=0.0))

        ren_row = Gtk.Box(spacing=6)
        entry = Gtk.Entry(text=current_speaker, width_chars=18)
        ren_btn = Gtk.Button(label="Renombrar")
        ren_btn.add_css_class("suggested-action")

        def _do_rename(_w) -> None:
            new_name = entry.get_text().strip()
            pop.popdown()
            if new_name and new_name != current_speaker:
                self._on_rename_speaker(meeting_id, current_speaker, new_name)

        entry.connect("activate", _do_rename)
        ren_btn.connect("clicked", _do_rename)
        ren_row.append(entry)
        ren_row.append(ren_btn)
        box.append(ren_row)

        others = [sp for sp in all_speakers if sp != current_speaker]
        if others:
            box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
            box.append(Gtk.Label(label="Cambiar solo este fragmento a:", xalign=0.0))
            for other in others:
                b = Gtk.Button(label=other, halign=Gtk.Align.FILL)
                b.add_css_class("flat")

                def _do_reassign(_w, target=other) -> None:
                    pop.popdown()
                    self._on_reassign_segment_speaker(meeting_id, segment_index, target)

                b.connect("clicked", _do_reassign)
                box.append(b)

        pop.set_child(box)
        return pop

    def _render_detail_markers(self, rec: MeetingRecord) -> None:
        self._clear_box(self._detail_markers_box)
        if not rec.markers:
            empty = Gtk.Label(label="Sin marcadores aún.", xalign=0.0)
            empty.add_css_class("dim-label")
            self._detail_markers_box.append(empty)
            return
        for m in sorted(rec.markers, key=lambda x: x.time_sec):
            card = Gtk.Box(spacing=8)
            card.add_css_class("marker-card")
            ts_btn = Gtk.Button(label=format_timestamp(m.time_sec))
            ts_btn.add_css_class("flat")
            ts_btn.add_css_class("segment-ts")
            ts_btn.connect("clicked", lambda _b, t=m.time_sec: self._on_player_seek(t))
            card.append(ts_btn)
            lbl = Gtk.Label(label=m.text, xalign=0.0, wrap=True, hexpand=True, selectable=True)
            card.append(lbl)
            self._detail_markers_box.append(card)

    def _add_badge(self, box: Gtk.Box, text: str, *, accent: bool = False) -> None:
        lbl = Gtk.Label(label=text)
        lbl.add_css_class("meta-badge")
        if accent:
            lbl.add_css_class("meta-badge-accent")
        box.append(lbl)

    def _sync_cta_dropdowns(self) -> None:
        s = self._get_settings()
        m_idx = next((i for i, (c, _, _) in enumerate(WHISPER_MODELS) if c == getattr(s, "whisper_model", "small")), 2)
        l_idx = next((i for i, (c, _) in enumerate(TRANSCRIPTION_LANGUAGES) if c == getattr(s, "language", "es")), 1)
        self._cta_model_dd.set_selected(m_idx)
        self._cta_lang_dd.set_selected(l_idx)

    @staticmethod
    def _clear_box(box: Gtk.Box) -> None:
        child = box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            box.remove(child)
            child = nxt

    def _start_pulse(self) -> None:
        if self._pulse_timer_id is None:
            self._pulse_timer_id = GLib.timeout_add(650, self._tick_pulse)

    def _stop_pulse(self) -> None:
        if self._pulse_timer_id is not None:
            GLib.source_remove(self._pulse_timer_id)
            self._pulse_timer_id = None

    def _tick_pulse(self) -> bool:
        if not self._is_recording:
            self._pulse_timer_id = None
            return False
        if self._is_paused:
            return True
        self._pulse_state = not self._pulse_state
        if self._pulse_state:
            self._rec_dot.add_css_class("record-dot-dim")
        else:
            self._rec_dot.remove_css_class("record-dot-dim")
        return True

    def _flush_pending_saves(self) -> None:
        if self._title_timer_id is not None:
            GLib.source_remove(self._title_timer_id)
            self._title_timer_id = None
            self._persist_title()
        if self._save_timer_id is not None:
            GLib.source_remove(self._save_timer_id)
            self._save_timer_id = None
            self._persist_transcript()
        if self._notes_timer_id is not None:
            GLib.source_remove(self._notes_timer_id)
            self._notes_timer_id = None
            self._persist_notes()

    def _persist_title(self) -> bool:
        self._title_timer_id = None
        if self._current_record:
            new_title = self._title_entry.get_text().strip() or "Reunión sin título"
            updated = self._store.update(self._current_record.id, title=new_title)
            if updated:
                self._current_record = updated
                self._records_by_id[updated.id] = updated
                row = self._rows_by_id.get(updated.id)
                if row is not None and hasattr(row, "title_label"):
                    row.title_label.set_text(updated.title)  # type: ignore[attr-defined]
        return False

    def _persist_transcript(self) -> bool:
        self._save_timer_id = None
        if self._current_record:
            start, end = self._transcript_buf.get_bounds()
            text = self._transcript_buf.get_text(start, end, True)
            updated = self._store.update(self._current_record.id, transcript_text=text)
            if updated:
                self._current_record = updated
        return False

    def _persist_notes(self) -> bool:
        self._notes_timer_id = None
        if self._current_record:
            start, end = self._notes_buf.get_bounds()
            text = self._notes_buf.get_text(start, end, True)
            updated = self._store.update(self._current_record.id, notes=text)
            if updated:
                self._current_record = updated
        return False

    # ── Event Handlers ───────────────────────────────────────────────────────

    def _on_header_record_clicked(self, _btn) -> None:
        if self._is_recording:
            auto_t = bool(getattr(self._get_settings(), "auto_transcribe", True))
            self._on_stop_recording(auto_t)
        else:
            mode = getattr(self._get_settings(), "capture_mode", "both")
            self._on_start_recording(mode)

    def _on_welcome_start_clicked(self, _btn) -> None:
        idx = self._welcome_mode_dd.get_selected()
        mode = CAPTURE_MODES[idx][0] if 0 <= idx < len(CAPTURE_MODES) else "both"
        self._update_settings(capture_mode=mode)
        self._on_start_recording(mode)

    def _on_submit_live_marker(self, _widget) -> None:
        text = self._live_marker_entry.get_text().strip()
        if not text:
            return
        self._live_marker_entry.set_text("")
        self._on_add_live_marker(text)

    def _on_lp_switch_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if self._updating_ui:
            return
        enabled = sw.get_active()
        self._lp_scroll.set_visible(enabled)
        self._on_live_preview_toggled(enabled)

    def _on_add_detail_marker(self, _widget) -> None:
        if not self._current_record:
            return
        text = self._detail_marker_entry.get_text().strip()
        if not text:
            return
        self._detail_marker_entry.set_text("")
        cur_time = self._seek_scale.get_value() if self._player_card.get_visible() else 0.0
        markers = list(self._current_record.markers) + [MeetingMarker(time_sec=cur_time, text=text)]
        updated = self._store.update(self._current_record.id, markers=markers)
        if updated:
            self._current_record = updated
            self._render_detail_markers(updated)
            self.show_toast("Marcador añadido")

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        self._search_query = entry.get_text()
        self.reload_meetings()

    def _on_pin_filter_toggled(self, btn: Gtk.ToggleButton) -> None:
        self._pinned_only = btn.get_active()
        self.reload_meetings(select_first=True)

    def _on_row_selected(self, _box: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None or self._is_recording:
            return
        meeting_id = getattr(row, "meeting_id", None)
        if meeting_id is None:
            return
        rec = self._store.get(meeting_id)
        if rec:
            self._display_record(rec)

    def _on_title_changed(self, _entry: Gtk.Entry) -> None:
        if self._updating_ui or not self._current_record:
            return
        if self._title_timer_id is not None:
            GLib.source_remove(self._title_timer_id)
        self._title_timer_id = GLib.timeout_add(700, self._persist_title)

    def _on_transcript_buffer_changed(self, _buf: Gtk.TextBuffer) -> None:
        if self._updating_ui or not self._current_record:
            return
        if self._save_timer_id is not None:
            GLib.source_remove(self._save_timer_id)
        self._save_timer_id = GLib.timeout_add(500, self._persist_transcript)

    def _on_notes_buffer_changed(self, _buf: Gtk.TextBuffer) -> None:
        if self._updating_ui or not self._current_record:
            return
        if self._notes_timer_id is not None:
            GLib.source_remove(self._notes_timer_id)
        self._notes_timer_id = GLib.timeout_add(500, self._persist_notes)

    def _on_pin_toggled(self, btn: Gtk.ToggleButton) -> None:
        if self._updating_ui or not self._current_record:
            return
        updated = self._store.update(self._current_record.id, pinned=btn.get_active())
        if updated:
            self._current_record = updated
            self.reload_meetings(select_id=updated.id)

    def _on_view_mode_toggled(self, _btn: Gtk.ToggleButton) -> None:
        if self._seg_mode_btn.get_active():
            self._transcript_stack.set_visible_child_name("segments")
        else:
            self._transcript_stack.set_visible_child_name("text")

    def _on_cta_model_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        idx = dd.get_selected()
        if 0 <= idx < len(WHISPER_MODELS):
            self._update_settings(whisper_model=WHISPER_MODELS[idx][0])

    def _on_cta_lang_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        idx = dd.get_selected()
        if 0 <= idx < len(TRANSCRIPTION_LANGUAGES):
            self._update_settings(language=TRANSCRIPTION_LANGUAGES[idx][0])

    def _on_transcribe_clicked(self, _btn) -> None:
        if self._current_record:
            self._live_segments = []
            self._on_transcribe_requested(self._current_record.id)

    def _on_cancel_transcribe_clicked(self, _btn) -> None:
        if self._current_record:
            self._on_cancel_transcription(self._current_record.id)

    def _on_copy_clicked(self, _btn) -> None:
        if not self._current_record:
            return
        text = self._current_record.transcript_text.strip()
        if not text:
            self.show_toast("No hay texto para copiar")
            return
        self._on_copy_text(text, "Transcripción copiada al portapapeles")

    def _trigger_export(self, fmt: str) -> None:
        if self._current_record:
            self._flush_pending_saves()
            self._on_export_requested(self._current_record.id, fmt)

    def _trigger_open_folder(self) -> None:
        if self._current_record:
            self._on_open_folder(self._current_record.id)

    def _on_delete_clicked(self, _btn) -> None:
        rec = self._current_record
        if not rec:
            return
        dlg = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.NONE,
            text=f"¿Eliminar «{rec.title}»?",
            secondary_text="Se borrarán el audio grabado, los marcadores y la transcripción.",
        )
        dlg.add_button("Cancelar", Gtk.ResponseType.CANCEL)
        del_btn = dlg.add_button("Eliminar", Gtk.ResponseType.ACCEPT)
        del_btn.add_css_class("destructive-action")

        def _on_response(dialog: Gtk.MessageDialog, response: int) -> None:
            dialog.destroy()
            if response == Gtk.ResponseType.ACCEPT:
                if self._active_transcribe_id == rec.id:
                    self._on_cancel_transcription(rec.id)
                self._on_player_stop()
                self._store.delete(rec.id, delete_files=True)
                self._current_record = None
                self.reload_meetings(select_first=True)
                self.show_toast("Reunión eliminada")

        dlg.connect("response", _on_response)
        dlg.show()

    def _on_seek_change_value(self, _scale: Gtk.Range, _scroll: Gtk.ScrollType, value: float) -> bool:
        self._seeking = True
        self._on_player_seek(max(0.0, value))
        self._seeking = False
        return False

    def _focus_marker_input(self) -> None:
        if self._is_recording:
            self._live_marker_entry.grab_focus()
        elif self._current_record:
            self._detail_stack.set_visible_child_name("notes")
            self._detail_marker_entry.grab_focus()

    def _on_drop_enter(self, _target, _x, _y):
        self._toast_overlay.add_css_class("drop-highlight")
        return Gdk.DragAction.COPY

    def _on_drop_leave(self, _target) -> None:
        self._toast_overlay.remove_css_class("drop-highlight")

    def _on_drop_file(self, _target, value, _x, _y) -> bool:
        self._toast_overlay.remove_css_class("drop-highlight")
        if isinstance(value, Gio.File) and value.get_path():
            path = Path(value.get_path())
            if path.suffix.lower() in SUPPORTED_AUDIO_EXTENSIONS:
                self._on_import_file(path)
                return True
            self.show_toast(f"Formato no soportado: {path.suffix}")
        return False

    def _on_close_request(self, _win) -> bool:
        self._flush_pending_saves()
        w = self.get_width()
        h = self.get_height()
        if w >= 600 and h >= 400:
            self._update_settings(window_width=w, window_height=h)
        keep_bg = bool(getattr(self._get_settings(), "keep_in_background", False))
        if keep_bg or self._is_recording or self._active_transcribe_id is not None:
            self.set_visible(False)
            if self._is_recording:
                self.show_toast("MeetNote sigue grabando en segundo plano")
            return True
        self._on_player_stop()
        self._on_quit_requested()
        return False
