#!/usr/bin/env bash
# ==============================================================================
# MeetNote - Build release artifacts (.deb, portable .tar.gz, SHA256SUMS.txt)
# Usage: ./packaging/build-release.sh [VERSION]
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
DIST_DIR="$PROJECT_DIR/dist"
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/meetnote-release.XXXXXX")"
trap 'rm -rf "$WORK_DIR"' EXIT

if [[ -n "${1:-}" ]]; then
    VERSION="${1#v}"
    VERSION="${VERSION#meetnote-v}"
else
    VERSION="$(python3 -c "
import pathlib, re
text = (pathlib.Path('$PROJECT_DIR') / 'pyproject.toml').read_text(encoding='utf-8')
m = re.search(r'^version\s*=\s*\"([^\"]+)\"', text, re.M)
assert m, 'version not found'
print(m.group(1))
")"
fi

if [[ ! "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z.]+)?$ ]]; then
    echo "Invalid version string: $VERSION" >&2
    exit 1
fi

echo "==> Building MeetNote release artifacts for v${VERSION}"
rm -rf "$DIST_DIR"
mkdir -p "$DIST_DIR"

# ── 1. Build Debian/Ubuntu package (.deb) ────────────────────────────────────
DEB_NAME="meetnote_${VERSION}_all.deb"
DEB_ROOT="$WORK_DIR/deb"

mkdir -p \
    "$DEB_ROOT/DEBIAN" \
    "$DEB_ROOT/usr/bin" \
    "$DEB_ROOT/usr/share/meetnote" \
    "$DEB_ROOT/usr/share/applications" \
    "$DEB_ROOT/usr/share/icons/hicolor/scalable/apps"

cp -r "$PROJECT_DIR/src" "$DEB_ROOT/usr/share/meetnote/src"
find "$DEB_ROOT/usr/share/meetnote/src" -name '__pycache__' -type d -exec rm -rf {} +
find "$DEB_ROOT/usr/share/meetnote/src" -name '*.pyc' -delete
cp "$PROJECT_DIR/pyproject.toml" "$PROJECT_DIR/README.md" "$PROJECT_DIR/LICENSE" \
    "$DEB_ROOT/usr/share/meetnote/"

cat > "$DEB_ROOT/usr/bin/meetnote" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/usr/share/meetnote"
VENV_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/meetnote/venv"
REQ_STAMP="$VENV_DIR/.meetnote_deps_ok"

ensure_venv() {
    if [[ -x "$VENV_DIR/bin/python" && -f "$REQ_STAMP" ]]; then
        return 0
    fi

    mkdir -p "$(dirname "$VENV_DIR")"
    UV_BIN="$(command -v uv || true)"
    [[ -z "$UV_BIN" && -x "$HOME/.local/bin/uv" ]] && UV_BIN="$HOME/.local/bin/uv"

    install_deps() {
        if [[ -n "$UV_BIN" ]]; then
            [[ -x "$VENV_DIR/bin/python" ]] || "$UV_BIN" venv --python /usr/bin/python3 --system-site-packages "$VENV_DIR"
            "$UV_BIN" pip install --python "$VENV_DIR/bin/python" "faster-whisper>=1.0.0"
        else
            [[ -x "$VENV_DIR/bin/python" ]] || /usr/bin/python3 -m venv --system-site-packages "$VENV_DIR"
            "$VENV_DIR/bin/python" -m pip install --upgrade pip
            "$VENV_DIR/bin/python" -m pip install "faster-whisper>=1.0.0"
        fi
        date -u +"%Y-%m-%dT%H:%M:%SZ" > "$REQ_STAMP"
    }

    if [[ -t 1 ]]; then
        echo "MeetNote: Preparando entorno local de transcripción (solo la primera vez)..."
        install_deps
    elif command -v zenity >/dev/null 2>&1; then
        (
            echo "# Preparando entorno offline Whisper (solo la primera vez)..."
            install_deps
        ) 2>&1 | zenity --progress \
            --title="MeetNote" \
            --text="Preparando motor de transcripción offline (faster-whisper)…" \
            --pulsate --auto-close --no-cancel || {
                zenity --error --title="MeetNote" \
                    --text="No se pudieron instalar las dependencias. Ejecuta 'meetnote' en una terminal."
                exit 1
            }
        if [[ ! -f "$REQ_STAMP" ]]; then
            zenity --error --title="MeetNote" \
                --text="No se completó la instalación de dependencias. Ejecuta 'meetnote' en una terminal."
            exit 1
        fi
    else
        install_deps
    fi
}

ensure_venv
export PYTHONPATH="${APP_DIR}/src${PYTHONPATH:+:$PYTHONPATH}"
exec "$VENV_DIR/bin/python" -m meetnote "$@"
EOF
chmod 0755 "$DEB_ROOT/usr/bin/meetnote"

cp "$PROJECT_DIR/assets/io.github.meetnote.App.svg" \
    "$DEB_ROOT/usr/share/icons/hicolor/scalable/apps/io.github.meetnote.App.svg"
cp "$PROJECT_DIR/assets/io.github.meetnote.App-recording.svg" \
    "$DEB_ROOT/usr/share/icons/hicolor/scalable/apps/io.github.meetnote.App-recording.svg"
sed "s|Exec=meetnote|Exec=/usr/bin/meetnote|g" \
    "$PROJECT_DIR/desktop/io.github.meetnote.App.desktop" \
    > "$DEB_ROOT/usr/share/applications/io.github.meetnote.App.desktop"
chmod 0644 "$DEB_ROOT/usr/share/applications/io.github.meetnote.App.desktop"
chmod 0644 "$DEB_ROOT/usr/share/icons/hicolor/scalable/apps/io.github.meetnote.App.svg"
chmod 0644 "$DEB_ROOT/usr/share/icons/hicolor/scalable/apps/io.github.meetnote.App-recording.svg"

INSTALLED_SIZE="$(du -sk "$DEB_ROOT/usr" | cut -f1)"

cat > "$DEB_ROOT/DEBIAN/control" <<EOF
Package: meetnote
Version: ${VERSION}
Section: sound
Priority: optional
Architecture: all
Installed-Size: ${INSTALLED_SIZE}
Maintainer: Blakpat <blakpat@users.noreply.github.com>
Depends: python3 (>= 3.10), python3-gi, python3-venv, gir1.2-gtk-4.0, gir1.2-adw-1, gir1.2-gstreamer-1.0, gir1.2-notify-0.7, gstreamer1.0-plugins-base, gstreamer1.0-plugins-good, pulseaudio-utils, zenity
Recommends: pipewire-pulse | pulseaudio, gstreamer1.0-pipewire
Homepage: https://github.com/blakpat/Linux/tree/main/meetnote
Description: Meeting recorder and offline Whisper transcriber (GTK4/Libadwaita)
 MeetNote records microphone and system audio simultaneously via PipeWire /
 PulseAudio (GStreamer) with dual-track speaker attribution (You vs. Meeting)
 and transcribes offline using faster-whisper.
EOF

cat > "$DEB_ROOT/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || true
fi
exit 0
EOF
chmod 0755 "$DEB_ROOT/DEBIAN/postinst"

cat > "$DEB_ROOT/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || true
fi
exit 0
EOF
chmod 0755 "$DEB_ROOT/DEBIAN/postrm"

dpkg-deb --build --root-owner-group "$DEB_ROOT" "$DIST_DIR/$DEB_NAME"

# ── 2. Build portable tarball (.tar.gz) ──────────────────────────────────────
TAR_NAME="meetnote-${VERSION}-linux.tar.gz"
TAR_STAGE="$WORK_DIR/meetnote-${VERSION}"
mkdir -p "$TAR_STAGE"

cp -r "$PROJECT_DIR/src" "$PROJECT_DIR/assets" "$PROJECT_DIR/desktop" "$TAR_STAGE/"
find "$TAR_STAGE" -name '__pycache__' -type d -exec rm -rf {} +
find "$TAR_STAGE" -name '*.pyc' -delete
cp "$PROJECT_DIR/install.sh" "$PROJECT_DIR/uninstall.sh" \
    "$PROJECT_DIR/pyproject.toml" "$PROJECT_DIR/README.md" "$PROJECT_DIR/LICENSE" \
    "$TAR_STAGE/"
chmod 0755 "$TAR_STAGE/install.sh" "$TAR_STAGE/uninstall.sh"

tar -C "$WORK_DIR" -czf "$DIST_DIR/$TAR_NAME" "meetnote-${VERSION}"

# ── 3. Generate SHA256 checksums ─────────────────────────────────────────────
(
    cd "$DIST_DIR"
    sha256sum "$DEB_NAME" "$TAR_NAME" > SHA256SUMS.txt
)

echo "==> Release artifacts created in $DIST_DIR:"
ls -lh "$DIST_DIR"

