"""Sello de lacre: recurso visual recurrente del canal stickman.

Regla fija (docs/RECURSO_SELLO.md): se estampa, dura 2,5 s y se desvanece
como tinta que se seca. Dos variantes, sin texto: ``mentira`` (pluma tachada)
y ``giro`` (llave). El arte se construye en SVG/PIL, una sola vez; no hay API de pago.

Enganche previsto en la tabla de planos (una columna, sin tocar tabla.py aquí):
    sello: mentira|giro
El montaje, después de cartela, etiquetas y subtítulos quemados, llama a
``superponer(fotograma, variante, t)``. Antes de producir: ``validar_frecuencia(planos)``.
"""
from __future__ import annotations

import argparse
import math
import subprocess
import tempfile
import wave
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageFilter, ImageOps

from . import svg as svgkit

# ---------------------------------------------------------------- constantes (la regla no cambia de un vídeo a otro)

FPS = 30
DURACION_S = 2.5
ENTRADA_FOTOGRAMAS = 6
# Escala por fotograma de entrada: cae desde 1,4, pisa con un pequeño sobreimpulso y se queda en 1,0.
ESCALA_ENTRADA = (1.40, 1.18, 1.00, 0.94, 1.03, 1.00)
# El golpe cae en el fotograma 3 (cuando la escala pasa por debajo de 1,0).
FOTOGRAMA_GOLPE = 3
SACUDIDA_FOTOGRAMAS = 3
# Desplazamiento de la cámara a 1080 de alto, en los 3 fotogramas del golpe (x, y).
SACUDIDA_PX = ((6, -3), (-5, 4), (3, -2))
SALIDA_S = 0.6
FOTOGRAMAS_TOTAL = int(round(DURACION_S * FPS))          # 75
FOTOGRAMAS_SALIDA = int(round(SALIDA_S * FPS))            # 18
FOTOGRAMA_SALIDA = FOTOGRAMAS_TOTAL - FOTOGRAMAS_SALIDA   # 57

# Tamaño y sitio fijos, relativos al cuadro (1920×1080 de referencia).
DIAMETRO_FRACCION_ALTO = 0.22          # diámetro del disco de lacre (sin la sombra)
CENTRO_X_FRACCION = 0.82               # tercio inferior derecho
CENTRO_Y_FRACCION = 0.68
# Zona de subtítulos quemados (copia de estilo.yaml; no se lee de ahí para no competir con el otro ejecutor).
SUB_MARGEN_INFERIOR = 64
SUB_TAM = 50
SUB_MAX_LINEAS = 2
SUB_INTERLINEADO = 10
SUB_CONTORNO_PX = 5

INTERVALO_MIN_S = 90.0                 # como mucho un sello cada ~90 s
VARIANTES = ("mentira", "giro")

TINTA = "#030202"
SOMBRA_DURA = "#1A0C0A"
# Mentira: lacre rojo lacado, más vivo. Giro: carmesí más oscuro.
COLORES = {
    "mentira": {
        "lacre": "#C42B24",
        "lacre_sombra": "#8A1C18",
        "pozo": "#A8241F",
        "emblema": "#5C1410",
    },
    "giro": {
        "lacre": "#6E1520",
        "lacre_sombra": "#3F0C12",
        "pozo": "#5A111A",
        "emblema": "#23080A",
    },
}
TINTA_SECA = (0x3A, 0x22, 0x20)        # color al desaturar en la salida

# Lienzo del SVG (incluye la sombra dura desplazada).
SVG_TAM = 400
SVG_CX, SVG_CY = 184.0, 184.0
SVG_RADIO = 160.0
SVG_SOMBRA = (20.0, 22.0)
SVG_TRAZO = 8.0

SR = 48000
GOLPE_DUR_S = 0.22

CARPETA_MOTOR = Path(__file__).resolve().parent
CARPETA_ESTILO = CARPETA_MOTOR.parent
CARPETA_ACTIVOS = CARPETA_ESTILO / "biblioteca" / "sello"
REPO = CARPETA_ESTILO.parent.parent

FONDO_PREFERENTE = (
    REPO
    / "salida/prueba/2026-12-01_como-era-vivir-siendo-verdugo-en-la-edad-media"
    / "03_montaje/fotogramas/fotograma_050000ms.png"
)
FONDO_RESERVA = Path("/workspace/guiones/stickman_comparativa/b_chatgpt.png")
CARPETA_PREVIEW = Path("/workspace/guiones/sello_preview")


