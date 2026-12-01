# Salida

Aquí se guarda todo lo que genera el sistema. **No se sube a GitHub** (solo este README y
`.gitkeep`), porque son archivos pesados que se pueden regenerar.

## Una carpeta por vídeo

```
salida/<canal>/<AAAA-MM-DD>_<titulo-corto>/
    01_guion/        guion.md, guion_meta.json, prompt.md, respuesta_cruda.txt y la verificación:
                     guion_verificado.md, verificacion.md/.json, prompt_verificacion.md
    02_audio/        locución
    03_montaje/      archivos de montaje (imágenes, clips, proyecto del estilo)
    04_video/        vídeo final
    05_miniatura/    miniatura
    06_ficha/        descripción y etiquetas
    07_subtitulos/   subtítulos (.srt)
    estado.json      qué pasos están hechos y cuándo, y copia de la config del canal usada
```

Así se puede revisar cualquier paso después sin regenerar nada. Si se crea otro vídeo con
el mismo título el mismo día, no se pisa: se añade `-2`, `-3`…

## Crear la carpeta de un vídeo nuevo (vacía, sin generar contenido)

```bash
# Windows
.venv\Scripts\python -m pipeline.nuevo_video --canal prueba --titulo "Cómo era vivir siendo verdugo"
# Linux / macOS
.venv/bin/python -m pipeline.nuevo_video --canal prueba --titulo "Cómo era vivir siendo verdugo"
```

## estado.json

- `canal`, `titulo`, `carpeta`, `creado` (fecha y hora de creación).
- `config_canal`: copia de `canales/<canal>.yaml` en el momento de crear el vídeo, para saber
  con qué voz, estilo y reglas se hizo aunque el canal cambie después.
- `pasos`: `guion`, `verificacion`, `audio`, `montaje`, `video`, `miniatura`, `ficha`,
  `subtitulos`, cada uno con `{"hecho": false, "fecha": null}`. Cada paso del pipeline lo marca
  al terminar con `pipeline.video.marcar_paso(carpeta, "<paso>")`.

`salida/.uso_claude.json` guarda la última lectura de la ventana de uso de Claude (la usan el
guion y la verificación para no pasar de `CLAUDE_USO_MAX`).
