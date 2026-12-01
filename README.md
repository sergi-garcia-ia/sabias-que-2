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

## Pruebas

```powershell
.venv\Scripts\python -m unittest discover -s tests -v
```
