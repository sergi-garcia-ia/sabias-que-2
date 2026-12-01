# Estilos de edición

Cada estilo es una carpeta independiente con un `estilo.py` que define `generar(entrada) -> SalidaEstilo` (ver `base.py`).

- **Entrada:** guion, audio, configuración del canal y carpeta de salida.
- **Salida:** vídeo final y archivos de apoyo.

## Añadir un estilo nuevo (sin tocar el motor)
1. Copia `estilos/_plantilla/` como `estilos/<nombre>/`.
2. Implementa `generar()` en su `estilo.py`.
3. Añade `<nombre>: <nombre>` en `estilos/registro.yaml`.
4. En el canal que lo use, pon `estilo: <nombre>` en `canales/<canal>.yaml`.
