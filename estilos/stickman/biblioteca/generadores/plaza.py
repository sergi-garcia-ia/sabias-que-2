"""Escenario «plaza» · plaza de una ciudad alemana del s. XVI (Núremberg), día cubierto y brumoso.

3840×1080 (panorámica de 2 pantallas). Capas fondo (trazo 2) / medio (4) / primer_plano (5).
Zonas libres para actores en el suelo (y 860–1060): x 150–1500, 1700–2400 y 3000–3300.
"""
from __future__ import annotations

import random

from .svgkit import TINTA, circle, ellipse, f, line, mezcla, path, poly, rect, roca, svg

W, H = 3840, 1080
CIELO = "#C9CBCB"
SUELO_Y = 820


def _cielo(rng):
    c = [rect(0, 0, W, H, CIELO, 0), rect(0, 0, W, 180, "#BEC1C2", 0), rect(0, 180, W, 140, "#C4C6C7", 0)]
    for _ in range(9):  # nubes de bolas planas con contorno fino
        cx, cy = rng.uniform(100, W - 100), rng.uniform(40, 260)
        bolas = [(cx + dx, cy + rng.uniform(-18, 10), rng.uniform(30, 58)) for dx in range(-110, 120, 45)]
        c += [circle(x, y, r, "#D3D5D5", 0) for x, y, r in bolas]
        c.append(rect(cx - 130, cy + 8, 260, 40, "#D3D5D5", 0, 20))
        c.append(path(f"M{f(cx-150)},{f(cy+46)} L{f(cx+150)},{f(cy+46)}", sw=1.5, stroke="#A9ADAE"))
    for _ in range(7):  # pájaros
        x, y = rng.uniform(1300, 2700), rng.uniform(80, 260)
        c.append(path(f"M{f(x-9)},{f(y-4)} Q{f(x-4)},{f(y-7)} {f(x)},{f(y)} Q{f(x+4)},{f(y-7)} {f(x+9)},{f(y-4)}", sw=2,
                      stroke="#6E7273"))
    return c


