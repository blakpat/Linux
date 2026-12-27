#!/usr/bin/env bash
# ==============================================================================
# Entra ID (Himmelblau) Suite - Build release artifacts (.tar.gz, scripts, SHA256SUMS.txt)
# Usage: ./packaging/build-release.sh [VERSION]
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
DIST_DIR="$PROJECT_DIR/dist"
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/himmelblau-release.XXXXXX")"
trap 'rm -rf "$WORK_DIR"' EXIT

if [[ -n "${1:-}" ]]; then
    VERSION="${1#v}"
    VERSION="${VERSION#himmelblau-v}"
else
    VERSION="$(grep -m1 '^HIMMELBLAU_VERSION=' "$PROJECT_DIR/setup_himmelblau.sh" | sed -E 's/.*:-([^}]+).*/\1/' | tr -d '"')"
fi

if [[ ! "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z.]+)?$ ]]; then
    echo "Invalid version string: $VERSION" >&2
    exit 1
fi

echo "==> Building Entra ID (Himmelblau) release artifacts for v${VERSION}"
rm -rf "$DIST_DIR"
mkdir -p "$DIST_DIR"

TAR_NAME="entra-id-himmelblau-${VERSION}.tar.gz"
STAGE="$WORK_DIR/entra-id-himmelblau-${VERSION}"
mkdir -p "$STAGE"

cp "$PROJECT_DIR/setup_himmelblau.sh" "$PROJECT_DIR/verify_installation.sh" "$PROJECT_DIR/README.md" "$STAGE/"
cp -r "$PROJECT_DIR/docs" "$STAGE/docs"
chmod 0755 "$STAGE/setup_himmelblau.sh" "$STAGE/verify_installation.sh"

tar -C "$WORK_DIR" -czf "$DIST_DIR/$TAR_NAME" "entra-id-himmelblau-${VERSION}"

# Copy standalone scripts for direct curl/Intune/MDM downloads
cp "$PROJECT_DIR/setup_himmelblau.sh" "$DIST_DIR/setup_himmelblau.sh"
cp "$PROJECT_DIR/verify_installation.sh" "$DIST_DIR/verify_installation.sh"
chmod 0755 "$DIST_DIR/setup_himmelblau.sh" "$DIST_DIR/verify_installation.sh"

(
    cd "$DIST_DIR"
    sha256sum "$TAR_NAME" setup_himmelblau.sh verify_installation.sh > SHA256SUMS.txt
)

echo "==> Release artifacts created in $DIST_DIR:"
ls -lh "$DIST_DIR"
