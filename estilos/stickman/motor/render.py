"""Render del estilo stickman: plan de planos → fotogramas → ffmpeg (H.264, 30 fps, 1920×1080, sin audio).

Cada plano = escenario (SVG de la biblioteca) + actores (SVG de personaje con su cara) + rótulos fijos, dibujado
una sola vez como fotograma base a la resolución justa; luego la cámara (zoom ×1,055 en S hasta el 70 %, paneo)
recorta cada fotograma. Encima, sin zoom: cartelas con «pop», etiquetas de nombre y subtítulos.
Corte seco entre planos; fundido a negro solo entre bloques y al final.
"""
from __future__ import annotations

import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import yaml
from PIL import Image, ImageDraw

from . import svg as svgmod
from . import texto
from .camara import Camara, ajustar

RAIZ_ESTILO = Path(__file__).resolve().parent.parent
BIBLIOTECA = RAIZ_ESTILO / "biblioteca"
ANCLA_X, ANCLA_Y, ALTO_FIGURA = 400.0, 915.0, 855.0      # contrato de personajes (viewBox 800×1000)


def cargar_estilo(ruta: Path | None = None) -> dict:
    return yaml.safe_load((ruta or RAIZ_ESTILO / "estilo.yaml").read_text(encoding="utf-8"))


def ffmpeg() -> str:
    return "ffmpeg"


# ---------------------------------------------------------------- fotograma base de un plano

class Activos:
    def __init__(self, indice: list[dict], carpeta: Path | None = None):
        from . import biblioteca as _bib
        self.por_id = {a["id"]: a for a in indice}
        self.carpeta = Path(carpeta or _bib.CARPETA)       # se resuelve al crear (las pruebas cambian CARPETA)

    def texto(self, id_: str) -> str:
        if id_ not in self.por_id:
            raise KeyError(f"El activo «{id_}» no está en la biblioteca (biblioteca/indice.yaml)")
        return svgmod.leer(self.carpeta / self.por_id[id_]["archivo"])

    def tam(self, id_: str) -> tuple[float, float]:
        _, _, w, h = svgmod.viewbox(self.texto(id_))
        return w, h


def _con_viewbox(svg: str, x0: float, y0: float, w: float, h: float) -> str:
    svg = svgmod.RE_VIEWBOX.sub(f'viewBox="{x0:.2f} {y0:.2f} {w:.2f} {h:.2f}"', svg, count=1)
    svg = re.sub(r'(<svg\b[^>]*?)\swidth="[^"]*"', r"\1", svg, count=1)
    return re.sub(r'(<svg\b[^>]*?)\sheight="[^"]*"', r"\1", svg, count=1)


def punto(svg: str, id_: str) -> tuple[float, float] | None:
    m = re.search(rf'<circle\b[^>]*\bid="{re.escape(id_)}"[^>]*>', svg)
    if not m:
        return None
    t = m.group(0)
    cx, cy = re.search(r'cx="([-\d.]+)"', t), re.search(r'cy="([-\d.]+)"', t)
    return (float(cx.group(1)), float(cy.group(1))) if cx and cy else None