# ---------------------------------------------------------------- geometría del cuadro

def diametro_px(alto: int) -> int:
    return max(1, int(round(DIAMETRO_FRACCION_ALTO * alto)))


def centro_px(ancho: int, alto: int) -> tuple[int, int]:
    return (int(round(CENTRO_X_FRACCION * ancho)), int(round(CENTRO_Y_FRACCION * alto)))


def margen_subtitulos_superior(alto: int) -> int:
    """Y del borde superior de la zona reservada a los subtítulos quemados.

    Los valores de estilo.yaml están en px a 1080 de alto; aquí se escalan.
    """
    k = alto / 1080.0
    alto_bloque = k * (
        SUB_MARGEN_INFERIOR
        + SUB_MAX_LINEAS * SUB_TAM
        + max(0, SUB_MAX_LINEAS - 1) * SUB_INTERLINEADO
        + SUB_CONTORNO_PX
    )
    return int(alto - alto_bloque)


def caja_sello(ancho: int, alto: int) -> tuple[int, int, int, int]:
    """Caja del disco + sombra dura, en píxeles del cuadro."""
    d = diametro_px(alto)
    cx, cy = centro_px(ancho, alto)
    escala = d / (2 * SVG_RADIO)
    sx, sy = SVG_SOMBRA[0] * escala, SVG_SOMBRA[1] * escala
    # Los lóbulos y la gota se salen ~12 % del radio nominal; el trazo, medio grosor.
    radio = (d / 2) * 1.12
    extra = (SVG_TRAZO / 2) * escala + 1
    x0 = int(math.floor(cx - radio - extra))
    y0 = int(math.floor(cy - radio - extra))
    x1 = int(math.ceil(cx + radio + sx + extra))
    y1 = int(math.ceil(cy + radio + sy + extra))
    return x0, y0, x1, y1


def solapa_subtitulos(ancho: int, alto: int) -> bool:
    """True si la caja del sello invadiría la zona de subtítulos (no debe ocurrir)."""
    *_, y1 = caja_sello(ancho, alto)
    return y1 > margen_subtitulos_superior(alto)


# ---------------------------------------------------------------- arte SVG (una vez, reutilizable)

def _scallop(cx: float, cy: float, r: float, n: int = 14, prof: float = 0.13) -> str:
    """Borde de cera: lóbulos en arco circular (no dientes de engranaje) y una gota abajo."""
    a = r * prof * 1.25
    base = r - a * 0.50
    da = 2 * math.pi / n
    half = base * math.sin(da / 2)
    if half >= a * 0.98:
        a = half * 1.08
        half = base * math.sin(da / 2)
    h = math.sqrt(max(1e-6, a * a - half * half))
    rad_valley = base * math.cos(da / 2) - h
    partes: list[str] = []
    for i in range(n):
        mid_prev = (i - 0.5) * da
        mid_next = (i + 0.5) * da
        ang = i * da
        jitter = 1 + 0.03 * math.sin(i * 2.15 + 0.5)
        gota = 1 + 0.14 * math.exp(-((ang - math.pi / 2) / 0.4) ** 2)
        rv = rad_valley * jitter
        x0, y0 = cx + rv * math.cos(mid_prev), cy + rv * math.sin(mid_prev)
        x1, y1 = cx + rv * math.cos(mid_next), cy + rv * math.sin(mid_next)
        if i == 0:
            partes.append(f"M{x0:.2f},{y0:.2f}")
        # sweep=1: el arco exterior, el de la cera; el 0 dibujaría el valle invertido.
        partes.append(f"A{a * gota:.2f},{a * gota:.2f} 0 0 1 {x1:.2f},{y1:.2f}")
    return "".join(partes) + "Z"


