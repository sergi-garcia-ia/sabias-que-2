"""Composición de la miniatura: fondo + texto grande (hook) legible, con Pillow.

- Tamaño final según el formato del canal (16:9 -> 1280x720), JPG de menos de 2 MB (límite de YouTube).
- Degradado oscuro en el lado del texto para que se lea sobre cualquier fondo.
- Hook en mayúsculas, fuente condensada gruesa, blanco con una palabra destacada en amarillo, contorno negro y sombra.
"""
from __future__ import annotations

import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from pipeline.miniatura.proveedores import ASPECTOS

VERSION_PLANTILLA = "1"
MAX_BYTES = 2 * 1024 * 1024
FUENTES = [  # la primera que exista; MINIATURA_FUENTE en .env para otra
    "/usr/share/fonts/truetype/sand-box/google/Antonio/Antonio-VariableFont_wght.ttf",
    "/usr/share/fonts/truetype/sand-box/google/Oswald/Oswald-VariableFont_wght.ttf",
    "C:/Windows/Fonts/impact.ttf", "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Impact.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]
BLANCO, AMARILLO, NEGRO = (255, 255, 255), (255, 212, 0), (0, 0, 0)
COLORES = {"amarillo": AMARILLO, "rojo": (235, 35, 35), "blanco": BLANCO, "naranja": (255, 140, 0),
           "verde": (90, 220, 90), "azul": (80, 190, 255)}


def _fuente(tam: int) -> ImageFont.FreeTypeFont:
    for ruta in [os.getenv("MINIATURA_FUENTE")] + FUENTES:
        if ruta and Path(ruta).exists():
            f = ImageFont.truetype(ruta, tam)
            try:
                f.set_variation_by_name("Bold")
            except Exception:
                pass
            return f
    return ImageFont.load_default(tam)


def _lineas(palabras: list[str]) -> list[list[str]]:
    """Reparte el hook en 1-2 líneas equilibradas (3-4 palabras -> 2 líneas)."""
    if len(palabras) <= 2 and sum(map(len, palabras)) <= 12:
        return [palabras]
    mejor, dif = None, 1e9
    for i in range(1, len(palabras)):
        a, b = " ".join(palabras[:i]), " ".join(palabras[i:])
        if abs(len(a) - len(b)) < dif:
            mejor, dif = [palabras[:i], palabras[i:]], abs(len(a) - len(b))
    return mejor or [palabras]


def componer(fondo: Path, hook: str, destacada: str, destino: Path, aspecto: str = "16:9",
             color_destacada: str = "amarillo") -> dict:
    ancho, alto = ASPECTOS.get(aspecto, ASPECTOS["16:9"])
    img = ImageOps.fit(Image.open(fondo).convert("RGB"), (ancho, alto), Image.LANCZOS, centering=(0.6, 0.5))
    vertical = alto > ancho

    # degradado oscuro hacia el lado del texto (izquierda; abajo en vertical)
    mascara = Image.new("L", (ancho, alto), 0)
    dm = ImageDraw.Draw(mascara)
    pasos = 64
    for i in range(pasos):
        t = i / pasos
        if vertical:
            y0 = int(alto * (0.45 + 0.55 * t))
            dm.rectangle([0, y0, ancho, alto], fill=int(200 * t))
        else:
            x1 = int(ancho * (0.68 * (1 - t)))
            dm.rectangle([0, 0, x1, alto], fill=int(215 * t))
    mascara = mascara.filter(ImageFilter.GaussianBlur(40))
    img = Image.composite(Image.new("RGB", img.size, NEGRO), img, mascara)

    palabras = hook.upper().split()
    lineas = _lineas(palabras)
    caja_w = ancho * (0.86 if vertical else 0.58)
    caja_h = alto * (0.34 if vertical else 0.74)
    tam = int(alto * (0.2 if vertical else 0.42))
    while tam > 40:
        f = _fuente(tam)
        anchos = [f.getlength(" ".join(l)) for l in lineas]
        alto_linea = f.getbbox("ÁNGQ")[3] - f.getbbox("ÁNGQ")[1]
        if max(anchos) <= caja_w and alto_linea * len(lineas) * 1.08 <= caja_h:
            break
        tam -= 4
    f = _fuente(tam)
    asc = f.getbbox("ÁNGQ")
    alto_linea = int((asc[3] - asc[1]) * 1.08)
    total_h = alto_linea * len(lineas)
    x0 = int(ancho * 0.06)
    y0 = int(alto * 0.62) if vertical else int((alto - total_h) / 2)
    borde = max(4, tam // 14)
    clave_dest = destacada.upper()

    sombra = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ds = ImageDraw.Draw(sombra)
    capa = Image.new("RGBA", img.size, (0, 0, 0, 0))
    dc = ImageDraw.Draw(capa)
    for n, linea in enumerate(lineas):
        x, y = x0, y0 + n * alto_linea - asc[1]
        for palabra in linea:
            color = COLORES.get(color_destacada, AMARILLO) if palabra.strip(".,!?¿¡") == clave_dest.strip(".,!?¿¡") else BLANCO
            ds.text((x + borde, y + borde * 1.5), palabra, font=f, fill=(0, 0, 0, 200))
            dc.text((x, y), palabra, font=f, fill=color, stroke_width=borde, stroke_fill=NEGRO)
            x += f.getlength(palabra + " ")
    sombra = sombra.filter(ImageFilter.GaussianBlur(borde))
    img = Image.alpha_composite(Image.alpha_composite(img.convert("RGBA"), sombra), capa).convert("RGB")

    calidad = 92
    while True:
        img.save(destino, "JPEG", quality=calidad, optimize=True, progressive=True)
        if destino.stat().st_size <= MAX_BYTES or calidad <= 50:
            break
        calidad -= 8
    return {"ancho": ancho, "alto": alto, "bytes": destino.stat().st_size, "calidad_jpg": calidad,
            "tam_fuente": tam, "lineas": [" ".join(l) for l in lineas]}
