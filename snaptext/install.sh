#!/usr/bin/env bash
# ==============================================================================
# SnapText - User-space installer for Ubuntu / GNOME Wayland (no sudo required)
# ==============================================================================

set -euo pipefail

GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$PROJECT_DIR/.venv"
ICON_SRC="$PROJECT_DIR/assets/io.github.snaptext.App.svg"
DESKTOP_SRC="$PROJECT_DIR/desktop/io.github.snaptext.App.desktop"

TARGET_BIN="$HOME/.local/bin"
TARGET_ICONS="$HOME/.local/share/icons/hicolor/scalable/apps"
TARGET_APPS="$HOME/.local/share/applications"

echo -e "${BLUE}===============================================${NC}"
echo -e "${BLUE}            SnapText Installer                 ${NC}"
echo -e "${BLUE}===============================================${NC}"

# 1. Verify system Python and GTK4/Libadwaita bindings
echo -e "\n${BLUE}[1/5] Checking system requirements...${NC}"
if ! command -v python3 >/dev/null 2>&1; then
    echo -e "${RED}✗ python3 not found. Please install Python 3.11+.${NC}"
    exit 1
fi

if ! python3 -c "
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
gi.require_version('Notify', '0.7')
from gi.repository import Gtk, Adw, Notify
" >/dev/null 2>&1; then
    echo -e "${RED}✗ Missing GTK4 / Libadwaita / Libnotify GI bindings.${NC}"
    echo -e "${YELLOW}On Ubuntu/Debian install them with:${NC}"
    echo -e "  sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-notify-0.7"
    exit 1
fi
echo -e "${GREEN}✓ Python 3, GTK4, Libadwaita, and Notify bindings are ready.${NC}"

# 2. Create virtual environment inheriting system GI packages
echo -e "\n${BLUE}[2/5] Setting up Python virtual environment...${NC}"
if command -v uv >/dev/null 2>&1; then
    if [ ! -x "$VENV_DIR/bin/python" ]; then
        uv venv --python "$(command -v python3)" --system-site-packages "$VENV_DIR"
    fi
    uv pip install --python "$VENV_DIR/bin/python" rapidocr onnxruntime pillow
else
    if [ ! -x "$VENV_DIR/bin/python" ]; then
        python3 -m venv --system-site-packages "$VENV_DIR"
    fi
    "$VENV_DIR/bin/python" -m pip install --upgrade pip
    "$VENV_DIR/bin/python" -m pip install rapidocr onnxruntime pillow
fi
echo -e "${GREEN}✓ OCR dependencies installed in .venv.${NC}"

# 3. Install CLI launcher wrapper
echo -e "\n${BLUE}[3/5] Installing launcher in $TARGET_BIN/snaptext...${NC}"
mkdir -p "$TARGET_BIN" "$TARGET_ICONS" "$TARGET_APPS"

cat > "$TARGET_BIN/snaptext" <<EOF
#!/usr/bin/env bash
set -euo pipefail
PROJECT_DIR="$PROJECT_DIR"
export PYTHONPATH="\${PROJECT_DIR}/src\${PYTHONPATH:+:\$PYTHONPATH}"
exec "\${PROJECT_DIR}/.venv/bin/python" -m snaptext "\$@"
EOF
chmod +x "$TARGET_BIN/snaptext"

if [[ ":$PATH:" != *":$TARGET_BIN:"* ]]; then
    echo -e "${YELLOW}Note: Add $TARGET_BIN to your PATH to run 'snaptext' directly from the terminal.${NC}"
fi

# 4. Install SVG icon
echo -e "\n${BLUE}[4/5] Installing application icon...${NC}"
cp "$ICON_SRC" "$TARGET_ICONS/io.github.snaptext.App.svg"
gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true

# 5. Install desktop entry
echo -e "\n${BLUE}[5/5] Installing desktop launcher entry...${NC}"
sed "s|Exec=snaptext|Exec=$TARGET_BIN/snaptext|g" "$DESKTOP_SRC" > "$TARGET_APPS/io.github.snaptext.App.desktop"
update-desktop-database "$TARGET_APPS" >/dev/null 2>&1 || true

echo -e "\n${GREEN}===============================================${NC}"
echo -e "${GREEN}✓ SnapText installed successfully!${NC}"
echo -e "${GREEN}===============================================${NC}"
echo -e "Launch it from your app menu or run:"
echo -e "  ${BLUE}snaptext${NC}               Open the main window"
echo -e "  ${BLUE}snaptext --capture${NC}     Capture screen area & copy text"
echo -e "  ${BLUE}snaptext --file <img/>${NC} Extract text from an image file"
echo -e "  ${BLUE}snaptext --background${NC}  Start silently in the background"
echo -e "\nTip: Click the shortcut pill in the top bar (Ctrl+K) to set your global GNOME shortcut."
