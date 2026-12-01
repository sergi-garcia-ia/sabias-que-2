"""Escenario «casa» · casa del verdugo junto al río, interior de NOCHE (paleta fría + acento de fuego).

2880×1080 (1,5 pantallas). Zonas libres para actores (suelo y 860–1060): x 1050–1650 y 1850–2250.
"""
from __future__ import annotations

import random

from .svgkit import TINTA, circle, ellipse, f, line, mezcla, path, poly, rect, roca, svg

W, H = 2880, 1080
SUELO_Y = 820
MURO, MURO_S, JUNTA = "#4A5566", "#3E4857", "#2C3440"
MADERA, MADERA_S = "#3B2E25", "#2A211B"


def _muro(rng):
    g = ['<g id="fondo">', rect(0, 0, W, SUELO_Y, MURO, 0)]
    y, fila = 70, 0
    while y < SUELO_Y:
        h = rng.uniform(52, 66)
        x = -rng.uniform(0, 80)
        while x < W:
            w = rng.uniform(90, 150)
            tono = rng.choice([MURO, MURO, "#465061", "#4E596B"])
            g.append(path(roca(x + w / 2, y + h / 2, w * 0.96, h * 0.9, rng, 8), tono, 2, stroke=JUNTA))
            if rng.random() < 0.35:
                g.append(path(f"M{f(x+w*0.2)},{f(y+h*0.75)} L{f(x+w*0.75)},{f(y+h*0.78)}", sw=2, stroke=MURO_S))
            x += w
        y += h
        fila += 1
    # vigas del techo y postes
    g.append(rect(0, 0, W, 70, MADERA, 4))
    for x in range(0, W, 240):
        g.append(rect(x + 100, 0, 46, 92, MADERA_S, 4, 4))
    for x in (40, 1040, 1780, 2840):
        g.append(rect(x - 22, 60, 44, SUELO_Y - 60, MADERA, 5))
        g.append(rect(x + 8, 60, 14, SUELO_Y - 60, MADERA_S, 0))
        g.append(rect(x - 22, 60, 44, SUELO_Y - 60, "none", 5))
    g.append("</g>")
    return g


def _ventana(rng):
    x0, y0, x1, y1 = 560, 230, 1000, 660
    g = ['<g id="ventana">', rect(x0, y0, x1 - x0, y1 - y0, "#101824", 0)]
    g.append(circle(880, 320, 38, "#D8D9CF", 2, stroke="#6E7482"))                      # luna
    g.append(circle(866, 310, 7, "#C4C5BB", 0))
    ciudad = [(x0, 560)]
    x = x0
    while x < x1:                                                                         # siluetas lejanas
        w = rng.uniform(30, 60)
        h = rng.uniform(40, 110)
        ciudad += [(x, 560 - h), (x + w / 2, 560 - h - rng.uniform(10, 30)), (x + w, 560 - h)]
        x += w
    ciudad += [(x1, 560)]
    g.append(poly(ciudad, "#1A2230", 2, stroke="#0C1118"))
    for _ in range(14):
        wx, wy = rng.uniform(x0 + 10, x1 - 20), rng.uniform(470, 545)
        g.append(rect(wx, wy, 7, 9, "#E6C066", 0))
    g.append(path(f"M{x0},585 Q{(x0+x1)/2},520 {x1},585 L{x1},600 L{x0},600 Z", "#2A3240", 2, stroke="#0C1118"))  # puente
    for k in range(3):
        cx = x0 + 80 + k * 140
        g.append(path(f"M{cx-45},600 Q{cx},548 {cx+45},600 Z", "#101824", 0))
    g.append(rect(x0, 600, x1 - x0, y1 - 600, "#1D2934", 0))                             # río
    for k in range(8):
        yy = 612 + k * 6
        xx = rng.uniform(x0 + 20, x1 - 120)
        g.append(line(xx, yy, xx + rng.uniform(40, 110), yy, 2, "#3A4A5A"))
    g.append(line(850, 618, 910, 618, 3, "#9EA3A0"))
    g.append(line(860, 630, 900, 630, 3, "#9EA3A0"))
    # marco y parteluz
    g.append(rect(x0 - 26, y0 - 26, x1 - x0 + 52, 26, MADERA, 5))
    g.append(rect(x0 - 26, y1, x1 - x0 + 52, 30, MADERA, 5))
    g.append(rect(x0 - 26, y0 - 26, 26, y1 - y0 + 56, MADERA, 5))
    g.append(rect(x1, y0 - 26, 26, y1 - y0 + 56, MADERA, 5))
    g.append(rect((x0 + x1) / 2 - 9, y0, 18, y1 - y0, MADERA, 4))
    g.append(rect(x0, (y0 + y1) / 2 - 8, x1 - x0, 16, MADERA, 4))
    g.append(rect(x0, y0, x1 - x0, y1 - y0, "none", 5))
    g.append("</g>")
    return g


