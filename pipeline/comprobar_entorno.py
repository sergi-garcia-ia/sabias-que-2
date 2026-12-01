"""Comprobación del entorno técnico del proyecto.

Uso (desde la raíz del proyecto):
    Windows:      .venv\\Scripts\\python pipeline\\comprobar_entorno.py
    Linux/macOS:  .venv/bin/python pipeline/comprobar_entorno.py

Muestra una lista de comprobación: versión de Python, entorno virtual, paquetes,
ffmpeg, git y archivo .env (qué claves están vacías; NUNCA muestra sus valores).
Solo usa la biblioteca estándar, así funciona aunque falten paquetes.
Código de salida: 0 si lo imprescindible está bien, 1 si falta algo imprescindible.
"""
from __future__ import annotations

import importlib
from importlib import metadata
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PYTHON_MINIMO = (3, 10)
# nombre en requirements.txt -> módulo que se importa
PAQUETES = {"python-dotenv": "dotenv", "PyYAML": "yaml", "anthropic": "anthropic", "Pillow": "PIL"}
# Ajustes de .env que pueden ir vacíos a propósito (no son claves que falten)
OPCIONALES = {"CLAUDE_BACKEND", "CLAUDE_CLI_PATH", "CLAUDE_OAUTH_TOKEN_FILE", "CLAUDE_MODEL",
              "CLAUDE_EFFORT", "ANTHROPIC_API_KEY", "ANTHROPIC_MODEL", "CLAUDE_USO_MAX",
              "CLAUDE_VERIF_EFFORT", "CLAUDE_VERIF_MAX_TURNOS", "CLAUDE_VERIF_MIN_BUSQUEDAS",
              "CLAUDE_VERIF_MAX_BUSQUEDAS", "CLAUDE_FICHA_EFFORT", "MINIATURA_PROVEEDOR",
              "GEMINI_IMAGE_MODEL", "MINIATURA_FUENTE", "FICHA_FUENTES_EN_DESCRIPCION",
              "GROK_IMAGE_MODEL", "CODEX_CLI_PATH",
              "CODEX_HOME", "CODEX_MODEL", "CODEX_EFFORT", "CHATGPT_LOTE", "MINIATURA_MANUAL_DIR"}  # tienen valor por defecto o solo hacen falta con CLAUDE_BACKEND=api

try:  # que los acentos no rompan en consolas antiguas de Windows
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

errores = 0
avisos = 0


def ok(texto: str) -> None:
    print(f"  [OK]    {texto}")


def aviso(texto: str) -> None:
    global avisos
    avisos += 1
    print(f"  [AVISO] {texto}")


def error(texto: str) -> None:
    global errores
    errores += 1
    print(f"  [FALTA] {texto}")


def leer_claves(ruta: Path) -> dict[str, str]:
    """Lee CLAVE=valor de un archivo .env sin depender de paquetes externos."""
    claves: dict[str, str] = {}
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        if linea.startswith("export "):
            linea = linea[len("export "):]
        nombre, valor = linea.split("=", 1)
        valor = valor.split(" #", 1)[0].strip().strip('"').strip("'")
        claves[nombre.strip()] = valor
    return claves


def version_herramienta(comando: list[str]) -> str:
    try:
        salida = subprocess.run(comando, capture_output=True, text=True, timeout=15)
        primera = (salida.stdout or salida.stderr).strip().splitlines()
        return primera[0] if primera else ""
    except Exception:
        return ""


