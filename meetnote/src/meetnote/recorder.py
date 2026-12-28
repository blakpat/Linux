"""Dual-track PipeWire / PulseAudio meeting recorder built on GStreamer."""

from __future__ import annotations

import array
import logging
import math
import shutil
import threading
import time
import wave
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
CHANNELS = 1
SAMPLE_WIDTH = 2  # s16le

Gst.init(None)


@dataclass
class RecordingResult:
    audio_path: Path
    mic_path: Path | None
    system_path: Path | None
    duration_sec: float
    capture_mode: str


def _rms_to_unit(rms_db: float) -> float:
    """Convert GStreamer level RMS dB (-60..0) to normalized 0.0..1.0."""
    if not math.isfinite(rms_db) or rms_db <= -60.0:
        return 0.0
    if rms_db >= 0.0:
        return 1.0
    return max(0.0, min(1.0, (rms_db + 60.0) / 60.0))


def _escape_gst_value(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _build_track_pipeline(device: str, output_wav: Path, level_name: str) -> Gst.Pipeline:
    src_device = f'device="{_escape_gst_value(device)}"' if device else ""
    dest = _escape_gst_value(str(output_wav))
    desc = (
        f"pulsesrc {src_device} do-timestamp=true ! "
        "queue max-size-buffers=200 ! "
        "audioconvert ! audioresample ! "
        f"audio/x-raw,format=S16LE,rate={SAMPLE_RATE},channels={CHANNELS} ! "
        f"level name={level_name} interval=80000000 post-messages=true ! "
        "wavenc ! "
        f'filesink location="{dest}" sync=false'
    )
    pipeline = Gst.parse_launch(desc)
    assert isinstance(pipeline, Gst.Pipeline)
    return pipeline


def _encode_audio_file(src_wav: Path, dest_path: Path, fmt: str) -> Path:
    """Encode a 16kHz PCM WAV to flac/ogg or copy if wav."""
    fmt = fmt.lower()
    if fmt == "wav" or dest_path.suffix.lower() == ".wav":
        if src_wav.resolve() != dest_path.resolve():
            shutil.copy2(src_wav, dest_path)
        return dest_path

    if fmt == "flac":
        encoder = "flacenc quality=5"
    elif fmt == "ogg":
        encoder = "opusenc bitrate=32000 audio-type=voice ! oggmux"
    else:
        wav_dest = dest_path.with_suffix(".wav")
        shutil.copy2(src_wav, wav_dest)
        return wav_dest

    src = _escape_gst_value(str(src_wav))
    dst = _escape_gst_value(str(dest_path))
    desc = (
        f'filesrc location="{src}" ! wavparse ! audioconvert ! audioresample ! '
        f'{encoder} ! filesink location="{dst}"'
    )
    try:
        pipeline = Gst.parse_launch(desc)
        bus = pipeline.get_bus()
        pipeline.set_state(Gst.State.PLAYING)
        deadline = time.monotonic() + 300.0
        ok = False
        while time.monotonic() < deadline:
            msg = bus.timed_pop_filtered(
                200 * Gst.MSECOND,
                Gst.MessageType.EOS | Gst.MessageType.ERROR,
            )
            if msg is None:
                continue
            if msg.type == Gst.MessageType.EOS:
                ok = True
                break
            if msg.type == Gst.MessageType.ERROR:
                err, debug = msg.parse_error()
                log.warning("Audio encode error (%s): %s / %s", fmt, err, debug)
                break
        pipeline.set_state(Gst.State.NULL)
        if ok and dest_path.is_file() and dest_path.stat().st_size > 0:
            return dest_path
    except Exception as exc:
        log.warning("Failed to encode %s -> %s: %s", src_wav, dest_path, exc)

    # Graceful fallback to WAV if encoder plugin fails
    wav_dest = dest_path.with_suffix(".wav")
    if src_wav.resolve() != wav_dest.resolve():
        shutil.copy2(src_wav, wav_dest)
    return wav_dest


def wav_duration_seconds(path: Path) -> float:
    """Safely return duration of a WAV file in seconds."""
    if not path.is_file():
        return 0.0
    try:
        with wave.open(str(path), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            if rate <= 0:
                return 0.0
            return frames / float(rate)
    except Exception:
        size = max(0, path.stat().st_size - 44)
        return size / float(SAMPLE_RATE * CHANNELS * SAMPLE_WIDTH)


def mix_wav_tracks(mic_wav: Path | None, system_wav: Path | None, out_wav: Path) -> float:
    """Mix one or two mono 16kHz s16le WAV files into a single mono WAV without external tools."""
    sources = [p for p in (mic_wav, system_wav) if p is not None and p.is_file() and p.stat().st_size > 44]
    if not sources:
        raise RuntimeError("No se grabó ningún dato de audio.")

    if len(sources) == 1:
        if sources[0].resolve() != out_wav.resolve():
            shutil.copy2(sources[0], out_wav)
        return wav_duration_seconds(out_wav)

    chunk_frames = SAMPLE_RATE  # 1s chunks
    total_frames = 0
    with wave.open(str(sources[0]), "rb") as w1, wave.open(str(sources[1]), "rb") as w2, wave.open(
        str(out_wav), "wb"
    ) as wout:
        wout.setnchannels(CHANNELS)
        wout.setsampwidth(SAMPLE_WIDTH)
        wout.setframerate(SAMPLE_RATE)
        while True:
            b1 = w1.readframes(chunk_frames)
            b2 = w2.readframes(chunk_frames)
            if not b1 and not b2:
                break
            a1 = array.array("h")
            a2 = array.array("h")
            a1.frombytes(b1)
            a2.frombytes(b2)
            n = max(len(a1), len(a2))
            if len(a1) < n:
                a1.extend([0] * (n - len(a1)))
            if len(a2) < n:
                a2.extend([0] * (n - len(a2)))
            mixed = array.array("h", [0] * n)
            for i in range(n):
                val = a1[i] + a2[i]
                if val > 32767:
                    val = 32767
                elif val < -32768:
                    val = -32768
                mixed[i] = val
            wout.writeframes(mixed.tobytes())
            total_frames += n

    return total_frames / float(SAMPLE_RATE)


class MeetingRecorder:
    """Manages live dual-track GStreamer recording, pause/resume, and level metering."""

    def __init__(
        self,
        *,
        on_levels: Callable[[float, float], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        self._on_levels = on_levels
        self._on_error = on_error
        self._lock = threading.RLock()
        self._pipelines: dict[str, Gst.Pipeline] = {}
        self._bus_watches: dict[str, int] = {}
        self._temp_paths: dict[str, Path] = {}
        self._target_dir: Path | None = None
        self._capture_mode = "both"
        self._audio_format = "flac"
        self._levels = {"mic": 0.0, "system": 0.0}
        self._recording = False
        self._paused = False
        self._started_mono = 0.0
        self._accumulated_sec = 0.0

    @property
    def is_recording(self) -> bool:
        return self._recording

    @property
    def is_paused(self) -> bool:
        return self._paused

    def get_active_raw_tracks(self) -> list[tuple[str, Path]]:
        """Return active `(role, raw_wav_path)` pairs while recording."""
        with self._lock:
            return list(self._temp_paths.items())

    @property
    def elapsed_sec(self) -> float:
        with self._lock:
            if not self._recording:
                return self._accumulated_sec
            if self._paused:
                return self._accumulated_sec
            return self._accumulated_sec + max(0.0, time.monotonic() - self._started_mono)

    def start(
        self,
        target_dir: Path,
        *,
        capture_mode: str = "both",
        mic_device: str | None = None,
        system_device: str | None = None,
        audio_format: str = "flac",
    ) -> None:
        with self._lock:
            if self._recording:
                raise RuntimeError("Ya hay una grabación en curso.")

            target_dir.mkdir(parents=True, exist_ok=True)
            self._target_dir = target_dir
            self._capture_mode = capture_mode
            self._audio_format = audio_format
            self._temp_paths = {}
            self._pipelines = {}
            self._levels = {"mic": 0.0, "system": 0.0}

            tracks: list[tuple[str, str | None]] = []
            if capture_mode in ("both", "mic"):
                tracks.append(("mic", mic_device))
            if capture_mode in ("both", "system"):
                tracks.append(("system", system_device))
            if not tracks:
                raise RuntimeError("Modo de captura no válido.")

            try:
                for role, dev in tracks:
                    wav_path = target_dir / f".raw_{role}.wav"
                    wav_path.unlink(missing_ok=True)
                    pipeline = _build_track_pipeline(dev or "", wav_path, f"lvl_{role}")
                    bus = pipeline.get_bus()
                    bus.add_signal_watch()
                    watch_id = bus.connect("message", self._on_bus_message, role)
                    self._pipelines[role] = pipeline
                    self._bus_watches[role] = watch_id
                    self._temp_paths[role] = wav_path

                for role, pipeline in self._pipelines.items():
                    ret = pipeline.set_state(Gst.State.PLAYING)
                    if ret == Gst.StateChangeReturn.FAILURE:
                        raise RuntimeError(f"No se pudo iniciar la captura de audio ({role}).")

                self._recording = True
                self._paused = False
                self._accumulated_sec = 0.0
                self._started_mono = time.monotonic()
            except Exception:
                self._cleanup_pipelines_locked()
                raise

    def _on_bus_message(self, _bus: Gst.Bus, msg: Gst.Message, role: str) -> None:
        if msg.type == Gst.MessageType.ELEMENT:
            struct = msg.get_structure()
            if struct and struct.get_name() == "level":
                rms_arr = struct.get_value("rms")
                if rms_arr and len(rms_arr) > 0:
                    val = _rms_to_unit(float(rms_arr[0]))
                    self._levels[role] = val
                    if self._on_levels and not self._paused:
                        self._on_levels(self._levels.get("mic", 0.0), self._levels.get("system", 0.0))
        elif msg.type == Gst.MessageType.ERROR:
            err, debug = msg.parse_error()
            log.error("Recorder pipeline error (%s): %s / %s", role, err, debug)
            if self._on_error:
                GLib.idle_add(self._on_error, f"Error de audio ({role}): {err.message}")

    def pause(self) -> None:
        with self._lock:
            if not self._recording or self._paused:
                return
            self._accumulated_sec += max(0.0, time.monotonic() - self._started_mono)
            self._paused = True
            for pipeline in self._pipelines.values():
                pipeline.set_state(Gst.State.PAUSED)
            if self._on_levels:
                self._on_levels(0.0, 0.0)

    def resume(self) -> None:
        with self._lock:
            if not self._recording or not self._paused:
                return
            for pipeline in self._pipelines.values():
                pipeline.set_state(Gst.State.PLAYING)
            self._started_mono = time.monotonic()
            self._paused = False

    def stop_and_finalize(self) -> RecordingResult:
        """Stop pipelines cleanly, send EOS so WAV headers flush, mix and encode tracks."""
        with self._lock:
            if not self._recording:
                raise RuntimeError("No hay ninguna grabación activa.")
            elapsed = self.elapsed_sec
            pipelines = dict(self._pipelines)
            temp_paths = dict(self._temp_paths)
            target_dir = self._target_dir
            capture_mode = self._capture_mode
            audio_format = self._audio_format
            self._recording = False
            self._paused = False
            self._accumulated_sec = 0.0

            # Disconnect signal watches before blocking EOS wait
            for role, pipeline in pipelines.items():
                bus = pipeline.get_bus()
                watch_id = self._bus_watches.pop(role, None)
                if watch_id is not None:
                    try:
                        bus.disconnect(watch_id)
                    except Exception:
                        pass
                bus.remove_signal_watch()

            self._pipelines = {}
            self._temp_paths = {}

        # Stop & flush outside the lock so UI thread stays responsive
        for role, pipeline in pipelines.items():
            try:
                bus = pipeline.get_bus()
                pipeline.set_state(Gst.State.PLAYING)
                pipeline.send_event(Gst.Event.new_eos())
                deadline = time.monotonic() + 2.5
                while time.monotonic() < deadline:
                    msg = bus.timed_pop_filtered(
                        100 * Gst.MSECOND,
                        Gst.MessageType.EOS | Gst.MessageType.ERROR,
                    )
                    if msg is not None:
                        break
            except Exception as exc:
                log.debug("EOS wait failed for %s: %s", role, exc)
            finally:
                pipeline.set_state(Gst.State.NULL)

        assert target_dir is not None
        raw_mic = temp_paths.get("mic")
        raw_sys = temp_paths.get("system")

        ext = {"flac": ".flac", "ogg": ".ogg", "wav": ".wav"}.get(audio_format, ".flac")
        mixed_wav = target_dir / ".mixed.wav"
        duration = mix_wav_tracks(raw_mic, raw_sys, mixed_wav)
        if duration <= 0.0:
            duration = elapsed

        final_audio = _encode_audio_file(mixed_wav, target_dir / f"meeting{ext}", audio_format)
        mixed_wav.unlink(missing_ok=True)

        final_mic: Path | None = None
        final_sys: Path | None = None

        if capture_mode == "both" and raw_mic and raw_sys and raw_mic.is_file() and raw_sys.is_file():
            # Keep individual tracks compressed as FLAC/WAV for exact speaker attribution
            track_fmt = "flac" if audio_format != "wav" else "wav"
            track_ext = ".flac" if track_fmt == "flac" else ".wav"
            final_mic = _encode_audio_file(raw_mic, target_dir / f"mic{track_ext}", track_fmt)
            final_sys = _encode_audio_file(raw_sys, target_dir / f"system{track_ext}", track_fmt)
            raw_mic.unlink(missing_ok=True)
            raw_sys.unlink(missing_ok=True)
        else:
            if raw_mic:
                raw_mic.unlink(missing_ok=True)
            if raw_sys:
                raw_sys.unlink(missing_ok=True)

        return RecordingResult(
            audio_path=final_audio,
            mic_path=final_mic,
            system_path=final_sys,
            duration_sec=duration,
            capture_mode=capture_mode,
        )

    def _cleanup_pipelines_locked(self) -> None:
        for role, pipeline in list(self._pipelines.items()):
            bus = pipeline.get_bus()
            watch_id = self._bus_watches.pop(role, None)
            if watch_id is not None:
                try:
                    bus.disconnect(watch_id)
                except Exception:
                    pass
            try:
                bus.remove_signal_watch()
            except Exception:
                pass
            pipeline.set_state(Gst.State.NULL)
        self._pipelines.clear()
        self._recording = False
        self._paused = False

