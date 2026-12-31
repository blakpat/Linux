# 🐧 Linux Automation & Endpoint Management

**[🇺🇸 English](README.md) · [🇪🇸 Español](README.es.md)**

A curated collection of production-ready automation scripts, endpoint integrations, and system administration tools for Linux workstations and servers.

---

## 📂 Projects & Scripts

### 🌌 [Microsoft Entra ID (Azure AD) Integration via Himmelblau](entra-id-himmelblau/)
- **Path**: `entra-id-himmelblau/setup_himmelblau.sh`
- **Description**: Automated installation, PAM/NSS configuration, Windows Hello (TPM+PIN), and Entra ID join for Ubuntu 22.04, 24.04 & 25.10.
- **Modes**: Interactive TUI (Whiptail) & Unattended (`--auto`).

### 🖱️ [Mouse Jiggler for Pop!_OS & Ubuntu](mouse-jiggler/)
- **Path**: `mouse-jiggler/install.sh`
- **Description**: Lightweight native GNOME / AppIndicator tray tool & floating widget that moves cursor pixels imperceptibly to prevent screen lock and keep Teams/Slack active.
- **Features**: Tray toggle (`🟢 ON` / `⚪ OFF`), configurable intervals (10s-5m), smart idle detection, CLI commands (`--toggle`, `--move-now`), and autostart.

### ⚡ [Tabby Connection Homepage Pro](tabby-connection-homepage-pro/)
- **Path**: `tabby-connection-homepage-pro/install.sh`
- **Description**: Enhanced connection homepage plugin for Tabby Terminal with modern UI, collapsible categories, custom category color pickers, category visibility toggles, multi-language support (i18n), and click-outside dismissal.
- **Installation**: 1-click automated installer (`./install.sh`) or symlink development mode (`./install.sh --link`).

### 📷 [SnapText — Screen Capture OCR](snaptext/)
- **Path**: `snaptext/install.sh`
- **Description**: Native GTK4 + Libadwaita desktop app for Ubuntu / GNOME Wayland that captures screen areas, extracts text offline with RapidOCR (Spanish, English & European), auto-copies to the clipboard with notifications, keeps an editable searchable history, and lets you record a custom GNOME global shortcut directly from the UI.
- **Installation**: User-space installer (`./install.sh`, no `sudo` required) with CLI support (`--capture`, `--file`, `--background`).

### 🎙️ [MeetNote — Meeting Recorder & Offline Transcriber](meetnote/)
- **Path**: `meetnote/install.sh`
- **Description**: Native GTK4 + Libadwaita desktop app (Ubuntu / Pop!_OS 22.04+) that records microphone and system audio simultaneously via PipeWire / PulseAudio (GStreamer) with dual-track speaker attribution (`Tú` vs. `Reunión`), live VU meters, timestamped markers, integrated player, searchable SQLite library, export (`.md`, `.txt`, `.srt`, `.vtt`, AI summary prompt), and 100% offline transcription with `faster-whisper`.
- **Installation**: User-space installer (`./install.sh`, no `sudo` required) with CLI support (`--record`, `--toggle`, `--file`, `--background`).

### ⌨️ [MiraBox Control — Physical Key Controller](mirabox-control/)
- **Path**: `mirabox-control/`
- **Description**: Native GTK4 + Libadwaita desktop app for Ubuntu 24.04 x86_64 that configures the MiraBox HSV293S / Stream Dock 293S (15 physical keys, VID `5548` / PID `6670`, USB). Scenes & pages, library of functions with drag-and-drop assignment, key properties, popular presets, brightness, boot logo and autostart.
- **Installation**: Download the `.deb` from [GitHub Releases](https://github.com/blakpat/Linux/releases) (`sudo apt install ./mirabox-control_*.deb`), or build it locally from source (see [`mirabox-control/README.md`](mirabox-control/README.md)).

---

## 🛠️ Usage & Contributions

Feel free to fork, open issues, or submit PRs to improve scripts and expand platform support.

## 📄 License
Licensed under the [MIT License](LICENSE).