def _casa_lejana(x, base, w, h, rng, t):
    pared = mezcla("#D9CDB2", CIELO, t)
    tejado = mezcla("#8E4B3A", CIELO, t)
    tinta = mezcla(TINTA, CIELO, t * 0.6)
    pico = h * rng.uniform(0.45, 0.7)
    out = [rect(x, base - h, w, h, pared, 2, stroke=tinta),
           poly([(x - 8, base - h), (x + w / 2, base - h - pico), (x + w + 8, base - h)], tejado, 2, stroke=tinta)]
    for k in range(int(w // 34)):
        out.append(rect(x + 12 + k * 34, base - h + 20, 12, 18, mezcla("#5E5A55", CIELO, t), 1.5, stroke=tinta))
    return out


def _fondo(rng):
    g = ['<g id="fondo">', rect(0, 640, W, 200, mezcla("#8A7E6E", CIELO, 0.45), 0)]
    # hilera de tejados lejanos
    x = 900
    while x < 2950:
        w = rng.uniform(90, 170)
        g += _casa_lejana(x, 800, w, rng.uniform(110, 200), rng, 0.55)
        x += w + rng.uniform(-10, 10)
    g.append('<g transform="translate(0,140)">')
    # iglesia de piedra gris pálida (centro)
    piedra = mezcla("#A9A49A", CIELO, 0.35)
    sombra = mezcla("#8A857C", CIELO, 0.35)
    tinta = mezcla(TINTA, CIELO, 0.35)
    g.append(rect(1990, 360, 420, 300, piedra, 2, stroke=tinta))                       # nave
    g.append(rect(2300, 360, 110, 300, sombra, 0))
    g.append(rect(1990, 360, 420, 300, "none", 2, stroke=tinta))
    g.append(poly([(1975, 362), (2200, 230), (2425, 362)], mezcla("#5E6670", CIELO, 0.3), 2, stroke=tinta))
    for k in range(4):
        x0 = 2030 + k * 95
        g.append(path(f"M{x0},560 L{x0},470 Q{x0+20},440 {x0+40},470 L{x0+40},560 Z", mezcla("#4A5060", CIELO, 0.3),
                      2, stroke=tinta))
    g.append(rect(1830, 170, 170, 490, piedra, 2, stroke=tinta))                        # campanario
    g.append(rect(1945, 170, 55, 490, sombra, 0))
    g.append(rect(1830, 170, 170, 490, "none", 2, stroke=tinta))
    for y in (250, 330, 430):
        g.append(line(1830, y, 2000, y, 1.5, tinta))
    g.append(path("M1880,320 L1880,270 Q1915,235 1950,270 L1950,320 Z", mezcla("#3A4050", CIELO, 0.3), 2, stroke=tinta))
    g.append(path("M1890,520 L1890,470 Q1915,445 1940,470 L1940,520 Z", mezcla("#3A4050", CIELO, 0.3), 2, stroke=tinta))
    g.append(poly([(1815, 172), (1915, 20), (2015, 172)], mezcla("#5E6670", CIELO, 0.3), 2, stroke=tinta))
    g.append(poly([(1915, 20), (2015, 172), (1960, 172)], mezcla("#4A525C", CIELO, 0.3), 0))
    g.append(line(1915, 20, 1915, -10, 2, tinta))
    g.append(line(1903, 2, 1927, 2, 2, tinta))
    g.append("</g>")
    x = 1330
    while x < 1800:                   # casas a media distancia a los lados de la iglesia
        w = rng.uniform(110, 150)
        g += _casa_lejana(x, 810, w, rng.uniform(120, 170), rng, 0.3)
        x += w + 6
    x = 2560
    while x < 2440:
        break
    # vecinos diminutos al fondo (≈3 % del alto)
    for gx in (1560, 3120):
        for k in range(5):
            x, y = gx + k * 26 + rng.uniform(-6, 6), 812 + rng.uniform(-4, 4)
            ropa = rng.choice(["#6A5A4A", "#5D5841", "#6E3B36", "#4E5866", "#4A4A51"])
            g.append(rect(x - 7, y - 24, 14, 24, mezcla(ropa, CIELO, 0.25), 1.5, 3, stroke="#2A2626"))
            g.append(circle(x, y - 31, 7, "#ECECEC", 1.5, stroke="#2A2626"))
    g.append("</g>")
    return g


def _ventana(x, y, w, h, sw):
    out = [rect(x - 10, y, 10, h, "#5E4A3A", sw - 1), rect(x + w, y, 10, h, "#5E4A3A", sw - 1),
           rect(x, y, w, h, "#3A4048", sw)]
    out.append(line(x + w / 2, y, x + w / 2, y + h, 2))
    out.append(line(x, y + h / 2, x + w, y + h / 2, 2))
    out.append(rect(x - 6, y + h, w + 12, 8, "#8F785C", 2))
    return out


def _casa(x, w, alto, rng, cartel=False):
    """Casa de entramado: planta baja de piedra, 2 pisos de yeso con vigas, tejado de dos aguas."""
    sw = 4
    base = SUELO_Y + 10
    pb = 190                          # planta baja
    top = base - alto
    out = [rect(x, base - pb, w, pb, "#A39C90", sw)]
    for k in range(6):                # sillares
        y = base - pb + 30 * k + 15
        out.append(line(x, y, x + w, y, 1.5, "#6E675C"))
    out.append(rect(x + w - 60, base - pb, 60, pb, "#878074", 0))
    out.append(rect(x, base - pb, w, pb, "none", sw))
    dx = x + w * rng.uniform(0.2, 0.35)
    out.append(path(f"M{f(dx)},{base} L{f(dx)},{base-120} Q{f(dx+45)},{base-170} {f(dx+90)},{base-120} L{f(dx+90)},{base} Z",
                    "#5A4636", sw))
    out.append(line(dx + 45, base - 150, dx + 45, base, 2))
    out.append(circle(dx + 70, base - 60, 4, "#B39A5E", 2))
    out += _ventana(x + w * 0.62, base - 140, 56, 60, sw)
    # pisos de yeso (voladizo de 14 u)
    y1 = base - pb
    pared = [(x - 14, y1), (x + w + 14, y1), (x + w + 14, top), (x - 14, top)]
    out.append(poly(pared, "#E6DABE", sw))
    out.append(rect(x + w - 50, top, 64, y1 - top, "#C9BC9C", 0))
    out.append(poly(pared, "none", sw))
    viga = "#4A3628"
    pisos = 2
    hp = (y1 - top) / pisos
    for p in range(pisos + 1):
        yy = y1 - p * hp
        out.append(rect(x - 18, yy - 7, w + 36, 14, viga, 3))
    cols = max(3, int(w // 90))
    for p in range(pisos):
        ya, yb = y1 - p * hp - 7, y1 - (p + 1) * hp + 7
        for c in range(cols + 1):
            xx = x - 14 + c * (w + 28) / cols
            out.append(rect(xx - 6, yb, 12, ya - yb, viga, 2.5))
        for c in range(cols):
            xa = x - 14 + c * (w + 28) / cols
            xb = xa + (w + 28) / cols
            if c % 2 == 0:
                out.append(path(f"M{f(xa+6)},{f(ya)} L{f(xb-6)},{f(yb)}", sw=10, stroke=viga))
            else:
                out += _ventana(xa + (xb - xa) / 2 - 26, yb + hp * 0.25, 52, hp * 0.42, sw)
    # tejado
    pico = w * 0.5
    out.append(poly([(x - 34, top + 4), (x + w / 2, top - pico), (x + w + 34, top + 4)], "#8E4B3A", 5))
    out.append(poly([(x + w / 2, top - pico), (x + w + 34, top + 4), (x + w * 0.7, top + 4)], "#6E3A2E", 0))
    for k in range(1, 7):             # hiladas de teja
        t = k / 7
        ya = top - pico + pico * t
        out.append(line(x + w / 2 - (w / 2 + 34) * t, ya, x + w / 2 + (w / 2 + 34) * t, ya, 2, "#4E2A22"))
    out.append(poly([(x - 34, top + 4), (x + w / 2, top - pico), (x + w + 34, top + 4)], "none", 5))
    out += _ventana(x + w / 2 - 22, top - pico * 0.45, 44, 50, 3)
    out.append(rect(x + w * 0.68, top - pico * 0.75, 34, 90, "#8A7E70", 4))  # chimenea
    out.append(rect(x + w * 0.68 - 6, top - pico * 0.75 - 10, 46, 14, "#6E675C", 3))
    if cartel:                        # letrero de taberna con jarra
        bx, by = x + w + 14, y1 - 60
        out.append(path(f"M{f(bx)},{f(by)} L{f(bx+110)},{f(by)} M{f(bx)},{f(by+40)} L{f(bx+40)},{f(by)}", sw=6, stroke="#2A2522"))
        out.append(line(bx + 90, by, bx + 90, by + 22, 3))
        out.append(rect(bx + 50, by + 22, 80, 96, "#7A5A3C", 4, 6))
        out.append(path(f"M{f(bx+70)},{f(by+50)} L{f(bx+108)},{f(by+50)} L{f(bx+104)},{f(by+100)} L{f(bx+74)},{f(by+100)} Z",
                        "#B39A5E", 3))
        out.append(path(f"M{f(bx+106)},{f(by+60)} Q{f(bx+122)},{f(by+72)} {f(bx+105)},{f(by+86)}", sw=3))
    return out


def _medio(rng):
    g = ['<g id="medio">']
    for x, w, alto, cartel in ((-30, 430, 560, False), (420, 470, 600, True), (910, 430, 540, False),
                               (2420, 440, 560, False), (2880, 470, 600, True), (3370, 500, 570, False)):
        g += _casa(x, w, alto, rng, cartel)
    # barriles y cajas junto a las fachadas
    for bx in (300, 1260, 3700):
        g.append(rect(bx, 760, 70, 80, "#7A5A3C", 4, 10))
        g.append(line(bx, 780, bx + 70, 780, 3))
        g.append(line(bx, 820, bx + 70, 820, 3))
    # cadalso de madera (x 2500–2950, plataforma en y≈700)
    m, ms = "#6C513B", "#4C3C2C"
    for px in (2520, 2700, 2920):
        g.append(rect(px - 14, 700, 28, 190, m, 4))
        g.append(rect(px + 4, 700, 10, 190, ms, 0))
        g.append(rect(px - 14, 700, 28, 190, "none", 4))
    for a, b in ((2520, 2700), (2700, 2920)):
        g.append(path(f"M{a},{720} L{b},{870} M{b},{720} L{a},{870}", sw=16, stroke=TINTA))
        g.append(path(f"M{a},{720} L{b},{870} M{b},{720} L{a},{870}", sw=10, stroke=m))
    g.append(rect(2490, 690, 460, 34, "#826E50", 5))
    for k in range(9):
        g.append(line(2490 + k * 51, 690, 2490 + k * 51, 724, 2))
    g.append(rect(2490, 712, 460, 12, "#5C4733", 0))
    g.append(rect(2490, 690, 460, 34, "none", 5))
    # escalera
    g.append(path("M2440,890 L2520,700 M2480,890 L2560,700", sw=14, stroke=TINTA))
    g.append(path("M2440,890 L2520,700 M2480,890 L2560,700", sw=8, stroke=m))
    for k in range(1, 7):
        t = k / 7
        g.append(line(2440 + 80 * t, 890 - 190 * t, 2480 + 80 * t, 890 - 190 * t, 6))
    # tajo sobre el cadalso (sin sangre)
    g.append(rect(2770, 640, 80, 52, "#8A6A48", 4, 6))
    g.append(line(2780, 660, 2840, 660, 2))
    # pozo de piedra con polea (x≈3350)
    g.append(rect(3270, 770, 180, 110, "#9A9488", 5, 8))
    for k in range(3):
        g.append(line(3270, 790 + 30 * k, 3450, 790 + 30 * k, 2, "#5E5850"))
        for j in range(5):
            g.append(line(3290 + j * 36 + (18 if k % 2 else 0), 790 + 30 * k, 3290 + j * 36 + (18 if k % 2 else 0), 820 + 30 * k, 2, "#5E5850"))
    g.append(rect(3270, 770, 180, 110, "none", 5, 8))
    g.append(ellipse(3360, 772, 92, 16, "#2A2E33", 4))
    for px in (3282, 3438):
        g.append(rect(px - 9, 600, 18, 172, "#6C513B", 4))
    g.append(poly([(3240, 610), (3360, 540), (3480, 610)], "#8E4B3A", 5))
    g.append(line(3273, 640, 3447, 640, 8))
    g.append(circle(3360, 640, 16, "#8A6A48", 4))
    g.append(line(3360, 656, 3360, 730, 2))
    g.append(rect(3345, 730, 30, 30, "#7A5A3C", 3, 3))
    g.append("</g>")
    return g


def _primer_plano(rng):
    g = ['<g id="primer_plano">', rect(0, SUELO_Y, W, H - SUELO_Y, "#8A7E6E", 0)]
    y = SUELO_Y + 6
    fila = 0
    while y < H + 20:
        alto = 14 + fila * 4.2
        ancho = alto * 1.9
        sw = 2 if fila < 4 else (3 if fila < 8 else 4)
        x = -rng.uniform(0, ancho)
        while x < W + ancho:
            w = ancho * rng.uniform(0.8, 1.15)
            tono = rng.choice(["#968A78", "#8C806E", "#9E927F", "#857967"])
            g.append(path(roca(x + w / 2, y + alto / 2, w * 0.92, alto * 0.9, rng), tono, sw, stroke="#4A4238"))
            if fila >= 6 and rng.random() < 0.5:     # sombra dura abajo a la derecha del adoquín
                g.append(path(f"M{f(x+w*0.25)},{f(y+alto*0.78)} Q{f(x+w*0.6)},{f(y+alto*0.95)} {f(x+w*0.85)},{f(y+alto*0.6)}",
                              sw=2, stroke="#5E5448"))
            x += w
        y += alto * 0.95
        fila += 1
    g.append(line(0, SUELO_Y, W, SUELO_Y, 3, "#4A4238"))
    g.append("</g>")
    return g


def generar(semilla: int = 1578) -> str:
    rng = random.Random(semilla)
    cuerpo = _cielo(rng) + _fondo(rng) + _medio(rng) + _primer_plano(rng)
    return svg(W, H, cuerpo, "escenario: plaza · zonas_libres_x: 150-1500, 1700-2400, 3000-3300 · suelo_y: 900 · "
               "plaza de Núremberg s. XVI, día cubierto; generado por biblioteca/generadores/plaza.py")