def rotulo(txt: str, cfg: dict) -> Image.Image:
    f = texto.fuente(cfg["fuente"], int(cfg.get("tam", 40)), "Bold")
    asc, desc = f.getmetrics()
    w, h = int(f.getlength(txt)) + 36, asc + desc + 18
    img = Image.new("RGBA", (w + 5, h + 5), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle((5, 5, w + 4, h + 4), fill=cfg.get("tinta", "#030202"))
    d.rectangle((0, 0, w - 1, h - 1), fill=cfg.get("papel", "#F5F2E6"), outline=cfg.get("tinta", "#030202"), width=3)
    d.text((18, 9), txt, font=f, fill=cfg.get("tinta", "#030202"))
    return img


@dataclass
class Base:
    imagen: Image.Image                     # RGB del fotograma base
    region: tuple[float, float, float, float]
    escala: float                           # px por unidad de escenario
    cam: Camara


def camara_de(plano: dict, cfg: dict, w_esc: float, h_esc: float) -> Camara:
    c = cfg["camara"]
    enc = plano.get("encuadre") or {}
    ancho = float(enc.get("ancho", min(w_esc, h_esc * 16 / 9)))
    pan = plano.get("pan") or {}
    tipo = plano.get("camara", "zoom")
    zoom_inicio, zoom = 1.0, float(plano.get("zoom", c["zoom"]))
    if tipo == "zoom_out":
        zoom_inicio, zoom = float(c.get("zoom_out_inicio", 1.10)), 1.0
    elif tipo == "clave":
        zoom = float(c.get("zoom_clave", 1.24))
    elif tipo == "pan":
        zoom = float(plano.get("zoom", 1.0))
    cam = Camara(cx0=float(enc.get("cx", w_esc / 2)), cy0=float(enc.get("cy", h_esc - ancho * 9 / 32)),
                 ancho=ancho, cx1=pan.get("cx"), cy1=pan.get("cy"), zoom_inicio=zoom_inicio, zoom=zoom,
                 fin=float(c.get("fin", 0.7)), easing=c.get("easing", "inout"),
                 pan_t=tuple(pan.get("t", (0.3, 0.8))), pan_easing=pan.get("easing", c.get("pan_easing", "inout")))
    return ajustar(cam, w_esc, h_esc)


RASTER = (".png", ".jpg", ".jpeg", ".webp")
_cache_raster: dict[tuple, Image.Image] = {}


def gradacion(img: Image.Image, g: dict | None) -> Image.Image:
    """Gradación global en frío (skill: la hora y el tono se cuentan con gradación global, nunca degradados):
    baja la saturación y tiñe sombras de azul pizarra y luces de gris niebla."""
    if not g:
        return img
    import numpy as np
    a = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
    lum = (0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2])[..., None]
    a = lum + (a - lum) * float(g.get("saturacion", 1.0))
    def hexa(h):
        h = h.lstrip("#")
        return np.array([int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)], dtype=np.float32)
    ks = float(g.get("fuerza_sombras", 0)) * (1 - lum) ** 2
    kl = float(g.get("fuerza_luces", 0)) * lum ** 2
    a = a * (1 - ks - kl) + hexa(g.get("tinte_sombras", "#1D2934")) * ks + hexa(g.get("tinte_luces", "#DADFE6")) * kl
    return Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype("uint8"))


def _raster(ruta: str, cfg: dict, graduar: bool = True) -> Image.Image:
    clave = (str(ruta), graduar)
    if clave not in _cache_raster:
        im = Image.open(ruta).convert("RGB")
        g = (cfg.get("ilustracion") or {}).get("gradacion") if graduar else None
        _cache_raster[clave] = gradacion(im, g)
    return _cache_raster[clave]


def ruta_raster(plano: dict, activos: Activos) -> str | None:
    if plano.get("imagen_archivo"):
        return plano["imagen_archivo"]
    a = activos.por_id.get(plano.get("escenario", ""))
    if a and str(a.get("archivo", "")).lower().endswith(RASTER):
        return str(activos.carpeta / a["archivo"])
    return None


def _base_raster(plano: dict, ruta: str, cfg: dict) -> Base:
    W = cfg["formato"]["ancho"]
    im = _raster(ruta, cfg, graduar=not plano.get("tarjeta"))
    w_esc, h_esc = im.size
    cam = camara_de(plano, cfg, w_esc, h_esc)
    x0, y0, x1, y1 = cam.region()
    escala = W * cam.zoom_max() / cam.ancho
    pw, ph = max(1, int(round((x1 - x0) * escala))), max(1, int(round((y1 - y0) * escala)))
    rec = im.crop((int(x0), int(y0), int(round(x1)), int(round(y1))))
    rec = rec.resize((pw, ph), Image.LANCZOS)
    img = rec.convert("RGBA")
    return Base(img.convert("RGB"), (x0, y0, x1, y1), escala, cam)