def _pluma() -> str:
    """Pluma (cálamo y barba) en coordenadas locales, vertical, plumón arriba."""
    barba = (
        "M0,-96 C22,-88 34,-70 36,-48 C38,-28 28,-14 8,-10 L4,-8 L4,18 L-4,18 L-4,-8 L-8,-10 "
        "C-28,-14 -38,-28 -36,-48 C-34,-70 -22,-88 0,-96Z"
    )
    raquis = []
    for i, y in enumerate((-80, -68, -56, -44, -32, -20)):
        a = 26 - i * 2.2
        raquis.append(
            f'<path d="M0,{y} L{-a},{y + 10}" fill="none" stroke-width="2.2"/>'
        )
        raquis.append(
            f'<path d="M0,{y} L{a},{y + 10}" fill="none" stroke-width="2.2"/>'
        )
    return (
        f'<g id="emblema" transform="translate({SVG_CX:.1f},{SVG_CY:.1f}) rotate(-38)" '
        f'stroke="{TINTA}">'
        f'<path d="{barba}" stroke-width="4.4"/>'
        f'<path d="M0,-90 L0,16" fill="none" stroke-width="2.6"/>'
        + "".join(raquis)
        + '<path d="M-3.4,16 L-3.4,70 L3.4,70 L3.4,16Z" stroke-width="4.2"/>'
        + '<path d="M-6,70 L-2,70 L-2,84 L0,91 L2,84 L2,70 L6,70 L1.6,70 L1.6,80 L-1.6,80 L-1.6,70Z" stroke-width="4.2"/>'
        + '<path d="M-78,-18 L78,36" fill="none" stroke-width="11" stroke-linecap="round"/>'
        + "</g>"
    )


def _llave() -> str:
    """Llave de guardia medieval, silueta con ojal hueco (evenodd), sin texto."""
    # Ojal centrado en (0, -56): radio exterior 40, interior 21.
    ojal_ext = "M0,-96 A40,40 0 1 1 0,-16 A40,40 0 1 1 0,-96Z"
    ojal_int = "M0,-77 A21,21 0 1 0 0,-35 A21,21 0 1 0 0,-77Z"
    cuello = "M-16,-28 L16,-28 L16,-12 L-16,-12Z"
    vastago = "M-7,-12 L7,-12 L7,78 L-7,78Z"
    paleton = (
        "M7,48 L50,48 L50,86 L7,86 L7,74 L22,74 L22,68 L7,68 L7,62 L28,62 L28,56 L7,56Z"
    )
    d = ojal_ext + ojal_int + cuello + vastago + paleton
    return (
        f'<g id="emblema" transform="translate({SVG_CX:.1f},{SVG_CY:.1f})" stroke="{TINTA}">'
        f'<path fill-rule="evenodd" d="{d}" stroke-width="4.6"/>'
        f"</g>"
    )


def _grietas() -> str:
    """Grietas del golpe (solo mentira). Nacen en el borde y no tapan el emblema."""
    # Trazos quebrados, más finos que el contorno, en tinta.
    trazos = (
        f'<path d="M{SVG_CX + 118:.1f},{SVG_CY - 86:.1f} L{SVG_CX + 86:.1f},{SVG_CY - 58:.1f} '
        f'L{SVG_CX + 94:.1f},{SVG_CY - 40:.1f} L{SVG_CX + 62:.1f},{SVG_CY - 18:.1f}"/>',
        f'<path d="M{SVG_CX + 132:.1f},{SVG_CY + 28:.1f} L{SVG_CX + 100:.1f},{SVG_CY + 22:.1f} '
        f'L{SVG_CX + 88:.1f},{SVG_CY + 44:.1f} L{SVG_CX + 58:.1f},{SVG_CY + 36:.1f}"/>',
        f'<path d="M{SVG_CX - 40:.1f},{SVG_CY + 140:.1f} L{SVG_CX - 28:.1f},{SVG_CY + 108:.1f} '
        f'L{SVG_CX - 48:.1f},{SVG_CY + 92:.1f} L{SVG_CX - 22:.1f},{SVG_CY + 70:.1f}"/>',
        f'<path d="M{SVG_CX - 130:.1f},{SVG_CY - 20:.1f} L{SVG_CX - 100:.1f},{SVG_CY - 8:.1f} '
        f'L{SVG_CX - 108:.1f},{SVG_CY + 16:.1f} L{SVG_CX - 76:.1f},{SVG_CY + 8:.1f}"/>',
    )
    return (
        '<g id="grietas" fill="none" stroke="%s" stroke-width="3.4" '
        'stroke-linecap="round" stroke-linejoin="round">' % TINTA
        + "".join(trazos)
        + "</g>"
    )