def main() -> int:
    print("Comprobación del entorno del proyecto\n")

    print("Python")
    v = sys.version_info
    if (v.major, v.minor) >= PYTHON_MINIMO:
        ok(f"Python {v.major}.{v.minor}.{v.micro} (mínimo {PYTHON_MINIMO[0]}.{PYTHON_MINIMO[1]})")
    else:
        error(f"Python {v.major}.{v.minor} es demasiado antiguo; hace falta 3.10 o superior: https://www.python.org/downloads/")

    if sys.prefix != sys.base_prefix:
        ok(f"Entorno virtual activo: {sys.prefix}")
    else:
        aviso("No se está usando el entorno virtual .venv. Ejecuta con .venv\\Scripts\\python (Windows) o .venv/bin/python (Linux/macOS), o vuelve a lanzar el instalador.")

    print("\nPaquetes de Python (requirements.txt)")
    for paquete, modulo in PAQUETES.items():
        try:
            importlib.import_module(modulo)
            try:
                version = metadata.version(paquete)
            except metadata.PackageNotFoundError:
                version = ""
            ok(f"{paquete} {version}".strip())
        except ImportError:
            error(f"{paquete} no está instalado. Vuelve a lanzar el instalador.")

    print("\nHerramientas del sistema")
    if shutil.which("ffmpeg"):
        ok(f"ffmpeg: {version_herramienta(['ffmpeg', '-version'])[:60]}")
    else:
        aviso("ffmpeg no encontrado (hará falta para montaje, audio y subtítulos). Windows: winget install Gyan.FFmpeg | macOS: brew install ffmpeg | Linux: sudo apt install ffmpeg")
    if shutil.which("git"):
        ok(f"git: {version_herramienta(['git', '--version'])}")
    else:
        aviso("git no encontrado (hace falta para bajar/subir el proyecto a GitHub). Windows: winget install Git.Git | macOS: xcode-select --install | Linux: sudo apt install git")

    print("\nArchivo de claves .env")
    env = RAIZ / ".env"
    plantilla = RAIZ / ".env.example"
    if not env.exists():
        aviso("No existe .env. Copia .env.example como .env y rellena tus claves (el instalador lo hace solo).")
    else:
        ok(".env existe (no se muestran valores)")
        if plantilla.exists():
            esperadas = leer_claves(plantilla)
            reales = leer_claves(env)
            esperadas = {n: v for n, v in esperadas.items() if n not in OPCIONALES}
            vacias = [n for n in esperadas if not reales.get(n)]
            rellenas = len(esperadas) - len(vacias)
            ok(f"{rellenas} de {len(esperadas)} claves rellenas")
            if vacias:
                aviso("Claves vacías (rellénalas cuando vayas a usar ese servicio): " + ", ".join(vacias))

    print("\nClaude (escribe los guiones)")
    reales = leer_claves(env) if env.exists() else {}
    backend = (reales.get("CLAUDE_BACKEND") or "cli").lower()
    if backend == "api":
        if reales.get("ANTHROPIC_API_KEY"):
            ok("Vía api: ANTHROPIC_API_KEY rellena")
        else:
            aviso("CLAUDE_BACKEND=api pero ANTHROPIC_API_KEY está vacía")
    else:
        ruta = reales.get("CLAUDE_CLI_PATH") or "claude"
        cli = shutil.which(ruta) or (str(Path.home() / ".local/bin/claude")
                                     if not reales.get("CLAUDE_CLI_PATH") and (Path.home() / ".local/bin/claude").exists() else None)
        if cli:
            ok(f"Vía cli: Claude Code encontrado ({version_herramienta([cli, '--version'])})")
        else:
            aviso("No encuentro Claude Code (vía cli, la de por defecto). Instálalo: https://docs.anthropic.com/en/docs/claude-code o pon su ruta en CLAUDE_CLI_PATH")
        token = Path(reales.get("CLAUDE_OAUTH_TOKEN_FILE") or "~/.secrets/claude_oauth_token").expanduser()
        if token.is_file():
            ok("Archivo de token de Claude Code presente (no se muestra)")
        else:
            ok("Sin archivo de token: se usará la sesión iniciada en Claude Code")

    print()
    if errores:
        print(f"Resultado: faltan {errores} cosa(s) imprescindible(s) y hay {avisos} aviso(s).")
        return 1
    print(f"Resultado: lo imprescindible está listo ({avisos} aviso(s)).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
