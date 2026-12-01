"""Marca de agua quemada y metadatos del canal para el encode final.

La marca va en los píxeles (filtro drawtext de ffmpeg), no en una pista de
superposición que se pueda quitar. Alterna de posición cada cierto tiempo, con
un fundido corto, en un ciclo determinista por semilla del vídeo. Evita la zona
de subtítulos (abajo al centro) y el tercio inferior derecho (sello de lacre).

Uso típico: pipeline.exportacion.exportar() lo combina en la misma pasada que
los subtítulos quemados, si se piden.
"""
from __future__ import annotations

import hashlib
import random
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

# Valores por defecto de canales/<id>.yaml → marca_agua
POR_DEFECTO = {
    "activa": True,
    "texto": "",            # vacío = se usa el nombre del canal
    "intervalo_s": 30,      # base; el real se desvía un poco (sigue en 20–40 s)
    "opacidad": 0.30,       # 25–35 % recomendado
    "fundido_s": 0.5,
    "tamano_rel": 0.025,    # ~2,5 % de la altura del fotograma
    "margen_rel": 0.025,
}

INTERVALO_MIN_S = 20.0
INTERVALO_MAX_S = 40.0
OPACIDAD_MIN, OPACIDAD_MAX = 0.25, 0.35
# Reserva inferior para no pisar subtítulos (2 líneas + margen, estilo stickman ~64 px + texto).
RESERVA_SUBTITULOS_REL = 0.22

# Posiciones seguras: no abajo-centro (subtítulos) ni tercio inferior derecho (sello).
POSICIONES = ("arriba_izquierda", "arriba_derecha", "medio_izquierda", "medio_derecha_alto", "abajo_izquierda")

# Cinzel encaja con el estilo stickman; si no está, se busca en el sistema y luego DejaVu.
_FUENTES_CANDIDATAS = (
    RAIZ / "estilos" / "stickman" / "fuentes" / "Cinzel.ttf",
    Path("/usr/share/fonts/truetype/sand-box/google/Cinzel/Cinzel-VariableFont_wght.ttf"),
    Path("C:/Windows/Fonts/georgia.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"),
    Path("/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"),
)


class MarcaAguaInvalida(ValueError):
    """La configuración de marca_agua no es válida."""


def escapar_drawtext(texto: str) -> str:
    """Escapa un texto para usarlo en text='…' de drawtext."""
    return (
        texto.replace("\\", "\\\\")
        .replace("'", r"\'")
        .replace(":", r"\:")
        .replace("%", r"\%")
    )


def escapar_ruta_filtro(ruta: Path | str) -> str:
    """Ruta para fontfile=/subtitles= dentro de un grafo de filtros de ffmpeg."""
    s = Path(ruta).resolve().as_posix().replace("\\", "/")
    return s.replace("'", r"\'").replace(":", r"\:")


def semilla_numerica(semilla: str | int | None) -> int:
    """Entero estable a partir de un texto (no usa hash() de Python, que cambia entre procesos)."""
    if semilla is None:
        semilla = "0"
    if isinstance(semilla, int):
        return semilla & ((1 << 63) - 1)
    h = hashlib.sha256(str(semilla).encode("utf-8")).hexdigest()
    return int(h[:16], 16)


def fuente_por_defecto(ruta: str | Path | None = None) -> Path:
    """Fuente de la marca: la pedida, Cinzel del estilo stickman, o una serif del sistema."""
    candidatas = []
    if ruta:
        candidatas.append(Path(ruta))
    candidatas.extend(_FUENTES_CANDIDATAS)
    for p in candidatas:
        if p.is_file():
            return p
    raise FileNotFoundError(
        "No se encontró una fuente para la marca de agua (Cinzel o DejaVu/Liberation Serif)."
    )


def url_youtube(canal: dict) -> str:
    for clave in ("url_youtube", "youtube"):
        valor = (canal or {}).get(clave)
        if isinstance(valor, str) and valor.strip():
            return valor.strip()
    return ""


