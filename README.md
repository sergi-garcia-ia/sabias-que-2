# Vídeos ¿Sabías que…?

## Instalación

Todo se instala con **un solo comando** desde la carpeta del proyecto. Se puede repetir
cuando quieras (por ejemplo, al cambiar de ordenador o si algo se rompe): reutiliza lo
que ya funciona y **nunca sobrescribe tu `.env`**.

**Windows (PowerShell):**

```powershell
powershell -ExecutionPolicy Bypass -File instalar.ps1
```

`-ExecutionPolicy Bypass` solo permite ejecutar este script en esa llamada; no cambia la
configuración de seguridad de Windows.

**Linux / macOS:**

```bash
bash instalar.sh
```

### Qué hace el instalador

1. Comprueba que hay Python 3.10 o superior (si no, explica cómo instalarlo).
2. Crea el entorno virtual propio del proyecto en `.venv/` (no se sube a GitHub). Si está
   roto, por ejemplo copiado de otro ordenador, lo vuelve a crear.
3. Actualiza pip e instala las dependencias de `requirements.txt`.
4. Si no existe `.env`, lo crea copiando `.env.example`. Después rellenas tus claves en `.env`.
5. Comprueba si están ffmpeg y git. Si faltan, avisa de cómo instalarlos, pero no se detiene.
6. Ejecuta `pipeline/comprobar_entorno.py`, que muestra una lista de comprobación.

### Qué hay que instalar a mano (una vez por ordenador)

| Programa | Para qué | Windows | macOS | Linux (Debian/Ubuntu) |
|---|---|---|---|---|
| Python 3.10+ | Ejecuta todo el sistema | `winget install Python.Python.3.12` | `brew install python@3.12` | `sudo apt install python3 python3-venv` |
| Git | Bajar y subir el proyecto a GitHub | `winget install Git.Git` | `xcode-select --install` | `sudo apt install git` |
| ffmpeg | Montaje de vídeo, audio y subtítulos | `winget install Gyan.FFmpeg` | `brew install ffmpeg` | `sudo apt install ffmpeg` |

En Windows, después de instalar algo con `winget`, cierra y vuelve a abrir PowerShell para
que lo encuentre.

### Comprobar el entorno en cualquier momento

```bash
# Windows
.venv\Scripts\python pipeline\comprobar_entorno.py
# Linux / macOS
.venv/bin/python pipeline/comprobar_entorno.py
```

Muestra la versión de Python, si se usa `.venv`, los paquetes, ffmpeg, git y qué claves de
`.env` están vacías (nunca muestra los valores).

## Canales y vídeos

- Cada canal tiene su configuración en `canales/<id>.yaml` (ver `canales/README.md`).
  Validarlos todos: `.venv\Scripts\python -m pipeline.canales` (Windows).
- Cada vídeo tiene su propia carpeta en `salida/<canal>/<fecha>_<titulo>/` con todos los
  archivos intermedios (ver `salida/README.md`). Crear una vacía:
  `.venv\Scripts\python -m pipeline.nuevo_video --canal prueba --titulo "Mi título"`.

## Guion

El guion de cada vídeo lo escribe **siempre Claude**, por defecto con **Claude Code y tu
suscripción** (hace falta tener Claude Code instalado y con sesión iniciada; sin API de pago).
La API de Anthropic es opcional (`CLAUDE_BACKEND=api` en `.env`). Crea la carpeta del vídeo y deja el guion y su
metadata en `01_guion/` (ver `pipeline/guion/README.md`):

```powershell
.venv\Scripts\python -m pipeline.guion --canal prueba --titulo "Cómo era vivir siendo verdugo en la Edad Media" --minutos 5
```

## Verificación de datos

Después del guion, Claude comprueba con búsquedas web cada nombre, fecha, cifra y hecho. Corrige
o elimina lo que no se puede confirmar y deja `guion_verificado.md` y un informe
`verificacion.md` en `01_guion/` (ver `pipeline/verificacion/README.md`):

```powershell
.venv\Scripts\python -m pipeline.verificacion --carpeta salida\prueba\<carpeta-del-video>
```

## Locución
La voz de cada canal va en `canales/<id>.yaml` (bloque `voz`). Para convertir el guion verificado en audio con OpenSpeaker (ai33):
```
.venv\Scripts\python -m pipeline.voz --carpeta salida\<canal>\<video> --estimar     # coste, no gasta
.venv\Scripts\python -m pipeline.voz --carpeta salida\<canal>\<video> --confirmar   # genera (o reutiliza)
```
Revisa sola el audio (silencios, cortes, duración); si falla lo repite una vez y, si vuelve a fallar, para y avisa.
Si el vídeo ya tiene una locución válida con el mismo texto y la misma voz, la reutiliza (0 créditos); `--forzar` la rehace. Detalles en `pipeline/voz/README.md`.

