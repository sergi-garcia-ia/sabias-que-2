"""SVG → imagen (Pillow) con resvg (rueda de pip, funciona igual en Windows, Linux y macOS).

También elige la expresión de un personaje (deja visible solo `<g id="cara_<emocion>">`).

Uso suelto para revisar un dibujo:
    python -m estilos.stickman.motor.svg entrada.svg salida.png [ancho]
"""
from __future__ import annotations

import io
import re
import sys
from functools import lru_cache
from pathlib import Path

from PIL import Image

RE_VIEWBOX = re.compile(r'viewBox="\s*([-\d.]+)[\s,]+([-\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)\s*"')
RE_CARA = re.compile(r'<g\b([^>]*)\bid="cara_([a-z_]+)"([^>]*)>')
PROHIBIDO = ("<linearGradient", "<radialGradient", "<filter", "<image", "feGaussianBlur")


def viewbox(svg: str) -> tuple[float, float, float, float]:
    m = RE_VIEWBOX.search(svg)
    if not m:
        raise ValueError("El SVG no tiene viewBox")
    return tuple(float(v) for v in m.groups())  # type: ignore[return-value]


def caras(svg: str) -> list[str]:
    """Expresiones disponibles en un personaje."""
    return [m.group(2) for m in RE_CARA.finditer(svg)]


def con_cara(svg: str, emocion: str | None) -> str:
    """Deja visible solo la expresión pedida (si no existe, la primera; si no hay caras, el SVG tal cual)."""
    disponibles = caras(svg)
    if not disponibles:
        return svg
    elegida = emocion if emocion in disponibles else ("neutro" if "neutro" in disponibles else disponibles[0])

    def sustituir(m: re.Match) -> str:
        antes, nombre, despues = m.groups()
        attrs = (antes + despues).replace('display="none"', "")
        visible = "" if nombre == elegida else ' display="none"'
        return f'<g{attrs} id="cara_{nombre}"{visible}>'

    return RE_CARA.sub(sustituir, svg)


def revisar(svg: str) -> list[str]:
    """Problemas de estilo detectables por código (degradados, filtros, fotos…)."""
    return [f"usa {p}" for p in PROHIBIDO if p in svg]


def _resvg():
    try:
        import resvg_py  # type: ignore
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("Falta resvg-py: instala las dependencias (pip install -r requirements.txt)") from e
    return resvg_py


def a_imagen(svg: str, ancho: int | None = None, alto: int | None = None) -> Image.Image:
    """Renderiza un SVG (texto) a una imagen RGBA del tamaño pedido."""
    _, _, vw, vh = viewbox(svg)
    if ancho is None and alto is None:
        ancho = int(round(vw))
    if ancho is None:
        ancho = max(1, int(round(alto * vw / vh)))
    datos = _resvg().svg_to_bytes(svg_string=svg, width=int(ancho), height=None if alto is None else int(alto))
    img = Image.open(io.BytesIO(bytes(datos))).convert("RGBA")
    if alto is not None and img.size != (int(ancho), int(alto)):
        img = img.resize((int(ancho), int(alto)), Image.LANCZOS)
    return img


@lru_cache(maxsize=256)
def _leer(ruta: str, mtime: float) -> str:
    return Path(ruta).read_text(encoding="utf-8")


def leer(ruta: Path) -> str:
    return _leer(str(ruta), ruta.stat().st_mtime)


if __name__ == "__main__":
    entrada, salida = Path(sys.argv[1]), Path(sys.argv[2])
    ancho = int(sys.argv[3]) if len(sys.argv) > 3 else None
    texto = entrada.read_text(encoding="utf-8")
    for p in revisar(texto):
        print("AVISO:", p)
    img = a_imagen(texto, ancho)
    fondo = Image.new("RGBA", img.size, "#F5F2E6")
    fondo.alpha_composite(img)
    fondo.convert("RGB").save(salida)
    print(f"OK {salida} {img.size[0]}x{img.size[1]} caras={caras(texto)}")
