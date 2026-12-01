"""Diagramas de papel (20 % de los planos): mapa del sur del Sacro Imperio y árbol de dinastías de verdugos.

Sin texto (los rótulos los pone el motor en Cinzel). Los puntos rotulables llevan id con coordenadas exactas.
"""
from __future__ import annotations

import math
import random

from .svgkit import TINTA, circle, f, line, path, poly, rect, svg

W, H = 1920, 1080
PAPEL, PAPEL_S = "#F0E7CE", "#E2D5B4"
ROJO, OLIVA, DORADO, RIO = "#B7322B", "#545B35", "#E6C066", "#6C7F8E"

CIUDADES = {  # id: (x, y, principal)
    "punto_nuremberg": (1050, 560, True),
    "punto_hof": (1185, 330, False),
    "punto_bamberg": (985, 430, False),
    "punto_kulmbach": (1110, 385, False),
    "punto_augsburgo": (905, 815, False),
    "punto_ratisbona": (1235, 700, False),
}


def _marco():
    return [rect(0, 0, W, H, "#2A2522", 0), rect(28, 28, W - 56, H - 56, PAPEL, 6),
            rect(52, 52, W - 104, H - 104, "none", 3)]


def _arbolito(x, y, s=1.0):
    return (poly([(x - 11 * s, y), (x, y - 26 * s), (x + 11 * s, y)], OLIVA, 2) + line(x, y, x, y + 6 * s, 2))


def mapa_imperio(semilla: int = 1555) -> str:
    rng = random.Random(semilla)
    c = _marco()
    c.append(path("M60,60 L1860,60 L1860,1020 L60,1020 Z", "#EADFC2", 0))
    # ríos: Rin (oeste), Meno (centro-norte, hacia el Rin), Danubio (sur)
    rin = "M330,60 C360,260 300,420 360,600 C400,760 330,900 380,1020"
    meno = "M1120,360 C1040,380 1000,450 930,470 C820,500 760,420 640,440 C520,460 460,520 345,520"
    danubio = "M560,760 C700,720 820,760 960,720 C1080,690 1150,690 1240,700 C1380,715 1500,760 1860,720"
    for d, w in ((rin, 9), (meno, 6), (danubio, 9)):
        c.append(path(d, sw=w + 4, stroke=TINTA))
        c.append(path(d, sw=w, stroke=RIO))
    # bosques
    for _ in range(26):
        x, y = rng.uniform(450, 1750), rng.uniform(120, 980)
        if any(math.hypot(x - cx, y - cy) < 90 for cx, cy, _ in CIUDADES.values()):
            continue
        for k in range(rng.randint(3, 5)):
            c.append(_arbolito(x + rng.uniform(-30, 30), y + rng.uniform(-14, 14), rng.uniform(0.8, 1.1)))
    # Alpes al sur
    for k in range(16):
        x = 520 + k * 85 + rng.uniform(-10, 10)
        h = rng.uniform(50, 90)
        c.append(poly([(x - 50, 990), (x, 990 - h), (x + 50, 990)], "#B9AE92", 3))
        c.append(poly([(x - 12, 990 - h * 0.76), (x, 990 - h), (x + 12, 990 - h * 0.76)], "#F5F2E6", 0))
    # límite del Sacro Imperio (discontinuo rojo) y tierra de fuera más oscura (Bohemia al este)
    c.append(path("M1500,60 C1420,240 1520,420 1460,560 C1420,660 1560,760 1600,1020", sw=6, stroke=ROJO,
                  extra=' stroke-dasharray="22 14"'))
    # ruta Hof → Núremberg
    hx, hy, _ = CIUDADES["punto_hof"]
    nx, ny, _ = CIUDADES["punto_nuremberg"]
    c.append(path(f"M{hx},{hy} C{hx-20},{hy+90} {nx+90},{ny-130} {nx},{ny}", sw=5, stroke=TINTA,
                  extra=' id="ruta_hof_nuremberg" stroke-dasharray="4 14"'))
    for cid, (x, y, principal) in CIUDADES.items():
        if principal:
            c.append(circle(x, y, 30, "none", 4, stroke=ROJO))
            c.append(circle(x, y, 16, ROJO, 4, extra=f' id="{cid}"'))
        else:
            c.append(circle(x, y, 11, TINTA, 0, extra=f' id="{cid}"'))
            c.append(circle(x, y, 5, PAPEL, 0))
    # rosa de los vientos
    rx, ry = 1700, 200
    c.append(circle(rx, ry, 70, "none", 3))
    c.append(poly([(rx, ry - 95), (rx + 16, ry), (rx, ry + 95), (rx - 16, ry)], DORADO, 3))
    c.append(poly([(rx - 95, ry), (rx, ry - 16), (rx + 95, ry), (rx, ry + 16)], PAPEL_S, 3))
    c.append(poly([(rx, ry - 95), (rx + 16, ry), (rx, ry)], "#B08F3E", 0))
    return svg(W, H, c, "diagrama: mapa_imperio · puntos: " + ", ".join(CIUDADES) +
               " · sur del Sacro Imperio s. XVI; generado por biblioteca/generadores/diagramas.py")