def fotograma_base(plano: dict, activos: Activos, cfg: dict) -> Base:
    W, H = cfg["formato"]["ancho"], cfg["formato"]["alto"]
    r = ruta_raster(plano, activos)
    if r:
        return _base_raster(plano, r, cfg)
    esc_svg = activos.texto(plano["escenario"])
    _, _, w_esc, h_esc = svgmod.viewbox(esc_svg)
    cam = camara_de(plano, cfg, w_esc, h_esc)
    x0, y0, x1, y1 = cam.region()
    escala = W * cam.zoom_max() / cam.ancho
    pw, ph = max(1, int(round((x1 - x0) * escala))), max(1, int(round((y1 - y0) * escala)))
    img = svgmod.a_imagen(_con_viewbox(esc_svg, x0, y0, x1 - x0, y1 - y0), pw, ph)
    for a in sorted(plano.get("actores") or [], key=lambda a: a.get("y", 0)):   # los de detrás primero
        t = svgmod.con_cara(activos.texto(a["id"]), a.get("cara"))
        k = float(a["alto"]) / ALTO_FIGURA * escala
        _, _, vw, vh = svgmod.viewbox(t)
        fig = svgmod.a_imagen(t, max(1, int(round(vw * k))), max(1, int(round(vh * k))))
        if a.get("voltear"):
            fig = fig.transpose(Image.FLIP_LEFT_RIGHT)
        px = (float(a["x"]) - x0) * escala - ANCLA_X * k
        py = (float(a["y"]) - y0) * escala - ANCLA_Y * k
        img.alpha_composite(fig, (int(round(px)), int(round(py))))
    for r in plano.get("rotulos") or []:
        p = punto(esc_svg, r["punto"]) if r.get("punto") else (r["x"], r["y"])
        if not p:
            continue
        im = rotulo(r["texto"], {**cfg["etiqueta"], "tam": int(r.get("tam", 38))})
        lado = r.get("lado", "derecha")
        px, py = (p[0] - x0) * escala, (p[1] - y0) * escala
        dx = {"derecha": 34, "izquierda": -34 - im.width, "arriba": -im.width / 2, "abajo": -im.width / 2}[lado]
        dy = {"derecha": -im.height / 2, "izquierda": -im.height / 2, "arriba": -46 - im.height, "abajo": 40}[lado]
        img.alpha_composite(im, (int(px + dx), int(py + dy)))
    return Base(img.convert("RGB"), (x0, y0, x1, y1), escala, cam)


def encuadrar(base: Base, u: float, W: int, H: int) -> Image.Image:
    vx0, vy0, vx1, vy1 = base.cam.ventana(u)
    x0, y0, _, _ = base.region
    s = base.escala
    caja = ((vx0 - x0) * s, (vy0 - y0) * s, (vx1 - x0) * s, (vy1 - y0) * s)
    return base.imagen.transform((W, H), Image.EXTENT, caja, resample=Image.BICUBIC)


def a_pantalla(base: Base, u: float, x: float, y: float, W: int) -> tuple[float, float]:
    vx0, vy0, vx1, _ = base.cam.ventana(u)
    k = W / (vx1 - vx0)
    return (x - vx0) * k, (y - vy0) * k


# ---------------------------------------------------------------- subtítulos

def leer_srt(ruta: Path) -> list[tuple[float, float, str]]:
    def seg(t: str) -> float:
        h, m, r = t.strip().split(":")
        s, ms = r.split(",")
        return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000

    out = []
    for bloque in re.split(r"\n\s*\n", ruta.read_text(encoding="utf-8").strip()):
        lineas = bloque.strip().splitlines()
        if len(lineas) >= 3 and "-->" in lineas[1]:
            a, b = lineas[1].split("-->")
            out.append((seg(a), seg(b), " ".join(l.strip() for l in lineas[2:])))
    return out


def recortar_subtitulos(subs, inicio: float, fin: float):
    """Subtítulos del tramo [inicio, fin], con los tiempos desplazados al corte."""
    return [(max(a, inicio) - inicio, min(b, fin) - inicio, t) for a, b, t in subs if b > inicio and a < fin]


# ---------------------------------------------------------------- render completo

def _brillo(img: Image.Image, k: float) -> Image.Image:
    if k >= 0.999:
        return img
    return Image.eval(img, lambda v: int(v * max(k, 0.0)))


POSICIONES_CARTELA = ("arriba_izq", "arriba_centro", "arriba_der")
MARGEN_CARTELA_X, Y_CARTELA = 90, 70


