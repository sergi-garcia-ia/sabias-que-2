"""Biblioteca de activos reutilizables del estilo stickman (regla de Sergi, 1 dic 2026).

Antes de crear un escenario, personaje, objeto o diagrama nuevo, cada vídeo busca aquí algo que ya sirva.
Solo se dibuja desde cero lo que de verdad no existe (dibujar es lo más caro del proceso).

Índice: estilos/stickman/biblioteca/indice.yaml, una entrada por activo:
    id, tipo (personaje|escenario|diagrama|objeto|hoja|ilustracion|figurante), archivo, etiquetas, epoca, tema, descripcion,
    variantes (caras/poses), video_origen, creado, coste (cómo se hizo: sesión de Claude, a mano…)

Uso típico (planificador):
    necesidades = [Necesidad("personaje", ["verdugo", "capucha roja"], "s. XVI", "verdugo con hacha")]
    resultado = emparejar(necesidades, cargar_indice())
    -> cada Emparejamiento dice «reutilizar» (con el activo), «dudoso» (que lo juzgue Claude) o «crear».
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable

import yaml

CARPETA = Path(__file__).resolve().parent.parent / "biblioteca"
INDICE = CARPETA / "indice.yaml"
TIPOS = ("personaje", "escenario", "diagrama", "objeto", "hoja", "ilustracion", "figurante")
SIN_ARCHIVO = ("figurante", "escenario")    # pueden existir solo como descripción (se pintan dentro de una ilustración)
UMBRAL_REUTILIZAR = 0.45
UMBRAL_DUDOSO = 0.25
VACIAS = {"de", "la", "el", "los", "las", "un", "una", "y", "o", "en", "con", "del", "al", "a", "por", "para",
          "su", "sus", "que", "se", "s", "siglo", "the", "of", "and"}


@dataclass
class Necesidad:
    tipo: str
    etiquetas: list[str]
    epoca: str = ""
    descripcion: str = ""
    id_sugerido: str = ""


@dataclass
class Emparejamiento:
    necesidad: Necesidad
    decision: str                      # reutilizar | dudoso | crear
    activo: dict | None = None
    puntuacion: float = 0.0
    motivo: str = ""
    candidatos: list[tuple[str, float]] = field(default_factory=list)


# ---------------------------------------------------------------- índice

def cargar_indice(ruta: Path | None = None) -> list[dict]:
    ruta = ruta or CARPETA / "indice.yaml"     # se resuelve al llamar (las pruebas cambian CARPETA)
    if not Path(ruta).exists():
        return []
    datos = yaml.safe_load(Path(ruta).read_text(encoding="utf-8")) or {}
    return list(datos.get("activos") or [])


def guardar_indice(activos: list[dict], ruta: Path | None = None) -> None:
    ruta = ruta or CARPETA / "indice.yaml"
    cab = ("# Índice de la biblioteca de activos del estilo stickman. Lo mantiene el motor (motor/biblioteca.py):\n"
           "# cada activo nuevo se añade aquí con sus metadatos para que los vídeos siguientes lo reutilicen.\n")
    Path(ruta).write_text(cab + yaml.safe_dump({"activos": activos}, allow_unicode=True, sort_keys=False, width=110),
                          encoding="utf-8")


def validar(activos: list[dict], carpeta: Path | None = None) -> list[str]:
    """Errores del índice (ids repetidos, tipos desconocidos, archivos que no existen)."""
    carpeta = Path(carpeta or CARPETA)
    errores, vistos = [], set()
    for a in activos:
        i = a.get("id")
        if not i:
            errores.append(f"activo sin id: {a}")
            continue
        if i in vistos:
            errores.append(f"id repetido: {i}")
        vistos.add(i)
        if a.get("tipo") not in TIPOS:
            errores.append(f"{i}: tipo desconocido {a.get('tipo')!r}")
        if not a.get("archivo") and a.get("tipo") in SIN_ARCHIVO and a.get("descripcion_en"):
            continue
        if not a.get("archivo") or not (carpeta / a["archivo"]).exists():
            errores.append(f"{i}: no existe el archivo {a.get('archivo')!r}")
    return errores


def buscar(activos: list[dict], id_: str) -> dict | None:
    return next((a for a in activos if a.get("id") == id_), None)


def registrar(activos: list[dict], activo: dict, video: str = "", coste: str = "") -> dict:
    """Añade (o actualiza) un activo nuevo con sus metadatos."""
    activo = {**activo}
    activo.setdefault("video_origen", video)
    activo.setdefault("creado", datetime.now().astimezone().isoformat(timespec="seconds"))
    if coste:
        activo.setdefault("coste", coste)
    previo = buscar(activos, activo["id"])
    if previo is not None:
        previo.update(activo)
        return previo
    activos.append(activo)
    return activo


# ---------------------------------------------------------------- comparación

def _norm(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _raiz(p: str) -> str:
    # raíz pobre pero estable: quita plurales y terminaciones de género («verdugos» = «verdugo», «vecina» ≈ «vecino»)
    for suf in ("es", "s", "a", "o"):
        if len(p) > 4 and p.endswith(suf):
            return p[: -len(suf)]
    return p


def palabras(texto: str | Iterable[str]) -> set[str]:
    if not isinstance(texto, str):
        texto = " ".join(texto)
    return {_raiz(p) for p in re.findall(r"[a-z0-9ñ]+", _norm(texto)) if p not in VACIAS and len(p) > 1}


def _solape(a: set[str], b: set[str]) -> float:
    """Parte de lo pedido (a) que cubre el activo (b)."""
    return len(a & b) / len(a) if a else 0.0


def puntuar(nec: Necesidad, activo: dict) -> float:
    """0..1. Tipo distinto = 0. Pesa sobre todo las etiquetas; luego descripción y época/tema."""
    if activo.get("tipo") != nec.tipo:
        return 0.0
    et_activo = palabras(list(activo.get("etiquetas") or []) + [activo.get("id", "").replace("_", " ")])
    texto_activo = et_activo | palabras(activo.get("descripcion", "")) | palabras(
        " ".join(str(v) for v in (activo.get("variantes") or {}).values()) if isinstance(activo.get("variantes"), dict)
        else " ".join(activo.get("variantes") or []))
    p_et = _solape(palabras(nec.etiquetas), texto_activo)
    p_desc = _solape(palabras(nec.descripcion), texto_activo) if nec.descripcion else p_et
    epoca_nec = palabras(nec.epoca)
    p_epoca = _solape(epoca_nec, palabras(f"{activo.get('epoca', '')} {activo.get('tema', '')}")) if epoca_nec else 0.5
    return round(0.6 * p_et + 0.25 * p_desc + 0.15 * p_epoca, 3)


def emparejar(necesidades: list[Necesidad], activos: list[dict], umbral: float = UMBRAL_REUTILIZAR,
              umbral_dudoso: float = UMBRAL_DUDOSO,
              juez: Callable[[Necesidad, list[dict]], str | None] | None = None) -> list[Emparejamiento]:
    """Para cada necesidad: el mejor activo de la biblioteca y la decisión.
    - puntuación ≥ umbral → reutilizar;
    - entre umbral_dudoso y umbral → si hay `juez` (Claude), decide él con los candidatos (devuelve un id o None);
      sin juez queda «dudoso» y el planificador lo trata como reutilizable con aviso;
    - por debajo → crear desde cero.
    Un mismo activo puede cubrir varias necesidades (es justo lo que se busca: reutilizar)."""
    salida = []
    for nec in necesidades:
        ranking = sorted(((a, puntuar(nec, a)) for a in activos), key=lambda x: -x[1])
        ranking = [(a, p) for a, p in ranking if p > 0][:5]
        cand = [(a["id"], p) for a, p in ranking]
        if ranking and ranking[0][1] >= umbral:
            a, p = ranking[0]
            salida.append(Emparejamiento(nec, "reutilizar", a, p, f"coincide con «{a['id']}»", cand))
        elif ranking and ranking[0][1] >= umbral_dudoso:
            if juez is not None:
                elegido = juez(nec, [a for a, _ in ranking])
                a = buscar(activos, elegido) if elegido else None
                if a is not None:
                    salida.append(Emparejamiento(nec, "reutilizar", a, dict(cand).get(a["id"], 0.0),
                                                 f"Claude juzga que «{a['id']}» sirve", cand))
                else:
                    salida.append(Emparejamiento(nec, "crear", None, ranking[0][1], "Claude juzga que nada sirve", cand))
            else:
                a, p = ranking[0]
                salida.append(Emparejamiento(nec, "dudoso", a, p, f"parecido a «{a['id']}»; revisar", cand))
        else:
            salida.append(Emparejamiento(nec, "crear", None, ranking[0][1] if ranking else 0.0,
                                         "no hay nada parecido en la biblioteca", cand))
    return salida


# ---------------------------------------------------------------- registro por vídeo

def informe_uso(usados: list[str], creados: list[str], activos: list[dict], emparejamientos=None) -> dict:
    """Qué activos ha reutilizado y cuáles ha creado un vídeo (para 03_montaje/activos.json y costes)."""
    reut = [u for u in dict.fromkeys(usados) if u not in creados]
    return {
        "reutilizados": reut,
        "creados": list(dict.fromkeys(creados)),
        "n_reutilizados": len(reut),
        "n_creados": len(set(creados)),
        "biblioteca_total": len(activos),
        "emparejamientos": [
            {"pedido": asdict(e.necesidad), "decision": e.decision, "activo": (e.activo or {}).get("id"),
             "puntuacion": e.puntuacion, "motivo": e.motivo, "candidatos": e.candidatos}
            for e in (emparejamientos or [])],
    }


def guardar_informe(carpeta: Path, informe: dict) -> tuple[Path, Path]:
    carpeta.mkdir(parents=True, exist_ok=True)
    j = carpeta / "activos.json"
    j.write_text(json.dumps(informe, ensure_ascii=False, indent=2), encoding="utf-8")
    md = carpeta / "activos.md"
    lineas = ["# Activos visuales del vídeo", "",
              f"- Reutilizados de la biblioteca: **{informe['n_reutilizados']}**",
              f"- Creados desde cero: **{informe['n_creados']}**",
              f"- Activos en la biblioteca: {informe['biblioteca_total']}", ""]
    if informe["reutilizados"]:
        lineas += ["## Reutilizados", *[f"- {i}" for i in informe["reutilizados"]], ""]
    if informe["creados"]:
        lineas += ["## Creados (añadidos a la biblioteca)", *[f"- {i}" for i in informe["creados"]], ""]
    md.write_text("\n".join(lineas), encoding="utf-8")
    return j, md
