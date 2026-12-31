"""Unit tests for MeetNote core modules."""

from __future__ import annotations

import array
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from meetnote.audio_devices import parse_pactl_sources, resolve_device
from meetnote.config import ConfigManager
from meetnote.exporter import (
    build_summary_prompt,
    export_markdown,
    export_srt,
    export_txt,
    export_vtt,
    format_srt_timestamp,
    format_timestamp,
    segments_to_plain_text,
)
from meetnote.recorder import _encode_audio_file, _rms_to_unit, mix_wav_tracks, wav_duration_seconds
from meetnote.storage import MeetingMarker, MeetingStore, TranscriptSegment
from meetnote.transcriber import merge_speaker_segments


def _write_test_wav(path: Path, samples: list[int], rate: int = 16000) -> None:
    arr = array.array("h", samples)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(arr.tobytes())


def test_config_roundtrip(tmp_path: Path) -> None:
    cfg_file = tmp_path / "settings.json"
    cm = ConfigManager(cfg_file)
    assert cm.settings.whisper_model == "small"
    cm.update(whisper_model="base", language="en", capture_mode="mic")

    cm2 = ConfigManager(cfg_file)
    assert cm2.settings.whisper_model == "base"
    assert cm2.settings.language == "en"
    assert cm2.settings.capture_mode == "mic"


def test_parse_pactl_sources() -> None:
    sample = """
Source #51
\tState: RUNNING
\tName: sink.hdmi.monitor
\tDescription: Monitor of HDMI Output
\tMonitor of Sink: sink.hdmi

Source #52
\tState: RUNNING
\tName: mic.headphones
\tDescription: Headphones Microphone
\tMonitor of Sink: n/a

Source #53
\tState: SUSPENDED
\tName: mic.internal
\tDescription: Internal Digital Mic
\tMonitor of Sink: n/a
"""
    mics, monitors = parse_pactl_sources(
        sample,
        default_source="mic.headphones",
        default_sink="sink.hdmi",
    )
    assert len(mics) == 2
    assert mics[0].name == "mic.headphones"
    assert mics[0].is_default is True
    assert len(monitors) == 1
    assert monitors[0].name == "sink.hdmi.monitor"
    assert monitors[0].description == "HDMI Output"
    assert resolve_device("default", mics) == "mic.headphones"
    assert resolve_device("mic.internal", mics) == "mic.internal"
    assert resolve_device("missing.device", mics) == "mic.headphones"


def test_storage_crud_and_search(tmp_path: Path) -> None:
    store = MeetingStore(tmp_path / "meetings.db", tmp_path / "recordings")
    try:
        rec = store.create(title="Daily Backend", language="es", capture_mode="both")
        folder = store.create_meeting_dir(rec.id)
        dummy_audio = folder / "meeting.flac"
        dummy_audio.write_bytes(b"fake")

        segs = [
            TranscriptSegment(start=0.0, end=4.2, text="Hola equipo", speaker="Tú"),
            TranscriptSegment(start=4.5, end=9.0, text="Revisemos el despliegue", speaker="Reunión"),
        ]
        markers = [MeetingMarker(time_sec=5.0, text="Decisión despliegue")]
        updated = store.update(
            rec.id,
            status="done",
            duration_sec=9.0,
            audio_path=str(dummy_audio),
            segments=segs,
            transcript_text=segments_to_plain_text(segs),
            markers=markers,
            notes="Confirmar ventana de mantenimiento",
            pinned=True,
        )
        assert updated is not None
        assert updated.pinned is True
        assert len(updated.segments) == 2
        assert len(updated.markers) == 1

        hits = store.list(search="despliegue")
        assert len(hits) == 1
        assert hits[0].id == rec.id
        assert len(store.list(pinned_only=True)) == 1

        store.delete(rec.id, delete_files=True)
        assert store.get(rec.id) is None
        assert not folder.exists()
    finally:
        store.close()


