# plastilina
Diorama de plastilina en stop-motion (claymation). Estilo visual guardado a petición de Sergi (2026-12-01) para
renderizar vídeos completos si el stickman no convence.

- `visual.yaml`: descripción, `prompt_base` con `{escena}`, negativo, notas, proveedor recomendado
  (`nanobanana_flow`: Nano Banana Lite en Flow, importado a mano; alternativos `grok` y `chatgpt`) y referencias.
- `referencias/fondo_21.png`: la imagen original que gustó (idea 21 del verdugo).
- Uso desde código: `from pipeline.estilos import prompt_escena; prompt_escena("plastilina", "an executioner in a small town square")`.
- El montaje del vídeo (`estilo.py`) está pendiente.
