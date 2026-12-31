"""Lightweight offline multi-speaker diarization via WeSpeaker ONNX + numpy.

Uses zero PyTorch and zero HuggingFace tokens — only `onnxruntime`, `numpy`, and
`av` (all already installed with `faster-whisper`).
"""

from __future__ import annotations

import logging
import threading
import urllib.request
from pathlib import Path

import numpy as np

from meetnote import DEFAULT_SPEAKER_PREFIX
from meetnote.config import models_dir
from meetnote.storage import TranscriptSegment

log = logging.getLogger(__name__)

DIARIZATION_MODEL_NAME = "wespeaker_en_voxceleb_resnet34_LM.onnx"
DIARIZATION_MODEL_URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
    "speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx"
)
SAMPLE_RATE = 16000


def _hz_to_mel(hz: np.ndarray | float) -> np.ndarray | float:
    return 1127.0 * np.log(1.0 + np.asarray(hz, dtype=np.float64) / 700.0)


def _mel_to_hz(mel: np.ndarray | float) -> np.ndarray | float:
    return 700.0 * (np.exp(np.asarray(mel, dtype=np.float64) / 1127.0) - 1.0)


def _mel_filterbank(
    sample_rate: int = SAMPLE_RATE,
    n_fft: int = 512,
    n_mels: int = 80,
    f_low: float = 20.0,
    f_high: float = 7600.0,
) -> np.ndarray:
    """Create a Kaldi-compatible triangular mel filterbank matrix of shape (n_mels, n_fft//2+1)."""
    n_freqs = n_fft // 2 + 1
    mel_points = np.linspace(_hz_to_mel(f_low), _hz_to_mel(f_high), n_mels + 2)
    hz_points = _mel_to_hz(mel_points)
    fft_freqs = np.linspace(0.0, sample_rate / 2.0, n_freqs)

    fb = np.zeros((n_mels, n_freqs), dtype=np.float32)
    for m in range(n_mels):
        left, center, right = hz_points[m], hz_points[m + 1], hz_points[m + 2]
        if center <= left or right <= center:
            continue
        up = (fft_freqs - left) / (center - left)
        down = (right - fft_freqs) / (right - center)
        fb[m] = np.maximum(0.0, np.minimum(up, down))
    return fb


_MEL_FB = _mel_filterbank()


