"""Busca en estilos/registro.yaml qué carpeta ejecutar y llama a su generar().

No hay que tocar este archivo para añadir estilos nuevos.
"""
import importlib.util
from pathlib import Path

import yaml

from estilos.base import EntradaEstilo, SalidaEstilo

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_ESTILOS = RAIZ / "estilos"


def registro() -> dict:
    with open(CARPETA_ESTILOS / "registro.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def cargar_estilo(nombre: str):
    reg = registro()
    if nombre not in reg:
        raise ValueError(f"Estilo «{nombre}» no registrado. Disponibles: {', '.join(reg)}")
    archivo = CARPETA_ESTILOS / reg[nombre] / "estilo.py"
    if not archivo.exists():
        raise FileNotFoundError(f"Falta {archivo} para el estilo «{nombre}»")
    spec = importlib.util.spec_from_file_location(f"estilos.{reg[nombre]}.estilo", archivo)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    if not hasattr(modulo, "generar"):
        raise AttributeError(f"{archivo} no define generar(entrada)")
    return modulo


CAMPOS_VISUAL = ("nombre", "descripcion", "prompt_base", "proveedor_recomendado")


def estilo_visual(nombre: str) -> dict | None:
    """Estilo visual guardado (estilos/<carpeta>/visual.yaml) o None si el estilo no tiene. Las rutas de
    «referencias» se devuelven absolutas en «referencias_rutas»."""
    reg = registro()
    if nombre not in reg:
        raise ValueError(f"Estilo «{nombre}» no registrado. Disponibles: {', '.join(reg)}")
    carpeta = CARPETA_ESTILOS / reg[nombre]
    archivo = carpeta / "visual.yaml"
    if not archivo.exists():
        return None
    with open(archivo, encoding="utf-8") as f:
        datos = yaml.safe_load(f) or {}
    faltan = [c for c in CAMPOS_VISUAL if not datos.get(c)]
    if faltan:
        raise ValueError(f"{archivo}: faltan {', '.join(faltan)}")
    if "{escena}" not in datos["prompt_base"]:
        raise ValueError(f"{archivo}: prompt_base debe llevar {{escena}}")
    datos["referencias_rutas"] = [carpeta / r for r in datos.get("referencias") or []]
    return datos


def prompt_escena(nombre: str, escena: str) -> str:
    """Prompt de imagen para una escena con el estilo visual guardado (escena en inglés, sin punto final)."""
    v = estilo_visual(nombre)
    if not v:
        raise ValueError(f"El estilo «{nombre}» no tiene estilo visual guardado (visual.yaml)")
    return " ".join(v["prompt_base"].replace("{escena}", escena.strip().rstrip(".")).split())


def ejecutar_estilo(canal: dict, guion: Path, audio: Path, carpeta_salida: Path) -> SalidaEstilo:
    modulo = cargar_estilo(canal["estilo"])
    carpeta_salida.mkdir(parents=True, exist_ok=True)
    salida = modulo.generar(EntradaEstilo(guion, audio, canal, carpeta_salida))
    if not isinstance(salida, SalidaEstilo):
        raise TypeError(f"El estilo «{canal['estilo']}» debe devolver SalidaEstilo")
    return salida
