#!/usr/bin/env bash
# ==============================================================================
# Mouse Jiggler - Build release artifacts (.deb, portable .tar.gz, SHA256SUMS.txt)
# Usage: ./packaging/build-release.sh [VERSION]
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
DIST_DIR="$PROJECT_DIR/dist"
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/mouse-jiggler-release.XXXXXX")"
trap 'rm -rf "$WORK_DIR"' EXIT

VERSION="${1:-1.0.0}"
VERSION="${VERSION#v}"
VERSION="${VERSION#mouse-jiggler-v}"

if [[ ! "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z.]+)?$ ]]; then
    echo "Invalid version string: $VERSION" >&2
    exit 1
fi

echo "==> Building Mouse Jiggler release artifacts for v${VERSION}"
rm -rf "$DIST_DIR"
mkdir -p "$DIST_DIR"

# ── 1. Build Debian/Ubuntu package (.deb) ────────────────────────────────────
DEB_NAME="mouse-jiggler_${VERSION}_all.deb"
DEB_ROOT="$WORK_DIR/deb"

mkdir -p \
    "$DEB_ROOT/DEBIAN" \
    "$DEB_ROOT/usr/bin" \
    "$DEB_ROOT/usr/share/applications" \
    "$DEB_ROOT/usr/share/icons/hicolor/scalable/apps" \
    "$DEB_ROOT/usr/share/doc/mouse-jiggler"

cp "$PROJECT_DIR/bin/mouse-jiggler" "$DEB_ROOT/usr/bin/mouse-jiggler"
chmod 0755 "$DEB_ROOT/usr/bin/mouse-jiggler"

cp "$PROJECT_DIR/assets/mouse-jiggler-active.svg" \
   "$PROJECT_DIR/assets/mouse-jiggler-inactive.svg" \
   "$DEB_ROOT/usr/share/icons/hicolor/scalable/apps/"
chmod 0644 "$DEB_ROOT/usr/share/icons/hicolor/scalable/apps/"*.svg

sed "s|Exec=mouse-jiggler|Exec=/usr/bin/mouse-jiggler|g" \
    "$PROJECT_DIR/desktop/mouse-jiggler.desktop" \
    > "$DEB_ROOT/usr/share/applications/mouse-jiggler.desktop"
chmod 0644 "$DEB_ROOT/usr/share/applications/mouse-jiggler.desktop"

cp "$PROJECT_DIR/README.md" "$PROJECT_DIR/LICENSE" \
   "$DEB_ROOT/usr/share/doc/mouse-jiggler/"

INSTALLED_SIZE="$(du -sk "$DEB_ROOT/usr" | cut -f1)"

cat > "$DEB_ROOT/DEBIAN/control" <<EOF
Package: mouse-jiggler
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: all
Installed-Size: ${INSTALLED_SIZE}
Maintainer: Blakpat <blakpat@users.noreply.github.com>
Depends: python3, python3-gi, gir1.2-gtk-3.0, gir1.2-ayatanaappindicator3-0.1, xdotool
Recommends: gir1.2-notify-0.7
Homepage: https://github.com/blakpat/Linux/tree/main/mouse-jiggler
Description: Lightweight GNOME/AppIndicator mouse jiggler utility
 Moves the cursor by 1 pixel imperceptibly at configurable intervals to
 prevent screen lock and keep chat apps active. Includes smart idle detection,
 an optional floating pill widget, autostart toggle, and CLI controls.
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
TAR_NAME="mouse-jiggler-${VERSION}-linux.tar.gz"
TAR_STAGE="$WORK_DIR/mouse-jiggler-${VERSION}"
mkdir -p "$TAR_STAGE"

cp -r "$PROJECT_DIR/bin" "$PROJECT_DIR/assets" "$PROJECT_DIR/desktop" "$TAR_STAGE/"
cp "$PROJECT_DIR/install.sh" "$PROJECT_DIR/uninstall.sh" \
   "$PROJECT_DIR/README.md" "$PROJECT_DIR/LICENSE" \
   "$TAR_STAGE/"
chmod 0755 "$TAR_STAGE/bin/mouse-jiggler" "$TAR_STAGE/install.sh" "$TAR_STAGE/uninstall.sh"

tar -C "$WORK_DIR" -czf "$DIST_DIR/$TAR_NAME" "mouse-jiggler-${VERSION}"

# ── 3. Generate SHA256 checksums ─────────────────────────────────────────────
(
    cd "$DIST_DIR"
    sha256sum "$DEB_NAME" "$TAR_NAME" > SHA256SUMS.txt
)

echo "==> Release artifacts created in $DIST_DIR:"
ls -lh "$DIST_DIR"
