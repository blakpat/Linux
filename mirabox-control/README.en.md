# ⌨️ MiraBox Control

**[🇪🇸 Español](README.md) · [🇺🇸 English](README.en.md)**

[![Linux](https://img.shields.io/badge/Platform-Ubuntu%2024.04%20x86__64-orange?logo=ubuntu&logoColor=white)](https://github.com/blakpat/Linux)
[![GTK4](https://img.shields.io/badge/UI-GTK4%20%2B%20Libadwaita%201.5-3584e4?logo=gnome&logoColor=white)](https://gnome.org)
[![Wayland & X11](https://img.shields.io/badge/Session-Wayland%20%7C%20X11-2ec27e)](https://github.com/blakpat/Linux/tree/main/mirabox-control)
[![Hardware](https://img.shields.io/badge/Hardware-HSV293S%20(5548%3A6670)-6f42c1)](https://github.com/blakpat/Linux/releases)
[![Release](https://img.shields.io/github/v/release/blakpat/Linux?filter=mirabox-control-v*&label=Release&color=3584e4)](https://github.com/blakpat/Linux/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](../LICENSE)

Native desktop controller (**GTK4 + libadwaita 1.5**) for **MiraBox HSV293S / Stream Dock 293S** (`5548:6670`) on Linux. Follows the documented StreamDock layout: top toolbar, scenes, device view, function library, and key properties.

## Screenshots

<p align="center">
  <img src="assets/preview-main.png" alt="MiraBox Control — Main window with scenes, 5×3 matrix, key inspector and action library" width="100%"/>
</p>

*Main window in GTK4 + Libadwaita 1.5 with app-linked scenes, 5×3 hardware bezel, native inspector, and grouped action library.*

<p align="center">
  <img src="assets/preview-presets.png" alt="MiraBox Control — Popular presets" width="49%"/>
  <img src="assets/preview-settings.png" alt="MiraBox Control — Settings" width="49%"/>
</p>

<p align="center">
  <em>Left: 12 ready-to-use public presets with 5×3 preview. Right: native settings with instant apply.</em>
</p>

<p align="center">
  <img src="assets/preview-flow.png" alt="MiraBox Control — Action sequence editor" width="75%"/>
</p>

## Supported Systems

| Operating system / environment | Architecture | Status | Notes |
| :--- | :---: | :---: | :--- |
| **Ubuntu 24.04 LTS** (GNOME) | `x86_64` | ✅ Supported | Official `.deb` package (Wayland and X11), tested with Python 3.12 and Libadwaita 1.5. |
| **Ubuntu 24.04 derivatives** (Linux Mint 22, Pop!_OS 24.04, etc.) | `x86_64` | ⚠️ Compatible | Compatible with the `.deb` if Python 3.12 and Libadwaita ≥ 1.5 are present (not tested in CI). |
| **Other Linux distros** (Fedora, Arch, etc.) | `x86_64` | 🔧 Source only | No `.deb` package; requires GTK4, Libadwaita ≥ 1.5, Python ≥ 3.10, and `libhidapi`. |
| **Ubuntu 22.04 LTS / Debian 12** | `x86_64` | ❌ Not supported | The `.deb` package requires Python 3.12 and Libadwaita ≥ 1.5 (`Adw.PreferencesDialog` / `Adw.AlertDialog`). |
| **Linux ARM64 (`aarch64`)** | `arm64` | ❌ Not supported | The bundled `libtransport.so` binary from the official SDK is `linux-amd64` only. |
| **Windows / macOS** | — | ❌ Not supported | Native Linux application. |

### Display Session Compatibility

| Action | Wayland (GNOME) | X11 |
| :--- | :---: | :---: |
| Audio (`volume`, `mute`, `mic`) | ✅ `wpctl` / `pactl` / `amixer` | ✅ `wpctl` / `pactl` / `amixer` / `xdotool` |
| Media (`play`, `next`, `prev`) | ✅ MPRIS D-Bus (or `playerctl`) | ✅ MPRIS D-Bus (or `playerctl` / `xdotool`) |
| Interactive screenshot | ✅ XDG `Screenshot` portal | ✅ XDG portal / `gnome-screenshot` |
| Hotkeys and text (`hotkey`, `text`) | ✅ `RemoteDesktop` v2 portal (+ direct GNOME D-Bus) | ✅ `xdotool` |
| Auto-switch by active app | ⚠️ XWayland windows only (`xdotool`) | ✅ Full |

## Compatible Devices

The interface automatically adapts the hardware bezel (with or without the 3-slot side widget bar), icon resolution, and key mapping based on the detected USB model.

| Model | VID:PID | Keys | Side bar (3 LCDs) | Status |
| :--- | :---: | :---: | :---: | :---: |
| **MiraBox HSV293S / Stream Dock 293S** | `5548:6670` | 15 (5×3) | ✅ `80×80` | ✅ Tested |
| **Stream Dock 293sV3** | `6603:1014` | 15 (5×3) | ✅ `96×96` | 🧪 Experimental |
| **Stream Dock 293** | `5500:1001` | 15 (5×3) | — | 🧪 Experimental |
| **Stream Dock 293V3** | `6603:1005`, `1006`, `1010` | 15 (5×3) | — | 🧪 Experimental |
| **Stream Dock M18** | `5548:1000`, `6603:1009`, `1012` | 15 (5×3) | — | 🧪 Experimental |
| **Stream Dock Mini / XL** | various | 6 / 32 | — | 🚧 Planned |
| **M3 / N1 / N3 / N4 / N4Pro / H1Pro / K1Pro** | various | 6–20 + dials | Partial | 🚧 Planned |

> Models marked **Experimental** are already included in `99-mirabox.rules` and auto-detection based on the official `StreamDock` SDK, but still await testing on physical hardware. If you own one, feedback via issues/PRs is very welcome!

## Requirements

- **Operating system**: Ubuntu 24.04 LTS x86_64 (Python 3.12).
- **Hardware**: MiraBox HSV293S / Stream Dock 293S connected via USB (VID `5548`, PID `6670`).
- **Desktop dependencies**: `gir1.2-gtk-4.0`, `gir1.2-adw-1`, `python3-gi`, `xdotool`, `libhidapi-libusb0`, and `libusb-1.0-0` (APT installs them automatically with the `.deb`).

## Installation

### Option 1: Install from GitHub Releases (recommended)

1. Go to the **[Releases](https://github.com/blakpat/Linux/releases)** page and find the latest `MiraBox Control vX.Y.Z`.
2. Download `mirabox-control_X.Y.Z_amd64.deb` (and optionally `SHA256SUMS.txt`).
3. *(Optional)* Verify package integrity in the download folder:

```bash
sha256sum -c SHA256SUMS.txt
```

4. Install the package with APT:

```bash
sudo apt install ./mirabox-control_X.Y.Z_amd64.deb
```

5. **Unplug and reconnect** the MiraBox USB cable so Ubuntu applies the `udev` permission rule (`5548:6670`).
6. Launch **MiraBox Control** from the application menu or by running `mirabox-control`.

> **Don't see a Release for the latest version yet?** You can build the `.deb` locally using Option 2.

### Option 2: Build the `.deb` package from source

```bash
git clone https://github.com/blakpat/Linux.git
cd Linux/mirabox-control

sudo apt update
sudo apt install python3-venv python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 xdotool libhidapi-libusb0 libusb-1.0-0 dpkg-dev

python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
packaging/build-deb.sh
deactivate

sudo apt install ./build/mirabox-control_0.6.7_amd64.deb
```

The generated file is placed at `build/mirabox-control_<version>_amd64.deb` (`build/` is not tracked in Git). After installing, **unplug and reconnect** the MiraBox.

### Update or Reinstall

- **New version**: download or build the new `.deb` and run `sudo apt install ./mirabox-control_X.Y.Z_amd64.deb`. Your profile at `~/.config/mirabox-control/profile.json` is preserved.
- **Same version (reinstall)**: add `--reinstall`:

```bash
sudo apt install --reinstall ./mirabox-control_0.6.7_amd64.deb
```

- **Check installed version**:

```bash
dpkg-query -W mirabox-control
```

### Uninstall

```bash
sudo apt remove mirabox-control
```

Your settings are stored in `~/.config/mirabox-control/`. If you also want to remove them:

```bash
rm -rf ~/.config/mirabox-control
```

### Troubleshooting

- **Device not detected (`5548:6670`)**: verify it shows up in `lsusb | grep 5548:6670`, close any other app using the MiraBox, and unplug/reconnect the USB cable so `/lib/udev/rules.d/99-mirabox.rules` applies.
- **View diagnostic logs**: `~/.config/mirabox-control/app.log`.
- **Changes not visible after updating**: close any existing `mirabox-control` window/process and check the version with `dpkg-query -W mirabox-control`.

## Implemented Features

- Scenes: create, rename, duplicate, delete, import/export, and link to a desktop process for automatic switching.
- Pages: create, rename, navigate, and jump to a page from a key.
- Searchable drag-and-drop library for Toolbox, media, StreamDock navigation, and device controls.
- Keys: open app/command, open URL, hotkey, text, multi-step Operation Flow, folders, scene switch, page navigation, media controls, and brightness.
- Local icons, titles, copy/paste configuration, and key properties.
- General settings, launch on login, start minimized, LCD brightness, and static boot logo.
- 12 public presets with 5×3 preview, bundled transparent icons, and scene auto-switch: Streaming/OBS, OBS Scenes, Meetings, Ubuntu Productivity, Development (VS Code & Terminal), GNOME Desktop, Office, Design (GIMP/Inkscape/Figma), Media Editing, Music & Podcast, Gaming (Steam/Discord), and System & Homelab.
- Profile stored at `~/.config/mirabox-control/profile.json`.

Official documentation also describes the Store/MiraBox Space, external plugins, firmware updates, screen timeout, and controls for models with knobs/touchstrips. The HSV293S only exposes 15 physical keys to the protocol, and the open SDK does not implement the firmware updater or store service. Windows/macOS plugins cannot be installed as native Ubuntu plugins. This package opens MiraBox Space in the browser; community plugins can be added when a compatible Linux integration exists.

## HSV293S SDK and Protocol

This firmware reports press events without separate release events. MiraBox's SDK documents static icons for the 293S V2 family; the editor uploads fixed images to the 15 keys. The boot logo is written once using the SDK's dimensions/orientation, not as a dynamic image.