def resolver(canal: dict) -> dict:
    """Configuración efectiva de la marca, con avisos (p. ej. nombre del canal no confirmado)."""
    canal = canal or {}
    cruda = canal.get("marca_agua")
    if cruda is None:
        cruda = {}
    if not isinstance(cruda, dict):
        raise MarcaAguaInvalida("«marca_agua» debe ser un diccionario (clave: valor)")
    cfg = {**POR_DEFECTO, **{k: v for k, v in cruda.items() if v is not None}}
    avisos: list[str] = []
    nombre = str(canal.get("nombre") or "").strip()
    texto = str(cfg.get("texto") or "").strip() or nombre
    if not texto:
        raise MarcaAguaInvalida("No hay texto para la marca de agua (falta «marca_agua.texto» y «nombre» del canal)")
    if "nombre_confirmado" in cruda:
        confirmado = bool(cruda["nombre_confirmado"])
    else:
        # El canal stickman aún no tiene un nombre cerrado por Sergi.
        confirmado = canal.get("estilo") != "stickman"
    cfg["nombre_confirmado"] = confirmado
    if not confirmado:
        avisos.append(
            f"Canal{' stickman' if canal.get('estilo') == 'stickman' else ''} sin nombre confirmado; "
            f"se usa el nombre configurado «{nombre or texto}»."
        )
    cfg["texto"] = texto
    cfg["nombre"] = nombre or texto
    cfg["url_youtube"] = url_youtube(canal)
    cfg["avisos"] = avisos
    cfg["activa"] = bool(cfg.get("activa", True))
    cfg["intervalo_s"] = float(cfg["intervalo_s"])
    cfg["opacidad"] = float(cfg["opacidad"])
    cfg["fundido_s"] = float(cfg["fundido_s"])
    cfg["tamano_rel"] = float(cfg["tamano_rel"])
    cfg["margen_rel"] = float(cfg["margen_rel"])
    return cfg


def validar_bloque(datos, errores: list[str], origen: str = "marca_agua") -> None:
    """Añade fallos de validación a `errores` (para pipeline.canales.validar_canal)."""
    if datos is None:
        return
    if not isinstance(datos, dict):
        errores.append(f"«{origen}» debe ser un diccionario (clave: valor)")
        return
    if "activa" in datos and not isinstance(datos["activa"], bool):
        errores.append(f"«{origen}.activa» debe ser true o false")
    if "texto" in datos and not isinstance(datos["texto"], str):
        errores.append(f"«{origen}.texto» debe ser un texto")
    if "nombre_confirmado" in datos and not isinstance(datos["nombre_confirmado"], bool):
        errores.append(f"«{origen}.nombre_confirmado» debe ser true o false")
    if "fuente" in datos and datos["fuente"] is not None and (
        not isinstance(datos["fuente"], str) or not datos["fuente"].strip()
    ):
        errores.append(f"«{origen}.fuente» debe ser una ruta de fuente")
    for campo, lo, hi in (
        ("intervalo_s", 10, 60),
        ("opacidad", 0.05, 0.8),
        ("fundido_s", 0.1, 2.0),
        ("tamano_rel", 0.01, 0.08),
        ("margen_rel", 0.005, 0.08),
    ):
        if campo not in datos:
            continue
        v = datos[campo]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= float(v) <= hi:
            errores.append(f"«{origen}.{campo}» es «{v}»; debe ser un número entre {lo} y {hi}")


def _intervalos(duracion_s: float, intervalo: float, rng: random.Random,
                minimo: float = INTERVALO_MIN_S, maximo: float = INTERVALO_MAX_S) -> list[tuple[float, float]]:
    duracion_s = max(0.0, float(duracion_s))
    if duracion_s <= 0:
        return []
    base = min(maximo, max(minimo, float(intervalo)))
    if duracion_s <= minimo * 0.6:
        return [(0.0, duracion_s)]
    t, segs = 0.0, []
    while t < duracion_s - 0.01:
        d = min(maximo, max(minimo, base * rng.uniform(0.85, 1.15)))
        resto = duracion_s - t
        if resto <= maximo * 1.15:
            segs.append((round(t, 3), round(duracion_s, 3)))
            break
        t1 = t + d
        segs.append((round(t, 3), round(t1, 3)))
        t = t1
    if len(segs) >= 2 and (segs[-1][1] - segs[-1][0]) < 8:
        a, _ = segs[-2]
        segs[-2:] = [(a, segs[-1][1])]
    return segs


