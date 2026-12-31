# MiraBox Control

Controlador de escritorio para MiraBox HSV293S / Stream Dock 293S (`5548:6670`) en Ubuntu. La interfaz es GTK4 + libadwaita y sigue la organización documentada de StreamDock: barra superior, escenas, vista del dispositivo, biblioteca de funciones y propiedades de la tecla.

## Instalar en Ubuntu

El paquete listo está en `build/mirabox-control_0.5.0_amd64.deb`. Instálalo con:

```bash
sudo apt install ./build/mirabox-control_0.5.0_amd64.deb
```

APT instala las dependencias de escritorio y el paquete añade la regla udev para el HSV293S. Desconecta y vuelve a conectar el MiraBox después de instalar. Abre **MiraBox Control** desde el menú de aplicaciones o con `mirabox-control`.

## Construir el paquete

En Ubuntu 24.04 x86_64 (Python 3.12), con gir1.2-gtk-4.0 y gir1.2-adw-1 instalados:

```bash
sudo apt install python3-venv gir1.2-gtk-4.0 gir1.2-adw-1 xdotool libhidapi-libusb0 libusb-1.0-0 dpkg-dev
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
packaging/build-deb.sh
```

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
