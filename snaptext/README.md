# 📷 SnapText — Screen Capture OCR for Linux

**[🇺🇸 English](README.md) · [🇪🇸 Español](README.es.md)**

[![Linux](https://img.shields.io/badge/Platform-Ubuntu%20%7C%20GNOME%20Wayland-orange?logo=linux)](https://github.com/blakpat/Linux)
[![GTK4](https://img.shields.io/badge/UI-GTK4%20%2B%20Libadwaita-blue?logo=gnome)](https://gnome.org)
[![OCR](https://img.shields.io/badge/OCR-RapidOCR%20Offline-teal)](https://github.com/RapidAI/RapidOCR)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**SnapText** is a native Linux desktop application (**GTK4 + Libadwaita + RapidOCR**) built for Ubuntu / GNOME Wayland. Select any area of your screen and SnapText extracts the text locally offline, copies it automatically to your clipboard, notifies you, and saves it in an editable searchable history.

---

## 📸 Screenshots

<p align="center">
  <img src="assets/preview-main.png" alt="SnapText Main Window — History, Preview & OCR Editor" width="100%"/>
</p>

*Main workspace with searchable capture history, pinned items, live thumbnail preview, OCR confidence badge, quick actions (copy, join lines, clean, re-scan, export `.txt`, open detected URL), and editable extracted text.*

<p align="center">
  <img src="assets/preview-welcome.png" alt="SnapText Welcome Screen" width="49%"/>
  <img src="assets/preview-shortcut.png" alt="SnapText Global Shortcut Dialog" width="49%"/>
</p>

<p align="center">
  <em>Left: Empty welcome view with drag &amp; drop support. Right: Interactive GNOME global shortcut recorder with one-click presets.</em>
</p>

<p align="center">
  <img src="assets/preview-preferences.png" alt="SnapText Preferences Dialog" width="85%"/>
</p>

*Preferences for window behavior, OCR language, automatic clipboard copy, notifications, formatting, and screenshot folder monitoring.*

---

## ✨ Features

- **Wayland-Native Screen Capture**: Uses `org.freedesktop.portal.Screenshot` for smooth interactive area selection with no X11 hacks required.
- **Offline Multi-Language OCR (RapidOCR + ONNX Runtime)**: High-accuracy local recognition for Spanish/Latin accents (`á, é, í, ó, ú, ñ, ü, ¿, ¡`), English, and Chinese/English — your screenshots never leave your machine.
- **In-App Global Shortcut Setup (`Ctrl+K`)**: Click the shortcut pill in the header bar to record any custom key combination (e.g. `Super + Shift + T` or `Ctrl + Alt + O`) or pick a suggested preset. It registers directly in GNOME (`gsettings`) without touching your other shortcuts.
- **Auto-Copy & Desktop Notifications**: Copies extracted text straight to the clipboard and shows a quick notification preview.
- **Editable Searchable History**: Local SQLite history (`~/.local/share/snaptext/history.db`) with thumbnails, pinning, live search, and debounced auto-save.
- **Quick Text Actions**: Copy, join wrapped lines into paragraphs, clean extra whitespace, re-scan with another language, save as `.txt`, and open detected URLs in one click.
- **Optional Folder Automation**: Watch your screenshots folder (`~/Imágenes/Capturas de pantalla` or `~/Pictures/Screenshots`) to automatically OCR every new screenshot taken with `PrtSc`.
- **Drag & Drop + Clipboard Image OCR**: Drop image files directly into the window or press `Ctrl+Shift+V` to OCR an image copied to the clipboard.

---

## 🚀 Quick Installation

### Option 1: Install from GitHub Releases (`.deb`, Ubuntu / Debian)

Download `snaptext_<version>_all.deb` from [Releases](https://github.com/blakpat/Linux/releases) and install with `apt`:

```bash
sudo apt install ./snaptext_1.0.0_all.deb
```

*(On first launch, SnapText creates a user-space OCR virtualenv in `~/.local/share/snaptext/venv` with RapidOCR, ONNX Runtime, and Pillow. Installing `wl-clipboard` is recommended and pulled automatically by `apt`.)*

### Option 2: User-space Installer (No `sudo` required)

Clone the repository (or extract `snaptext-1.0.0-linux.tar.gz`) and run:

```bash
git clone https://github.com/blakpat/Linux.git
cd Linux/snaptext
./install.sh
```

The installer will:
1. Verify system `python3`, `GTK4`, `Libadwaita`, and `Notify` GI bindings.
2. Create a local `.venv` inheriting system GI packages (uses `uv` if installed, otherwise `python3 -m venv`).
3. Install `rapidocr`, `onnxruntime`, and `pillow` inside `.venv`.
4. Install the CLI wrapper (`~/.local/bin/snaptext`), SVG icon, and `.desktop` launcher entry.

> **First OCR run**: RapidOCR downloads the lightweight ONNX recognition model (~7.5 MB for Latin/Spanish) once and caches it locally for offline use.

> **Compatibility**: SnapText runs both on modern GNOME stacks (libadwaita ≥ 1.4, GTK ≥ 4.10, Python ≥ 3.11) and on older stacks such as Pop!_OS 22.04 / Ubuntu 22.04 (libadwaita 1.1, GTK 4.6, Python ≥ 3.10) through shims in `src/snaptext/ui/compat.py`. Where the modern widget API is absent, the UI automatically falls back to compatible widgets (e.g. `Gtk.FileChooserDialog`, `Gtk.Box` split view). Newer GNOME versions keep the native widgets.

### Uninstall

```bash
./uninstall.sh          # Remove app launcher, icon, desktop entry, and global shortcut
./uninstall.sh --purge  # Also delete history DB, settings, and .venv
```

---

## 🖥️ Usage

Launch **SnapText** from your application menu or run from a terminal:

```bash
snaptext               # Open the main window
snaptext --capture     # Capture a screen area & extract text (used by the global shortcut)
snaptext --file <img/> # Extract text from an image file
snaptext --background  # Start silently in the background with the OCR model warm
```

### Keyboard Shortcuts (In-App)

| Shortcut | Action |
| :--- | :--- |
| `Ctrl+N` | Capture screen area |
| `Ctrl+O` | Open image file |
| `Ctrl+Shift+V` | OCR image from clipboard |
| `Ctrl+K` | Configure GNOME global shortcut |
| `Ctrl+,` | Open preferences |
| `Ctrl+F` | Search capture history |
| `Ctrl+Q` | Quit SnapText |

---

## 🗂️ Project Structure

```text
snaptext/
├── assets/io.github.snaptext.App.svg
├── desktop/io.github.snaptext.App.desktop
├── install.sh
├── uninstall.sh
├── pyproject.toml
├── src/snaptext/
│   ├── app.py                  # Adw.Application lifecycle, single-instance CLI, OCR worker
│   ├── capture.py              # org.freedesktop.portal.Screenshot D-Bus integration
│   ├── clipboard_notify.py     # Wayland clipboard + desktop notifications
│   ├── config.py               # JSON settings (~/.config/snaptext/settings.json)
│   ├── ocr.py                  # RapidOCR cache, reading-order layout, URL/email helpers
│   ├── shortcuts.py            # Direct GNOME custom-keybindings manager via Gio.Settings
│   ├── storage.py              # SQLite history store (~/.local/share/snaptext/history.db)
│   ├── watcher.py              # Debounced directory watcher with SHA-256 deduplication
│   └── ui/                     # GTK4 + Libadwaita windows, dialogs, and CSS theme
└── tests/
    └── test_core.py            # Unit tests + real offline Spanish/English OCR test
```

---

## 🧪 Running Tests

```bash
cd Linux/snaptext
.venv/bin/python -m pip install pytest   # or: uv pip install --python .venv/bin/python pytest
.venv/bin/pytest -v
```

---

## 📄 License

Licensed under the [MIT License](LICENSE).
