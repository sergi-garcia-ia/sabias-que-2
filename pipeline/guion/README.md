# guion

Genera el guion de cada vídeo a partir del **nicho del canal** y el **título o idea** del vídeo.
El guion lo escribe **siempre Claude**. Por defecto a través de **Claude Code con la suscripción
de Sergi** (sin API de pago); la API de Anthropic queda como alternativa opcional.
De momento solo genera: la verificación de datos será el paso `verificacion`.

## Cómo se habla con Claude (`CLAUDE_BACKEND` en `.env`)

- **`cli` (por defecto)**: lanza `claude -p --output-format stream-json --verbose --json-schema … --tools ""
  --no-session-persistence --effort low` con el prompt por la entrada estándar. Claude devuelve
  un JSON con un esquema fijo (guion, título, pistola de Chéjov, afirmaciones), así que no hay que
  adivinar el formato. Credencial: el token del archivo `CLAUDE_OAUTH_TOKEN_FILE` (por defecto
  `~/.secrets/claude_oauth_token`, se crea con `claude setup-token`); si no existe, se usa la sesión
  iniciada en Claude Code. El token nunca se muestra ni se guarda en el proyecto, y si hubiera
  `ANTHROPIC_API_KEY` en `.env` no se le pasa a Claude Code (para que no cobre por API).
  Ajustes: `CLAUDE_CLI_PATH`, `CLAUDE_MODEL` (vacío = el de la cuenta), `CLAUDE_EFFORT`
  (`low` por defecto para gastar poca ventana; `medium` puede dar más calidad).
- **`api`**: API de pago de Anthropic con `ANTHROPIC_API_KEY` y `ANTHROPIC_MODEL`.

**Límite de uso**: la suscripción tiene una ventana de uso compartida con todos los bots y con
Sergi (regla: no pasar del 60 %). Si Claude Code responde con límite de uso, el comando **para**
(código 2) sin reintentar, deja la carpeta y `prompt.md`, y se reanuda más tarde con
`--carpeta salida/<canal>/<carpeta>`.

## Uso

```bash
# Windows
.venv\Scripts\python -m pipeline.guion --canal prueba --titulo "Cómo era vivir siendo verdugo en la Edad Media" --minutos 5
# Linux / macOS
.venv/bin/python -m pipeline.guion --canal prueba --titulo "Cómo era vivir siendo verdugo en la Edad Media" --minutos 5
```

Opciones: `--minutos N` (si no, sale de `reglas.duracion_objetivo` del canal; «8-10 min» = 9),
`--carpeta salida/<canal>/<carpeta>` para escribir en un vídeo ya creado (si no, crea uno nuevo),
`--backend cli|api` y `--modelo` para forzar la vía o el modelo.

Desde Python: `from pipeline.guion import generar_guion`.

## Qué deja en `01_guion/`

| Archivo | Contenido |
|---|---|
| `guion.md` | El texto que leerá la voz, tal cual. |
| `guion_meta.json` | Vía (cli/api), modelo, esfuerzo, duración, coste orientativo (`total_cost_usd`, no se cobra con la suscripción), versión del prompt, palabras, minutos estimados, pistola de Chéjov (objeto, planteamiento, cumplimiento), lista de afirmaciones para verificar después y avisos de estilo. |
| `prompt.md` | El prompt exacto enviado a Claude (sistema + usuario). |
| `respuesta_cruda.txt` | La respuesta de Claude sin tocar (el JSON de Claude Code). |

Y marca el paso `guion` en `estado.json`. Si se regenera en la misma carpeta, los archivos
anteriores se guardan como `*.anterior-<fecha>`; nunca se pisan.

## Reglas de estilo (siempre)

Están en `prompt_sistema.md`; el formato de respuesta va aparte en `formato_cli.md` o
`formato_api.md` según la vía (versionado: si lo cambias, sube el número de `version` de la
primera línea; queda anotado en cada `guion_meta.json`).

1. **Narración, nunca tutorial**: nada de «yo haría», «te voy a enseñar», saludos ni peticiones de like.
2. **Todo real y verificable**: nada de fuentes, estudios, cifras o citas inventadas; si un dato es dudoso, se omite.
3. **Pistola de Chéjov**: un objeto o dato concreto al principio, prometido narrativamente, que se cumple más adelante.
4. **Duración**: minutos × palabras por minuto (150 por defecto; cada canal puede fijar `reglas.extra.palabras_por_minuto`).
5. **Reglas del canal**: tono, palabras prohibidas y frase de cierre de `canales/<id>.yaml`.

## Comprobación automática (solo avisos)

Después de generar, `comprobacion.py` revisa sin bloquear: frases de instructor o tutorial,
palabras prohibidas, desviación de longitud de más del 15 %, si falta la frase de cierre y si la
pistola de Chéjov se plantea en el primer 30 % y se cumple después. Los avisos salen por pantalla
y en `guion_meta.json`. No comprueba si los datos son ciertos: eso es el paso de verificación.

## Pruebas

`python -m unittest tests.test_guion -v` (usa un Claude simulado: no gasta suscripción ni API, ni necesita claves).
