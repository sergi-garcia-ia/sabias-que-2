# verificacion

Segundo paso, después del guion: comprueba con búsquedas web que los nombres, fechas, cifras y
hechos del guion son reales, y deja un guion corregido. Lo hace **Claude** a través de Claude Code
con la suscripción (igual que el guion), pero esta vez con las herramientas `WebSearch` y
`WebFetch` activadas.

## Uso

```bash
# Windows
.venv\Scripts\python -m pipeline.verificacion --carpeta salida\prueba\2026-12-01_como-era-vivir-siendo-verdugo-en-la-edad-media
# Linux / macOS
.venv/bin/python -m pipeline.verificacion --carpeta salida/prueba/2026-12-01_como-era-vivir-siendo-verdugo-en-la-edad-media
```

Opciones: `--esfuerzo low|medium|high`, `--modelo`, `--sin-enlaces` (no probar los enlaces).
Desde Python: `from pipeline.verificacion import verificar_guion`.

## Qué hace

1. Extrae del guion todas las afirmaciones comprobables, usando como pista la lista de
   `guion_meta.json`, pero leyendo el texto de nuevo.
2. Las agrupa por tema y hace una o dos búsquedas amplias por grupo, no una por frase (entre
   `CLAUDE_VERIF_MIN_BUSQUEDAS`=4 y `CLAUDE_VERIF_MAX_BUSQUEDAS`=12 en total).
3. Marca cada una como **verificada**, **corregida** (con la versión verificada) o **eliminada**
   (y reescribe la frase para que siga sonando natural).
4. Devuelve el guion corregido con las mínimas modificaciones, manteniendo la narración, el tono,
   la frase de cierre y la pistola de Chéjov. Si el título tiene un dato inexacto, lo avisa y
   propone otro.

Las reglas están en `prompt_verificacion.md`, que lleva su número de versión.

## Comprobaciones automáticas (solo avisos)

- Cada fuente tiene que ser una URL **que de verdad apareció en las búsquedas o se abrió**: el
  programa lee lo que Claude vio y avisa de cualquier fuente que no salga ahí (así se detectan
  las inventadas).
- Las afirmaciones verificadas tienen que tener fuente, y las corregidas o eliminadas, un motivo.
- Prueba rápida de hasta 8 enlaces (HEAD/GET). Un 403 suele ser solo que la web bloquea programas.
- Avisa si se hicieron muy pocas búsquedas para el número de temas, porque entonces la
  verificación puede ser superficial.
- Vuelve a pasar la comprobación de estilo del guion sobre `guion_verificado.md`: instructor,
  palabras prohibidas, longitud, frase de cierre y pistola de Chéjov.

## Qué deja en `01_guion/`

| Archivo | Contenido |
|---|---|
| `guion_verificado.md` | El guion corregido. `guion.md` **nunca se modifica**. |
| `verificacion.md` | Resumen legible: recuento, resumen, nota del título, tabla de afirmaciones, avisos y búsquedas hechas. |
| `verificacion.json` | Todo lo anterior en datos, más modelo, turnos, duración, coste orientativo y uso de la ventana. |
| `prompt_verificacion.md` | El prompt exacto enviado. |
| `respuesta_verificacion_cruda.jsonl` | La salida de Claude Code tal cual, con las búsquedas y sus resultados. |

Marca el paso `verificacion` en `estado.json`. Si se repite, los archivos anteriores se guardan
como `*.anterior-<fecha>`.

## Límites de uso

Usa la misma ventana compartida que el guion. Antes de cada llamada se mira la última lectura
de la ventana (`salida/.uso_claude.json`): si iba por encima de `CLAUDE_USO_MAX` (60 % por
defecto) y aún no se ha reiniciado, no se llama a Claude. Si Claude Code responde con un límite
de uso, el programa para sin reintentar y se vuelve a lanzar más tarde. Hay un máximo de turnos,
`CLAUDE_VERIF_MAX_TURNOS` (30 por defecto), para que una verificación no se alargue sin control.
