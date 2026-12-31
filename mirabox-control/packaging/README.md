El paquete `.deb` incluye la app y sus dependencias Python. Depende de `python3-tk`, `xdotool`, HIDAPI y libusb, instalados por APT.

Construirlo en Ubuntu:

```bash
packaging/build-deb.sh
sudo apt install ./build/mirabox-control_0.2.0_amd64.deb
```

Al instalar, Ubuntu registra la regla udev para `5548:6670`. Desconecta y vuelve a conectar el MiraBox para aplicar permisos. El paquete agrega `MiraBox Control` al menú de aplicaciones.