def test_exporters(tmp_path: Path) -> None:
    store = MeetingStore(tmp_path / "meetings.db", tmp_path / "recordings")
    try:
        segs = [
            TranscriptSegment(start=2.0, end=5.5, text="Buenos días", speaker="Tú"),
            TranscriptSegment(start=65.2, end=70.0, text="Aprobamos el plan", speaker="Reunión"),
        ]
        rec = store.create(
            title="Planificación Q1",
            duration_sec=75.0,
            language="es",
            model="small",
            markers=[MeetingMarker(time_sec=65.0, text="Aprobación")],
            notes="Revisar presupuesto",
        )
        rec = store.update(
            rec.id,
            segments=segs,
            transcript_text=segments_to_plain_text(segs),
            detected_language="es",
            status="done",
        )
        assert rec is not None
        assert format_timestamp(65.2) == "01:05"
        assert format_timestamp(3661) == "1:01:01"
        assert format_srt_timestamp(65.25) == "00:01:05,250"
        assert format_srt_timestamp(65.25, vtt=True) == "00:01:05.250"

        md = export_markdown(rec)
        assert "# Planificación Q1" in md
        assert "**[01:05] Reunión:** Aprobamos el plan" in md
        assert "Revisar presupuesto" in md

        txt = export_txt(rec)
        assert "MARCADORES:" in txt
        assert "Aprobamos el plan" in txt

        srt = export_srt(rec)
        assert "00:00:02,000 --> 00:00:05,500" in srt
        assert "Tú: Buenos días" in srt

        vtt = export_vtt(rec)
        assert vtt.startswith("WEBVTT")
        assert "<v Reunión>Aprobamos el plan</v>" in vtt

        prompt = build_summary_prompt(rec)
        assert "Resumen ejecutivo" in prompt
        assert "Aprobamos el plan" in prompt
    finally:
        store.close()


def test_audio_mix_and_flac_encode(tmp_path: Path) -> None:
    mic = tmp_path / "mic.wav"
    sys_w = tmp_path / "sys.wav"
    out_wav = tmp_path / "mixed.wav"
    out_flac = tmp_path / "mixed.flac"

    _write_test_wav(mic, [1000] * 16000)  # 1s
    _write_test_wav(sys_w, [500] * 8000)  # 0.5s

    dur = mix_wav_tracks(mic, sys_w, out_wav)
    assert abs(dur - 1.0) < 0.01
    assert abs(wav_duration_seconds(out_wav) - 1.0) < 0.01

    with wave.open(str(out_wav), "rb") as wf:
        data = array.array("h")
        data.frombytes(wf.readframes(16000))
        assert data[0] == 1500
        assert data[12000] == 1000

    encoded = _encode_audio_file(out_wav, out_flac, "flac")
    assert encoded.is_file()
    assert encoded.stat().st_size > 0
    assert _rms_to_unit(-60.0) == 0.0
    assert _rms_to_unit(0.0) == 1.0
    assert 0.4 < _rms_to_unit(-30.0) < 0.6


def test_merge_speaker_segments() -> None:
    segs = [
        TranscriptSegment(start=10.0, end=12.0, text="Segundo", speaker="Reunión"),
        TranscriptSegment(start=1.0, end=3.0, text="Primero", speaker="Tú"),
        TranscriptSegment(start=5.0, end=6.0, text="   ", speaker="Tú"),
    ]
    merged = merge_speaker_segments(segs)
    assert [s.text for s in merged] == ["Primero", "Segundo"]


