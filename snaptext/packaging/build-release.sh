#!/usr/bin/env bash
# ==============================================================================
# SnapText - Build release artifacts (.deb, portable .tar.gz, SHA256SUMS.txt)
# Usage: ./packaging/build-release.sh [VERSION]
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
DIST_DIR="$PROJECT_DIR/dist"
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/snaptext-release.XXXXXX")"
trap 'rm -rf "$WORK_DIR"' EXIT

# Read version from argument or pyproject.toml
if [[ -n "${1:-}" ]]; then
    VERSION="${1#v}"
    VERSION="${VERSION#snaptext-v}"
else
    VERSION="$(python3 -c "
import pathlib, tomllib
data = tomllib.loads((pathlib.Path('$PROJECT_DIR') / 'pyproject.toml').read_text(encoding='utf-8'))
print(data['project']['version'])
")"
fi

if [[ ! "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z.]+)?$ ]]; then
    echo "Invalid version string: $VERSION" >&2
    exit 1
fi

echo "==> Building SnapText release artifacts for v${VERSION}"
rm -rf "$DIST_DIR"
mkdir -p "$DIST_DIR"

# ── 1. Build Debian/Ubuntu package (.deb) ────────────────────────────────────
DEB_NAME="snaptext_${VERSION}_all.deb"
DEB_ROOT="$WORK_DIR/deb"

mkdir -p \
    "$DEB_ROOT/DEBIAN" \
    "$DEB_ROOT/usr/bin" \
    "$DEB_ROOT/usr/share/snaptext" \
    "$DEB_ROOT/usr/share/applications" \
    "$DEB_ROOT/usr/share/icons/hicolor/scalable/apps"

# Copy clean Python source (exclude caches)
cp -r "$PROJECT_DIR/src" "$DEB_ROOT/usr/share/snaptext/src"
find "$DEB_ROOT/usr/share/snaptext/src" -name '__pycache__' -type d -exec rm -rf {} +
find "$DEB_ROOT/usr/share/snaptext/src" -name '*.pyc' -delete
cp "$PROJECT_DIR/pyproject.toml" "$PROJECT_DIR/README.md" "$PROJECT_DIR/LICENSE" \
    "$DEB_ROOT/usr/share/snaptext/"

# Install system launcher that bootstraps a user-space OCR venv on first run
cat > "$DEB_ROOT/usr/bin/snaptext" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/usr/share/snaptext"
VENV_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/snaptext/venv"
REQ_STAMP="$VENV_DIR/.snaptext_deps_ok"

ensure_venv() {
    if [[ -x "$VENV_DIR/bin/python" && -f "$REQ_STAMP" ]]; then
        return 0
    fi

    mkdir -p "$(dirname "$VENV_DIR")"

    install_deps() {
        if command -v uv >/dev/null 2>&1; then
            [[ -x "$VENV_DIR/bin/python" ]] || uv venv --python /usr/bin/python3 --system-site-packages "$VENV_DIR"
            uv pip install --python "$VENV_DIR/bin/python" rapidocr onnxruntime pillow
        else
            [[ -x "$VENV_DIR/bin/python" ]] || /usr/bin/python3 -m venv --system-site-packages "$VENV_DIR"
            "$VENV_DIR/bin/python" -m pip install --upgrade pip
            "$VENV_DIR/bin/python" -m pip install rapidocr onnxruntime pillow
        fi
        date -u +"%Y-%m-%dT%H:%M:%SZ" > "$REQ_STAMP"
    }

    if [[ -t 1 ]]; then
        echo "SnapText: Preparing local OCR environment (first run only)..."
        install_deps
    elif command -v zenity >/dev/null 2>&1; then
        (
            echo "# Preparando entorno OCR local (solo la primera vez)..."
            install_deps
        ) 2>&1 | zenity --progress \
            --title="SnapText" \
            --text="Preparando entorno OCR local (RapidOCR + ONNX Runtime)…" \
            --pulsate --auto-close --no-cancel || {
                zenity --error --title="SnapText" \
                    --text="No se pudieron instalar las dependencias OCR. Ejecuta 'snaptext' en una terminal para ver el error."
                exit 1
            }
        # Confirm completion because pipe masks subshell status without pipefail nuance
        if [[ ! -f "$REQ_STAMP" ]]; then
            zenity --error --title="SnapText" \
                --text="No se pudo completar la instalación de dependencias OCR. Ejecuta 'snaptext' en una terminal."
            exit 1
        fi
    else
        install_deps
    fi
}

ensure_venv
export PYTHONPATH="${APP_DIR}/src${PYTHONPATH:+:$PYTHONPATH}"
exec "$VENV_DIR/bin/python" -m snaptext "$@"
EOF
chmod 0755 "$DEB_ROOT/usr/bin/snaptext"

# Install icon and desktop entry pointing to /usr/bin/snaptext
cp "$PROJECT_DIR/assets/io.github.snaptext.App.svg" \
    "$DEB_ROOT/usr/share/icons/hicolor/scalable/apps/io.github.snaptext.App.svg"
sed "s|Exec=snaptext|Exec=/usr/bin/snaptext|g" \
    "$PROJECT_DIR/desktop/io.github.snaptext.App.desktop" \
    > "$DEB_ROOT/usr/share/applications/io.github.snaptext.App.desktop"
chmod 0644 "$DEB_ROOT/usr/share/applications/io.github.snaptext.App.desktop"
chmod 0644 "$DEB_ROOT/usr/share/icons/hicolor/scalable/apps/io.github.snaptext.App.svg"

INSTALLED_SIZE="$(du -sk "$DEB_ROOT/usr" | cut -f1)"

cat > "$DEB_ROOT/DEBIAN/control" <<EOF
Package: snaptext
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: all
Installed-Size: ${INSTALLED_SIZE}
Maintainer: Blakpat <blakpat@users.noreply.github.com>
Depends: python3 (>= 3.11), python3-gi, python3-venv, gir1.2-gtk-4.0, gir1.2-adw-1, gir1.2-notify-0.7, zenity
Recommends: wl-clipboard
Homepage: https://github.com/blakpat/Linux/tree/main/snaptext
Description: Screen-capture OCR desktop app for Linux (GTK4/Libadwaita)
 SnapText captures screen areas natively on Ubuntu / GNOME Wayland via
 org.freedesktop.portal.Screenshot, extracts text offline with RapidOCR
 (Spanish, English & European), copies it automatically to the clipboard
 with desktop notifications, and keeps an editable searchable history.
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
TAR_NAME="snaptext-${VERSION}-linux.tar.gz"
TAR_STAGE="$WORK_DIR/snaptext-${VERSION}"
mkdir -p "$TAR_STAGE"

cp -r "$PROJECT_DIR/src" "$PROJECT_DIR/assets" "$PROJECT_DIR/desktop" "$TAR_STAGE/"
find "$TAR_STAGE" -name '__pycache__' -type d -exec rm -rf {} +
find "$TAR_STAGE" -name '*.pyc' -delete
cp "$PROJECT_DIR/install.sh" "$PROJECT_DIR/uninstall.sh" \
    "$PROJECT_DIR/pyproject.toml" "$PROJECT_DIR/README.md" "$PROJECT_DIR/LICENSE" \
    "$TAR_STAGE/"
chmod 0755 "$TAR_STAGE/install.sh" "$TAR_STAGE/uninstall.sh"

tar -C "$WORK_DIR" -czf "$DIST_DIR/$TAR_NAME" "snaptext-${VERSION}"

# ── 3. Generate SHA256 checksums ─────────────────────────────────────────────
(
    cd "$DIST_DIR"
    sha256sum "$DEB_NAME" "$TAR_NAME" > SHA256SUMS.txt
)

echo "==> Release artifacts created in $DIST_DIR:"
ls -lh "$DIST_DIR"
