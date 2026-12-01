"""Carga central de claves: todas salen del archivo .env de la raíz del proyecto.

Uso:  from pipeline.config import clave
      api_key = clave("OPENSPEAKER_API_KEY")
Nunca escribas una clave directamente en el código.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
load_dotenv(RAIZ / ".env")


def clave(nombre: str, obligatoria: bool = True) -> str | None:
    valor = os.getenv(nombre)
    if obligatoria and not valor:
        raise RuntimeError(
            f"Falta {nombre} en el archivo .env de la raíz. Copia .env.example como .env y rellénala."
        )
    return valor or None
