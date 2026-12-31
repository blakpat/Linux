#!/usr/bin/env bash
# ==============================================================================
# MeetNote - User-space uninstaller
# Usage: ./uninstall.sh [--purge]
# ==============================================================================

set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PURGE=false
if [[ "${1:-}" == "--purge" ]]; then
    PURGE=true
fi

rm -f "$HOME/.local/bin/meetnote"
rm -f "$HOME/.local/share/icons/hicolor/scalable/apps/io.github.meetnote.App.svg"
rm -f "$HOME/.local/share/icons/hicolor/scalable/apps/io.github.meetnote.App-recording.svg"
rm -f "$HOME/.local/share/applications/io.github.meetnote.App.desktop"

gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true

echo "✓ MeetNote launcher, icon, and desktop entry removed."

if [[ "$PURGE" == true ]]; then
    rm -rf "$PROJECT_DIR/.venv"
    rm -rf "${XDG_CONFIG_HOME:-$HOME/.config}/meetnote"
    rm -rf "${XDG_DATA_HOME:-$HOME/.local/share}/meetnote"
    echo "✓ Recordings, database, settings, and .venv deleted."
else
    echo "Note: Recordings and settings were kept. Use './uninstall.sh --purge' to delete them."
fi

