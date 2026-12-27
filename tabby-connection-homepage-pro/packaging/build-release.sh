#!/usr/bin/env bash
# ==============================================================================
# Tabby Connection Homepage Pro - Build release artifacts (.tgz, .tar.gz, SHA256SUMS.txt)
# Usage: ./packaging/build-release.sh [VERSION]
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
OUT_DIR="$PROJECT_DIR/release-dist"
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/tabby-homepage-pro-release.XXXXXX")"
trap 'rm -rf "$WORK_DIR"' EXIT

if [[ -n "${1:-}" ]]; then
    VERSION="${1#v}"
    VERSION="${VERSION#tabby-homepage-pro-v}"
else
    VERSION="$(python3 -c "
import json, pathlib
print(json.loads((pathlib.Path('$PROJECT_DIR') / 'package.json').read_text(encoding='utf-8'))['version'])
")"
fi

if [[ ! "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z.]+)?$ ]]; then
    echo "Invalid version string: $VERSION" >&2
    exit 1
fi

echo "==> Building Tabby Connection Homepage Pro release artifacts for v${VERSION}"
rm -rf "$OUT_DIR"
mkdir -p "$OUT_DIR"

# ── 1. Build standard npm/Tabby plugin tarball (.tgz) ────────────────────────
NPM_TGZ="tabby-connection-homepage-pro-${VERSION}.tgz"
PKG_STAGE="$WORK_DIR/package"
mkdir -p "$PKG_STAGE"

cp -r "$PROJECT_DIR/dist" "$PKG_STAGE/dist"
cp "$PROJECT_DIR/package.json" "$PROJECT_DIR/README.md" "$PROJECT_DIR/LICENSE" "$PKG_STAGE/"

tar -C "$WORK_DIR" -czf "$OUT_DIR/$NPM_TGZ" "package"

# ── 2. Build portable installer archive (.tar.gz) ────────────────────────────
TAR_NAME="tabby-connection-homepage-pro-${VERSION}-installer.tar.gz"
TAR_STAGE="$WORK_DIR/tabby-connection-homepage-pro-${VERSION}"
mkdir -p "$TAR_STAGE"

cp -r "$PROJECT_DIR/dist" "$PROJECT_DIR/assets" "$TAR_STAGE/"
cp "$PROJECT_DIR/install.sh" "$PROJECT_DIR/uninstall.sh" \
   "$PROJECT_DIR/package.json" "$PROJECT_DIR/README.md" "$PROJECT_DIR/LICENSE" \
   "$TAR_STAGE/"
chmod 0755 "$TAR_STAGE/install.sh" "$TAR_STAGE/uninstall.sh"

tar -C "$WORK_DIR" -czf "$OUT_DIR/$TAR_NAME" "tabby-connection-homepage-pro-${VERSION}"

# ── 3. Generate SHA256 checksums ─────────────────────────────────────────────
(
    cd "$OUT_DIR"
    sha256sum "$NPM_TGZ" "$TAR_NAME" > SHA256SUMS.txt
)

echo "==> Release artifacts created in $OUT_DIR:"
ls -lh "$OUT_DIR"
