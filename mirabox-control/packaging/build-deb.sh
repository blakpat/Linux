#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
PYVER=$($ROOT/.venv/bin/python -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
SITE="$ROOT/.venv/lib/python$PYVER/site-packages"
BUILD="$ROOT/build/deb"
APP="$BUILD/opt/mirabox-control"

if [ ! -d "$SITE/StreamDock" ] || [ ! -d "$SITE/PIL" ]; then
    echo "Faltan dependencias. Activa/crea .venv e instala requirements.txt primero." >&2
    exit 1
fi
if ! command -v dpkg-deb >/dev/null 2>&1; then
    echo "Instala dpkg-deb (paquete dpkg) para construir el instalador." >&2
    exit 1
fi

# The upstream Python wheel omits its platform transport binary. Bundle the
# official Linux x86_64 transport library where LibUSBHIDAPI.py expects it.
mkdir -p "$SITE/StreamDock/Transport/TransportDLL"
install -m 755 "$ROOT/assets/transport/linux-amd64/libtransport.so" "$SITE/StreamDock/Transport/TransportDLL/libtransport.so"

rm -rf "$BUILD"
mkdir -p "$APP/vendor" "$BUILD/usr/bin" "$BUILD/usr/share/applications" "$BUILD/lib/udev/rules.d" "$BUILD/DEBIAN"
cp "$ROOT/app.py" "$APP/app.py"
cp "$ROOT/ui.py" "$APP/ui.py"
cp "$ROOT/core.py" "$APP/core.py"
cp "$ROOT/i18n.py" "$APP/i18n.py"
cp "$ROOT/tray.py" "$APP/tray.py"
cp "$ROOT/widgets.py" "$APP/widgets.py"
VERSION=$("$ROOT/.venv/bin/python" -c "import pathlib, tomllib; print(tomllib.loads(pathlib.Path('$ROOT/pyproject.toml').read_text(encoding='utf-8'))['project']['version'])")
printf '%s\n' "$VERSION" > "$APP/VERSION"
cp -a "$SITE/PIL" "$SITE/pillow.libs" "$SITE/pillow-"*.dist-info "$SITE/pyudev" "$SITE/pyudev-"*.dist-info "$SITE/StreamDock" "$SITE/streamdock-"*.dist-info "$APP/vendor/"
cp -a "$ROOT/assets" "$APP/assets"
cp "$ROOT/99-mirabox.rules" "$BUILD/lib/udev/rules.d/99-mirabox.rules"
install -m 755 "$ROOT/packaging/mirabox-control" "$BUILD/usr/bin/mirabox-control"
install -m 644 "$ROOT/packaging/mirabox-control.desktop" "$BUILD/usr/share/applications/mirabox-control.desktop"
mkdir -p "$BUILD/usr/share/icons/hicolor/scalable/apps"
install -m 644 "$ROOT/assets/mirabox-control.svg" "$BUILD/usr/share/icons/hicolor/scalable/apps/mirabox-control.svg"

cat > "$BUILD/DEBIAN/control" <<CONTROL
Package: mirabox-control
Version: $VERSION
Section: utils
Priority: optional
Architecture: amd64
Maintainer: MiraBox Control contributors
Depends: gir1.2-gtk-4.0, gir1.2-adw-1, python3-gi, python3 (>= 3.12), python3 (<< 3.13), xdotool, libhidapi-libusb0, libusb-1.0-0
Recommends: playerctl
Description: Controlador de escritorio para MiraBox HSV293S
 Configura escenas, páginas, iconos y acciones para MiraBox Stream Dock 293S.
CONTROL

cat > "$BUILD/DEBIAN/postinst" <<'POSTINST'
#!/bin/sh
set -e
if command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules || true
    udevadm trigger --subsystem-match=hidraw || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || true
fi
exit 0
POSTINST
chmod 755 "$BUILD/DEBIAN/postinst"

dpkg-deb --root-owner-group --build "$BUILD" "$ROOT/build/mirabox-control_${VERSION}_amd64.deb"
echo "Paquete creado: $ROOT/build/mirabox-control_${VERSION}_amd64.deb"