## Ficha, miniatura y subtítulos
Para dejar listo todo lo que hace falta para subir el vídeo a mano (no sube nada a YouTube):
```
.venv\Scripts\python -m pipeline.publicacion --carpeta salida\<canal>\<video>
```
Hace la ficha (`06_ficha/titulo.txt`, `descripcion.txt` sin adornos y `etiquetas.txt` de 500 caracteres como mucho,
con Claude), la miniatura (`05_miniatura/miniatura.jpg`, 1280x720) y los subtítulos (`07_subtitulos/*.srt` y `.vtt`,
gratis, desde la locución). Cada paso tiene también su comando (`pipeline.ficha`, `pipeline.miniatura`,
`pipeline.subtitulos`); ver sus README. Además de la miniatura principal, hace siempre 10 variantes por IA
(Grok Imagine web, ChatGPT y Nano Banana en Flow por defecto), cada una con un estilo distinto, con su hoja de
contactos en `05_miniatura/variantes_<ia>/`. Las de la web se generan a mano con los prompts que deja
(`prompts_*.md`) y se importan dejando los fondos en `importar/`. Se ajusta por canal con `reglas.miniatura_variantes`
y `reglas.miniatura_proveedores`.

## Pruebas

```powershell
.venv\Scripts\python -m unittest discover -s tests -v
```

## Panel web local (cola de producción)

```powershell
.venv\Scripts\python -m panel            # abre http://127.0.0.1:8765 (solo este ordenador)
.venv\Scripts\python -m panel --puerto 8766 --no-abrir
```
Muestra los canales, crea vídeos nuevos (uno o varios a la vez, de cualquier canal) y enseña la cola con la etapa
de cada uno (guion, verificación, voz, montaje, miniatura/ficha, listo); se actualiza sola. Los vídeos lanzados
pasan por los pasos en orden, con un máximo en paralelo (PANEL_MAX_PARALELO en .env, por defecto 1, o desde el
panel). Los pasos de pago (voz) solo corren si marcas «aprobar pasos de pago»; si no, el vídeo queda en
«esperando aprobación». Si un vídeo falla queda en ERROR con el motivo y los demás siguen; al reintentar o relanzar
(también tras cerrar el panel, que lo deja «interrumpido») sigue desde el primer paso sin terminar. Ver panel/.

## Costes por vídeo y gasto

```powershell
.venv\Scripts\python -m pipeline.costes                     # desglose del último vídeo (por fase y total)
.venv\Scripts\python -m pipeline.costes --canal prueba      # el último de un canal; --video <carpeta> uno concreto
.venv\Scripts\python -m pipeline.gastos                     # «Gasto 7 días» y «Gasto 30 días» por canal y fase
```
Cada paso deja en la carpeta del vídeo `costes.md` (para leer) y `costes.json`. Lo incluido en las suscripciones
(Claude Code, ChatGPT, Flow, Grok web) sale a 0 € con el uso apuntado; lo reutilizado, a 0. La voz de ai33 va en
créditos medidos con el saldo (en € solo si pones OPENSPEAKER_EUR_POR_CREDITO); los dólares se pasan a euros con
USD_EUR. `pipeline.gastos` avisa de los gastos que no encajan con lo normal y el panel para la cola hasta revisarlos.
Panel siempre en marcha en Windows: `powershell -ExecutionPolicy Bypass -File panel\instalar_autoarranque.ps1`.

## Control de gasto

Detalle en [docs/CONTROL_GASTO.md](docs/CONTROL_GASTO.md).

- **Máximo de agentes a la vez** (`AGENTES_MAX_PARALELO`, 2): Claude Code, Codex y navegador, contados entre
  todos los procesos. Estado: `python -m pipeline.agentes`.
- **Solo lo necesario**: cada paso envía trozos con tope; el tamaño de cada prompt queda en `costes.md`.
- **Sin empezar de cero**: puntos de control dentro de cada paso; un corte de cuota deja el vídeo «Pausado por
  cuota» y el panel lo reanuda solo a la hora de reinicio.
- **Estimación antes de lanzar**: `python -m pipeline.estimar --canal prueba --minutos 10`; en el panel,
  «Lanzar ahora» o «Esperar».

## Resumen del sistema

Para retomar el proyecto en una conversación nueva, lee primero [docs/RESUMEN_SISTEMA.md](docs/RESUMEN_SISTEMA.md): estilos, reglas no negociables y decisiones de coste.
