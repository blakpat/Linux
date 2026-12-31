"""Live transcript preview worker that reads growing raw PCM WAV tracks safely."""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from meetnote import DEFAULT_SPEAKER_MIC, DEFAULT_SPEAKER_SYSTEM

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
BYTES_PER_SAMPLE = 2  # S16LE mono
WAV_HEADER_BYTES = 44
MIN_SLICE_BYTES = SAMPLE_RATE * BYTES_PER_SAMPLE * 2  # >= 2s of new audio
SILENCE_RMS_THRESHOLD = 0.008  # skip near-silent slices to save CPU


@dataclass(frozen=True)
class LivePreviewLine:
    time_sec: float
    speaker: str
    text: str


def read_pcm16_slice(path: Path, offset_bytes: int) -> tuple[np.ndarray, int]:
    """Read newly appended S16LE mono samples from a growing WAV file without locking.

    Returns (float32_samples_in_[-1, 1], new_byte_offset).
    """
    if not path.is_file():
        return np.zeros(0, dtype=np.float32), offset_bytes
    start = max(WAV_HEADER_BYTES, int(offset_bytes))
    try:
        file_size = path.stat().st_size
    except OSError:
        return np.zeros(0, dtype=np.float32), offset_bytes

    available = file_size - start
    # Align to 2-byte sample boundary
    available -= available % BYTES_PER_SAMPLE
    if available < MIN_SLICE_BYTES:
        return np.zeros(0, dtype=np.float32), start

    # Cap each live chunk to 18s so preview latency remains responsive
    max_bytes = SAMPLE_RATE * BYTES_PER_SAMPLE * 18
    if available > max_bytes:
        start = file_size - max_bytes
        start -= start % BYTES_PER_SAMPLE
        available = file_size - start
        available -= available % BYTES_PER_SAMPLE

    try:
        with open(path, "rb") as fh:
            fh.seek(start)
            raw = fh.read(available)
    except OSError:
        return np.zeros(0, dtype=np.float32), start

    usable = len(raw) - (len(raw) % BYTES_PER_SAMPLE)
    if usable <= 0:
        return np.zeros(0, dtype=np.float32), start

    samples = np.frombuffer(raw[:usable], dtype="<i2").astype(np.float32) / 32768.0
    return samples, start + usable


def has_speech_energy(samples: np.ndarray, threshold: float = SILENCE_RMS_THRESHOLD) -> bool:
    """Fast RMS check to avoid invoking Whisper on silent chunks."""
    if samples.size == 0:
        return False
    rms = float(np.sqrt(np.mean(samples * samples)))
    return rms >= threshold


class LivePreviewWorker:
    """Periodically transcribes newly recorded chunks of mic/system WAVs on CPU."""

    def __init__(
        self,
        *,
        on_line: Callable[[LivePreviewLine], None],
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        self._on_line = on_line
        self._on_status = on_status
        self._stop_event = threading.Event()
        self._paused_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._model = None
        self._loaded_model_name = ""

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(
        self,
        tracks: list[tuple[str, Path]],
        *,
        model_name: str = "base",
        language: str = "es",
        interval_sec: int = 6,
        speaker_mic_label: str = DEFAULT_SPEAKER_MIC,
        speaker_system_label: str = DEFAULT_SPEAKER_SYSTEM,
        elapsed_getter: Callable[[], float] | None = None,
    ) -> None:
        self.stop()
        self._stop_event.clear()
        self._paused_event.clear()

        def _emit_status(msg: str) -> None:
            if self._on_status:
                self._on_status(msg)

        def _run() -> None:
            offsets = {role: WAV_HEADER_BYTES for role, _ in tracks}
            lang_arg = None if (not language or language == "auto") else language
            interval = max(3, min(15, int(interval_sec or 6)))

            _emit_status(f"Cargando vista previa ({model_name})…")
            try:
                model = self._get_model(model_name)
            except Exception as exc:
                log.warning("Live preview model load failed: %s", exc)
                _emit_status("Vista previa no disponible")
                return

            _emit_status("Escuchando en vivo…")

            while not self._stop_event.wait(interval):
                if self._paused_event.is_set():
                    _emit_status("En pausa")
                    continue

                for role, path in tracks:
                    if self._stop_event.is_set():
                        return
                    samples, new_off = read_pcm16_slice(path, offsets[role])
                    if samples.size == 0:
                        continue
                    offsets[role] = new_off
                    if not has_speech_energy(samples):
                        continue

                    label = speaker_mic_label if role == "mic" else speaker_system_label
                    chunk_dur = samples.size / float(SAMPLE_RATE)
                    now_sec = max(0.0, (elapsed_getter() if elapsed_getter else 0.0) - chunk_dur)
                    _emit_status(f"Transcribiendo {label}…")
                    try:
                        segs, _info = model.transcribe(
                            samples,
                            language=lang_arg,
                            beam_size=1,
                            best_of=1,
                            vad_filter=True,
                            vad_parameters={"min_silence_duration_ms": 350},
                            condition_on_previous_text=False,
                        )
                        parts = [(s.text or "").strip() for s in segs if (s.text or "").strip()]
                        text = " ".join(parts).strip()
                        if text and not self._stop_event.is_set():
                            self._on_line(LivePreviewLine(time_sec=now_sec, speaker=label, text=text))
                    except Exception as exc:
                        log.debug("Live preview chunk error (%s): %s", role, exc)
                if not self._stop_event.is_set():
                    _emit_status("Escuchando en vivo…")

        self._thread = threading.Thread(target=_run, name="meetnote-live-preview", daemon=True)
        self._thread.start()

    def set_paused(self, paused: bool) -> None:
        if paused:
            self._paused_event.set()
        else:
            self._paused_event.clear()

    def stop(self) -> None:
        self._stop_event.set()
        t = self._thread
        self._thread = None
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=1.5)

    def _get_model(self, model_name: str):
        if self._model is not None and self._loaded_model_name == model_name:
            return self._model
        from faster_whisper import WhisperModel

        threads = max(1, min(4, (os.cpu_count() or 4) // 3))
        self._model = WhisperModel(
            model_name,
            device="cpu",
            compute_type="int8",
            cpu_threads=threads,
        )
        self._loaded_model_name = model_name
        return self._model