def svg_sello(variante: str, grietas: bool | None = None) -> str:
    """SVG del sello (sin texto, sin degradados ni filtros). ``grietas`` solo afecta a mentira.

    Si ``grietas`` es None, mentira lleva grietas (el activo canónico, ya estampado).
    """
    v = normalizar_variante(variante)
    if grietas is None:
        grietas = v == "mentira"
    if v != "mentira":
        grietas = False
    col = COLORES[v]
    cuerpo = _scallop(SVG_CX, SVG_CY, SVG_RADIO)
    sombra = _scallop(SVG_CX + SVG_SOMBRA[0], SVG_CY + SVG_SOMBRA[1], SVG_RADIO)
    clip_id = f"cuerpo_{v}"
    # Faceta dura: un disco corrido hacia abajo-derecha, recortado al cuerpo (una sola sombra, sin difuminar).
    faceta = (
        f'<circle cx="{SVG_CX + 72:.1f}" cy="{SVG_CY + 86:.1f}" r="170" fill="{col["lacre_sombra"]}"/>'
    )
    emblema = _pluma() if v == "mentira" else _llave()
    anillo = (
        f'<circle cx="{SVG_CX}" cy="{SVG_CY}" r="108" fill="none" stroke="{TINTA}" '
        f'stroke-width="4.2"/>'
    )
    pozo = f'<circle cx="{SVG_CX}" cy="{SVG_CY}" r="118" fill="{col["pozo"]}"/>'
    g_grietas = _grietas() if grietas else '<g id="grietas" display="none"/>'
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SVG_TAM} {SVG_TAM}" width="{SVG_TAM}" height="{SVG_TAM}">
  <defs>
    <clipPath id="{clip_id}"><path d="{cuerpo}"/></clipPath>
  </defs>
  <g id="sello_{v}" fill="{col["emblema"]}" stroke="{TINTA}" stroke-width="{SVG_TRAZO}"
     stroke-linejoin="round" stroke-linecap="round">
    <path id="sombra_dura" d="{sombra}" fill="{SOMBRA_DURA}" stroke="none"/>
    <path id="cuerpo" d="{cuerpo}" fill="{col["lacre"]}"/>
    <g clip-path="url(#{clip_id})" stroke="none">{faceta}</g>
    <g stroke="none">{pozo}</g>
    {anillo}
    {emblema}
    {g_grietas}
  </g>
