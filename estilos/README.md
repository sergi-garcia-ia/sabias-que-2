# Estilos de edición

Cada estilo es una carpeta independiente con un `estilo.py` que define `generar(entrada) -> SalidaEstilo` (ver `base.py`).

- **Entrada:** guion, audio, configuración del canal y carpeta de salida.
- **Salida:** vídeo final y archivos de apoyo.

## Estilos visuales guardados (`visual.yaml`)
Un estilo puede llevar además `visual.yaml` con su aspecto: `descripcion`, `prompt_base` con `{escena}`,
`negativo`, `notas`, `proveedor_recomendado`, `proveedores_alternativos` y `referencias/` (imágenes de ejemplo).
Se lee con `pipeline.estilos.estilo_visual(nombre)` y se aplica a una escena con
`pipeline.estilos.prompt_escena(nombre, "escena en inglés")`; la ficha lo usa para el prompt de la miniatura.

| estilo | aspecto | referencia |
|---|---|---|
| `plastilina` | diorama de plastilina en stop-motion | `plastilina/referencias/fondo_21.png` |
| `tilt_shift` | foto tilt-shift, el mundo como una maqueta | `tilt_shift/referencias/fondo_28.png` |

Los dos salieron de la lluvia de ideas de miniaturas del verdugo (Nano Banana Lite en Flow) y se guardaron para
renderizar vídeos completos si el stickman no convence. Su montaje de vídeo (`estilo.py`) está pendiente.

## Añadir un estilo nuevo (sin tocar el motor)
1. Copia `estilos/_plantilla/` como `estilos/<nombre>/`.
2. Implementa `generar()` en su `estilo.py`.
3. Añade `<nombre>: <nombre>` en `estilos/registro.yaml`.
4. En el canal que lo use, pon `estilo: <nombre>` en `canales/<canal>.yaml`.
