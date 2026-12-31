# 🎙️ MeetNote — Offline Meeting Recorder & Transcriber for Linux

**[🇪🇸 Español](README.md) · [🇺🇸 English](README.en.md)**

[![Linux](https://img.shields.io/badge/Platform-Ubuntu%20%7C%20Pop!__OS%2022.04%2B-orange?logo=linux)](https://github.com/blakpat/Linux)
[![GTK4](https://img.shields.io/badge/UI-GTK4%20%2B%20Libadwaita-blue?logo=gnome)](https://gnome.org)
[![Whisper](https://img.shields.io/badge/ASR-faster--whisper%20Offline-teal)](https://github.com/SYSTRAN/faster-whisper)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**MeetNote** is a native desktop application for Linux (**GTK4 + Libadwaita + GStreamer + faster-whisper**) that records meetings (your **microphone** and **system audio** from Teams, Google Meet, Zoom, or your browser simultaneously) and transcribes them **100% offline** on your machine.

---

## 📸 Screenshots

<p align="center">
  <img src="assets/preview-main.png" alt="MeetNote — Main window with dual-track transcript and player" width="100%"/>
</p>

*Main view with searchable library, metadata badges, integrated player, and speaker-separated transcript (`Tú` vs. `Reunión`) with clickable timestamps.*

<p align="center">
  <img src="assets/preview-recording.png" alt="MeetNote — Live recording with VU meters and markers" width="49%"/>
  <img src="assets/preview-welcome.png" alt="MeetNote — Welcome screen" width="49%"/>
</p>

<p align="center">
  <em>Left: live dual-track recording with VU meters and quick markers. Right: welcome screen with mode selector and drag-and-drop support.</em>
</p>

<p align="center">
  <img src="assets/preview-preferences.png" alt="MeetNote — Preferences" width="75%"/>
</p>

*Preferences for audio devices (PipeWire / PulseAudio), storage format, offline Whisper model, and speaker separation.*

---

## ✨ Features

- **Native Dual-Track Recording (PipeWire / PulseAudio via GStreamer)**:
  - Simultaneous capture of **Microphone + System Audio**, **Microphone only**, or **System Audio only**.
  - Automatic speaker separation (**You** vs. **Meeting**) + **multi-speaker detection (ONNX diarization with WeSpeaker ~25 MB, 100% offline and token-free)**: labels `Participante 1`, `Participante 2`… with distinct colors and lets you rename speakers across the entire meeting or reassign segments in one click.
  - **Live text preview** while recording (with an on-screen toggle and fast `tiny`/`base` model to keep CPU usage low).
  - Live audio level meters (VU meters), tabular timer, and **Pause / Resume**.
  - Safe disk writing during recording (final compression to **FLAC**, **OGG Opus**, or **WAV**).
- **Quick Markers During Calls (`Ctrl+M`)**: Add timestamped notes while speaking so you can jump back to the exact audio moment later.
- **100% Offline Transcription (`faster-whisper` / CTranslate2 `int8`)**:
  - Selectable models: `tiny`, `base`, `small` *(recommended)*, `medium`, and `large-v3-turbo`.
  - Language support: Auto, Spanish, English, Catalan, French, German, Portuguese, and Italian.
  - Silence filter (**VAD**), real-time progress with streaming segments, and a **Cancel** button.
  - Uses bundled **PyAV**: no manual `ffmpeg` installation required.
- **Import Existing Files**: Drag or import `.wav`, `.mp3`, `.m4a`, `.ogg`, `.flac`, `.mp4`, `.webm`, `.mkv`, or `.opus`.
- **Integrated Player**: Play back each meeting's audio and click any `[MM:SS]` timestamp in the transcript or marker list to jump directly to that second.
- **Searchable Local Library (SQLite)**: Search by title, notes, markers, or full transcript text; pin important meetings and edit titles, notes, and transcripts with auto-save.
- **Full Export**: Markdown (`.md`), plain text (`.txt`), subtitles (`.srt` and `.vtt`), and a **Copy summary prompt (AI)** button ready to paste into any assistant without uploading audio to the cloud.
- **Compatible with Ubuntu / Pop!_OS 22.04 LTS and Ubuntu 24.04 / 25.10** (Libadwaita 1.1+ and Python 3.10+).

---

## 🚀 Quick Installation

### Option 1: User-space Installer (No `sudo` required)

```bash
cd Linux/meetnote
./install.sh
```

The installer checks `python3`, GTK4, Libadwaita, GStreamer, and `pactl`, creates `.venv` (using `uv` if available), and installs `faster-whisper`, the `~/.local/bin/meetnote` command, the SVG icon, and the `.desktop` launcher.

> **First transcription**: `faster-whisper` downloads the selected model (e.g. `small` ~480 MB) once into the local cache for offline use.

### Option 2: `.deb` Package

```bash
./packaging/build-release.sh
sudo apt install ./dist/meetnote_1.0.0_all.deb
```

### Uninstall

```bash
./uninstall.sh          # Remove launcher, icon, and .desktop entry
./uninstall.sh --purge  # Also delete recordings, SQLite DB, settings, and .venv
```

---

## 🖥️ Usage & CLI

```bash
meetnote                 # Open the main window
meetnote --record        # Start recording immediately
meetnote --toggle        # Start or stop the current recording (useful for a global shortcut)
meetnote --file <audio>  # Import and transcribe an audio or video file
meetnote --background    # Start in the background without showing a window
```

### Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Ctrl+R` | Start / stop recording |
| `Ctrl+M` | Add quick marker |
| `Ctrl+O` | Import audio / video file |
| `Ctrl+F` | Search meetings and transcripts |
| `Ctrl+,` | Open preferences |
| `Ctrl+Q` | Quit |

---

## 🗂️ Project Structure

```text
meetnote/
├── assets/io.github.meetnote.App.svg
├── desktop/io.github.meetnote.App.desktop
├── install.sh
├── uninstall.sh
├── pyproject.toml
├── packaging/build-release.sh
├── src/meetnote/
│   ├── app.py                  # Adw.Application lifecycle, CLI, and orchestration
│   ├── audio_devices.py        # PipeWire/PulseAudio detection via pactl (locale-safe)
│   ├── config.py               # JSON settings (~/.config/meetnote/settings.json)
│   ├── exporter.py             # .md, .txt, .srt, .vtt, and summary prompt export
│   ├── notify.py               # libnotify notifications and GTK4 clipboard
│   ├── player.py               # GStreamer playbin player with seeking
│   ├── recorder.py             # Dual-track GStreamer recorder + VU meters + WAV/FLAC/OGG muxing
│   ├── storage.py              # SQLite repository (~/.local/share/meetnote/meetings.db)
│   ├── transcriber.py          # Offline faster-whisper engine with dual-track attribution
│   └── ui/                     # GTK4 + Libadwaita 1.1+ UI and CSS theme
└── tests/
    └── test_core.py            # Unit tests
```

---

## 🧪 Tests

```bash
.venv/bin/python -m pytest -v
```

---

## 📄 License

Distributed under the [MIT License](LICENSE).
