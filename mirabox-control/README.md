# MiraBox Control

Controlador de escritorio nativo (**GTK4 + libadwaita**) para **MiraBox HSV293S / Stream Dock 293S** (`5548:6670`) en Ubuntu. Sigue la organización documentada de StreamDock: barra superior, escenas, vista del dispositivo, biblioteca de funciones y propiedades de la tecla.

## Requisitos

- **Sistema operativo**: Ubuntu 24.04 LTS x86_64 (Python 3.12).
- **Hardware**: MiraBox HSV293S / Stream Dock 293S conectado por USB (VID `5548`, PID `6670`).
- **Dependencias de escritorio**: `gir1.2-gtk-4.0`, `gir1.2-adw-1`, `python3-gi`, `xdotool`, `libhidapi-libusb0` y `libusb-1.0-0` (APT las instala automáticamente al usar el `.deb`).

## Instalación

### Opción 1: Instalar desde GitHub Releases (recomendado)

1. Ve a la página de **[Releases](https://github.com/blakpat/Linux/releases)** y busca la última versión `MiraBox Control vX.Y.Z`.
2. Descarga `mirabox-control_X.Y.Z_amd64.deb` (y opcionalmente `SHA256SUMS.txt`).
3. *(Opcional)* Verifica la integridad del paquete en la carpeta donde lo descargaste:

```bash
sha256sum -c SHA256SUMS.txt
```

4. Instala el paquete con APT:

```bash
sudo apt install ./mirabox-control_X.Y.Z_amd64.deb
```

5. **Desconecta y vuelve a conectar** el cable USB del MiraBox para que Ubuntu aplique la regla `udev` de permisos (`5548:6670`).
6. Abre **MiraBox Control** desde el menú de aplicaciones o ejecutando `mirabox-control`.

> **¿Aún no ves una Release para la última versión?** Puedes compilar el `.deb` localmente con la Opción 2.

### Opción 2: Compilar el paquete `.deb` desde el código fuente

```bash
git clone https://github.com/blakpat/Linux.git
cd Linux/mirabox-control

sudo apt update
sudo apt install python3-venv python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 xdotool libhidapi-libusb0 libusb-1.0-0 dpkg-dev

python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
packaging/build-deb.sh
deactivate

sudo apt install ./build/mirabox-control_0.6.1_amd64.deb
```

El archivo generado queda en `build/mirabox-control_<versión>_amd64.deb` (la carpeta `build/` no está en Git). Después de instalar, **desconecta y vuelve a conectar** el MiraBox.

### Actualizar o reinstalar

- **Nueva versión**: descarga o compila el nuevo `.deb` y ejecuta `sudo apt install ./mirabox-control_X.Y.Z_amd64.deb`. Tu perfil en `~/.config/mirabox-control/profile.json` se conserva.
- **Misma versión (reinstalación)**: añade `--reinstall`:

```bash
sudo apt install --reinstall ./mirabox-control_0.6.1_amd64.deb
```

- **Comprobar la versión instalada**:

```bash
dpkg-query -W mirabox-control
```

### Desinstalar

```bash
sudo apt remove mirabox-control
```

Tu configuración se guarda en `~/.config/mirabox-control/`. Si también quieres borrarla:

```bash
rm -rf ~/.config/mirabox-control
```

### Solución de problemas

- **No se detecta el dispositivo (`5548:6670`)**: comprueba que aparece en `lsusb | grep 5548:6670`, cierra cualquier otra app que use el MiraBox y desconecta/vuelve a conectar el USB para que aplique `/lib/udev/rules.d/99-mirabox.rules`.
- **Ver logs de diagnóstico**: `~/.config/mirabox-control/app.log`.
- **No aparecen los cambios tras actualizar**: cierra cualquier ventana/proceso previo de `mirabox-control` y verifica la versión con `dpkg-query -W mirabox-control`.

## Funciones implementadas

- Escenas: crear, renombrar, duplicar, borrar, importar/exportar y vincular a un proceso de escritorio para cambio automático.
- Páginas: crear, renombrar, navegar y saltar a una página desde una tecla.
- Biblioteca con búsqueda y asignación por arrastre, para Toolbox, multimedia, navegación StreamDock y controles del dispositivo.
- Teclas: abrir aplicación/comando, abrir URL, hotkey, texto, Operation Flow de varios pasos, carpetas, cambio de escena, navegación de páginas, controles multimedia y brillo.
- Iconos locales, títulos, copiar/pegar configuración y propiedades de tecla.
- Ajustes generales, inicio de sesión, inicio minimizado, brillo LCD y logo fijo de arranque.
- Presets populares con vista previa, acción completa e iconos/logos incluidos: Streaming/OBS, reuniones, productividad Ubuntu, edición multimedia y música/podcast.
- Perfil guardado en `~/.config/mirabox-control/profile.json`.

La documentación oficial también describe el Store/MiraBox Space, plugins externos, actualización de firmware, temporizador de pantalla y controles de modelos con perillas/táctil. El HSV293S solo presenta 15 teclas físicas al protocolo, y el SDK abierto no implementa el actualizador de firmware ni el servicio de tienda. Los plugins de Windows/macOS no se pueden instalar como plugins nativos de Ubuntu. Este paquete abre MiraBox Space en el navegador; los plugins de la comunidad se pueden añadir cuando exista una integración Linux compatible.

## SDK y protocolo del HSV293S

Este firmware informa eventos de pulsación, sin eventos independientes de soltar. El SDK de MiraBox documenta iconos estáticos para la familia 293S V2; el editor carga imágenes fijas en las 15 teclas. El logo de arranque se escribe una vez con las dimensiones/orientación del SDK, no como imagen dinámica.
