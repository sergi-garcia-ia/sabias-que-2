"""Cámara de montaje (receta de scripts/zoom_camara.py de la skill stickman-avanzado).

Zoom «in» ×1,055 con ease-in-out cúbica que termina al 70 % del plano y luego queda quieto; paneo opcional
con su propio tramo; zoom «out» 1,10→1,00 en pocos planos. Sin shake ni rotación.
Las coordenadas son del ESCENARIO (unidades del viewBox del SVG).
"""
from __future__ import annotations

from dataclasses import dataclass


def ease(x: float, tipo: str = "inout") -> float:
    x = min(max(x, 0.0), 1.0)
    if tipo == "linear":
        return x
    if tipo == "out":
        return 1 - (1 - x) ** 3
    if tipo == "in":
        return x ** 3
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def tramo(u: float, t0: float, t1: float, tipo: str) -> float:
    return 1.0 if t1 <= t0 else ease((u - t0) / (t1 - t0), tipo)


@dataclass
class Camara:
    cx0: float
    cy0: float
    ancho: float                 # ancho visible del escenario a zoom 1 (alto = ancho·9/16)
    cx1: float | None = None
    cy1: float | None = None
    zoom_inicio: float = 1.0
    zoom: float = 1.055
    fin: float = 0.70
    easing: str = "inout"
    pan_t: tuple[float, float] = (0.0, 0.7)
    pan_easing: str = "inout"
    aspecto: float = 16 / 9

    def ventana(self, u: float) -> tuple[float, float, float, float]:
        """(x0, y0, x1, y1) del escenario que se ve en la fracción u (0..1) del plano."""
        s = self.zoom_inicio + (self.zoom - self.zoom_inicio) * tramo(u, 0.0, self.fin, self.easing)
        p = tramo(u, self.pan_t[0], self.pan_t[1], self.pan_easing)
        cx1 = self.cx0 if self.cx1 is None else self.cx1
        cy1 = self.cy0 if self.cy1 is None else self.cy1
        cx = self.cx0 + (cx1 - self.cx0) * p
        cy = self.cy0 + (cy1 - self.cy0) * p
        w = self.ancho / s
        h = w / self.aspecto
        return cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2

    def quieta_desde(self) -> float:
        """Fracción del plano a partir de la cual la imagen ya no cambia."""
        z = self.fin if abs(self.zoom - self.zoom_inicio) > 1e-6 else 0.0
        hay_pan = (self.cx1 is not None and self.cx1 != self.cx0) or (self.cy1 is not None and self.cy1 != self.cy0)
        return max(z, self.pan_t[1] if hay_pan else 0.0)

    def region(self, limites: tuple[float, float, float, float] | None = None) -> tuple[float, float, float, float]:
        """Rectángulo del escenario que cubre todas las ventanas del plano (para renderizar el fotograma base)."""
        vs = [self.ventana(u) for u in (0.0, 0.25, 0.5, 0.75, 1.0)]
        x0, y0 = min(v[0] for v in vs), min(v[1] for v in vs)
        x1, y1 = max(v[2] for v in vs), max(v[3] for v in vs)
        return x0, y0, x1, y1

    def zoom_max(self) -> float:
        return max(self.zoom, self.zoom_inicio)


def ajustar(cam: Camara, ancho_esc: float, alto_esc: float) -> Camara:
    """Mete el encuadre dentro del escenario (sin salirse por los bordes en ningún momento del plano)."""
    h = cam.ancho / cam.aspecto
    if h > alto_esc:
        cam.ancho = alto_esc * cam.aspecto
        h = alto_esc
    cam.ancho = min(cam.ancho, ancho_esc)
    h = cam.ancho / cam.aspecto
    zmin = min(cam.zoom, cam.zoom_inicio)
    wv, hv = cam.ancho / zmin, h / zmin
    if wv > ancho_esc or hv > alto_esc:      # zoom «out» que se saldría: encoge el encuadre
        f = min(ancho_esc / wv, alto_esc / hv)
        cam.ancho *= f
        wv, hv = wv * f, hv * f

    def dentro(c, med, total):
        return min(max(c, med / 2), total - med / 2)

    cam.cx0, cam.cy0 = dentro(cam.cx0, wv, ancho_esc), dentro(cam.cy0, hv, alto_esc)
    if cam.cx1 is not None:
        cam.cx1 = dentro(cam.cx1, wv, ancho_esc)
    if cam.cy1 is not None:
        cam.cy1 = dentro(cam.cy1, hv, alto_esc)
    return cam
