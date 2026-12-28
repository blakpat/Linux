"""Preferences window for MeetNote (Adw.PreferencesWindow, Libadwaita 1.1+ compatible)."""

from __future__ import annotations

from collections.abc import Callable

from gi.repository import Adw, Gtk

from meetnote import (
    AUDIO_FORMATS,
    CAPTURE_MODES,
    DIARIZATION_SPEAKER_COUNTS,
    LIVE_PREVIEW_MODELS,
    TRANSCRIPTION_LANGUAGES,
    WHISPER_MODELS,
)
from meetnote.audio_devices import AudioDevice, list_audio_devices
from meetnote.config import ConfigManager


class PreferencesWindow(Adw.PreferencesWindow):
    """Configures audio sources, Whisper model, speaker attribution, and app behavior."""

    def __init__(
        self,
        parent: Gtk.Window,
        config_manager: ConfigManager,
        *,
        on_settings_changed: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(transient_for=parent, modal=True)
        self.set_title("Preferencias")
        self.set_default_size(620, 580)
        self.set_search_enabled(False)

        self._config = config_manager
        self._on_settings_changed = on_settings_changed
        self._loading = True
        self._mic_devices: list[AudioDevice] = []
        self._sys_devices: list[AudioDevice] = []

        self._build_audio_page()
        self._build_transcription_page()
        self._build_app_page()
        self._reload_devices()
        self._loading = False

    def _emit_changed(self) -> None:
        if not self._loading and self._on_settings_changed:
            self._on_settings_changed()

    def _build_audio_page(self) -> None:
        s = self._config.settings
        page = Adw.PreferencesPage(title="Audio", icon_name="audio-input-microphone-symbolic")

        grp_capture = Adw.PreferencesGroup(
            title="Grabación",
            description="Selecciona qué fuentes de audio se capturan en cada reunión.",
        )

        self._mode_row = Adw.ComboRow(title="Modo de captura")
        self._mode_row.set_model(Gtk.StringList.new([label for _, label in CAPTURE_MODES]))
        mode_idx = next((i for i, (c, _) in enumerate(CAPTURE_MODES) if c == s.capture_mode), 0)
        self._mode_row.set_selected(mode_idx)
        self._mode_row.connect("notify::selected", self._on_mode_changed)
        grp_capture.add(self._mode_row)

        self._mic_row = Adw.ComboRow(
            title="Micrófono",
            subtitle="Tu voz (canal izquierdo / etiqueta local)",
        )
        self._mic_row.connect("notify::selected", self._on_mic_changed)
        grp_capture.add(self._mic_row)

        self._sys_row = Adw.ComboRow(
            title="Audio del sistema",
            subtitle="Monitor de altavoces/auriculares (Teams, Meet, Zoom…)",
        )
        self._sys_row.connect("notify::selected", self._on_sys_changed)
        grp_capture.add(self._sys_row)

        refresh_row = Adw.ActionRow(
            title="Actualizar dispositivos de audio",
            subtitle="Vuelve a consultar fuentes PipeWire / PulseAudio",
        )
        refresh_btn = Gtk.Button(label="Actualizar", valign=Gtk.Align.CENTER)
        refresh_btn.connect("clicked", lambda _b: self._reload_devices())
        refresh_row.add_suffix(refresh_btn)
        refresh_row.set_activatable_widget(refresh_btn)
        grp_capture.add(refresh_row)
        page.add(grp_capture)

        grp_storage = Adw.PreferencesGroup(title="Almacenamiento")
        self._fmt_row = Adw.ComboRow(
            title="Formato de audio",
            subtitle="FLAC ahorra ~5× espacio sin pérdida de calidad",
        )
        self._fmt_row.set_model(Gtk.StringList.new([label for _, label, _ in AUDIO_FORMATS]))
        fmt_idx = next((i for i, (c, _, _) in enumerate(AUDIO_FORMATS) if c == s.audio_format), 0)
        self._fmt_row.set_selected(fmt_idx)
        self._fmt_row.connect("notify::selected", self._on_format_changed)
        grp_storage.add(self._fmt_row)

        self._keep_audio_row = Adw.ActionRow(
            title="Conservar archivos de audio",
            subtitle="Si se desactiva, se borran al terminar la transcripción",
        )
        self._keep_audio_switch = Gtk.Switch(active=s.keep_audio, valign=Gtk.Align.CENTER)
        self._keep_audio_switch.connect("notify::active", self._on_keep_audio_toggled)
        self._keep_audio_row.add_suffix(self._keep_audio_switch)
        self._keep_audio_row.set_activatable_widget(self._keep_audio_switch)
        grp_storage.add(self._keep_audio_row)

        page.add(grp_storage)
        self.add(page)

    def _build_transcription_page(self) -> None:
        s = self._config.settings
        page = Adw.PreferencesPage(title="Transcripción", icon_name="document-edit-symbolic")

        grp_model = Adw.PreferencesGroup(
            title="Motor Whisper offline (faster-whisper)",
            description="El modelo se descarga una sola vez y todo se transcribe en local sin enviar audio a la nube.",
        )

        self._model_row = Adw.ComboRow(title="Modelo Whisper")
        self._model_row.set_model(
            Gtk.StringList.new([f"{label} — {size}" for _, label, size in WHISPER_MODELS])
        )
        model_idx = next((i for i, (c, _, _) in enumerate(WHISPER_MODELS) if c == s.whisper_model), 2)
        self._model_row.set_selected(model_idx)
        self._model_row.connect("notify::selected", self._on_model_changed)
        grp_model.add(self._model_row)

        self._lang_row = Adw.ComboRow(title="Idioma predeterminado")
        self._lang_row.set_model(Gtk.StringList.new([label for _, label in TRANSCRIPTION_LANGUAGES]))
        lang_idx = next((i for i, (c, _) in enumerate(TRANSCRIPTION_LANGUAGES) if c == s.language), 1)
        self._lang_row.set_selected(lang_idx)
        self._lang_row.connect("notify::selected", self._on_lang_changed)
        grp_model.add(self._lang_row)

        auto_row = Adw.ActionRow(
            title="Transcribir automáticamente al detener",
            subtitle="Inicia Whisper nada más finalizar la grabación",
        )
        self._auto_switch = Gtk.Switch(active=s.auto_transcribe, valign=Gtk.Align.CENTER)
        self._auto_switch.connect("notify::active", self._on_auto_toggled)
        auto_row.add_suffix(self._auto_switch)
        auto_row.set_activatable_widget(self._auto_switch)
        grp_model.add(auto_row)

        vad_row = Adw.ActionRow(
            title="Filtro de silencio (VAD)",
            subtitle="Omite pausas largas y reduce alucinaciones",
        )
        self._vad_switch = Gtk.Switch(active=s.vad_filter, valign=Gtk.Align.CENTER)
        self._vad_switch.connect("notify::active", self._on_vad_toggled)
        vad_row.add_suffix(self._vad_switch)
        vad_row.set_activatable_widget(self._vad_switch)
        grp_model.add(vad_row)

        threads_row = Adw.ActionRow(
            title="Hilos de CPU",
            subtitle="0 = automático según los núcleos disponibles",
        )
        adj = Gtk.Adjustment(value=s.cpu_threads, lower=0, upper=32, step_increment=1, page_increment=2)
        self._threads_spin = Gtk.SpinButton(adjustment=adj, valign=Gtk.Align.CENTER)
        self._threads_spin.connect("value-changed", self._on_threads_changed)
        threads_row.add_suffix(self._threads_spin)
        grp_model.add(threads_row)
        page.add(grp_model)

        grp_speakers = Adw.PreferencesGroup(
            title="Separación de hablantes (Dual-Track)",
            description="Al grabar Micrófono + Sistema, separa automáticamente tu voz de los demás participantes.",
        )
        sep_row = Adw.ActionRow(title="Etiquetar pistas por separado")
        self._sep_switch = Gtk.Switch(active=s.separate_speakers, valign=Gtk.Align.CENTER)
        self._sep_switch.connect("notify::active", self._on_sep_toggled)
        sep_row.add_suffix(self._sep_switch)
        sep_row.set_activatable_widget(self._sep_switch)
        grp_speakers.add(sep_row)

        mic_lbl_row = Adw.ActionRow(title="Etiqueta para tu micrófono")
        self._mic_lbl_entry = Gtk.Entry(text=s.speaker_mic_label, valign=Gtk.Align.CENTER, width_chars=16)
        self._mic_lbl_entry.connect("changed", self._on_speaker_labels_changed)
        mic_lbl_row.add_suffix(self._mic_lbl_entry)
        grp_speakers.add(mic_lbl_row)

        sys_lbl_row = Adw.ActionRow(title="Etiqueta para audio del sistema")
        self._sys_lbl_entry = Gtk.Entry(text=s.speaker_system_label, valign=Gtk.Align.CENTER, width_chars=16)
        self._sys_lbl_entry.connect("changed", self._on_speaker_labels_changed)
        sys_lbl_row.add_suffix(self._sys_lbl_entry)
        grp_speakers.add(sys_lbl_row)

        page.add(grp_speakers)

        grp_diar = Adw.PreferencesGroup(
            title="Detección de personas (Diarización ONNX)",
            description="Identifica distintas voces en la pista de la reunión o en audios importados (WeSpeaker ~25 MB, 100% offline y sin token).",
        )
        diar_row = Adw.ActionRow(
            title="Detectar múltiples participantes",
            subtitle="Etiqueta como Participante 1, Participante 2… y permite renombrarlos",
        )
        self._diar_switch = Gtk.Switch(active=s.diarization_enabled, valign=Gtk.Align.CENTER)
        self._diar_switch.connect("notify::active", self._on_diar_toggled)
        diar_row.add_suffix(self._diar_switch)
        diar_row.set_activatable_widget(self._diar_switch)
        grp_diar.add(diar_row)

        self._diar_count_row = Adw.ComboRow(title="Número de personas")
        self._diar_count_row.set_model(
            Gtk.StringList.new([lbl for _, lbl in DIARIZATION_SPEAKER_COUNTS])
        )
        dc_idx = next(
            (i for i, (c, _) in enumerate(DIARIZATION_SPEAKER_COUNTS) if c == s.diarization_num_speakers),
            0,
        )
        self._diar_count_row.set_selected(dc_idx)
        self._diar_count_row.connect("notify::selected", self._on_diar_count_changed)
        grp_diar.add(self._diar_count_row)
        page.add(grp_diar)

        grp_live = Adw.PreferencesGroup(
            title="Vista previa de texto en vivo",
            description="Muestra transcripción provisional mientras grabas usando un modelo ligero en CPU.",
        )
        live_row = Adw.ActionRow(title="Activar vista previa en vivo")
        self._live_switch = Gtk.Switch(active=s.live_preview_enabled, valign=Gtk.Align.CENTER)
        self._live_switch.connect("notify::active", self._on_live_toggled)
        live_row.add_suffix(self._live_switch)
        live_row.set_activatable_widget(self._live_switch)
        grp_live.add(live_row)

        self._live_model_row = Adw.ComboRow(title="Modelo rápido para vista previa")
        self._live_model_row.set_model(
            Gtk.StringList.new([f"{label} — {size}" for _, label, size in LIVE_PREVIEW_MODELS])
        )
        lm_idx = next(
            (i for i, (c, _, _) in enumerate(LIVE_PREVIEW_MODELS) if c == s.live_preview_model),
            1,
        )
        self._live_model_row.set_selected(lm_idx)
        self._live_model_row.connect("notify::selected", self._on_live_model_changed)
        grp_live.add(self._live_model_row)

        live_int_row = Adw.ActionRow(
            title="Intervalo de actualización (segundos)",
            subtitle="Más alto consume menos CPU durante la llamada",
        )
        live_adj = Gtk.Adjustment(
            value=s.live_preview_interval_sec,
            lower=3,
            upper=15,
            step_increment=1,
            page_increment=2,
        )
        self._live_int_spin = Gtk.SpinButton(adjustment=live_adj, valign=Gtk.Align.CENTER)
        self._live_int_spin.connect("value-changed", self._on_live_int_changed)
        live_int_row.add_suffix(self._live_int_spin)
        grp_live.add(live_int_row)
        page.add(grp_live)

        self.add(page)

    def _build_app_page(self) -> None:
        s = self._config.settings
        page = Adw.PreferencesPage(title="General", icon_name="preferences-system-symbolic")
        grp = Adw.PreferencesGroup(title="Comportamiento")

        notif_row = Adw.ActionRow(
            title="Notificaciones de escritorio",
            subtitle="Avisa al iniciar/detener grabación y al completar la transcripción",
        )
        self._notif_switch = Gtk.Switch(active=s.notifications, valign=Gtk.Align.CENTER)
        self._notif_switch.connect("notify::active", self._on_notif_toggled)
        notif_row.add_suffix(self._notif_switch)
        notif_row.set_activatable_widget(self._notif_switch)
        grp.add(notif_row)

        bg_row = Adw.ActionRow(
            title="Mantener en segundo plano al cerrar",
            subtitle="Permite seguir grabando o usando 'meetnote --toggle'",
        )
        self._bg_switch = Gtk.Switch(active=s.keep_in_background, valign=Gtk.Align.CENTER)
        self._bg_switch.connect("notify::active", self._on_bg_toggled)
        bg_row.add_suffix(self._bg_switch)
        bg_row.set_activatable_widget(self._bg_switch)
        grp.add(bg_row)

        page.add(grp)
        self.add(page)

    def _reload_devices(self) -> None:
        prev_loading = self._loading
        self._loading = True
        try:
            self._mic_devices, self._sys_devices = list_audio_devices()
            mic_labels = ["Predeterminado del sistema"] + [d.display_label for d in self._mic_devices]
            sys_labels = ["Predeterminado del sistema"] + [d.display_label for d in self._sys_devices]
            self._mic_row.set_model(Gtk.StringList.new(mic_labels))
            self._sys_row.set_model(Gtk.StringList.new(sys_labels))

            mic_cfg = self._config.settings.mic_device
            mic_idx = 0
            if mic_cfg != "default":
                for i, d in enumerate(self._mic_devices, start=1):
                    if d.name == mic_cfg:
                        mic_idx = i
                        break
            self._mic_row.set_selected(mic_idx)

            sys_cfg = self._config.settings.system_device
            sys_idx = 0
            if sys_cfg != "default":
                for i, d in enumerate(self._sys_devices, start=1):
                    if d.name == sys_cfg:
                        sys_idx = i
                        break
            self._sys_row.set_selected(sys_idx)
        finally:
            self._loading = prev_loading

    def _on_mode_changed(self, row: Adw.ComboRow, _pspec) -> None:
        if self._loading:
            return
        idx = row.get_selected()
        if 0 <= idx < len(CAPTURE_MODES):
            self._config.update(capture_mode=CAPTURE_MODES[idx][0])
            self._emit_changed()

    def _on_mic_changed(self, row: Adw.ComboRow, _pspec) -> None:
        if self._loading:
            return
        idx = row.get_selected()
        dev = "default" if idx == 0 else self._mic_devices[idx - 1].name
        self._config.update(mic_device=dev)
        self._emit_changed()

    def _on_sys_changed(self, row: Adw.ComboRow, _pspec) -> None:
        if self._loading:
            return
        idx = row.get_selected()
        dev = "default" if idx == 0 else self._sys_devices[idx - 1].name
        self._config.update(system_device=dev)
        self._emit_changed()

    def _on_format_changed(self, row: Adw.ComboRow, _pspec) -> None:
        if self._loading:
            return
        idx = row.get_selected()
        if 0 <= idx < len(AUDIO_FORMATS):
            self._config.update(audio_format=AUDIO_FORMATS[idx][0])
            self._emit_changed()

    def _on_keep_audio_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._loading:
            self._config.update(keep_audio=sw.get_active())

    def _on_model_changed(self, row: Adw.ComboRow, _pspec) -> None:
        if self._loading:
            return
        idx = row.get_selected()
        if 0 <= idx < len(WHISPER_MODELS):
            self._config.update(whisper_model=WHISPER_MODELS[idx][0])
            self._emit_changed()

    def _on_lang_changed(self, row: Adw.ComboRow, _pspec) -> None:
        if self._loading:
            return
        idx = row.get_selected()
        if 0 <= idx < len(TRANSCRIPTION_LANGUAGES):
            self._config.update(language=TRANSCRIPTION_LANGUAGES[idx][0])
            self._emit_changed()

    def _on_auto_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._loading:
            self._config.update(auto_transcribe=sw.get_active())

    def _on_vad_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._loading:
            self._config.update(vad_filter=sw.get_active())

    def _on_threads_changed(self, spin: Gtk.SpinButton) -> None:
        if not self._loading:
            self._config.update(cpu_threads=int(spin.get_value()))

    def _on_sep_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._loading:
            self._config.update(separate_speakers=sw.get_active())

    def _on_speaker_labels_changed(self, _entry: Gtk.Entry) -> None:
        if self._loading:
            return
        mic_lbl = self._mic_lbl_entry.get_text().strip() or "Tú"
        sys_lbl = self._sys_lbl_entry.get_text().strip() or "Reunión"
        self._config.update(speaker_mic_label=mic_lbl, speaker_system_label=sys_lbl)

    def _on_diar_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._loading:
            self._config.update(diarization_enabled=sw.get_active())
            self._emit_changed()

    def _on_diar_count_changed(self, row: Adw.ComboRow, _pspec) -> None:
        if self._loading:
            return
        idx = row.get_selected()
        if 0 <= idx < len(DIARIZATION_SPEAKER_COUNTS):
            self._config.update(diarization_num_speakers=DIARIZATION_SPEAKER_COUNTS[idx][0])
            self._emit_changed()

    def _on_live_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._loading:
            self._config.update(live_preview_enabled=sw.get_active())
            self._emit_changed()

    def _on_live_model_changed(self, row: Adw.ComboRow, _pspec) -> None:
        if self._loading:
            return
        idx = row.get_selected()
        if 0 <= idx < len(LIVE_PREVIEW_MODELS):
            self._config.update(live_preview_model=LIVE_PREVIEW_MODELS[idx][0])
            self._emit_changed()

    def _on_live_int_changed(self, spin: Gtk.SpinButton) -> None:
        if not self._loading:
            self._config.update(live_preview_interval_sec=int(spin.get_value()))

    def _on_notif_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._loading:
            self._config.update(notifications=sw.get_active())

    def _on_bg_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._loading:
            self._config.update(keep_in_background=sw.get_active())

