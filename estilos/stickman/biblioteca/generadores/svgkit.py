"""Piezas comunes para escribir SVG a mano desde Python (tinta, trazos por plano, sombras duras)."""
from __future__ import annotations

import random

TINTA = "#030202"
TRAZO = {"fondo": 2, "medio": 4, "primer_plano": 5}


def f(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".")


def pts(p) -> str:
    return " ".join(f"{f(x)},{f(y)}" for x, y in p)


def poly(p, fill, sw=4, stroke=TINTA, extra="") -> str:
    s = f' stroke="{stroke}" stroke-width="{f(sw)}" stroke-linejoin="round"' if sw else ""
    return f'<polygon points="{pts(p)}" fill="{fill}"{s}{extra}/>'


def rect(x, y, w, h, fill, sw=4, rx=0, stroke=TINTA) -> str:
    s = f' stroke="{stroke}" stroke-width="{f(sw)}" stroke-linejoin="round"' if sw else ""
    r = f' rx="{f(rx)}"' if rx else ""
    return f'<rect x="{f(x)}" y="{f(y)}" width="{f(w)}" height="{f(h)}"{r} fill="{fill}"{s}/>'


def line(x1, y1, x2, y2, sw=2, stroke=TINTA) -> str:
    return (f'<line x1="{f(x1)}" y1="{f(y1)}" x2="{f(x2)}" y2="{f(y2)}" stroke="{stroke}" '
            f'stroke-width="{f(sw)}" stroke-linecap="round"/>')


def path(d, fill="none", sw=2, stroke=TINTA, extra="") -> str:
    s = f' stroke="{stroke}" stroke-width="{f(sw)}" stroke-linejoin="round" stroke-linecap="round"' if sw else ""
    return f'<path d="{d}" fill="{fill}"{s}{extra}/>'


def circle(cx, cy, r, fill, sw=2, stroke=TINTA, extra="") -> str:
    s = f' stroke="{stroke}" stroke-width="{f(sw)}"' if sw else ""
    return f'<circle cx="{f(cx)}" cy="{f(cy)}" r="{f(r)}" fill="{fill}"{s}{extra}/>'


def ellipse(cx, cy, rx, ry, fill, sw=2, stroke=TINTA) -> str:
    s = f' stroke="{stroke}" stroke-width="{f(sw)}"' if sw else ""
    return f'<ellipse cx="{f(cx)}" cy="{f(cy)}" rx="{f(rx)}" ry="{f(ry)}" fill="{fill}"{s}/>'


def mezcla(c1: str, c2: str, t: float) -> str:
    """Mezcla dos HEX (t=0 → c1). Para la perspectiva atmosférica: colores del fondo hacia el gris del cielo."""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(a, b))


def roca(cx, cy, w, h, rng: random.Random, n=7):
    """Contorno irregular redondeado (adoquín, piedra)."""
    import math
    p = []
    for k in range(n):
        a = 2 * math.pi * k / n + rng.uniform(-0.2, 0.2)
        rr = rng.uniform(0.82, 1.0)
        p.append((cx + math.cos(a) * w / 2 * rr, cy + math.sin(a) * h / 2 * rr))
    d = f"M{f((p[0][0] + p[-1][0]) / 2)},{f((p[0][1] + p[-1][1]) / 2)} "
    for i in range(n):
        x0, y0 = p[i]
        x1, y1 = p[(i + 1) % n]
        d += f"Q{f(x0)},{f(y0)} {f((x0 + x1) / 2)},{f((y0 + y1) / 2)} "
    return d + "Z"


def svg(ancho, alto, cuerpo: list[str], comentario: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {ancho} {alto}" width="{ancho}" height="{alto}">\n'
            f'  <!-- {comentario} -->\n' + "\n".join(cuerpo) + "\n</svg>\n")
