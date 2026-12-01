# tilt_shift
Fotografía tilt-shift de «mundo en miniatura». Estilo visual guardado a petición de Sergi (2026-12-01) para
renderizar vídeos completos si el stickman no convence.

- `visual.yaml`: descripción, `prompt_base` con `{escena}`, negativo, notas, proveedor recomendado
  (`nanobanana_flow`: Nano Banana Lite en Flow, importado a mano; alternativos `grok` y `chatgpt`) y referencias.
- `referencias/fondo_28.png`: la imagen original que gustó (idea 28 del verdugo).
- Uso desde código: `from pipeline.estilos import prompt_escena; prompt_escena("tilt_shift", "a busy 16th-century market square")`.
- Va mejor con escenas amplias que con primeros planos. El montaje del vídeo (`estilo.py`) está pendiente.