def _cabecita(x, y, r, tocado):
    out = [circle(x, y, r, "#FCFCFC", 4)]
    out.append(path(f"M{f(x-r*0.55)},{f(y+r*0.65)} A{f(r)},{f(r)} 0 0 0 {f(x+r*0.85)},{f(y+r*0.35)} "
                    f"A{f(r*1.05)},{f(r*1.05)} 0 0 1 {f(x-r*0.55)},{f(y+r*0.65)} Z", "#D7D6D4", 0))
    out.append(circle(x, y, r, "none", 4))
    for dx in (-0.33, 0.33):
        out.append(f'<ellipse cx="{f(x+dx*r)}" cy="{f(y)}" rx="{f(r*0.08)}" ry="{f(r*0.11)}" fill="{TINTA}"/>')
    out.append(line(x - r * 0.5, y - r * 0.32, x - r * 0.15, y - r * 0.24, 3))
    out.append(line(x + r * 0.5, y - r * 0.32, x + r * 0.15, y - r * 0.24, 3))
    out.append(line(x - r * 0.18, y + r * 0.45, x + r * 0.18, y + r * 0.45, 3))
    if tocado == "capucha":
        out.insert(0, path(f"M{f(x-r*1.25)},{f(y+r*1.1)} Q{f(x-r*1.3)},{f(y-r*1.35)} {f(x)},{f(y-r*1.32)} "
                           f"Q{f(x+r*1.3)},{f(y-r*1.35)} {f(x+r*1.25)},{f(y+r*1.1)} Z", "#A8322B", 4))
    else:
        out.insert(0, path(f"M{f(x-r*1.15)},{f(y+r*0.9)} Q{f(x-r*1.2)},{f(y-r*1.25)} {f(x)},{f(y-r*1.22)} "
                           f"Q{f(x+r*1.2)},{f(y-r*1.25)} {f(x+r*1.15)},{f(y+r*0.9)} Z", "#E6DABE", 4))
    return out


def dinastias(semilla: int = 1600) -> str:
    c = _marco()
    # espada de ejecución como eje central
    c.append(rect(940, 160, 40, 760, "#9A9A94", 5, 6))
    c.append(rect(962, 160, 18, 760, "#6E6E69", 0))
    c.append(rect(940, 160, 40, 760, "none", 5, 6))
    c.append(rect(860, 905, 200, 28, "#5A4636", 5, 6))
    c.append(rect(945, 930, 30, 80, "#4A3628", 5, 4))
    gen = {
        1: [(420, 250, "capucha"), (640, 250, "cofia"), (1280, 250, "capucha"), (1500, 250, "cofia")],
        2: [(530, 520, "capucha"), (750, 520, "cofia"), (1170, 520, "capucha"), (1390, 520, "cofia")],
        3: [(430, 800, "capucha"), (640, 800, "cofia"), (860, 800, "capucha"), (1060, 800, "capucha"),
            (1280, 800, "cofia"), (1500, 800, "capucha")],
    }
    lineas = [((530, 250), (530, 520)), ((1390, 250), (1390, 520)), ((750, 520), (1170, 520)),
              ((960, 520), (960, 680)), ((430, 680), (1500, 680))]
    lineas += [((x, 680), (x, 800)) for x, _, _ in gen[3]]
    lineas += [((420, 250), (640, 250)), ((1280, 250), (1500, 250))]
    for (a, b) in lineas:
        c.append(line(*a, *b, 5))
    c.append(circle(960, 520, 20, "none", 7, stroke=DORADO))          # anillo de la boda entre familias
    c.append(circle(960, 520, 20, "none", 2))
    for fila in gen.values():
        for x, y, t in fila:
            c += _cabecita(x, y, 52 if y < 700 else 46, t)
    return svg(W, H, c, "diagrama: dinastias · árbol de 3 generaciones de familias de verdugos unidas por matrimonio; "
               "generado por biblioteca/generadores/diagramas.py")