</svg>
"""


def normalizar_variante(valor: str) -> str:
    v = (valor or "").strip().lower()
    if v not in VARIANTES:
        raise ValueError(f"Variante de sello desconocida: {valor!r} (usa mentira o giro)")
    return v


# ---------------------------------------------------------------- imagen del sello

def _ancho_render(diametro: int) -> int:
    """Ancho del PNG para que el disco mida ``diametro`` píxeles."""
    return max(1, int(round(diametro * SVG_TAM / (2 * SVG_RADIO))))


@lru_cache(maxsize=16)
def imagen_sello(variante: str, diametro: int, grietas: bool | None = None) -> Image.Image:
    """PNG RGBA del sello, con el disco del diámetro pedido (la sombra va extra)."""
    v = normalizar_variante(variante)
    if grietas is None:
        grietas = v == "mentira"
    texto = svg_sello(v, grietas=grietas)
    avisos = svgkit.revisar(texto)
    if avisos:
        raise ValueError(f"El SVG del sello {v} rompe el estilo: {avisos}")
    return svgkit.a_imagen(texto, ancho=_ancho_render(diametro))


def punto_ancla(img: Image.Image) -> tuple[float, float]:
    """Píxel del centro del disco dentro de la imagen renderizada."""
    w, h = img.size
    return w * (SVG_CX / SVG_TAM), h * (SVG_CY / SVG_TAM)


# ---------------------------------------------------------------- tiempo (entrada, golpe, salida)

@dataclass(frozen=True)
class EstadoSello:
    visible: bool
    fotograma: int
    escala: float
    sacudida: tuple[int, int]      # desplazamiento de cámara en px a 1080 de alto
    grietas: bool
    progreso_salida: float         # 0 en el hold, 1 al apagarse del todo


def fotograma_de(t: float) -> int:
    """Índice de fotograma (0 … 74) para un t dentro del sello; fuera, -1 o TOTAL."""
    if t < 0:
        return -1
    return int(t * FPS + 1e-9)


def escala_entrada(fotograma: int) -> float:
    if fotograma < 0:
        return ESCALA_ENTRADA[0]
    if fotograma >= ENTRADA_FOTOGRAMAS:
        return 1.0
    return ESCALA_ENTRADA[fotograma]


def estado(t: float, variante: str = "mentira") -> EstadoSello:
    """Estado del overlay en el instante ``t`` (0 = primer fotograma en pantalla)."""
    v = normalizar_variante(variante)
    fi = fotograma_de(t)
    if fi < 0 or fi >= FOTOGRAMAS_TOTAL or t >= DURACION_S:
        return EstadoSello(False, fi, 1.0, (0, 0), v == "mentira", 1.0)
    escala = escala_entrada(fi)
    sac = (0, 0)
    if FOTOGRAMA_GOLPE <= fi < FOTOGRAMA_GOLPE + SACUDIDA_FOTOGRAMAS:
        sac = SACUDIDA_PX[fi - FOTOGRAMA_GOLPE]
    grietas = v == "mentira" and fi >= FOTOGRAMA_GOLPE
    if fi >= FOTOGRAMA_SALIDA:
        progreso = (t - (DURACION_S - SALIDA_S)) / SALIDA_S
    else:
        progreso = 0.0
    return EstadoSello(True, fi, escala, sac, grietas, float(min(1.0, max(0.0, progreso))))


# ---------------------------------------------------------------- disolución «tinta que se seca»

def _ruido(h: int, w: int, semilla: int, octavas: int = 4) -> np.ndarray:
    rng = np.random.default_rng(semilla)
    acc = np.zeros((h, w), dtype=np.float32)
    total = 0.0
    amp = 1.0
    for o in range(octavas):
        sh = max(2, h // (2 ** (octavas - 1 - o)))
        sw = max(2, w // (2 ** (octavas - 1 - o)))
        small = rng.random((sh, sw), dtype=np.float32)
        capa = np.array(
            Image.fromarray((small * 255).astype(np.uint8)).resize((w, h), Image.BILINEAR),
            dtype=np.float32,
        ) / 255.0
        acc += amp * capa
        total += amp
        amp *= 0.5
    return acc / total


@lru_cache(maxsize=8)
def _ruido_cached(h: int, w: int, semilla: int) -> np.ndarray:
    return _ruido(h, w, semilla)


def disolver_tinta(im: Image.Image, progreso: float, semilla: int = 17) -> Image.Image:
    """Desatura, oscurece y come el sello con una máscara de ruido (sin desenfoque gaussiano)."""
    if progreso <= 0:
        return im
    p = float(min(1.0, max(0.0, progreso)))
    rgba = np.array(im.convert("RGBA"), dtype=np.float32)
    h, w = rgba.shape[:2]
    ruido = _ruido_cached(h, w, semilla)
    # El umbral sube con p: primero se van los bordes «porosos», luego el centro.
    # Banda suave de 0,16 para que no parpadee a 30 fps.
    umbral = 0.08 + 1.05 * p
    borde = 0.16
    fade = np.clip((umbral - ruido) / borde, 0.0, 1.0)
    # Sangrado: el agujero se ensancha un poco (tinta que cunde por el papel).
    radio = 1 + 2 * int(round(3 * p))
    if radio % 2 == 0:
        radio += 1
    fade_img = Image.fromarray((fade * 255).astype(np.uint8))
    fade_img = fade_img.filter(ImageFilter.MaxFilter(size=radio))
    fade = np.array(fade_img, dtype=np.float32) / 255.0
    # Desaturar hacia el marrón de tinta seca y bajar el alfa (más rápido al final).
    rgb = rgba[:, :, :3]
    gris = rgb.mean(axis=2, keepdims=True)
    tinta = np.array(TINTA_SECA, dtype=np.float32).reshape(1, 1, 3)
    desat = 0.35 * p + 0.65 * p * p
    rgb = rgb * (1 - desat) + (0.45 * gris + 0.55 * tinta) * desat
    # Oscurece un poco al secarse.
    rgb *= 1.0 - 0.25 * p
    alfa_global = (1.0 - p) ** 1.35
    alfa = rgba[:, :, 3] * (1.0 - 0.92 * fade) * alfa_global
    out = np.empty_like(rgba, dtype=np.uint8)
    out[:, :, :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    out[:, :, 3] = np.clip(alfa, 0, 255).astype(np.uint8)
    return Image.fromarray(out)


# ---------------------------------------------------------------- composición sobre un fotograma

def _sacudida_en_cuadro(sac: tuple[int, int], alto: int) -> tuple[int, int]:
    k = alto / 1080.0
    return int(round(sac[0] * k)), int(round(sac[1] * k))


def _desplazar(im: Image.Image, dx: int, dy: int) -> Image.Image:
    """Mueve el cuadro entero (sacudida de cámara) rellenando el borde con el propio borde."""
    if dx == 0 and dy == 0:
        return im
    # ImageChops.offset envuelve; después pintamos los márgenes con una franja del borde.
    base = ImageChops.offset(im, dx, dy)
    w, h = im.size
    if dx > 0:
        tira = im.crop((0, 0, 1, h)).resize((dx, h), Image.NEAREST)
        base.paste(tira, (0, 0))
    elif dx < 0:
        tira = im.crop((w - 1, 0, w, h)).resize((-dx, h), Image.NEAREST)
        base.paste(tira, (w + dx, 0))
    if dy > 0:
        tira = base.crop((0, 0, w, 1)).resize((w, dy), Image.NEAREST)
        base.paste(tira, (0, 0))
    elif dy < 0:
        tira = base.crop((0, h - 1, w, h)).resize((w, -dy), Image.NEAREST)
        base.paste(tira, (0, h + dy))
    return base


def superponer(
    fotograma: Image.Image,
    variante: str,
    t: float,
    *,
    ancho: int | None = None,
    alto: int | None = None,
) -> Image.Image:
    """Pega el sello en el fotograma en el instante ``t`` (segundos desde que entra).

    El fotograma debería llevar ya cartela, etiquetas y subtítulos quemados.
    Si ``t`` está fuera de [0, 2,5), se devuelve el fotograma (con posible sacudida nula).
    """
    v = normalizar_variante(variante)
    fr = fotograma.convert("RGBA") if fotograma.mode != "RGBA" else fotograma.copy()
    W, H = ancho or fr.size[0], alto or fr.size[1]
    if fr.size != (W, H):
        fr = fr.resize((W, H), Image.LANCZOS)
    est = estado(t, v)
    if not est.visible:
        return fr
    sello = imagen_sello(v, diametro_px(H), grietas=est.grietas)
    if est.escala != 1.0:
        nw = max(1, int(round(sello.size[0] * est.escala)))
        nh = max(1, int(round(sello.size[1] * est.escala)))
        sello = sello.resize((nw, nh), Image.LANCZOS)
    if est.progreso_salida > 0:
        sello = disolver_tinta(sello, est.progreso_salida, semilla=17 if v == "mentira" else 23)
    cx, cy = centro_px(W, H)
    ax, ay = punto_ancla(sello)
    x = int(round(cx - ax))
    y = int(round(cy - ay))
    fr.alpha_composite(sello, (x, y))
    dx, dy = _sacudida_en_cuadro(est.sacudida, H)
    if dx or dy:
        fr = _desplazar(fr, dx, dy)
    return fr


# ---------------------------------------------------------------- frecuencia

def _t0_plano(p: dict) -> float:
    for k in ("t0", "t_inicio", "inicio", "start"):
        if k in p and p[k] is not None and p[k] != "":
            return float(p[k])
    return 0.0


def _variante_plano(p: dict) -> str | None:
    raw = p.get("sello")
    if raw is None:
        return None
    s = str(raw).strip().lower()
    if s in ("", "ninguno", "none", "no", "0"):
        return None
    return s


def validar_frecuencia(planos: list[dict]) -> list[str]:
    """Avisos si se rompe la regla: nunca en dos planos seguidos, mínimo 90 s entre sellos.

    Cada plano es un dict con ``sello`` (mentira|giro|vacío) y ``t0`` en segundos
    (inicio del plano en el vídeo). Opcional: ``id`` para el mensaje.
    """
    avisos: list[str] = []
    usos: list[tuple[int, float, str, str]] = []
    for i, p in enumerate(planos):
        v = _variante_plano(p)
        if v is None:
            continue
        etiqueta = str(p.get("id", i))
        if v not in VARIANTES:
            avisos.append(
                f"plano {etiqueta}: sello={v!r} no vale (usa mentira, giro o vacío)"
            )
            continue
        usos.append((i, _t0_plano(p), v, etiqueta))
    for k, (i, t0, v, etiqueta) in enumerate(usos):
        if k == 0:
            continue
        i_ant, t_ant, v_ant, et_ant = usos[k - 1]
        if i == i_ant + 1:
            avisos.append(
                f"planos {et_ant} y {etiqueta}: el sello no puede ir en dos planos consecutivos"
            )
        dt = t0 - t_ant
        if dt < INTERVALO_MIN_S - 1e-6:
            avisos.append(
                f"planos {et_ant} y {etiqueta}: solo {dt:.1f} s entre sellos "
                f"(mínimo {INTERVALO_MIN_S:.0f} s)"
            )
    return avisos


# ---------------------------------------------------------------- audio del golpe (síntesis local, nada de bancos)

def _paso_bajo(x: np.ndarray, corte: float) -> np.ndarray:
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    X *= 1 / np.sqrt(1 + (f / max(corte, 1.0)) ** 4)
    return np.fft.irfft(X, len(x))


def sintetizar_golpe(variante: str) -> np.ndarray:
    """Golpe corto de estampación, determinista. Mentira es más seco; giro, más grave."""
    v = normalizar_variante(variante)
    rng = np.random.default_rng(11 if v == "mentira" else 23)
    n = int(GOLPE_DUR_S * SR)
    t = np.arange(n) / SR
    if v == "giro":
        f0, f1, decay = 108.0, 40.0, 13.0
        ruido_amt, corte, ruido_dec = 0.32, 1100.0, 32.0
        click = 0.18
    else:
        f0, f1, decay = 155.0, 52.0, 18.0
        ruido_amt, corte, ruido_dec = 0.52, 2600.0, 48.0
        click = 0.34
    freq = f1 + (f0 - f1) * np.exp(-t * 22)
    fase = 2 * np.pi * np.cumsum(freq) / SR
    x = np.sin(fase) * np.exp(-t * decay)
    x += 0.55 * np.sin(2 * np.pi * (48 if v == "giro" else 62) * t) * np.exp(-t * 20)
    x += ruido_amt * _paso_bajo(rng.standard_normal(n), corte) * np.exp(-t * ruido_dec)
    x += click * rng.standard_normal(n) * np.exp(-t * 130)
    pico = float(np.max(np.abs(x))) or 1.0
    x = (x / pico * 0.86).astype(np.float32)
    return np.stack([x, x], axis=1)


def guardar_wav(ruta: Path, x: np.ndarray, sr: int = SR) -> Path:
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    x16 = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(ruta), "wb") as w:
        w.setnchannels(x.shape[1] if x.ndim == 2 else 1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(x16.tobytes())
    return ruta


def pista_preview(duracion_s: float, t_golpe: float, variante: str) -> np.ndarray:
    n = int(round(duracion_s * SR))
    pista = np.zeros((n, 2), dtype=np.float32)
    golpe = sintetizar_golpe(variante)
    i = int(round(t_golpe * SR))
    if i < 0:
        golpe, i = golpe[-i:], 0
    j = min(n, i + len(golpe))
    if i < n and j > i:
        pista[i:j] += golpe[: j - i]
    return np.clip(pista, -1, 1)


# ---------------------------------------------------------------- activos reutilizables y previews

def escribir_activos(carpeta: Path | None = None, diametro_png: int = 800) -> dict[str, Path]:
    """Escribe SVG, PNG transparentes y WAV del golpe en la biblioteca."""
    dest = Path(carpeta) if carpeta else CARPETA_ACTIVOS
    dest.mkdir(parents=True, exist_ok=True)
    rutas: dict[str, Path] = {}
    for v in VARIANTES:
        svg_path = dest / f"{v}.svg"
        svg_path.write_text(svg_sello(v), encoding="utf-8")
        rutas[f"{v}.svg"] = svg_path
        png = imagen_sello(v, diametro_png, grietas=(v == "mentira"))
        png_path = dest / f"{v}.png"
        png.save(png_path)
        rutas[f"{v}.png"] = png_path
        wav_path = guardar_wav(dest / f"golpe_{v}.wav", sintetizar_golpe(v))
        rutas[f"golpe_{v}.wav"] = wav_path
    # Mentira también se guarda sin grietas, por si el montaje quiere el fotograma previo al golpe.
    (dest / "mentira_sin_grietas.svg").write_text(svg_sello("mentira", grietas=False), encoding="utf-8")
    rutas["mentira_sin_grietas.svg"] = dest / "mentira_sin_grietas.svg"
    return rutas


def cargar_fondo(ruta: Path | None = None, tam: tuple[int, int] = (1920, 1080)) -> Image.Image:
    candidatos = [p for p in (ruta, FONDO_PREFERENTE, FONDO_RESERVA) if p]
    for p in candidatos:
        if p and Path(p).is_file():
            im = Image.open(p).convert("RGB")
            if im.size != tam:
                im = ImageOps.fit(im, tam, method=Image.LANCZOS, centering=(0.5, 0.55))
            return im
    raise FileNotFoundError("No hay fotograma de fondo para el preview del sello")


def render_preview(
    variante: str,
    salida: Path,
    *,
    fondo: Image.Image | None = None,
    duracion_s: float = 5.5,
    t_entrada: float = 1.0,
    still: Path | None = None,
    still_en_plano: Path | None = None,
) -> Path:
    """MP4 de 5–6 s: el plano, el sello (2,5 s con golpe) y la disolución. 30 fps, 1920×1080."""
    v = normalizar_variante(variante)
    salida = Path(salida)
    salida.parent.mkdir(parents=True, exist_ok=True)
    if fondo is None:
        fondo = cargar_fondo()
    W, H, fps = 1920, 1080, FPS
    if fondo.size != (W, H):
        fondo = ImageOps.fit(fondo.convert("RGB"), (W, H), method=Image.LANCZOS)
    n = int(round(duracion_s * fps))
    t_golpe = t_entrada + FOTOGRAMA_GOLPE / FPS
    if still:
        imagen_sello(v, 800, grietas=(v == "mentira")).save(still)
    if still_en_plano:
        # Un fotograma del hold (ya estampado, antes de la salida).
        t_hold = t_entrada + (FOTOGRAMA_GOLPE + SACUDIDA_FOTOGRAMAS + 4) / FPS
        superponer(fondo, v, t_hold - t_entrada).convert("RGB").save(still_en_plano)

    with tempfile.TemporaryDirectory(prefix="sello_preview_") as tmp:
        wav = Path(tmp) / "pista.wav"
        guardar_wav(wav, pista_preview(duracion_s, t_golpe, v))
        cmd = [
            "ffmpeg", "-v", "error", "-y",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
            "-i", str(wav),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "medium",
            "-c:a", "aac", "-b:a", "160k",
            "-movflags", "+faststart", "-shortest",
            str(salida),
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        try:
            for i in range(n):
                t = i / fps
                fr = superponer(fondo, v, t - t_entrada)
                proc.stdin.write(fr.convert("RGB").tobytes())
        finally:
            proc.stdin.close()
            rc = proc.wait()
        if rc:
            raise RuntimeError(f"ffmpeg falló al codificar {salida}")
    return salida


def generar_previews(carpeta: Path | None = None) -> dict[str, Path]:
    dest = Path(carpeta) if carpeta else CARPETA_PREVIEW
    dest.mkdir(parents=True, exist_ok=True)
    fondo = cargar_fondo()
    rutas: dict[str, Path] = {}
    for v in VARIANTES:
        rutas[f"{v}.mp4"] = render_preview(
            v,
            dest / f"sello_{v}.mp4",
            fondo=fondo,
            still=dest / f"sello_{v}.png",
            still_en_plano=dest / f"sello_{v}_en_plano.png",
        )
        rutas[f"{v}.png"] = dest / f"sello_{v}.png"
        rutas[f"{v}_en_plano.png"] = dest / f"sello_{v}_en_plano.png"
    return rutas


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Sello de lacre del canal stickman: activos y previews.")
    p.add_argument("--activos", action="store_true", help="Escribe SVG/PNG/WAV en biblioteca/sello/")
    p.add_argument("--preview", action="store_true", help="Renderiza los MP4 de muestra")
    p.add_argument("--carpeta-preview", type=Path, default=CARPETA_PREVIEW)
    args = p.parse_args(argv)
    if not args.activos and not args.preview:
        args.activos = args.preview = True
    if args.activos:
        r = escribir_activos()
        print("activos:")
        for k, path in r.items():
            print(f"  {k}: {path}")
    if args.preview:
        r = generar_previews(args.carpeta_preview)
        print("previews:")
        for k, path in r.items():
            print(f"  {k}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
