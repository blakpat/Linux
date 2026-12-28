"""MeetNote Adw.Application lifecycle, CLI handling, recording, and Whisper orchestration."""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
import threading
from datetime import datetime
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from meetnote import APP_ID, APP_NAME, VERSION
from meetnote.audio_devices import list_audio_devices, resolve_device
from meetnote.config import ConfigManager
from meetnote.exporter import build_summary_prompt, format_timestamp, write_export
from meetnote.live_preview import LivePreviewLine, LivePreviewWorker
from meetnote.notify import copy_to_clipboard, send_notification
from meetnote.player import AudioPlayer
from meetnote.recorder import MeetingRecorder
from meetnote.storage import MeetingMarker, MeetingStore, TranscriptSegment
from meetnote.transcriber import TranscriptionCancelled, WhisperTranscriber
from meetnote.tray import TrayIcon
from meetnote.ui.main_window import MainWindow
from meetnote.ui.preferences_window import PreferencesWindow

log = logging.getLogger(__name__)
_CSS_PATH = Path(__file__).parent / "ui" / "style.css"


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9áéíóúÁÉÍÓÚñÑ_-]+", "-", text.strip()).strip("-")
    return slug[:60] or "reunion"


class MeetNoteApplication(Adw.Application):
    """Single-instance GTK4/Libadwaita app for recording and transcribing meetings offline."""

    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        GLib.set_application_name(APP_NAME)
        GLib.set_prgname(APP_ID)

        self.config_manager = ConfigManager()
        self.store = MeetingStore()
        self.transcriber = WhisperTranscriber()
        self.live_preview = LivePreviewWorker(
            on_line=self._on_live_preview_line,
            on_status=self._on_live_preview_status,
        )
        self.recorder = MeetingRecorder(
            on_levels=self._on_recorder_levels,
            on_error=self._on_recorder_error,
        )
        self.player = AudioPlayer(
            on_position=self._on_player_position,
            on_state_changed=self._on_player_state_changed,
        )

        self.window: MainWindow | None = None
        self._prefs_win: PreferencesWindow | None = None
        self._timer_id: int | None = None
        self._active_meeting_id: int | None = None
        self._active_markers: list[MeetingMarker] = []
        self._cancel_events: dict[int, threading.Event] = {}
        self._hold_guard = False
        self._tray = TrayIcon(
            on_show=self._show_window,
            on_toggle_record=self._toggle_recording,
            on_pause_toggle=self._toggle_pause,
            on_quit=self._quit_app,
            icon_theme_path=str(Path.home() / ".local" / "share" / "icons"),
        )

        self.add_main_option(
            "record",
            ord("r"),
            GLib.OptionFlags.NONE,
            GLib.OptionArg.NONE,
            "Iniciar una nueva grabación inmediatamente",
            None,
        )
        self.add_main_option(
            "toggle",
            ord("t"),
            GLib.OptionFlags.NONE,
            GLib.OptionArg.NONE,
            "Iniciar o detener la grabación actual",
            None,
        )
        self.add_main_option(
            "file",
            ord("f"),
            GLib.OptionFlags.NONE,
            GLib.OptionArg.STRING,
            "Importar y transcribir un archivo de audio o vídeo",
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
        self._load_css()
        self._register_actions()
        self._tray.start()
        if not self._hold_guard:
            self.hold()
            self._hold_guard = True

    def do_activate(self) -> None:
        win = self._ensure_window()
        win.present()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        options = command_line.get_options_dict()
        want_record = options.contains("record")
        want_toggle = options.contains("toggle")
        want_bg = options.contains("background")
        file_variant = options.lookup_value("file", GLib.VariantType.new("s"))
        file_path = file_variant.get_string() if file_variant is not None else None

        win = self._ensure_window()
        if not want_bg:
            win.present()

        if file_path:
            self._import_audio_file(Path(file_path).expanduser())
        elif want_toggle:
            if self.recorder.is_recording:
                self._stop_recording(self.config_manager.settings.auto_transcribe)
            else:
                self._start_recording(self.config_manager.settings.capture_mode)
        elif want_record and not self.recorder.is_recording:
            self._start_recording(self.config_manager.settings.capture_mode)

        return 0

    def _load_css(self) -> None:
        display = Gdk.Display.get_default()
        if display is None or not _CSS_PATH.is_file():
            return
        provider = Gtk.CssProvider()
        provider.load_from_path(str(_CSS_PATH))
        Gtk.StyleContext.add_provider_for_display(
            display,
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def _register_actions(self) -> None:
        prefs_act = Gio.SimpleAction.new("preferences", None)
        prefs_act.connect("activate", lambda _a, _p: self._open_preferences())
        self.add_action(prefs_act)

        about_act = Gio.SimpleAction.new("about", None)
        about_act.connect("activate", lambda _a, _p: self._show_about())
        self.add_action(about_act)

        quit_act = Gio.SimpleAction.new("quit", None)
        quit_act.connect("activate", lambda _a, _p: self._quit_app())
        self.add_action(quit_act)

    def _ensure_window(self) -> MainWindow:
        if self.window is None:
            self.window = MainWindow(
                self,
                self.store,
                get_settings=lambda: self.config_manager.settings,
                update_settings=self.config_manager.update,
                on_start_recording=self._start_recording,
                on_pause_toggle=self._toggle_pause,
                on_stop_recording=self._stop_recording,
                on_add_live_marker=self._add_live_marker,
                on_live_preview_toggled=self._on_live_preview_toggled,
                on_import_file=self._import_audio_file,
                on_transcribe_requested=self._start_transcription,
                on_cancel_transcription=self._cancel_transcription,
                on_rename_speaker=self._rename_speaker,
                on_reassign_segment_speaker=self._reassign_segment_speaker,
                on_copy_text=self._copy_text,
                on_export_requested=self._export_meeting,
                on_open_folder=self._open_meeting_folder,
                on_open_preferences=self._open_preferences,
                on_player_load=self.player.load,
                on_player_toggle=self.player.toggle_play,
                on_player_seek=self.player.seek,
                on_player_stop=self.player.stop,
                on_quit_requested=self._quit_app,
            )
        return self.window

    # ── Recording Lifecycle ──────────────────────────────────────────────────

    def _show_window(self) -> None:
        win = self._ensure_window()
        win.set_visible(True)
        win.present()

    def _toggle_recording(self) -> None:
        if self.recorder.is_recording:
            self._stop_recording(self.config_manager.settings.auto_transcribe)
        else:
            self._show_window()
            self._start_recording(self.config_manager.settings.capture_mode)

    def _start_recording(self, capture_mode: str) -> None:
        if self.recorder.is_recording:
            return
        win = self._ensure_window()
        s = self.config_manager.settings
        mics, monitors = list_audio_devices()
        mic_dev = resolve_device(s.mic_device, mics) if capture_mode in ("both", "mic") else None
        sys_dev = resolve_device(s.system_device, monitors) if capture_mode in ("both", "system") else None

        if capture_mode in ("both", "mic") and not mic_dev:
            win.show_toast("No se detectó ningún micrófono disponible")
            if capture_mode == "mic":
                return
        if capture_mode in ("both", "system") and not sys_dev:
            win.show_toast("No se detectó ningún monitor de audio del sistema")
            if capture_mode == "system":
                return
        if capture_mode == "both" and (not mic_dev or not sys_dev):
            capture_mode = "mic" if mic_dev else "system"

        default_title = f"Reunión {datetime.now().strftime('%d/%m/%Y %H:%M')}"
        rec = self.store.create(
            title=default_title,
            source="recording",
            capture_mode=capture_mode,
            status="pending",
            model=s.whisper_model,
            language=s.language,
        )
        folder = self.store.create_meeting_dir(rec.id)

        try:
            self.recorder.start(
                folder,
                capture_mode=capture_mode,
                mic_device=mic_dev,
                system_device=sys_dev,
                audio_format=s.audio_format,
            )
        except Exception as exc:
            self.store.delete(rec.id, delete_files=True)
            win.show_toast(f"No se pudo iniciar la grabación: {exc}")
            return

        self._active_meeting_id = rec.id
        self._active_markers = []
        win.set_recording_state(True, paused=False, capture_mode=capture_mode)
        win.update_recording_timer(0.0)
        self._tray.update_state(recording=True, paused=False, tooltip="MeetNote — Grabando 00:00")
        if self._timer_id is None:
            self._timer_id = GLib.timeout_add(250, self._tick_recording_timer)
        if s.live_preview_enabled:
            self._start_live_preview()
        if s.notifications:
            send_notification("MeetNote grabando", f"Iniciada grabación: {default_title}")

    def _start_live_preview(self) -> None:
        if not self.recorder.is_recording:
            return
        s = self.config_manager.settings
        tracks = self.recorder.get_active_raw_tracks()
        if not tracks:
            return
        self.live_preview.start(
            tracks,
            model_name=s.live_preview_model,
            language=s.language,
            interval_sec=s.live_preview_interval_sec,
            speaker_mic_label=s.speaker_mic_label,
            speaker_system_label=s.speaker_system_label,
            elapsed_getter=lambda: self.recorder.elapsed_sec,
        )

    def _on_live_preview_toggled(self, enabled: bool) -> None:
        self.config_manager.update(live_preview_enabled=enabled)
        if not self.recorder.is_recording:
            return
        if enabled:
            self._start_live_preview()
            self.live_preview.set_paused(self.recorder.is_paused)
        else:
            self.live_preview.stop()
            if self.window:
                self.window.set_live_preview_status("Desactivada")

    def _on_live_preview_line(self, line: LivePreviewLine) -> None:
        if self.window:
            GLib.idle_add(self.window.append_live_preview_line, line)

    def _on_live_preview_status(self, message: str) -> None:
        if self.window:
            GLib.idle_add(self.window.set_live_preview_status, message)

    def _toggle_pause(self) -> None:
        if not self.recorder.is_recording or not self.window:
            return
        if self.recorder.is_paused:
            self.recorder.resume()
            self.live_preview.set_paused(False)
            self.window.set_recording_state(True, paused=False, capture_mode=self.config_manager.settings.capture_mode)
            self._tray.update_state(recording=True, paused=False)
        else:
            self.recorder.pause()
            self.live_preview.set_paused(True)
            self.window.set_recording_state(True, paused=True, capture_mode=self.config_manager.settings.capture_mode)
            self._tray.update_state(recording=True, paused=True)

    def _add_live_marker(self, text: str) -> None:
        if not self.recorder.is_recording or not self.window:
            return
        marker = MeetingMarker(time_sec=self.recorder.elapsed_sec, text=text)
        self._active_markers.append(marker)
        self.window.update_live_markers(self._active_markers)
        if self._active_meeting_id is not None:
            self.store.update(self._active_meeting_id, markers=self._active_markers)

    def _tick_recording_timer(self) -> bool:
        if not self.recorder.is_recording:
            self._timer_id = None
            return False
        elapsed = self.recorder.elapsed_sec
        if self.window:
            self.window.update_recording_timer(elapsed)
        if int(elapsed * 4) % 4 == 0:
            state_lbl = "En pausa" if self.recorder.is_paused else "Grabando"
            self._tray.update_state(
                recording=True,
                paused=self.recorder.is_paused,
                tooltip=f"MeetNote — {state_lbl} {format_timestamp(elapsed)}",
            )
        return True

    def _stop_recording(self, auto_transcribe: bool) -> None:
        if not self.recorder.is_recording or self._active_meeting_id is None:
            return
        meeting_id = self._active_meeting_id
        markers = list(self._active_markers)
        self._active_meeting_id = None
        self._active_markers = []

        if self._timer_id is not None:
            GLib.source_remove(self._timer_id)
            self._timer_id = None

        self.live_preview.stop()
        self._tray.update_state(recording=False, paused=False, tooltip="MeetNote — Guardando audio…")
        win = self._ensure_window()
        win.set_recording_state(False)
        win.show_toast("Guardando audio de la reunión…")

        def _finalize_worker() -> None:
            try:
                res = self.recorder.stop_and_finalize()
                self.store.update(
                    meeting_id,
                    duration_sec=res.duration_sec,
                    capture_mode=res.capture_mode,
                    audio_path=str(res.audio_path),
                    mic_path=str(res.mic_path) if res.mic_path else "",
                    system_path=str(res.system_path) if res.system_path else "",
                    markers=markers,
                )

                def _done_ui() -> bool:
                    win.reload_meetings(select_id=meeting_id)
                    if self.config_manager.settings.notifications:
                        send_notification(
                            "Grabación guardada",
                            f"Duración: {format_timestamp(res.duration_sec)}",
                        )
                    if auto_transcribe:
                        self._start_transcription(meeting_id)
                    return False

                GLib.idle_add(_done_ui)
            except Exception as exc:
                log.exception("Failed finalizing recording")
                self.store.update(meeting_id, status="error", error_message=str(exc))
                GLib.idle_add(lambda e=exc: (win.reload_meetings(select_id=meeting_id), win.show_toast(f"Error al guardar: {e}")) and False)

        threading.Thread(target=_finalize_worker, daemon=True).start()

    def _on_recorder_levels(self, mic: float, sys_lvl: float) -> None:
        if self.window:
            GLib.idle_add(self.window.update_recording_levels, mic, sys_lvl)

    def _on_recorder_error(self, message: str) -> None:
        if self.window:
            self.window.show_toast(message)

    # ── Importing External Audio ─────────────────────────────────────────────

    def _import_audio_file(self, src: Path) -> None:
        win = self._ensure_window()
        if not src.is_file():
            win.show_toast(f"Archivo no encontrado: {src.name}")
            return
        s = self.config_manager.settings
        title = src.stem.replace("_", " ").replace("-", " ").strip() or src.name
        rec = self.store.create(
            title=title,
            source="import",
            capture_mode="import",
            status="pending",
            model=s.whisper_model,
            language=s.language,
        )
        folder = self.store.create_meeting_dir(rec.id)
        dest = folder / f"imported{src.suffix.lower()}"
        try:
            shutil.copy2(src, dest)
        except Exception as exc:
            self.store.delete(rec.id, delete_files=True)
            win.show_toast(f"No se pudo importar el archivo: {exc}")
            return

        self.store.update(rec.id, audio_path=str(dest))
        win.reload_meetings(select_id=rec.id)
        win.show_toast(f"Audio importado: {src.name}")
        if s.auto_transcribe:
            self._start_transcription(rec.id)

    # ── Offline Transcription (faster-whisper) ───────────────────────────────

    def _start_transcription(self, meeting_id: int) -> None:
        if meeting_id in self._cancel_events:
            return
        rec = self.store.get(meeting_id)
        if not rec:
            return
        win = self._ensure_window()
        s = self.config_manager.settings

        audio_path = Path(rec.audio_path) if rec.audio_path else Path("")
        mic_path = Path(rec.mic_path) if rec.mic_path else None
        system_path = Path(rec.system_path) if rec.system_path else None
        if not audio_path.is_file() and not (mic_path and mic_path.is_file()):
            win.show_toast("No hay archivo de audio disponible para transcribir")
            return

        cancel_event = threading.Event()
        self._cancel_events[meeting_id] = cancel_event
        self.store.update(meeting_id, status="transcribing", error_message="", model=s.whisper_model, language=s.language)
        win.reload_meetings(select_id=meeting_id)
        win.set_transcription_progress(meeting_id, 0.02, f"Cargando Whisper ({s.whisper_model})…")

        def _worker() -> None:
            try:
                result = self.transcriber.transcribe(
                    audio_path=audio_path,
                    mic_path=mic_path,
                    system_path=system_path,
                    model_name=s.whisper_model,
                    language=s.language,
                    vad_filter=s.vad_filter,
                    separate_speakers=s.separate_speakers,
                    speaker_mic_label=s.speaker_mic_label,
                    speaker_system_label=s.speaker_system_label,
                    diarization_enabled=s.diarization_enabled,
                    diarization_num_speakers=s.diarization_num_speakers,
                    diarization_threshold=s.diarization_threshold,
                    cpu_threads=s.cpu_threads,
                    cancel_event=cancel_event,
                    on_progress=lambda frac, msg: GLib.idle_add(
                        win.set_transcription_progress, meeting_id, frac, msg
                    ),
                    on_segment=lambda seg: GLib.idle_add(win.append_live_segment, meeting_id, seg),
                )
                update_kwargs = dict(
                    status="done",
                    transcript_text=result.text,
                    segments=result.segments,
                    detected_language=result.detected_language,
                    model=result.model_name,
                    error_message="",
                )
                if result.duration_sec > 0 and rec.duration_sec <= 0:
                    update_kwargs["duration_sec"] = result.duration_sec
                self.store.update(meeting_id, **update_kwargs)

                if not s.keep_audio:
                    for p in (audio_path, mic_path, system_path):
                        if p and p.is_file() and self.store.media_root in p.parents:
                            p.unlink(missing_ok=True)
                    self.store.update(meeting_id, audio_path="", mic_path="", system_path="")

                def _ok_ui() -> bool:
                    self._cancel_events.pop(meeting_id, None)
                    win.finish_transcription(meeting_id)
                    win.show_toast("Transcripción completada")
                    if s.notifications:
                        send_notification(
                            "Transcripción lista",
                            f"{rec.title} ({len(result.segments)} segmentos)",
                        )
                    return False

                GLib.idle_add(_ok_ui)
            except TranscriptionCancelled:
                self.store.update(meeting_id, status="pending", error_message="")
                GLib.idle_add(
                    lambda: (
                        self._cancel_events.pop(meeting_id, None),
                        win.finish_transcription(meeting_id),
                        win.show_toast("Transcripción cancelada"),
                    )
                    and False
                )
            except Exception as exc:
                log.exception("Transcription error")
                self.store.update(meeting_id, status="error", error_message=str(exc))
                GLib.idle_add(
                    lambda e=exc: (
                        self._cancel_events.pop(meeting_id, None),
                        win.finish_transcription(meeting_id),
                        win.show_toast(f"Error al transcribir: {e}"),
                    )
                    and False
                )

        threading.Thread(target=_worker, daemon=True).start()

    def _cancel_transcription(self, meeting_id: int) -> None:
        ev = self._cancel_events.get(meeting_id)
        if ev:
            ev.set()

    def _rename_speaker(self, meeting_id: int, old_name: str, new_name: str) -> None:
        updated = self.store.rename_speaker(meeting_id, old_name, new_name)
        if updated and self.window:
            self.window.reload_meetings(select_id=meeting_id)
            self.window.show_toast(f"«{old_name}» renombrado a «{new_name}»")

    def _reassign_segment_speaker(self, meeting_id: int, segment_index: int, new_speaker: str) -> None:
        updated = self.store.update_segment_speaker(meeting_id, segment_index, new_speaker)
        if updated and self.window:
            self.window.reload_meetings(select_id=meeting_id)
            self.window.show_toast(f"Fragmento asignado a «{new_speaker}»")

    # ── Export, Clipboard, Dialogs ───────────────────────────────────────────

    def _copy_text(self, text: str, toast_msg: str) -> None:
        if copy_to_clipboard(text) and self.window:
            self.window.show_toast(toast_msg)

    def _export_meeting(self, meeting_id: int, fmt: str) -> None:
        rec = self.store.get(meeting_id)
        win = self._ensure_window()
        if not rec:
            return
        if fmt == "prompt":
            prompt = build_summary_prompt(rec)
            self._copy_text(prompt, "Prompt de resumen copiado al portapapeles")
            return
        default_name = f"{_slugify(rec.title)}.{fmt}"

        def _save(dest: Path) -> None:
            try:
                write_export(rec, dest, fmt)
                win.show_toast(f"Exportado en {dest.name}")
            except Exception as exc:
                win.show_toast(f"Error al exportar: {exc}")

        win.ask_save_export_path(default_name, fmt, _save)

    def _open_meeting_folder(self, meeting_id: int) -> None:
        folder = self.store.media_root / f"meeting-{meeting_id:05d}"
        folder.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.Popen(["xdg-open", str(folder)])
        except Exception as exc:
            if self.window:
                self.window.show_toast(f"No se pudo abrir la carpeta: {exc}")

    def _open_preferences(self) -> None:
        win = self._ensure_window()
        if self._prefs_win is None:
            self._prefs_win = PreferencesWindow(
                win,
                self.config_manager,
                on_settings_changed=win.sync_preferences,
            )
            self._prefs_win.connect("close-request", self._on_prefs_closed)
        self._prefs_win.present()

    def _on_prefs_closed(self, _win) -> bool:
        self._prefs_win = None
        return False

    def _show_about(self) -> None:
        dlg = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.CLOSE,
            text=f"{APP_NAME} v{VERSION}",
            secondary_text=(
                "Aplicación nativa GTK4 + Libadwaita para grabar reuniones "
                "(micrófono + audio del sistema) y transcribirlas 100% offline con faster-whisper."
            ),
        )
        dlg.connect("response", lambda d, _r: d.destroy())
        dlg.show()

    def _on_player_position(self, pos: float, dur: float) -> None:
        if self.window:
            self.window.update_player_position(pos, dur)

    def _on_player_state_changed(self, playing: bool) -> None:
        if self.window:
            self.window.update_player_state(playing)

    def _quit_app(self) -> None:
        for ev in list(self._cancel_events.values()):
            ev.set()
        self._tray.stop()
        self.live_preview.stop()
        self.player.stop()
        if self.recorder.is_recording and self._active_meeting_id is not None:
            try:
                self.recorder.stop_and_finalize()
            except Exception:
                pass
        if self._hold_guard:
            self._hold_guard = False
            self.release()
        self.store.close()
        self.quit()

