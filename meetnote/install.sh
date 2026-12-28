#!/usr/bin/env bash
# ==============================================================================
# MeetNote - User-space installer for Ubuntu / Pop!_OS (no sudo required)
# ==============================================================================

set -euo pipefail

GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$PROJECT_DIR/.venv"
ICON_SRC="$PROJECT_DIR/assets/io.github.meetnote.App.svg"
DESKTOP_SRC="$PROJECT_DIR/desktop/io.github.meetnote.App.desktop"

TARGET_BIN="$HOME/.local/bin"
TARGET_ICONS="$HOME/.local/share/icons/hicolor/scalable/apps"
TARGET_APPS="$HOME/.local/share/applications"

UV_BIN="$(command -v uv || true)"
if [[ -z "$UV_BIN" && -x "$HOME/.local/bin/uv" ]]; then
    UV_BIN="$HOME/.local/bin/uv"
fi

echo -e "${BLUE}===============================================${NC}"
echo -e "${BLUE}            MeetNote Installer                 ${NC}"
echo -e "${BLUE}===============================================${NC}"

# 1. Verify system Python, GTK4/Libadwaita, GStreamer, and pactl
echo -e "\n${BLUE}[1/5] Checking system requirements...${NC}"
if ! command -v python3 >/dev/null 2>&1; then
    echo -e "${RED}✗ python3 not found. Please install Python 3.10+.${NC}"
    exit 1
fi

if ! python3 -c "
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
gi.require_version('Gst', '1.0')
from gi.repository import Gtk, Adw, Gst
Gst.init(None)
assert Gst.ElementFactory.find('pulsesrc'), 'missing pulsesrc'
assert Gst.ElementFactory.find('wavenc'), 'missing wavenc'
assert Gst.ElementFactory.find('level'), 'missing level'
" >/dev/null 2>&1; then
    echo -e "${RED}✗ Missing GTK4 / Libadwaita / GStreamer GI bindings.${NC}"
    echo -e "${YELLOW}On Ubuntu / Pop!_OS install them with:${NC}"
    echo -e "  sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-gstreamer-1.0 gir1.2-notify-0.7 gstreamer1.0-plugins-base gstreamer1.0-plugins-good pulseaudio-utils"
    exit 1
fi

if ! command -v pactl >/dev/null 2>&1; then
    echo -e "${YELLOW}! Warning: 'pactl' not found. Device listing may be limited (install pulseaudio-utils).${NC}"
fi
echo -e "${GREEN}✓ Python 3, GTK4, Libadwaita, and GStreamer audio plugins are ready.${NC}"

# 2. Create virtual environment inheriting system GI packages
echo -e "\n${BLUE}[2/5] Setting up Python virtual environment...${NC}"
if [[ -n "$UV_BIN" ]]; then
    if [[ ! -x "$VENV_DIR/bin/python" ]]; then
        "$UV_BIN" venv --python "$(command -v python3)" --system-site-packages "$VENV_DIR"
    fi
    "$UV_BIN" pip install --python "$VENV_DIR/bin/python" "faster-whisper>=1.0.0"
else
    if [[ ! -x "$VENV_DIR/bin/python" ]]; then
        python3 -m venv --system-site-packages "$VENV_DIR"
    fi
    "$VENV_DIR/bin/python" -m pip install --upgrade pip
    "$VENV_DIR/bin/python" -m pip install "faster-whisper>=1.0.0"
fi
echo -e "${GREEN}✓ Offline transcription engine (faster-whisper) installed in .venv.${NC}"

# 3. Install CLI launcher wrapper
echo -e "\n${BLUE}[3/5] Installing launcher in $TARGET_BIN/meetnote...${NC}"
mkdir -p "$TARGET_BIN" "$TARGET_ICONS" "$TARGET_APPS"

cat > "$TARGET_BIN/meetnote" <<EOF
#!/usr/bin/env bash
set -euo pipefail
PROJECT_DIR="$PROJECT_DIR"
export PYTHONPATH="\${PROJECT_DIR}/src\${PYTHONPATH:+:\$PYTHONPATH}"
exec "\${PROJECT_DIR}/.venv/bin/python" -m meetnote "\$@"
EOF
chmod +x "$TARGET_BIN/meetnote"

if [[ ":$PATH:" != *":$TARGET_BIN:"* ]]; then
    echo -e "${YELLOW}Note: Add $TARGET_BIN to your PATH to run 'meetnote' directly from the terminal.${NC}"
fi

# 4. Install SVG icons
echo -e "\n${BLUE}[4/5] Installing application icons...${NC}"
cp "$ICON_SRC" "$TARGET_ICONS/io.github.meetnote.App.svg"
cp "$PROJECT_DIR/assets/io.github.meetnote.App-recording.svg" "$TARGET_ICONS/io.github.meetnote.App-recording.svg"
gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true

# 5. Install desktop entry
echo -e "\n${BLUE}[5/5] Installing desktop launcher entry...${NC}"
sed "s|Exec=meetnote|Exec=$TARGET_BIN/meetnote|g" "$DESKTOP_SRC" > "$TARGET_APPS/io.github.meetnote.App.desktop"
update-desktop-database "$TARGET_APPS" >/dev/null 2>&1 || true

echo -e "\n${GREEN}===============================================${NC}"
echo -e "${GREEN}✓ MeetNote installed successfully!${NC}"
echo -e "${GREEN}===============================================${NC}"
echo -e "Launch it from your app menu or run:"
echo -e "  ${BLUE}meetnote${NC}                 Open the main window"
echo -e "  ${BLUE}meetnote --record${NC}        Start recording immediately"
echo -e "  ${BLUE}meetnote --toggle${NC}        Toggle recording on/off"
echo -e "  ${BLUE}meetnote --file <audio>${NC}  Import and transcribe an audio/video file"
echo -e "  ${BLUE}meetnote --background${NC}    Start silently in the background"

