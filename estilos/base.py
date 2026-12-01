"""Interfaz común que cumplen TODOS los estilos de edición.

Cada estilo vive en estilos/<nombre>/ y tiene un archivo estilo.py con una función:

    def generar(entrada: EntradaEstilo) -> SalidaEstilo

El motor principal nunca conoce los estilos por dentro: solo llama a generar().
"""
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class EntradaEstilo:
    guion: Path            # archivo del guion (markdown o texto)
    audio: Path            # narración ya generada
    canal: dict            # configuración del canal (canales/<canal>.yaml)
    carpeta_salida: Path   # dónde debe dejar sus archivos (dentro de salida/)


@dataclass
class SalidaEstilo:
    video: Path                                        # vídeo final
    apoyo: list[Path] = field(default_factory=list)    # subtítulos, imágenes, logs...
