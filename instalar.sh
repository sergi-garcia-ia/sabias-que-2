#!/usr/bin/env bash
# Instalador del proyecto para Linux y macOS. Uso, desde la raíz del proyecto:
#     bash instalar.sh
# Crea el entorno virtual .venv, instala requirements.txt, crea .env a partir de
# .env.example (sin sobrescribir nunca uno existente) y comprueba el entorno.
# Se puede ejecutar todas las veces que quieras: no rompe nada de lo ya hecho.
set -euo pipefail

cd "$(dirname "$0")"
RAIZ="$(pwd)"
VENV="$RAIZ/.venv"

paso()  { printf '\n==> %s\n' "$1"; }
aviso() { printf '  [AVISO] %s\n' "$1"; }
fallo() { printf '\n  [ERROR] %s\n' "$1" >&2; exit 1; }

# 1) Python 3.10 o superior
paso "Buscando Python 3.10 o superior"
PY=""
for candidato in python3.13 python3.12 python3.11 python3.10 python3 python; do
    if command -v "$candidato" >/dev/null 2>&1 &&
       "$candidato" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
        PY="$(command -v "$candidato")"
        break
    fi
done
[ -n "$PY" ] || fallo "No se encontró Python 3.10 o superior.
  Descárgalo de https://www.python.org/downloads/
  macOS: brew install python@3.12   |   Debian/Ubuntu: sudo apt install python3 python3-venv
  Después vuelve a ejecutar: bash instalar.sh"
echo "  Usando $("$PY" --version) en $PY"

# 2) Entorno virtual .venv (se recrea solo si está roto, p. ej. copiado de otro ordenador)
paso "Entorno virtual .venv"
if [ -x "$VENV/bin/python" ] && "$VENV/bin/python" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
    echo "  Ya existe y funciona; se reutiliza."
else
    if [ -d "$VENV" ]; then
        echo "  .venv existe pero no funciona en este ordenador; se vuelve a crear."
        rm -rf "$VENV"
    fi
    "$PY" -m venv "$VENV" || fallo "No se pudo crear el entorno virtual.
  En Debian/Ubuntu instala el módulo venv: sudo apt install python3-venv
  Después vuelve a ejecutar: bash instalar.sh"
    echo "  Creado en $VENV"
fi
VPY="$VENV/bin/python"

# 3) pip y dependencias
paso "Actualizando pip"
"$VPY" -m pip install --upgrade pip --quiet --disable-pip-version-check
paso "Instalando dependencias de requirements.txt"
"$VPY" -m pip install -r "$RAIZ/requirements.txt" --quiet --disable-pip-version-check
echo "  Dependencias instaladas."

# 4) .env (nunca se sobrescribe)
paso "Archivo de claves .env"
if [ -f "$RAIZ/.env" ]; then
    echo "  .env ya existe; no se toca."
else
    cp "$RAIZ/.env.example" "$RAIZ/.env"
    echo "  Creado .env a partir de .env.example. Rellena tus claves en él."
fi

# 5) Herramientas del sistema (solo avisa, no detiene la instalación)
paso "Herramientas del sistema"
if command -v ffmpeg >/dev/null 2>&1; then
    echo "  ffmpeg encontrado."
else
    aviso "ffmpeg no está instalado (hará falta para montaje, audio y subtítulos).
          macOS: brew install ffmpeg   |   Debian/Ubuntu: sudo apt install ffmpeg"
fi
if command -v git >/dev/null 2>&1; then
    echo "  git encontrado."
else
    aviso "git no está instalado (hace falta para bajar/subir el proyecto a GitHub).
          macOS: xcode-select --install   |   Debian/Ubuntu: sudo apt install git"
fi

# 6) Comprobación final
paso "Comprobación del entorno"
"$VPY" "$RAIZ/pipeline/comprobar_entorno.py" || fallo "La comprobación encontró algo imprescindible que falta (mira la lista de arriba)."

printf '\nListo. Para usar el entorno en esta terminal: source .venv/bin/activate\n'
printf 'Panel web local: .venv/bin/python -m panel   (http://127.0.0.1:8765)\n'