def _estantes(rng):
    g = ['<g id="medio">']
    for y in (300, 460):                                                                 # estantes de remedios
        g.append(rect(1120, y, 520, 22, "#5A4636", 4))
        for k in range(6):
            x = 1140 + k * 82 + rng.uniform(-6, 6)
            alto = rng.uniform(46, 80)
            col = rng.choice(["#5D6B5A", "#7A5A3C", "#8A8478", "#4E5866", "#6E3B36"])
            g.append(rect(x, y - alto, 44, alto, col, 4, 8))
            g.append(rect(x + 8, y - alto - 12, 28, 14, "#8F785C", 3, 3))
            g.append(rect(x + 30, y - alto + 6, 8, alto - 14, mezcla(col, "#030202", 0.3), 0))
    # huesos de estudio y vendas en el estante de abajo (sin sangre)
    g.append(path("M1150,595 L1250,575", sw=14) + path("M1150,595 L1250,575", sw=8, stroke="#D8D2C4"))
    for cx, cy in ((1146, 590), (1150, 602), (1252, 568), (1256, 581)):
        g.append(circle(cx, cy, 9, "#D8D2C4", 3))
    g.append(rect(1120, 610, 520, 22, "#5A4636", 4))
    g.append(ellipse(1330, 588, 40, 22, "#E6DABE", 4))
    g.append(path("M1300,588 Q1330,574 1360,588", sw=2))
    for k in range(5):                                                                    # libros
        g.append(rect(1420 + k * 34, 610 - 90 + (k % 2) * 10, 30, 90 - (k % 2) * 10,
                      rng.choice(["#6E3B36", "#3E4A5C", "#5D5841", "#7A5A3C"]), 4, 2))
    # espada de ejecución en su vaina, colgada (x≈1700)
    g.append(rect(1688, 250, 24, 380, "#2A2522", 5, 8))
    g.append(line(1700, 270, 1700, 600, 2, "#4A4040"))
    g.append(rect(1650, 228, 100, 20, "#6E6E69", 5, 4))
    g.append(rect(1690, 150, 20, 80, "#5A4636", 4, 4))
    g.append(circle(1700, 140, 16, "#8A8A84", 4))
    g.append(path("M1670,250 L1640,200 M1730,250 L1760,200", sw=3))
    g.append(circle(1700, 196, 5, "#1C1C1F", 0))
    # chimenea con fuego quieto (x 2300–2700)
    g.append(rect(2280, 260, 440, 70, "#5E6778", 5))
    g.append(rect(2330, 120, 340, 140, "#525B6B", 5))
    g.append(rect(2300, 330, 60, 490, "#5E6778", 5))
    g.append(rect(2640, 330, 60, 490, "#5E6778", 5))
    g.append(rect(2360, 330, 280, 490, "#161B22", 5))
    g.append(path("M2390,800 L2610,770 M2400,770 L2600,805", sw=30) + path("M2390,800 L2610,770 M2400,770 L2600,805", sw=22,
                                                                         stroke="#5A4636"))
    llamas = [(2420, 770, 70, 170), (2500, 770, 90, 240), (2580, 770, 70, 180)]
    for cx, base, w, h in llamas:
        g.append(path(f"M{cx-w/2},{base} Q{cx-w/2},{base-h*0.5} {cx},{base-h} Q{cx+w/2},{base-h*0.5} {cx+w/2},{base} Z",
                      "#D9822B", 4))
        g.append(path(f"M{cx-w/4},{base} Q{cx-w/4},{base-h*0.35} {cx},{base-h*0.6} Q{cx+w/4},{base-h*0.35} {cx+w/4},{base} Z",
                      "#E6C066", 3))
    g.append(rect(2300, 330, 400, 18, "#46505F", 0))
    # banco y arcón
    g.append(rect(150, 700, 330, 40, "#5A4636", 5))
    for x in (175, 430):
        g.append(rect(x, 740, 26, 110, "#4A3A2E", 4))
    g.append(rect(2740, 690, 140, 150, "#5A4636", 5, 6))
    g.append(rect(2740, 690, 140, 30, "#4A3A2E", 4, 6))
    g.append(rect(2795, 735, 26, 30, "#B39A5E", 3, 3))
    g.append("</g>")
    return g


def _suelo(rng):
    g = ['<g id="primer_plano">', rect(0, SUELO_Y, W, H - SUELO_Y, "#5A4636", 0)]
    g.append(poly([(2280, SUELO_Y), (2720, SUELO_Y), (2860, H), (2140, H)], "#6E5440", 0))  # luz del fuego (plana)
    y = SUELO_Y
    for k in range(7):
        y2 = y + 22 + k * 9
        g.append(line(0, y2, W, y2, 3, "#3B2E25"))
        for j in range(int(W // 260) + 2):
            x = j * 260 + (k % 2) * 130 + rng.uniform(-20, 20)
            g.append(line(x, y, x, y2, 3, "#3B2E25"))
        y = y2
    g.append(line(0, SUELO_Y, W, SUELO_Y, 5))
    g.append("</g>")
    return g


def generar(semilla: int = 1617) -> str:
    rng = random.Random(semilla)
    cuerpo = _muro(rng) + _ventana(rng) + _estantes(rng) + _suelo(rng)
    return svg(W, H, cuerpo, "escenario: casa · zonas_libres_x: 1050-1650, 1850-2250 · suelo_y: 900 · interior de la casa "
               "del verdugo junto al río, de noche; generado por biblioteca/generadores/casa.py")