def test_speaker_rename_and_reassign(tmp_path: Path) -> None:
    store = MeetingStore(tmp_path / "meetings.db", tmp_path / "recordings")
    try:
        segs = [
            TranscriptSegment(0.0, 3.0, "Hola", "Tú"),
            TranscriptSegment(3.5, 6.0, "Qué tal", "Participante 1"),
            TranscriptSegment(6.5, 9.0, "Bien, gracias", "Participante 2"),
            TranscriptSegment(9.5, 12.0, "Empecemos", "Participante 1"),
        ]
        rec = store.create(title="Retro", duration_sec=12.0, status="done")
        store.update(rec.id, segments=segs, transcript_text=segments_to_plain_text(segs))

        renamed = store.rename_speaker(rec.id, "Participante 1", "Ana")
        assert renamed is not None
        assert [s.speaker for s in renamed.segments] == ["Tú", "Ana", "Participante 2", "Ana"]
        assert "Ana: Qué tal" in renamed.transcript_text
        assert "Participante 1" not in renamed.transcript_text

        reassigned = store.update_segment_speaker(rec.id, 2, "Carlos")
        assert reassigned is not None
        assert reassigned.segments[2].speaker == "Carlos"
        assert "Carlos: Bien, gracias" in reassigned.transcript_text
    finally:
        store.close()


def test_diarizer_clustering_and_fbank() -> None:
    import numpy as np

    from meetnote.diarizer import (
        cluster_embeddings,
        compute_fbank_80,
        relabel_by_first_appearance,
    )

    # Synthetic sine wave -> 80-bin fbank shape & finite values
    t = np.linspace(0, 1.5, 24000, endpoint=False, dtype=np.float32)
    wav = 0.5 * np.sin(2.0 * np.pi * 220.0 * t)
    feats = compute_fbank_80(wav)
    assert feats.ndim == 2 and feats.shape[1] == 80 and feats.shape[0] > 100
    assert np.isfinite(feats).all()

    # Two clearly separated speaker clusters + fixed k=2 check
    embs = np.array(
        [
            [1.0, 0.05, 0.0],
            [0.98, 0.02, 0.04],
            [0.0, 1.0, 0.05],
            [0.03, 0.99, 0.02],
        ],
        dtype=np.float32,
    )
    labels = cluster_embeddings(embs, num_speakers=0, distance_threshold=0.3)
    assert labels == [0, 0, 1, 1]
    assert relabel_by_first_appearance(labels) == [
        "Participante 1",
        "Participante 1",
        "Participante 2",
        "Participante 2",
    ]
    assert relabel_by_first_appearance([5, 5], single_fallback="Reunión") == ["Reunión", "Reunión"]


def test_live_preview_pcm_slicing_and_silence(tmp_path: Path) -> None:
    import numpy as np

    from meetnote.live_preview import has_speech_energy, read_pcm16_slice

    wav_path = tmp_path / ".raw_mic.wav"
    silent = [0] * (16000 * 3)
    _write_test_wav(wav_path, silent)

    samples, off = read_pcm16_slice(wav_path, 44)
    assert samples.size == 16000 * 3
    assert off == 44 + 16000 * 3 * 2
    assert not has_speech_energy(samples)

    # Append 2.5s of tone
    tone = (0.2 * 32767 * np.sin(2.0 * np.pi * 300.0 * np.linspace(0, 2.5, 40000, endpoint=False))).astype("<i2")
    with open(wav_path, "ab") as fh:
        fh.write(tone.tobytes())

    samples2, off2 = read_pcm16_slice(wav_path, off)
    assert samples2.size == 40000
    assert off2 == off + 80000
    assert has_speech_energy(samples2)


def test_tray_menu_entries() -> None:
    from meetnote.tray import build_menu_entries

    idle = build_menu_entries(recording=False, paused=False)
    labels_idle = [p["label"].get_string() for _, p in idle if "label" in p]
    assert "Mostrar MeetNote" in labels_idle
    assert "Iniciar grabación" in labels_idle
    assert "Salir" in labels_idle

    rec = build_menu_entries(recording=True, paused=False)
    labels_rec = [p["label"].get_string() for _, p in rec if "label" in p]
    assert "Detener y transcribir" in labels_rec
    assert "Pausar grabación" in labels_rec

    paused = build_menu_entries(recording=True, paused=True)
    labels_paused = [p["label"].get_string() for _, p in paused if "label" in p]
    assert "Reanudar grabación" in labels_paused

