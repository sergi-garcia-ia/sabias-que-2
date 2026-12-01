"""Leer y enviar solo lo necesario: trozos de archivo con tope de tamaño, y registro del tamaño de cada prompt.

- seccion_md(texto, "Título")        -> solo esa sección de un Markdown (hasta el siguiente título de igual nivel)
- lineas(texto, desde, hasta)        -> rango de líneas (1 = primera)
- leer(ruta, max_car)                -> lee como mucho max_car caracteres (no carga archivos enormes enteros)
- recortar(texto, max_car)           -> principio + final con «[…]» en medio
- extracto(texto, max_car)           -> si cabe, entero; si no, párrafos repartidos (inicio, final y del medio)
- campos(dic, ["a", "b.c"])          -> solo esas claves de un JSON
- con_registro(carpeta, paso)        -> mientras dura, cada llamada a un LLM apunta su tamaño en <vídeo>/prompts.json
- anotar_llamada(...)                -> lo llaman claude.llamar_cli y el proveedor ChatGPT (Codex)
"""
from __future__ import annotations

import contextlib
import json
import math
import re
from datetime import datetime
from pathlib import Path

MARCA = "\n[…]\n"
CAR_POR_TOKEN = 4.0  # español: ~4 caracteres por token (orientativo)
_registro: dict | None = None


def tokens_aprox(texto: str) -> int:
    return math.ceil(len(texto or "") / CAR_POR_TOKEN)


def seccion_md(texto: str, titulo: str) -> str:
    """La sección cuyo título contiene `titulo` (sin distinguir mayúsculas), con su título. '' si no está."""
    lineas_ = (texto or "").splitlines()
    for i, l in enumerate(lineas_):
        m = re.match(r"^(#{1,6})\s+(.*)$", l)
        if m and titulo.lower() in m.group(2).lower():
            nivel = len(m.group(1))
            fin = len(lineas_)
            for j in range(i + 1, len(lineas_)):
                m2 = re.match(r"^(#{1,6})\s+", lineas_[j])
                if m2 and len(m2.group(1)) <= nivel:
                    fin = j
                    break
            return "\n".join(lineas_[i:fin]).strip()
    return ""


def lineas(texto: str, desde: int, hasta: int | None = None) -> str:
    ls = (texto or "").splitlines()
    return "\n".join(ls[max(0, desde - 1):hasta])


def leer(ruta: str | Path, max_car: int | None = None) -> str:
    """Lee un texto; con max_car solo lee ese principio del archivo (no entero)."""
    with open(ruta, encoding="utf-8", errors="replace") as f:
        return f.read() if max_car is None else f.read(max_car)


def recortar(texto: str, max_car: int) -> str:
    texto = texto or ""
    if len(texto) <= max_car:
        return texto
    mitad = max(0, (max_car - len(MARCA)) // 2)
    return texto[:mitad].rstrip() + MARCA + texto[-mitad:].lstrip()


def extracto(texto: str, max_car: int) -> str:
    """Entero si cabe. Si no: primeros párrafos, último y párrafos repartidos del medio, en su orden,
    sin pasar de max_car (para que un resumen/miniatura «vea» toda la historia sin leerla entera)."""
    texto = (texto or "").strip()
    if len(texto) <= max_car:
        return texto
    parrafos = [p.strip() for p in re.split(r"\n\s*\n", texto) if p.strip()]
    if len(parrafos) < 4:
        return recortar(texto, max_car)
    orden = [0, len(parrafos) - 1, 1]
    huecos = len(parrafos) - 3
    paso = max(1, huecos // 6)
    orden += list(range(2, len(parrafos) - 1, paso))
    elegidos, usado = set(), 0
    for i in orden:
        if i in elegidos:
            continue
        coste = len(parrafos[i]) + len(MARCA)
        if usado + coste > max_car:
            continue
        elegidos.add(i)
        usado += coste
    if not elegidos:
        return recortar(texto, max_car)
    out, previo = [], -1
    for i in sorted(elegidos):
        if previo >= 0 and i != previo + 1:
            out.append("[…]")
        out.append(parrafos[i])
        previo = i
    return "\n\n".join(out)


def campos(datos: dict, claves: list[str]) -> dict:
    """{"a": .., "b.c": ..} solo con las claves pedidas (las que no existen se omiten)."""
    out = {}
    for c in claves:
        v = datos
        for parte in c.split("."):
            if not isinstance(v, dict) or parte not in v:
                v = None
                break
            v = v[parte]
        if v is not None:
            out[c] = v
    return out


# --- registro de tamaños de prompt -------------------------------------------------------------------

@contextlib.contextmanager
def con_registro(carpeta: str | Path | None, paso: str):
    """Las llamadas a LLM dentro del bloque apuntan su tamaño en <carpeta>/prompts.json (lo lee costes)."""
    global _registro
    previo = _registro
    _registro = {"carpeta": Path(carpeta), "paso": paso} if carpeta else None
    try:
        yield
    finally:
        _registro = previo


def anotar_llamada(proveedor: str, sistema: str, usuario: str, info: dict | None = None) -> dict:
    info = info or {}
    fila = {"fecha": datetime.now().astimezone().isoformat(timespec="seconds"), "proveedor": proveedor,
            "caracteres_sistema": len(sistema or ""), "caracteres_usuario": len(usuario or ""),
            "tokens_aprox": tokens_aprox((sistema or "") + (usuario or ""))}
    for k in ("tokens_entrada", "tokens_salida", "turnos"):
        if info.get(k) is not None:
            fila[k] = info[k]
    if _registro:
        fila["paso"] = _registro["paso"]
        ruta = _registro["carpeta"] / "prompts.json"
        try:
            filas = json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else []
        except (OSError, ValueError):
            filas = []
        filas.append(fila)
        try:
            tmp = ruta.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(filas[-500:], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            tmp.replace(ruta)
        except OSError:
            pass
    return fila


def leer_registro(carpeta: str | Path) -> list[dict]:
    try:
        datos = json.loads((Path(carpeta) / "prompts.json").read_text(encoding="utf-8"))
        return datos if isinstance(datos, list) else []
    except (OSError, ValueError):
        return []


def resumen_registro(carpeta: str | Path) -> dict:
    """{paso: {"llamadas", "caracteres", "tokens_aprox", "mayor"}}"""
    out: dict = {}
    for f in leer_registro(carpeta):
        r = out.setdefault(f.get("paso", "?"), {"llamadas": 0, "caracteres": 0, "tokens_aprox": 0, "mayor": 0})
        car = f.get("caracteres_sistema", 0) + f.get("caracteres_usuario", 0)
        r["llamadas"] += 1
        r["caracteres"] += car
        r["tokens_aprox"] += f.get("tokens_aprox", 0)
        r["mayor"] = max(r["mayor"], car)
    return out
