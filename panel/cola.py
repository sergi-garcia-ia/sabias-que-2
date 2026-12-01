"""Lógica del panel (sin HTTP): canales, vídeos de salida/ y en qué etapa está cada uno.

No genera contenido ni gasta nada: solo lee estado.json y crea carpetas con crear_carpeta_video.
"""
import json
import os
from pathlib import Path

import pipeline.video as video
from pipeline.canales import cargar_canal, listar_canales

# Etapas de la cola -> pasos de estado.json que tienen que estar hechos.
ETAPAS = (
    ("guion", "Guion", ("guion",)),
    ("verificacion", "Verificación", ("verificacion",)),
    ("voz", "Voz", ("audio",)),
    ("montaje", "Montaje", ("montaje", "video")),
    ("publicacion", "Miniatura / ficha", ("miniatura", "ficha", "subtitulos")),
)
LISTO = "listo"
NOMBRES = {clave: nombre for clave, nombre, _ in ETAPAS} | {LISTO: "Listo"}
ETAPAS_SIN_HERRAMIENTA = {"montaje"}  # aún no hay comando en el pipeline


def canales() -> list[dict]:
    """Todos los canales (sin _plantilla). Un canal con errores sale con «error» en vez de romper el panel."""
    salida = []
    for cid in listar_canales():
        try:
            c = cargar_canal(cid)
            salida.append({"id": cid, "nombre": c.get("nombre", cid), "idioma": c.get("idioma", ""),
                           "nicho": c.get("nicho", ""), "estilo": c.get("estilo", ""),
                           "duracion": (c.get("reglas") or {}).get("duracion_objetivo") or "", "error": None})
        except Exception as e:  # noqa: BLE001 - se enseña en el panel
            salida.append({"id": cid, "nombre": cid, "idioma": "", "nicho": "", "estilo": "",
                           "duracion": "", "error": str(e)})
    return salida


def estado_etapas(pasos: dict, pendiente_importar: dict | None = None) -> list[dict]:
    """Para cada etapa: «hecho», «error» o «pendiente» (+ motivos si hay error)."""
    resultado = []
    for clave, nombre, nombres_pasos in ETAPAS:
        datos = [pasos.get(p) or {} for p in nombres_pasos]
        motivos = [m for d in datos if d.get("error") for m in (d.get("motivos") or ["error"])]
        if pendiente_importar and "miniatura" in nombres_pasos:
            estado = "pendiente"
        elif all(d.get("hecho") for d in datos):
            estado = "hecho"
        elif motivos:
            estado = "error"
        else:
            estado = "pendiente"
        resultado.append({"clave": clave, "nombre": nombre, "estado": estado, "motivos": motivos})
    return resultado


def etapa_actual(etapas: list[dict]) -> str:
    """Primera etapa no terminada; «listo» si están todas."""
    for e in etapas:
        if e["estado"] != "hecho":
            return e["clave"]
    return LISTO


def videos() -> list[dict]:
    """Todos los vídeos de salida/<canal>/<carpeta>/estado.json, el más nuevo primero."""
    lista = []
    raiz = Path(video.CARPETA_SALIDA)
    for archivo in raiz.glob("*/*/estado.json"):
        carpeta = archivo.parent
        try:
            est = video.leer_estado(carpeta)
        except (OSError, ValueError) as e:
            lista.append({"canal": carpeta.parent.name, "titulo": carpeta.name, "carpeta": carpeta,
                          "creado": "", "etapas": [], "actual": "error", "minutos": None,
                          "error": f"estado.json ilegible: {e}", "cola": {}, "coste": None})
            continue
        etapas = estado_etapas(est.get("pasos") or {}, est.get("pendiente_importar"))
        lista.append({"canal": est.get("canal", carpeta.parent.name), "titulo": est.get("titulo", carpeta.name),
                      "carpeta": carpeta, "creado": est.get("creado", ""), "etapas": etapas,
                      "actual": etapa_actual(etapas), "minutos": est.get("minutos_objetivo"), "error": None,
                      "cola": est.get("panel") or {}, "coste": _coste_guardado(carpeta)})
    lista.sort(key=lambda v: (v["creado"], str(v["carpeta"])), reverse=True)
    return lista


def _coste_guardado(carpeta: Path) -> str | None:
    """Total corto de costes.json (lo escribe cada paso al terminar). None si aún no hay."""
    from pipeline import costes
    try:
        datos = json.loads((Path(carpeta) / "costes.json").read_text(encoding="utf-8"))
        return costes.total_corto(datos)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def crear_video(canal_id: str, titulo: str, minutos: str | float | None = None) -> Path:
    """Crea solo la carpeta y su estado.json (no gasta). Los minutos, si se dan, se guardan en estado.json."""
    if canal_id not in listar_canales():
        raise ValueError(f"El canal «{canal_id}» no existe")
    mins = None
    if minutos not in (None, ""):
        try:
            mins = float(str(minutos).replace(",", "."))
        except ValueError:
            raise ValueError("La duración debe ser un número de minutos (p. ej. 5)") from None
        if not 0 < mins <= 120:
            raise ValueError("La duración debe estar entre 0 y 120 minutos")
    carpeta = video.crear_carpeta_video(canal_id, titulo)
    if mins is not None:
        est = video.leer_estado(carpeta)
        est["minutos_objetivo"] = mins
        video._guardar_estado(carpeta, est)
    return carpeta


def carpeta_de_id(vid: str) -> Path:
    """«<canal>/<carpeta>» -> ruta dentro de salida/, sin dejar salir de ella."""
    raiz = Path(video.CARPETA_SALIDA).resolve()
    partes = [p for p in (vid or "").split("/") if p]
    if len(partes) != 2 or any(p in (".", "..") or "\\" in p for p in partes):
        raise ValueError("Vídeo no válido")
    carpeta = (raiz / partes[0] / partes[1]).resolve()
    if carpeta.parent.parent != raiz or not (carpeta / "estado.json").is_file():
        raise ValueError("Ese vídeo no existe")
    return carpeta


def id_video(carpeta: Path) -> str:
    return f"{Path(carpeta).parent.name}/{Path(carpeta).name}"


def _python() -> str:
    return r".venv\Scripts\python" if os.name == "nt" else ".venv/bin/python"


def _ruta(carpeta: Path) -> str:
    try:
        r = Path(carpeta).resolve().relative_to(video.RAIZ)
    except ValueError:
        r = Path(carpeta)
    return str(r)


def siguiente_comando(v: dict) -> str:
    """Comando para copiar y pegar en la terminal con el siguiente paso (el panel no lo ejecuta)."""
    py, carpeta, actual = _python(), _ruta(v["carpeta"]), v["actual"]
    if actual == "guion":
        titulo = v["titulo"].replace('"', "'")
        mins = f" --minutos {v['minutos']:g}" if v.get("minutos") else ""
        return f'{py} -m pipeline.guion --canal {v["canal"]} --titulo "{titulo}" --carpeta "{carpeta}"{mins}'
    if actual == "verificacion":
        return f'{py} -m pipeline.verificacion --carpeta "{carpeta}"'
    if actual == "voz":
        return f'{py} -m pipeline.voz --carpeta "{carpeta}" --estimar   (luego --confirmar, gasta créditos)'
    if actual == "montaje":
        return "El montaje todavía no está en el pipeline."
    if actual == "publicacion":
        return f'{py} -m pipeline.publicacion --carpeta "{carpeta}"'
    return ""
