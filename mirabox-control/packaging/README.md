# Empaquetado `.deb` de MiraBox Control

El paquete `.deb` incluye la aplicación y sus dependencias Python (empaquetadas en `/opt/mirabox-control/vendor/`). Depende de `gir1.2-gtk-4.0`, `gir1.2-adw-1`, `python3-gi`, `python3` (3.12), `xdotool`, `libhidapi-libusb0` y `libusb-1.0-0`, que APT instala automáticamente.

## Construir e instalar en Ubuntu 24.04 x86_64

```bash
sudo apt install python3-venv python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 xdotool libhidapi-libusb0 libusb-1.0-0 dpkg-dev
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
packaging/build-deb.sh
deactivate

sudo apt install ./build/mirabox-control_0.6.6_amd64.deb
```

Al instalar:
- Se registra la regla udev `/lib/udev/rules.d/99-mirabox.rules` para `5548:6670` (desconecta y vuelve a conectar el MiraBox para aplicar permisos).
- Se añade **MiraBox Control** al menú de aplicaciones con su icono SVG en `hicolor`.
- Se instala el comando `/usr/bin/mirabox-control`.

Para la guía completa de instalación, actualización y resolución de problemas, consulta [../README.md](../README.md).
