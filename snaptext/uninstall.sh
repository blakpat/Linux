#!/usr/bin/env bash
# ==============================================================================
# SnapText - Uninstaller
# Usage: ./uninstall.sh [--purge]
#   --purge  Also remove local history database, config, and .venv
# ==============================================================================

set -euo pipefail

GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
NC='\033[0m'

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PURGE=false
if [[ "${1:-}" == "--purge" ]]; then
    PURGE=true
fi

echo -e "${BLUE}=== Uninstalling SnapText ===${NC}"

# Remove SnapText's custom GNOME keybinding if present
if command -v python3 >/dev/null 2>&1; then
    PYTHONPATH="$PROJECT_DIR/src" python3 -c "
try:
    from snaptext import shortcuts
    if shortcuts.is_gnome_shortcut_supported() and shortcuts.get_shortcut():
        shortcuts.clear_shortcut()
        print('Removed SnapText global GNOME shortcut.')
except Exception:
    pass
" || true
fi

rm -f "$HOME/.local/bin/snaptext"
rm -f "$HOME/.local/share/applications/io.github.snaptext.App.desktop"
rm -f "$HOME/.local/share/icons/hicolor/scalable/apps/io.github.snaptext.App.svg"

if $PURGE; then
    echo -e "${YELLOW}Purging history, config, and virtual environment...${NC}"
    rm -rf "$HOME/.local/share/snaptext"
    rm -rf "$HOME/.config/snaptext"
    rm -rf "$PROJECT_DIR/.venv"
fi

update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true

echo -e "${GREEN}✓ SnapText has been uninstalled.${NC}"
if ! $PURGE; then
    echo -e "History and settings were kept in ~/.local/share/snaptext and ~/.config/snaptext (use --purge to remove)."
fi