def xy_posicion(nombre: str, ancho: int, alto: int, tw: int, th: int,
                margen: int, reserva_subs: int) -> tuple[int, int]:
    """Esquina superior izquierda aproximada de la marca (para pruebas y zonas prohibidas)."""
    if nombre == "arriba_izquierda":
        return margen, margen
    if nombre == "arriba_derecha":
        return ancho - tw - margen, margen
    if nombre == "medio_izquierda":
        return margen, max(margen, (alto - th) // 2)
    if nombre == "medio_derecha_alto":
        return ancho - tw - margen, max(margen, int(alto * 0.28) - th // 2)
    if nombre == "abajo_izquierda":
        return margen, alto - th - reserva_subs
    raise ValueError(f"Posición de marca de agua desconocida: {nombre}")


def en_zona_prohibida(x: int, y: int, tw: int, th: int, ancho: int, alto: int) -> bool:
    """True si la caja invade el tercio inferior derecho o el centro inferior (subtítulos)."""
    cx = x + tw / 2
    if x + tw > ancho * (2 / 3) and y + th > alto * (2 / 3):
        return True
    # Franja central inferior (subtítulos centrados, ~78 % de ancho en stickman, aquí un tercio central).
    if y + th > alto * (1 - RESERVA_SUBTITULOS_REL) and ancho * 0.28 < cx < ancho * 0.72:
        return True
    return False


def expresiones_xy(nombre: str, margen: int, reserva_subs: int) -> tuple[str, str]:
    """Expresiones x/y de drawtext (tw/th/w/h los resuelve ffmpeg)."""
    m, r = int(margen), int(reserva_subs)
    if nombre == "arriba_izquierda":
        return str(m), str(m)
    if nombre == "arriba_derecha":
        return f"w-tw-{m}", str(m)
    if nombre == "medio_izquierda":
        return str(m), "(h-th)/2"
    if nombre == "medio_derecha_alto":
        return f"w-tw-{m}", f"{int(0.28 * 1000)}*h/1000-th/2"
    if nombre == "abajo_izquierda":
        return str(m), f"h-th-{r}"
    raise ValueError(f"Posición de marca de agua desconocida: {nombre}")


def programar(duracion_s: float, semilla: str | int | None, cfg: dict,
              ancho: int = 1920, alto: int = 1080) -> list[dict]:
    """Tramos (t0, t1, posición) deterministas para un vídeo. Misma semilla = mismo programa."""
    rng = random.Random(semilla_numerica(semilla))
    intervalo = float(cfg.get("intervalo_s", POR_DEFECTO["intervalo_s"]))
    segs = _intervalos(duracion_s, intervalo, rng)
    orden = list(POSICIONES)
    rng.shuffle(orden)
    tam = max(12, int(round(alto * float(cfg.get("tamano_rel", 0.025)))))
    # Anchura aproximada: ~0,55 em por carácter (Cinzel es ancha); solo para comprobar zonas.
    texto = str(cfg.get("texto") or "")
    tw = max(tam, int(len(texto) * tam * 0.55))
    th = int(tam * 1.25)
    margen = max(8, int(round(alto * float(cfg.get("margen_rel", 0.025)))))
    reserva = max(int(alto * RESERVA_SUBTITULOS_REL), th + margen)
    programa = []
    previa = None
    i = 0
    for t0, t1 in segs:
        # Elige la siguiente posición distinta y que no caiga en zona prohibida.
        elegida = None
        for k in range(len(orden)):
            cand = orden[(i + k) % len(orden)]
            if cand == previa and len(orden) > 1:
                continue
            x, y = xy_posicion(cand, ancho, alto, tw, th, margen, reserva)
            if not en_zona_prohibida(x, y, tw, th, ancho, alto):
                elegida = cand
                i = (i + k + 1) % len(orden)
                break
        if elegida is None:
            elegida = next(p for p in orden if p != previa) if previa in orden and len(orden) > 1 else orden[0]
            i += 1
        x, y = xy_posicion(elegida, ancho, alto, tw, th, margen, reserva)
        xe, ye = expresiones_xy(elegida, margen, reserva)
        programa.append({
            "t0": t0, "t1": t1, "posicion": elegida,
            "x": x, "y": y, "x_expr": xe, "y_expr": ye,
        })
        previa = elegida
    return programa


def _alpha(t0: float, t1: float, fundido: float) -> str:
    """Expresión alpha 0–1 con fundido de entrada y salida (comas escapadas para el grafo)."""
    d = t1 - t0
    f = min(float(fundido), max(0.05, d / 3))
    # if(lt(t-t0, f), (t-t0)/f, if(lt(t1-t, f), (t1-t)/f, 1))
    return (
        f"if(lt(t-{t0:.3f}\\,{f:.3f}),(t-{t0:.3f})/{f:.3f},"
        f"if(lt({t1:.3f}-t\\,{f:.3f}),({t1:.3f}-t)/{f:.3f},1))"
    )


def filtro_drawtext(cfg: dict, programa: list[dict], alto: int, fuente: Path | None = None) -> str:
    """Grafo de filtros drawtext (uno por tramo) listo para -vf. Cadena vacía si no hay marca."""
    if not cfg.get("activa", True) or not programa:
        return ""
    font = fuente_por_defecto(cfg.get("fuente") or fuente)
    fontfile = escapar_ruta_filtro(font)
    texto = escapar_drawtext(cfg["texto"])
    tam = max(12, int(round(alto * float(cfg.get("tamano_rel", 0.025)))))
    op = float(cfg.get("opacidad", 0.30))
    fundido = float(cfg.get("fundido_s", 0.5))
    # Crema del estilo, con un trazo de tinta para que se lea en papel claro y en noche.
    color = f"0xF5F2E6@{op:.3f}"
    borde = "0x030202@0.50"
    piezas = []
    for tramo in programa:
        t0, t1 = float(tramo["t0"]), float(tramo["t1"])
        piezas.append(
            "drawtext="
            f"fontfile='{fontfile}':"
            f"text='{texto}':"
            f"fontsize={tam}:"
            f"fontcolor={color}:"
            f"borderw=2:bordercolor={borde}:"
            f"x={tramo['x_expr']}:"
            f"y={tramo['y_expr']}:"
            f"enable='between(t,{t0:.3f},{t1:.3f})':"
            f"alpha='{_alpha(t0, t1, fundido)}'"
        )
    return ",".join(piezas)


def filtro_subtitulos(srt: Path) -> str:
    """Filtro subtitles= para quemar un .srt en la misma pasada que la marca."""
    ruta = escapar_ruta_filtro(srt)
    return f"subtitles='{ruta}'"


def filtro_video(cfg: dict, programa: list[dict], alto: int, srt: Path | None = None,
                 fuente: Path | None = None) -> str:
    """Grafo completo: subtítulos (opcional) + marca, en este orden, misma pasada."""
    partes = []
    if srt is not None:
        partes.append(filtro_subtitulos(Path(srt)))
    marca = filtro_drawtext(cfg, programa, alto, fuente=fuente)
    if marca:
        partes.append(marca)
    return ",".join(partes)


def argumentos_metadatos(canal: dict, titulo: str | None = None) -> list[str]:
    """Argumentos -metadata de ffmpeg: title, artist, copyright, comment."""
    cfg = resolver(canal)
    nombre = cfg["nombre"]
    titulo = (titulo or "").strip() or nombre
    commentario = nombre
    if cfg["url_youtube"]:
        commentario = f"{nombre} | {cfg['url_youtube']}"
    pares = [
        ("title", titulo),
        ("artist", nombre),
        ("copyright", f"© {nombre}"),
        ("comment", commentario),
    ]
    args: list[str] = []
    for clave, valor in pares:
        args.extend(["-metadata", f"{clave}={valor}"])
    return args


def validar_url_youtube(valor, errores: list[str], campo: str = "url_youtube") -> None:
    if valor is None or valor == "":
        return
    if not isinstance(valor, str) or not valor.strip():
        errores.append(f"«{campo}» debe ser una URL (texto)")
        return
    v = valor.strip()
    if not re.match(r"^https?://", v, re.I):
        errores.append(f"«{campo}» debe ser una URL que empiece por http:// o https://")