def caras_en_pantalla(plano: dict, base: Base, u: float, W: int) -> list[tuple[float, float, float, float]]:
    """Cajas (x0, y0, x1, y1) en pantalla de la cabeza de cada actor (1/4,5 superior de la figura, con margen)."""
    cajas = []
    for a in plano.get("actores") or []:
        alto = float(a["alto"])
        x, y = float(a["x"]), float(a["y"])
        ax0, ay0 = a_pantalla(base, u, x - alto * 0.13, y - alto * 1.04, W)
        ax1, ay1 = a_pantalla(base, u, x + alto * 0.13, y - alto + alto / 4.5, W)
        cajas.append((ax0, ay0, ax1, ay1))
    for x0, y0, x1, y1 in plano.get("caras") or []:       # caras declaradas (ilustraciones): en unidades de escena
        ax0, ay0 = a_pantalla(base, u, x0, y0, W)
        ax1, ay1 = a_pantalla(base, u, x1, y1, W)
        cajas.append((ax0, ay0, ax1, ay1))
    return cajas


def caja_cartela(pos: str, w: int, h: int, W: int) -> tuple[float, float, float, float]:
    m, y = MARGEN_CARTELA_X * W / 1920, Y_CARTELA * W / 1920
    x = {"arriba_izq": m, "arriba_der": W - m - w}.get(pos, (W - w) // 2)
    return x, y, x + w, y + h


def _choca(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def posicion_cartela(plano: dict, base: Base, w: int, h: int, W: int) -> tuple[str, bool]:
    """La cartela nunca tapa una cara: prueba la posición pedida y luego las otras (al inicio y al final del
    movimiento de cámara). Devuelve (posición, tapa_cara). Si ninguna libra, se queda la pedida y avisa."""
    pedida = (plano.get("cartela") or {}).get("pos", "arriba_centro")
    caras = caras_en_pantalla(plano, base, 0.0, W) + caras_en_pantalla(plano, base, 1.0, W)
    for pos in (pedida, *[q for q in POSICIONES_CARTELA if q != pedida]):
        if not any(_choca(caja_cartela(pos, w, h, W), c) for c in caras):
            return pos, False
    return pedida, True


def _pegar(fr: Image.Image, im: Image.Image, xy: tuple[int, int]) -> None:
    fr.paste(im, xy, im)            # fondo opaco: equivale a alpha_composite sin convertir el fotograma entero


def comando_ffmpeg(cfg: dict, salida: Path) -> list[str]:
    W, H, FPS = cfg["formato"]["ancho"], cfg["formato"]["alto"], int(cfg["formato"]["fps"])
    return [ffmpeg(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
            "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", str(cfg["formato"].get("crf", 18)),
            "-preset", cfg["formato"].get("preset", "medium"), "-movflags", "+faststart", "-an", str(salida)]


def eventos_sello(plan: dict) -> list[tuple[float, str]]:
    """(segundo global en que entra, variante) de cada sello del plan (columna `sello` de la tabla)."""
    return [(float(p["t0"]) + float(p.get("sello_t0") or 0.0), str(p["sello"]))
            for p in plan.get("planos") or [] if p.get("sello")]


def _render_tramo(plan: dict, ip0: int, ip1: int, salida: Path, activos: Activos, cfg: dict, subs, capturas: dict,
                  progreso=None) -> dict:
    """Codifica los planos [ip0, ip1) en `salida`. Cada plano es independiente (corte seco, fundidos locales)."""
    W, H, FPS = cfg["formato"]["ancho"], cfg["formato"]["alto"], int(cfg["formato"]["fps"])
    planos = plan["planos"]
    n_total = int(round(float(plan["duracion_s"]) * FPS))
    ritmo = cfg["ritmo"]
    n_fb = int(round(float(ritmo.get("fundido_bloque_s", 0.4)) * FPS))
    n_ff = int(round(float(ritmo.get("fundido_final_s", 1.2)) * FPS))
    cart_cfg, eti_cfg, sub_cfg = cfg["cartela"], cfg["etiqueta"], cfg["subtitulos"]
    enc = subprocess.Popen(comando_ffmpeg(cfg, salida), stdin=subprocess.PIPE)
    subs_img: dict[int, Image.Image] = {}
    from . import sello as sello_mod
    sellos = eventos_sello(plan)
    tiempos_base, n_frames, avisos = 0.0, 0, []
    try:
        for ip in range(ip0, ip1):
            p = planos[ip]
            f0, f1 = int(round(p["t0"] * FPS)), int(round(p["t1"] * FPS))
            if ip == len(planos) - 1:
                f1 = n_total
            n = max(1, f1 - f0)
            tb = time.time()
            base = fotograma_base(p, activos, cfg)
            tiempos_base += time.time() - tb
            quieta = base.cam.quieta_desde()
            fijo = None
            fin_bloque = ip + 1 < len(planos) and planos[ip + 1].get("bloque") != p.get("bloque")
            ini_bloque = ip > 0 and planos[ip - 1].get("bloque") != p.get("bloque")
            cart = None
            if p.get("cartela"):
                c = p["cartela"]
                im = texto.cartela(c["texto"], cart_cfg, W)
                pos, tapa = posicion_cartela(p, base, im.width, im.height, W)
                if tapa:
                    avisos.append(f"plano {p.get('id', ip)}: la cartela tapa una cara en todas las posiciones")
                cart = (im, c, pos)
            etis = [(texto.etiqueta(e["texto"], eti_cfg), e) for e in p.get("etiquetas") or []]
            for k in range(n):
                u = k / max(1, n - 1)
                if u >= quieta and fijo is not None:
                    fr = fijo.copy()
                else:
                    fr = encuadrar(base, u, W, H)
                    if u >= quieta:
                        fijo = fr.copy()
                if cart:
                    im, c, pos = cart
                    k_in = k - int(round(float(c.get("t0", 0.3)) * FPS))
                    k_out = int(round(float(c["t1"]) * FPS)) - int(round(float(c.get("t0", 0.3)) * FPS)) if c.get("t1") else None
                    st = texto.pop(im, k_in, int(cart_cfg.get("pop_fotogramas", 6)), k_out,
                                   int(cart_cfg.get("salida_fotogramas", 5)))
                    if st:
                        img, dy = st
                        x, y = caja_cartela(pos, im.width, im.height, W)[:2]
                        x -= (img.width - im.width) / 2
                        _pegar(fr, img, (int(x), int(y + dy - (img.height - im.height) / 2)))
                for im, e in etis:
                    k_in = k - int(round(float(e.get("t0", 0.4)) * FPS))
                    st = texto.pop(im, k_in, 6)
                    if st:
                        img, dy = st
                        if e.get("pos"):
                            ax, ay = a_pantalla(base, u, float(e["pos"][0]), float(e["pos"][1]), W)
                        else:
                            actor = (p.get("actores") or [])[int(e.get("actor", 0))]
                            ax, ay = a_pantalla(base, u, float(actor["x"]), float(actor["y"]) - float(actor["alto"]) * 1.02, W)
                        _pegar(fr, img, (int(ax - img.width / 2), int(max(10, ay - img.height + dy))))
                t_glob = (f0 + k) / FPS
                for j, (a, b, txt) in enumerate(subs):
                    if a <= t_glob < b:
                        if j not in subs_img:
                            subs_img[j] = texto.subtitulo(txt, sub_cfg, W)
                        si = subs_img[j]
                        _pegar(fr, si, ((W - si.width) // 2, H - int(sub_cfg.get("margen_inferior", 64)) - si.height))
                        break
                for ts, vs in sellos:                    # sello de lacre: encima de cartela, etiquetas y subtítulos
                    if 0.0 <= t_glob - ts < sello_mod.DURACION_S:
                        fr = sello_mod.superponer(fr, vs, t_glob - ts).convert("RGB")
                g = f0 + k
                brillo = 1.0
                if fin_bloque and k >= n - n_fb:
                    brillo = min(brillo, (n - k - 1) / max(1, n_fb))
                if ini_bloque and k < n_fb:
                    brillo = min(brillo, (k + 1) / max(1, n_fb))
                if g >= n_total - n_ff:
                    brillo = min(brillo, (n_total - g - 1) / max(1, n_ff))
                if g < n_fb:
                    brillo = min(brillo, (g + 1) / max(1, n_fb))
                fr = _brillo(fr, brillo)
                if g in capturas:
                    fr.save(capturas[g])
                enc.stdin.write(fr.tobytes())
                n_frames += 1
            if progreso:
                progreso(ip + 1, len(planos))
    finally:
        enc.stdin.close()
        enc.wait()
    if enc.returncode != 0:
        raise RuntimeError(f"ffmpeg ha fallado al codificar {salida}")
    return {"fotogramas": n_frames, "segundos_fotogramas_base": tiempos_base, "avisos": avisos}


def _trabajador(args) -> dict:
    plan, ip0, ip1, salida, indice, carpeta, cfg, subs, capturas = args
    return _render_tramo(plan, ip0, ip1, Path(salida), Activos(indice, Path(carpeta)), cfg, subs, capturas)


def repartir(plan: dict, n: int, fps: int) -> list[tuple[int, int]]:
    """Trozos contiguos de planos con un número de fotogramas parecido."""
    planos = plan["planos"]
    pesos = [max(1, int(round((p["t1"] - p["t0"]) * fps))) for p in planos]
    n = max(1, min(n, len(planos)))
    objetivo, trozos, ini, acum = sum(pesos) / n, [], 0, 0
    for i, w in enumerate(pesos):
        acum += w
        if acum >= objetivo * (len(trozos) + 1) and len(trozos) < n - 1 and i + 1 < len(planos):
            trozos.append((ini, i + 1))
            ini = i + 1
    trozos.append((ini, len(planos)))
    return trozos


def render(plan: dict, salida: Path, activos: Activos, cfg: dict, subtitulos=None, capturas=None,
           progreso=None, procesos: int | None = None) -> dict:
    """Escribe el vídeo sin audio en `salida`. capturas = {tiempo_s: ruta_png}. Devuelve métricas.

    `procesos` > 1 reparte los planos en tramos que se codifican en paralelo y se unen sin recodificar
    (concat de ffmpeg). Funciona igual en Windows (multiprocessing con «spawn»)."""
    import os
    FPS = int(cfg["formato"]["fps"])
    salida = Path(salida)
    salida.parent.mkdir(parents=True, exist_ok=True)
    caps = {int(round(t * FPS)): Path(p) for t, p in (capturas or {}).items()}
    subs = list(subtitulos or [])
    if procesos is None:
        procesos = int(cfg["formato"].get("procesos", 0)) or max(1, min(6, (os.cpu_count() or 2) - 1))
    t0 = time.time()
    trozos = repartir(plan, procesos, FPS)
    if len(trozos) == 1:
        r = _render_tramo(plan, 0, len(plan["planos"]), salida, activos, cfg, subs, caps, progreso)
        partes = [r]
    else:
        import multiprocessing as mp
        tmp = salida.with_name(salida.stem + ".tramos")
        tmp.mkdir(exist_ok=True)
        rutas = [tmp / f"tramo_{i:02d}.mp4" for i in range(len(trozos))]
        tareas = [(plan, a, b, str(rutas[i]), list(activos.por_id.values()), str(activos.carpeta), cfg, subs, caps)
                  for i, (a, b) in enumerate(trozos)]
        with mp.get_context("spawn").Pool(len(trozos)) as pool:
            partes = pool.map(_trabajador, tareas)
        lista = tmp / "lista.txt"
        lista.write_text("".join(f"file '{r.resolve().as_posix()}'\n" for r in rutas), encoding="utf-8")
        rr = subprocess.run([ffmpeg(), "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lista),
                             "-c", "copy", "-movflags", "+faststart", str(salida)], capture_output=True, text=True)
        if rr.returncode:
            raise RuntimeError(f"No se pudieron unir los tramos: {rr.stderr[-300:]}")
        for r in rutas:
            r.unlink(missing_ok=True)
        lista.unlink(missing_ok=True)
        tmp.rmdir()
    n = sum(p["fotogramas"] for p in partes)
    return {"fotogramas": n, "planos": len(plan["planos"]), "duracion_s": round(n / FPS, 3),
            "procesos": len(trozos), "segundos_render": round(time.time() - t0, 1),
            "segundos_fotogramas_base": round(sum(p["segundos_fotogramas_base"] for p in partes), 1),
            "avisos": [a for p in partes for a in p["avisos"]]}