def compute_fbank_80(samples: np.ndarray, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Compute mean-normalized 80-bin log-mel Fbank features of shape (T, 80) float32."""
    wav = np.asarray(samples, dtype=np.float32)
    if wav.ndim > 1:
        wav = wav.mean(axis=1)
    if wav.size == 0:
        return np.zeros((0, 80), dtype=np.float32)

    # Scale to int16 amplitude domain like Kaldi/WeSpeaker expects
    peak = float(np.max(np.abs(wav)))
    if peak <= 1.05:
        wav = wav * 32768.0

    frame_len = int(0.025 * sample_rate)  # 400
    frame_step = int(0.010 * sample_rate)  # 160
    n_fft = 512

    if wav.size < frame_len:
        wav = np.pad(wav, (0, frame_len - wav.size))

    num_frames = 1 + (wav.size - frame_len) // frame_step
    strides = (wav.strides[0] * frame_step, wav.strides[0])
    frames = np.lib.stride_tricks.as_strided(wav, shape=(num_frames, frame_len), strides=strides).copy()

    # Remove DC offset + pre-emphasis (0.97)
    frames -= frames.mean(axis=1, keepdims=True)
    frames[:, 1:] -= 0.97 * frames[:, :-1]
    frames[:, 0] *= 0.03

    # Povey window (Hamming raised to 0.85, matches Kaldi default)
    window = np.power(0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(frame_len) / (frame_len - 1)), 0.85).astype(np.float32)
    frames *= window

    spec = np.fft.rfft(frames, n=n_fft, axis=1)
    power = (spec.real ** 2 + spec.imag ** 2).astype(np.float32)
    mel = power @ _MEL_FB.T
    log_mel = np.log(np.maximum(mel, 1e-6)).astype(np.float32)

    # Cepstral mean normalization (CMN) per segment
    log_mel -= log_mel.mean(axis=0, keepdims=True)
    return log_mel


def decode_audio_mono_16k(audio_path: Path) -> np.ndarray:
    """Decode any audio/video file to mono 16kHz float32 samples via PyAV."""
    import av

    chunks: list[np.ndarray] = []
    with av.open(str(audio_path)) as container:
        if not container.streams.audio:
            return np.zeros(0, dtype=np.float32)
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="flt", layout="mono", rate=SAMPLE_RATE)
        for frame in container.decode(stream):
            for out_frame in resampler.resample(frame):
                arr = out_frame.to_ndarray()
                chunks.append(arr.reshape(-1).astype(np.float32, copy=False))
        for out_frame in resampler.resample(None):
            arr = out_frame.to_ndarray()
            chunks.append(arr.reshape(-1).astype(np.float32, copy=False))

    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks)


def _normalize_embeddings(embs: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(embs, axis=1, keepdims=True)
    norms = np.maximum(norms, 1e-8)
    return embs / norms


def cluster_embeddings(
    embeddings: np.ndarray,
    *,
    num_speakers: int = 0,
    distance_threshold: float = 0.44,
) -> list[int]:
    """Pure-numpy average-linkage agglomerative clustering using cosine distance.

    Returns integer cluster labels (0..k-1).
    """
    n = len(embeddings)
    if n == 0:
        return []
    if n == 1:
        return [0]

    normed = _normalize_embeddings(np.asarray(embeddings, dtype=np.float32))
    sim = np.clip(normed @ normed.T, -1.0, 1.0)
    dist = 1.0 - sim

    clusters: list[list[int]] = [[i] for i in range(n)]
    target_k = int(num_speakers) if num_speakers and num_speakers >= 1 else 0

    while len(clusters) > 1:
        if target_k and len(clusters) <= target_k:
            break

        best_d = float("inf")
        best_pair = (0, 1)
        m = len(clusters)
        for i in range(m):
            idx_i = clusters[i]
            for j in range(i + 1, m):
                idx_j = clusters[j]
                avg_d = float(dist[np.ix_(idx_i, idx_j)].mean())
                if avg_d < best_d:
                    best_d = avg_d
                    best_pair = (i, j)

        if not target_k and best_d > distance_threshold:
            break

        i, j = best_pair
        clusters[i].extend(clusters[j])
        del clusters[j]

    # Sort clusters by earliest segment index for stable labeling
    clusters.sort(key=lambda c: min(c))
    labels = [0] * n
    for cid, members in enumerate(clusters):
        for idx in members:
            labels[idx] = cid
    return labels


def relabel_by_first_appearance(
    raw_labels: list[int],
    *,
    prefix: str = DEFAULT_SPEAKER_PREFIX,
    single_fallback: str = "",
) -> list[str]:
    """Map integer cluster IDs to human labels like `Participante 1`, `Participante 2`."""
    if not raw_labels:
        return []
    unique = sorted(set(raw_labels))
    if len(unique) == 1 and single_fallback:
        return [single_fallback] * len(raw_labels)

    mapping: dict[int, str] = {}
    nxt = 1
    out: list[str] = []
    for cid in raw_labels:
        if cid not in mapping:
            mapping[cid] = f"{prefix} {nxt}"
            nxt += 1
        out.append(mapping[cid])
    return out


class SpeakerDiarizer:
    """Offline speaker diarizer backed by WeSpeaker ResNet34-LM ONNX."""

    def __init__(self, model_path: Path | None = None) -> None:
        self._model_path = model_path or (models_dir() / DIARIZATION_MODEL_NAME)
        self._session = None
        self._input_name = "feats"
        self._output_name = "embs"
        self._lock = threading.Lock()

    def ensure_model(self) -> Path:
        """Return local ONNX model path, downloading it once if missing."""
        if self._model_path.is_file() and self._model_path.stat().st_size > 1_000_000:
            return self._model_path
        self._model_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._model_path.with_suffix(".part")
        log.info("Downloading speaker diarization model: %s", DIARIZATION_MODEL_URL)
        try:
            urllib.request.urlretrieve(DIARIZATION_MODEL_URL, str(tmp))
            tmp.replace(self._model_path)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
        return self._model_path

    def _get_session(self):
        with self._lock:
            if self._session is not None:
                return self._session
            import onnxruntime as ort

            path = self.ensure_model()
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 4
            sess = ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"])
            self._input_name = sess.get_inputs()[0].name
            self._output_name = sess.get_outputs()[0].name
            self._session = sess
            return sess

    def extract_embedding(self, samples: np.ndarray) -> np.ndarray:
        """Compute a 256-D L2-normalized speaker voiceprint for a 16kHz mono float32 clip."""
        sess = self._get_session()
        feats = compute_fbank_80(samples, SAMPLE_RATE)
        if feats.shape[0] < 10:
            return np.zeros(256, dtype=np.float32)
        inp = feats[np.newaxis, :, :]  # (1, T, 80)
        out = sess.run([self._output_name], {self._input_name: inp})[0]
        vec = np.asarray(out[0], dtype=np.float32)
        norm = float(np.linalg.norm(vec))
        return vec / norm if norm > 1e-8 else vec

    def assign_speakers(
        self,
        audio_path: Path,
        segments: list[TranscriptSegment],
        *,
        num_speakers: int = 0,
        distance_threshold: float = 0.44,
        prefix: str = DEFAULT_SPEAKER_PREFIX,
        single_fallback: str = "",
        cancel_event: threading.Event | None = None,
    ) -> list[TranscriptSegment]:
        """Assign detected speaker labels to transcript segments in-place (returning a new list)."""
        if not segments or len(segments) < 2:
            if segments and single_fallback:
                return [TranscriptSegment(s.start, s.end, s.text, single_fallback) for s in segments]
            return list(segments)

        try:
            samples = decode_audio_mono_16k(audio_path)
            if samples.size < SAMPLE_RATE // 2:
                return list(segments)
            self._get_session()
        except Exception as exc:
            log.warning("Speaker diarization unavailable (%s); keeping default speaker label.", exc)
            if single_fallback:
                return [TranscriptSegment(s.start, s.end, s.text, single_fallback) for s in segments]
            return list(segments)

        # Compute embeddings for segments >= 0.8s; assign very short clips to nearest speaker
        long_indices: list[int] = []
        long_embs: list[np.ndarray] = []
        short_indices: list[int] = []
        min_samples = int(0.8 * SAMPLE_RATE)

        for idx, seg in enumerate(segments):
            if cancel_event and cancel_event.is_set():
                return list(segments)
            s_i = max(0, int(seg.start * SAMPLE_RATE))
            e_i = min(samples.size, int(seg.end * SAMPLE_RATE))
            clip = samples[s_i:e_i]
            if clip.size >= min_samples:
                # Cap clip to 12 seconds for fast consistent embeddings
                if clip.size > 12 * SAMPLE_RATE:
                    clip = clip[: 12 * SAMPLE_RATE]
                emb = self.extract_embedding(clip)
                if np.linalg.norm(emb) > 1e-6:
                    long_indices.append(idx)
                    long_embs.append(emb)
                    continue
            short_indices.append(idx)

        if not long_embs:
            if single_fallback:
                return [TranscriptSegment(s.start, s.end, s.text, single_fallback) for s in segments]
            return list(segments)

        long_labels = cluster_embeddings(
            np.stack(long_embs, axis=0),
            num_speakers=num_speakers,
            distance_threshold=distance_threshold,
        )

        # Map every segment index to a cluster ID
        cluster_by_idx: dict[int, int] = {
            seg_idx: cid for seg_idx, cid in zip(long_indices, long_labels)
        }
        # Precompute centroids for short-segment fallback
        centroids: dict[int, np.ndarray] = {}
        emb_arr = np.stack(long_embs, axis=0)
        for cid in set(long_labels):
            members = [emb_arr[k] for k, c in enumerate(long_labels) if c == cid]
            c_vec = np.mean(members, axis=0)
            n = float(np.linalg.norm(c_vec))
            centroids[cid] = c_vec / n if n > 1e-8 else c_vec

        for s_idx in short_indices:
            seg = segments[s_idx]
            s_i = max(0, int(seg.start * SAMPLE_RATE))
            e_i = min(samples.size, int(seg.end * SAMPLE_RATE))
            clip = samples[s_i:e_i]
            if clip.size >= int(0.35 * SAMPLE_RATE) and centroids:
                emb = self.extract_embedding(clip)
                if np.linalg.norm(emb) > 1e-6:
                    best_cid = max(centroids, key=lambda c: float(np.dot(emb, centroids[c])))
                    cluster_by_idx[s_idx] = best_cid
                    continue
            # Otherwise inherit nearest temporal neighbor's cluster
            nearest = min(long_indices, key=lambda li: abs(segments[li].start - seg.start))
            cluster_by_idx[s_idx] = cluster_by_idx[nearest]

        ordered_cids = [cluster_by_idx[i] for i in range(len(segments))]
        names = relabel_by_first_appearance(
            ordered_cids,
            prefix=prefix,
            single_fallback=single_fallback,
        )
        return [
            TranscriptSegment(s.start, s.end, s.text, names[i])
            for i, s in enumerate(segments)
        ]

