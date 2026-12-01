"""Texto en pantalla del estilo: cartelas de papel (Cinzel), etiquetas de nombre y subtítulos quemados.

Todo se dibuja con Pillow sobre RGBA; el render los compone encima del plano (no les afecta el zoom).
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

RAIZ_ESTILO = Path(__file__).resolve().parent.parent


@lru_cache(maxsize=64)
def fuente(ruta: str, tam: int, peso: str | None = None) -> ImageFont.FreeTypeFont:
    p = Path(ruta)
    if not p.is_absolute():
        p = RAIZ_ESTILO / p
    f = ImageFont.truetype(str(p), tam)
    if peso:
        try:
            f.set_variation_by_name(peso)
        except (OSError, ValueError):
            pass
    return f


def _ancho(f, t: str) -> int:
    return int(round(f.getlength(t)))


def partir(texto: str, f, max_px: int, max_lineas: int | None = None) -> list[str]:
    """Parte en líneas que quepan en max_px, equilibrando (evita una última palabra sola)."""
    palabras = texto.split()
    if not palabras:
        return []
    lineas, actual = [], ""
    for p in palabras:
        prueba = f"{actual} {p}".strip()
        if actual and _ancho(f, prueba) > max_px:
            lineas.append(actual)
            actual = p
        else:
            actual = prueba
    lineas.append(actual)
    if len(lineas) == 2:  # equilibrar dos líneas
        mejor = lineas
        total = palabras
        mejor_dif = abs(_ancho(f, lineas[0]) - _ancho(f, lineas[1]))
        for corte in range(1, len(total)):
            a, b = " ".join(total[:corte]), " ".join(total[corte:])
            if _ancho(f, a) <= max_px and _ancho(f, b) <= max_px:
                d = abs(_ancho(f, a) - _ancho(f, b))
                if d < mejor_dif:
                    mejor, mejor_dif = [a, b], d
        lineas = mejor
    if max_lineas and len(lineas) > max_lineas:
        lineas = lineas[: max_lineas - 1] + [" ".join(lineas[max_lineas - 1:])]
    return lineas


RE_RESALTE = re.compile(r"\*([^*]+)\*")


def cartela(texto: str, cfg: dict, ancho_cuadro: int = 1920) -> Image.Image:
    """Cartela de papel crema: doble marco de tinta, sombra dura desplazada, Cinzel. *texto* = acento rojo."""
    tam = int(cfg.get("tam", 64))
    max_px = int(ancho_cuadro * float(cfg.get("max_ancho", 0.62)))
    limpio = RE_RESALTE.sub(lambda m: m.group(1), texto)
    while True:
        f = fuente(cfg["fuente"], tam, cfg.get("peso"))
        lineas = partir(limpio, f, max_px - 120, 3)
        if len(lineas) <= 3 and all(_ancho(f, l) <= max_px - 120 for l in lineas) or tam <= int(cfg.get("tam_min", 40)):
            break
        tam -= 4
    resaltes = {w.lower() for m in RE_RESALTE.finditer(texto) for w in m.group(1).split()}
    asc, desc = f.getmetrics()
    alto_linea = int((asc + desc) * 1.08)
    w = max(_ancho(f, l) for l in lineas) + 120
    h = alto_linea * len(lineas) + 70
    b = int(cfg.get("borde", 5))
    sombra = 9
    img = Image.new("RGBA", (w + sombra, h + sombra), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    tinta = cfg.get("tinta", "#030202")
    d.rounded_rectangle((sombra, sombra, w + sombra - 1, h + sombra - 1), 10, fill=tinta)        # sombra dura
    d.rounded_rectangle((0, 0, w - 1, h - 1), 10, fill=cfg.get("papel", "#F0E7CE"), outline=tinta, width=b)
    d.rounded_rectangle((14, 14, w - 15, h - 15), 6, outline=cfg.get("papel_sombra", "#D9CBA6"), width=3)
    y = 35
    for l in lineas:
        x = (w - _ancho(f, l)) // 2
        for i, pal in enumerate(l.split(" ")):
            color = cfg.get("acento", "#B7322B") if pal.lower().strip(".,:;!?¡¿«»") in resaltes else tinta
            d.text((x, y), pal, font=f, fill=color)
            x += _ancho(f, pal + " ")
        y += alto_linea
    return img


def etiqueta(texto: str, cfg: dict) -> Image.Image:
    """Etiqueta de nombre: tira de papel con marco fino y una flecha corta hacia abajo (al personaje)."""
    f = fuente(cfg["fuente"], int(cfg.get("tam", 40)), "Bold")
    asc, desc = f.getmetrics()
    w, h = _ancho(f, texto) + 56, asc + desc + 28
    tinta, b = cfg.get("tinta", "#030202"), int(cfg.get("borde", 4))
    img = Image.new("RGBA", (w + 6, h + 26), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle((6, 6, w + 5, h + 5), fill=tinta)
    cx = w // 2
    d.polygon([(cx - 14, h - 2), (cx + 14, h - 2), (cx, h + 20)], fill=cfg.get("papel", "#F5F2E6"), outline=tinta)
    d.line([(cx - 14, h - 2), (cx, h + 20), (cx + 14, h - 2)], fill=tinta, width=b)
    d.rectangle((0, 0, w - 1, h - 1), fill=cfg.get("papel", "#F5F2E6"), outline=tinta, width=b)
    d.text((28, 14), texto, font=f, fill=tinta)
    return img


def subtitulo(texto: str, cfg: dict, ancho_cuadro: int = 1920) -> Image.Image:
    """Bloque de subtítulo: blanco de la cara con contorno de tinta (sin caja, sin sombra difusa)."""
    f = fuente(cfg["fuente"], int(cfg.get("tam", 50)))
    sw = int(cfg.get("contorno_px", 5))
    lineas = partir(" ".join(texto.split()), f, int(ancho_cuadro * float(cfg.get("max_ancho", 0.78))),
                    int(cfg.get("max_lineas", 2)))
    asc, desc = f.getmetrics()
    alto_linea = int((asc + desc) * 1.05)
    w = max(_ancho(f, l) for l in lineas) + 2 * sw + 8
    h = alto_linea * len(lineas) + 2 * sw + 6
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = sw + 2
    for l in lineas:
        x = (w - _ancho(f, l)) // 2
        d.text((x, y), l, font=f, fill=cfg.get("color", "#FCFCFC"), stroke_width=sw,
               stroke_fill=cfg.get("contorno", "#030202"))
        y += alto_linea
    return img


def ease_out(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def pop(img: Image.Image, k: int, n_pop: int = 6, k_salida: int | None = None, n_salida: int = 5):
    """Estado de una cartela en el fotograma k desde su entrada: devuelve (imagen, dy) o None si no se ve.
    Entrada en n_pop fotogramas: opacidad 0→1, escala 1,10→1,00, y +8 px→0 (ease-out)."""
    if k < 0:
        return None
    alfa = 1.0
    escala, dy = 1.0, 0
    if k < n_pop:
        u = ease_out((k + 1) / n_pop)
        alfa, escala, dy = u, 1.10 - 0.10 * u, int(round(8 * (1 - u)))
    if k_salida is not None and k >= k_salida:
        alfa *= max(0.0, 1 - (k - k_salida + 1) / n_salida)
        if alfa <= 0:
            return None
    out = img
    if abs(escala - 1) > 1e-3:
        out = img.resize((max(1, int(img.width * escala)), max(1, int(img.height * escala))), Image.BICUBIC)
    if alfa < 0.999:
        a = out.getchannel("A").point(lambda v: int(v * alfa))
        out = out.copy()
        out.putalpha(a)
    return out, dy
