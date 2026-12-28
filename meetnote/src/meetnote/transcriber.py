"""Offline meeting transcription powered by faster-whisper + ONNX speaker diarization."""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from meetnote import DEFAULT_SPEAKER_MIC, DEFAULT_SPEAKER_PREFIX, DEFAULT_SPEAKER_SYSTEM
from meetnote.diarizer import SpeakerDiarizer
from meetnote.exporter import segments_to_plain_text
from meetnote.storage import TranscriptSegment

log = logging.getLogger(__name__)


class TranscriptionCancelled(RuntimeError):
    """Raised when the user cancels an ongoing transcription."""


@dataclass
class TranscriptionResult:
    segments: list[TranscriptSegment]
    text: str
    detected_language: str
    duration_sec: float
    model_name: str
    speaker_count: int = 0


def merge_speaker_segments(segments: list[TranscriptSegment]) -> list[TranscriptSegment]:
    """Sort segments chronologically and drop empty text entries."""
    cleaned = [s for s in segments if s.text.strip()]
    cleaned.sort(key=lambda s: (s.start, s.end))
    return cleaned


class WhisperTranscriber:
    """Lazy-loading, cached faster-whisper engine with dual-track + multi-speaker diarization."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model = None
        self._loaded_key: tuple[str, int] | None = None
        self.diarizer = SpeakerDiarizer()

    def _get_model(self, model_name: str, cpu_threads: int = 0):
        threads = cpu_threads if cpu_threads > 0 else max(1, min(8, (os.cpu_count() or 4) - 1))
        key = (model_name, threads)
        with self._lock:
            if self._model is not None and self._loaded_key == key:
                return self._model
            from faster_whisper import WhisperModel

            device = "cpu"
            compute_type = "int8"
            try:
                import ctranslate2

                if ctranslate2.get_cuda_device_count() > 0:
                    device = "cuda"
                    compute_type = "float16"
            except Exception:
                pass

            log.info(
                "Loading faster-whisper model=%s device=%s compute=%s threads=%d",
                model_name,
                device,
                compute_type,
                threads,
            )
            self._model = WhisperModel(
                model_name,
                device=device,
                compute_type=compute_type,
                cpu_threads=threads,
            )
            self._loaded_key = key
            return self._model

    def _transcribe_single(
        self,
        model,
        audio_path: Path,
        *,
        language: str | None,
        vad_filter: bool,
        speaker: str,
        cancel_event: threading.Event | None,
        progress_offset: float,
        progress_scale: float,
        on_progress: Callable[[float, str], None] | None,
        on_segment: Callable[[TranscriptSegment], None] | None,
    ) -> tuple[list[TranscriptSegment], str, float]:
        segments_iter, info = model.transcribe(
            str(audio_path),
            language=language,
            beam_size=5,
            vad_filter=vad_filter,
            vad_parameters={"min_silence_duration_ms": 500} if vad_filter else None,
            condition_on_previous_text=False,
        )
        duration = float(getattr(info, "duration", 0.0) or 0.0)
        detected_lang = str(getattr(info, "language", "") or "")
        collected: list[TranscriptSegment] = []

        for seg in segments_iter:
            if cancel_event and cancel_event.is_set():
                raise TranscriptionCancelled("Transcripción cancelada.")
            text = (seg.text or "").strip()
            if not text:
                continue
            item = TranscriptSegment(
                start=float(seg.start),
                end=float(seg.end),
                text=text,
                speaker=speaker,
            )
            collected.append(item)
            if on_segment:
                on_segment(item)
            if on_progress and duration > 0:
                frac = min(1.0, max(0.0, item.end / duration))
                pct = progress_offset + frac * progress_scale
                label = f"Transcribiendo {speaker}…" if speaker else "Transcribiendo…"
                on_progress(pct, label)

        return collected, detected_lang, duration

    def transcribe(
        self,
        *,
        audio_path: Path,
        mic_path: Path | None = None,
        system_path: Path | None = None,
        model_name: str = "small",
        language: str = "es",
        vad_filter: bool = True,
        separate_speakers: bool = True,
        speaker_mic_label: str = DEFAULT_SPEAKER_MIC,
        speaker_system_label: str = DEFAULT_SPEAKER_SYSTEM,
        diarization_enabled: bool = True,
        diarization_num_speakers: int = 0,
        diarization_threshold: float = 0.44,
        cpu_threads: int = 0,
        cancel_event: threading.Event | None = None,
        on_progress: Callable[[float, str], None] | None = None,
        on_segment: Callable[[TranscriptSegment], None] | None = None,
    ) -> TranscriptionResult:
        if cancel_event and cancel_event.is_set():
            raise TranscriptionCancelled("Transcripción cancelada.")

        if on_progress:
            on_progress(0.02, f"Cargando modelo Whisper ({model_name})…")

        model = self._get_model(model_name, cpu_threads=cpu_threads)
        lang_arg = None if (not language or language == "auto") else language

        has_dual = (
            separate_speakers
            and mic_path is not None
            and system_path is not None
            and mic_path.is_file()
            and system_path.is_file()
        )

        diar_scale = 0.12 if diarization_enabled else 0.0

        if has_dual:
            assert mic_path is not None and system_path is not None
            if on_progress:
                on_progress(0.05, f"Transcribiendo {speaker_mic_label}…")
            mic_segs, mic_lang, mic_dur = self._transcribe_single(
                model,
                mic_path,
                language=lang_arg,
                vad_filter=vad_filter,
                speaker=speaker_mic_label,
                cancel_event=cancel_event,
                progress_offset=0.05,
                progress_scale=0.40,
                on_progress=on_progress,
                on_segment=on_segment,
            )
            sys_segs, sys_lang, sys_dur = self._transcribe_single(
                model,
                system_path,
                language=lang_arg or (mic_lang or None),
                vad_filter=vad_filter,
                speaker=speaker_system_label,
                cancel_event=cancel_event,
                progress_offset=0.45,
                progress_scale=(0.50 - diar_scale),
                on_progress=on_progress,
                on_segment=on_segment,
            )
            if diarization_enabled and len(sys_segs) >= 2:
                if cancel_event and cancel_event.is_set():
                    raise TranscriptionCancelled("Transcripción cancelada.")
                if on_progress:
                    on_progress(0.88, "Detectando personas en la reunión…")
                sys_segs = self.diarizer.assign_speakers(
                    system_path,
                    sys_segs,
                    num_speakers=diarization_num_speakers,
                    distance_threshold=diarization_threshold,
                    prefix=DEFAULT_SPEAKER_PREFIX,
                    single_fallback=speaker_system_label,
                    cancel_event=cancel_event,
                )

            merged = merge_speaker_segments(mic_segs + sys_segs)
            detected_lang = mic_lang or sys_lang or (language if language != "auto" else "")
            duration = max(mic_dur, sys_dur)
        else:
            if not audio_path.is_file():
                raise FileNotFoundError(f"No se encuentra el archivo de audio: {audio_path}")
            if on_progress:
                on_progress(0.05, "Transcribiendo audio…")
            merged, detected_lang, duration = self._transcribe_single(
                model,
                audio_path,
                language=lang_arg,
                vad_filter=vad_filter,
                speaker="",
                cancel_event=cancel_event,
                progress_offset=0.05,
                progress_scale=(0.92 - diar_scale),
                on_progress=on_progress,
                on_segment=on_segment,
            )
            if diarization_enabled and len(merged) >= 2:
                if cancel_event and cancel_event.is_set():
                    raise TranscriptionCancelled("Transcripción cancelada.")
                if on_progress:
                    on_progress(0.88, "Detectando personas en el audio…")
                merged = self.diarizer.assign_speakers(
                    audio_path,
                    merged,
                    num_speakers=diarization_num_speakers,
                    distance_threshold=diarization_threshold,
                    prefix=DEFAULT_SPEAKER_PREFIX,
                    single_fallback="",
                    cancel_event=cancel_event,
                )

        unique_speakers = {s.speaker for s in merged if s.speaker}
        if on_progress:
            on_progress(1.0, "Transcripción completada")

        return TranscriptionResult(
            segments=merged,
            text=segments_to_plain_text(merged),
            detected_language=detected_lang,
            duration_sec=duration,
            model_name=model_name,
            speaker_count=len(unique_speakers),
        )
