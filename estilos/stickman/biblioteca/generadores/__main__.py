"""python -m estilos.stickman.biblioteca.generadores [plaza casa mapa_imperio dinastias]"""
import sys
from pathlib import Path

from . import casa, diagramas, plaza

DESTINOS = {
    "plaza": ("escenarios/plaza.svg", plaza.generar),
    "casa": ("escenarios/casa.svg", casa.generar),
    "mapa_imperio": ("diagramas/mapa_imperio.svg", diagramas.mapa_imperio),
    "dinastias": ("diagramas/dinastias.svg", diagramas.dinastias),
}

if __name__ == "__main__":
    base = Path(__file__).resolve().parent.parent
    for n in sys.argv[1:] or list(DESTINOS):
        ruta, fn = DESTINOS[n]
        (base / ruta).write_text(fn(), encoding="utf-8")
        print("OK", base / ruta)
