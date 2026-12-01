# Notas de impacto de un cambio (regla R-10)

Antes de aplicar una mejora o un cambio, sobre todo si toca algo compartido
(pipeline, panel, plantilla de canal, registro de estilos…), se rellena una
nota a partir de [IMPACTO.md](IMPACTO.md):

1. ¿Afecta a otros canales o estilos que ya funcionan?
2. ¿Hay riesgo de romper algo?
3. Si lo hay, primero una prueba aislada (rama, flag o vídeo de prueba).
   Solo después se aplica de forma general.

El comprobador está en `pipeline/reglas.py` (`impacto_cambio`). No bloquea la
producción de un vídeo: solo actúa cuando se declara que se va a aplicar un
cambio (`aplicar_cambio` / `cambio_general` / una lista de archivos tocados).

```text
python -m pipeline.reglas --impacto docs/cambios/YYYY-MM-DD_titulo.md
```
