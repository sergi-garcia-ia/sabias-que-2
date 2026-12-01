"""Tabla de planos: un plano = una fila (regla de Sergi, 1 dic 2026).

La mayoría de los planos se producen rellenando `03_montaje/planos.csv` (Excel/LibreOffice, separador «;» o «,»)
y eligiendo un TIPO del catálogo `biblioteca/tipos_plano.yaml`. El tipo convierte la fila en:
  - prompt en inglés para ChatGPT + referencias (UNA hoja de personaje + como mucho UNA de escenario),
  - encuadre, cámara, cartela, rótulos y etiquetas,
sin escribir código por plano. Solo los planos `especial` llevan código, en `motor/especiales/<modulo>.py`.

Columnas (ver docs/ESTILO_STICKMAN.md §12):
  id, t0, t1 | duracion, bloque, tipo, personajes («franz:triste, vecina:desprecio»), objetos, escenario,
  accion (inglés), texto (cartela, *palabra* en rojo), texto_pos, etiqueta, camara, encuadre, lado, imagen,
  modulo, nota

Reutilizar antes de crear: cada ilustración pedida se busca en la biblioteca por su clave (tipo + personajes con
expresión + escenario + acción + objetos + luz) y, si no está, por parecido; solo lo que falta se encarga.
"""
from __future__ import annotations

import csv
import importlib
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import biblioteca as bib

CATALOGO = bib.CARPETA / "tipos_plano.yaml"
COLUMNAS = ("id", "t0", "t1", "duracion", "bloque", "tipo", "personajes", "objetos", "escenario", "accion", "texto",
            "texto_pos", "etiqueta", "camara", "encuadre", "lado", "imagen", "modulo", "sello", "sello_t0", "nota")
CAMARAS = ("zoom", "zoom_out", "clave", "fijo", "pan_der", "pan_izq", "pan_arriba", "pan_abajo")
ENCUADRES = ("completo", "izq", "der", "centro", "arriba", "abajo")
POS_CARTELA = ("arriba_izq", "arriba_centro", "arriba_der")
LADOS = {"izq": "left", "der": "right", "centro": "center"}
RASTER = (".png", ".jpg", ".jpeg", ".webp")
VERSION_PROMPT = 1          # súbela si cambia la forma de los prompts: las claves cambian y se regenera


# ---------------------------------------------------------------- lectura

def cargar_catalogo(ruta: Path = CATALOGO) -> dict:
    return (yaml.safe_load(Path(ruta).read_text(encoding="utf-8")) or {}).get("tipos") or {}


def leer_tabla(ruta: Path | str) -> list[dict]:
    """Filas de la tabla (CSV con «;» o «,»). Ignora filas vacías y las que empiezan por «#»."""
    texto = Path(ruta).read_text(encoding="utf-8-sig")
    return leer_texto(texto)


def leer_texto(texto: str) -> list[dict]:
    primera = texto.splitlines()[0] if texto.strip() else ""
    sep = ";" if primera.count(";") >= primera.count(",") else ","
    filas = []
    for f in csv.DictReader(io.StringIO(texto), delimiter=sep):
        f = {(k or "").strip().lower(): (v or "").strip() for k, v in f.items() if k is not None}
        if not any(f.values()) or f.get("id", "").startswith("#"):
            continue
        filas.append(f)
    return filas


def personajes(celda: str) -> list[tuple[str, str | None]]:
    """«franz:triste, vecina:desprecio» → [("franz", "triste"), ("vecina", "desprecio")].
    Separadores: «,», «+» o «|» (el «;» es el separador del CSV)."""
    out = []
    for parte in re.split(r"[,+|]", celda or ""):
        parte = parte.strip()
        if not parte:
            continue
        clave, _, expr = parte.partition(":")
        out.append((clave.strip().lower(), expr.strip().lower() or None))
    return out


def resolver_personaje(clave: str, indice: list[dict]) -> tuple[dict | None, dict | None]:
    """(hoja, ficha): la hoja de personaje con imagen (si existe) y la ficha descriptiva (figurante)."""
    hoja = next((a for a in indice if a.get("tipo") == "hoja" and a.get("personaje") == clave), None)
    ficha = next((a for a in indice if a.get("tipo") == "figurante" and a.get("personaje") == clave), None)
    return hoja, ficha


def _num(v) -> float | None:
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None


def encuadre_de(celda: str) -> tuple[float, float, float] | None:
    """Encuadre en fracciones de la imagen (cx, cy, ancho). «completo» → None (imagen entera)."""
    c = (celda or "completo").strip().lower()
    fijos = {"completo": None, "izq": (0.33, 0.5, 0.62), "der": (0.67, 0.5, 0.62), "centro": (0.5, 0.5, 0.62),
             "arriba": (0.5, 0.36, 0.7), "abajo": (0.5, 0.64, 0.7)}
    if c in fijos:
        return fijos[c]
    partes = [_num(x) for x in c.split("/")] if "/" in c else [_num(x) for x in c.split()]
    if len(partes) == 3 and all(p is not None for p in partes):
        return tuple(partes)  # type: ignore[return-value]
    raise ValueError(f"encuadre «{celda}» no válido (completo|izq|der|centro|arriba|abajo|cx/cy/ancho)")


# ---------------------------------------------------------------- validación

def validar_fila(f: dict, catalogo: dict, indice: list[dict], cfg: dict, ids_previos: set | None = None) -> list[str]:
    """Errores de UNA fila (antes de gastar nada)."""
    n = f.get("id") or "?"
    err = []
    tipo = f.get("tipo", "")
    t = catalogo.get(tipo)
    if not t or t.get("interno"):
        return [f"fila {n}: tipo «{tipo}» no está en el catálogo ({', '.join(k for k, v in catalogo.items() if not v.get('interno'))})"]
    if not f.get("id"):
        err.append("fila sin id")
    t0, t1, dur = _num(f.get("t0")), _num(f.get("t1")), _num(f.get("duracion"))
    if t1 is None and dur is None:
        err.append(f"fila {n}: falta t1 o duracion")
    if t0 is not None and t1 is not None and t1 <= t0:
        err.append(f"fila {n}: t1 <= t0")
    if dur is not None and dur <= 0:
        err.append(f"fila {n}: duracion <= 0")
    for c in t.get("requiere") or []:
        if f.get("imagen") and c != "imagen":
            continue              # reutiliza una imagen hecha: no hace falta describirla
        if not f.get(c):
            err.append(f"fila {n}: el tipo {tipo} necesita «{c}»")
    pers = personajes(f.get("personajes", ""))
    lo, hi = (t.get("personajes") or [0, 99])
    if t.get("generador") == "chatgpt" and not (lo <= len(pers) <= hi):
        err.append(f"fila {n}: {tipo} admite {lo}-{hi} personajes y lleva {len(pers)}")
    exprs = (cfg.get("ilustracion") or {}).get("expresiones") or {}
    for clave, expr in pers:
        hoja, ficha = resolver_personaje(clave, indice)
        if not hoja and not ficha:
            err.append(f"fila {n}: personaje «{clave}» sin hoja ni ficha en la biblioteca")
        if expr and expr not in exprs:
            err.append(f"fila {n}: expresión «{expr}» desconocida ({', '.join(exprs)})")
    ids = {a["id"]: a for a in indice}
    esc = f.get("escenario")
    if esc:
        a = ids.get(esc)
        gen = t.get("generador")
        if not a:
            err.append(f"fila {n}: escenario «{esc}» no está en la biblioteca")
        elif gen == "svg" and a.get("tipo") != "diagrama":
            err.append(f"fila {n}: {tipo} necesita un diagrama/mapa SVG y «{esc}» es {a.get('tipo')}")
        elif gen == "chatgpt" and a.get("tipo") != "escenario":
            err.append(f"fila {n}: «{esc}» no es un escenario")
    cam = (f.get("camara") or t.get("camara") or "zoom").lower()
    if cam not in CAMARAS:
        err.append(f"fila {n}: cámara «{cam}» desconocida ({', '.join(CAMARAS)})")
    try:
        encuadre_de(f.get("encuadre", ""))
    except ValueError as e:
        err.append(f"fila {n}: {e}")
    if f.get("texto_pos") and f["texto_pos"] not in POS_CARTELA:
        err.append(f"fila {n}: texto_pos «{f['texto_pos']}» no válido ({', '.join(POS_CARTELA)})")
    if f.get("lado") and f["lado"] not in LADOS:
        err.append(f"fila {n}: lado «{f['lado']}» no válido (izq|der|centro)")
    img = f.get("imagen", "")
    if img:
        if img.startswith("="):
            if ids_previos is not None and img[1:] not in ids_previos:
                err.append(f"fila {n}: «imagen {img}» apunta a una fila que no existe o va después")
        elif img not in ids or ids[img].get("tipo") != "ilustracion":
            err.append(f"fila {n}: la ilustración «{img}» no está en la biblioteca")
    if tipo == "mapa" and f.get("etiqueta"):
        svg = (bib.CARPETA / ids[esc]["archivo"]).read_text(encoding="utf-8") if esc in ids and ids[esc].get("archivo") else ""
        for r in _rotulos(f["etiqueta"]):
            if r.get("punto") and f'id="{r["punto"]}"' not in svg:
                err.append(f"fila {n}: el mapa no tiene el punto «{r['punto']}»")
    if (f.get("sello") or "").strip().lower() not in ("", "ninguno"):
        from .sello import VARIANTES
        if f["sello"].strip().lower() not in VARIANTES:
            err.append(f"fila {n}: sello «{f['sello']}» no válido ({', '.join(VARIANTES)} o vacío)")
        st0 = _num(f.get("sello_t0")) if f.get("sello_t0") else 0.0
        if st0 is None or st0 < 0 or (t0 is not None and t1 is not None and st0 >= t1 - t0):
            err.append(f"fila {n}: sello_t0 «{f.get('sello_t0')}» debe ser ≥ 0 y caer dentro del plano")
    if tipo == "especial":
        try:
            mod = importlib.import_module(f"estilos.stickman.motor.especiales.{f.get('modulo')}")
            if not hasattr(mod, "plano"):
                err.append(f"fila {n}: el módulo especial «{f.get('modulo')}» no tiene función plano()")
        except ImportError:
            err.append(f"fila {n}: no existe motor/especiales/{f.get('modulo')}.py")
    return err


def validar_tabla(filas: list[dict], catalogo: dict, indice: list[dict], cfg: dict) -> list[str]:
    err, vistos = [], set()
    if not filas:
        return ["la tabla de planos está vacía"]
    previo = None
    for f in filas:
        if f.get("id") in vistos:
            err.append(f"id repetido: {f.get('id')}")
        err += validar_fila(f, catalogo, indice, cfg, vistos)
        t0, t1 = _num(f.get("t0")), _num(f.get("t1"))
        if t0 is not None and previo is not None and abs(t0 - previo) > 0.05:
            err.append(f"fila {f.get('id')}: hueco o solape con la anterior ({previo:.2f} → {t0:.2f})")
        if t1 is not None:
            previo = t1
        elif t0 is not None and _num(f.get("duracion")):
            previo = t0 + _num(f.get("duracion"))
        else:
            previo = None
        vistos.add(f.get("id"))
    return err


# ---------------------------------------------------------------- encargos de imagen

@dataclass
class Encargo:
    id: str                      # id del activo en la biblioteca (ilustraciones/<id>.png)
    tipo_plano: str
    prompt: str
    refs: list[str]              # ids de activos (hoja, referencia de escenario); se resuelven al generar
    meta: dict = field(default_factory=dict)
    fase: int = 2                # 1 = hojas y referencias limpias (antes que las escenas)
    filas: list[str] = field(default_factory=list)

    @property
    def grupo(self) -> tuple:
        return (self.fase, tuple(self.refs))


def _clave(*partes) -> str:
    from pipeline.checkpoints import huella
    return huella(VERSION_PROMPT, *partes)[:10]


def _slug(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", bib._norm(t)).strip("_")[:28]


def _frase_personaje(clave: str, expr: str | None, indice: list[dict], cfg: dict, con_hoja: bool) -> str:
    hoja, ficha = resolver_personaje(clave, indice)
    desc = (hoja or ficha or {}).get("descripcion_en") or clave
    e = ((cfg.get("ilustracion") or {}).get("expresiones") or {}).get(expr or "", "")
    base = f"the character of the attached character sheet, reproduced EXACTLY ({desc})" if con_hoja else desc
    return base + (f", {e}" if e else "")


def prompt_de(tipo: dict, f: dict, indice: list[dict], cfg: dict, con_hoja: str | None, con_ref: bool) -> str:
    il = cfg.get("ilustracion") or {}
    ids = {a["id"]: a for a in indice}
    esc = ids.get(f.get("escenario", "")) or {}
    pers = personajes(f.get("personajes", ""))
    frases = [_frase_personaje(c, e, indice, cfg, con_hoja == c) for c, e in pers]
    if len(frases) > 1:
        txt_p = "The characters: " + "; ".join(f"({i + 1}) {x}" for i, x in enumerate(frases)) + "."
    elif frases:
        txt_p = frases[0][0].upper() + frases[0][1:] + "."
    else:
        txt_p = ""
    lado = f.get("lado") or tipo.get("lado") or "izq"
    opuesto = {"izq": "der", "der": "izq"}.get(lado, "der")
    cuerpo = (tipo.get("prompt") or "").format(
        escenario=esc.get("descripcion_en") or f.get("escenario", ""), personajes=txt_p,
        accion=(f.get("accion") or "").rstrip(".") + "." if f.get("accion") else "",
        objetos=(f"Objects: {f['objetos']}." if f.get("objetos") else ""), luz="",
        lado=LADOS.get(lado, "left"), lado_opuesto=LADOS.get(opuesto, "right"))
    partes = [il.get("base_estilo", ""), il.get("paleta", ""),
              "Lighting: " + (il.get("luces") or {}).get(esc.get("luz", "dia_cubierto"), ""),
              re.sub(r"\s+", " ", cuerpo).strip()]
    if pers:
        partes.append(il.get("unicos", ""))
    if con_hoja:
        partes.append("Attached image 1 is the character sheet: use it ONLY to reproduce that one character's head "
                      "formula, costume and colors; draw him once, in the pose described, never the sheet's poses side by side.")
    if con_ref:
        partes.append("The attached scene image is ONLY a reference for the setting, line work and level of detail; "
                      "do not copy any person from it.")
    partes += [il.get("negativo", ""), "No text, letters or numbers anywhere in the image."]
    return "\n".join(p for p in partes if p)


def compilar(filas: list[dict], catalogo: dict, indice: list[dict], cfg: dict) -> tuple[list[dict], list[Encargo], dict]:
    """Filas → (planos «borrador», encargos de imagen, informe). Los planos de ChatGPT llevan `ilustracion`
    (id de la biblioteca) que existirá cuando se hayan hecho los encargos."""
    ids = {a["id"]: a for a in indice}
    il = cfg.get("ilustracion") or {}
    encargos: dict[str, Encargo] = {}
    planos, informe = [], {"filas": len(filas), "por_tipo": {}, "especiales": [], "reutilizadas": [], "nuevas": []}
    por_fila: dict[str, dict] = {}
    t_actual = 0.0

    def pedir_hoja(clave: str) -> str | None:
        hoja, ficha = resolver_personaje(clave, indice)
        if hoja:
            return hoja["id"]
        if ficha and ficha.get("necesita_hoja"):
            hid = f"hoja_{clave}"
            if hid not in encargos:
                estilo_ref = next((a["id"] for a in indice if a.get("tipo") == "hoja"), None)
                t = catalogo["hoja_personaje"]
                p = "\n".join([il.get("base_estilo", ""), il.get("paleta", ""),
                               re.sub(r"\s+", " ", t["prompt"].format(personajes=ficha["descripcion_en"])),
                               il.get("negativo", ""), "No text or labels."])
                encargos[hid] = Encargo(hid, "hoja_personaje", p, [estilo_ref] if estilo_ref else [], fase=1, meta={
                    "tipo": "hoja", "personaje": clave, "archivo": f"referencias/{hid}.png",
                    "etiquetas": list(ficha.get("etiquetas") or []) + ["hoja de personaje"], "epoca": ficha.get("epoca", ""),
                    "tema": ficha.get("tema", ""), "descripcion": f"Hoja de personaje: {ficha.get('descripcion', clave)}",
                    "descripcion_en": ficha["descripcion_en"]})
            return hid
        return None

    def pedir_ref(esc: dict, hay_personajes: bool) -> str | None:
        """Referencia de escenario para la llamada. Si la referencia tiene personas y el plano lleva personajes,
        se usa (o se encarga una vez) una versión VACÍA del escenario, para que ChatGPT no duplique a nadie."""
        if not esc.get("referencia"):
            return None
        if not (esc.get("referencia_con_personajes") and hay_personajes):
            return esc["id"] + "#ref"
        rid = f"ref_{esc['id']}_vacia"
        if rid in ids:
            return rid
        if rid not in encargos:
            p = "\n".join([il.get("base_estilo", ""), il.get("paleta", ""),
                           "Lighting: " + (il.get("luces") or {}).get(esc.get("luz", "dia_cubierto"), ""),
                           f"16:9 wide establishing view of {esc.get('descripcion_en')}. The place is EMPTY: no people "
                           "at all, no characters, no animals. Keep the architecture, layout and line work of the "
                           "attached scene, but remove every person and any scaffold or execution platform.",
                           il.get("negativo", ""), "No text."])
            encargos[rid] = Encargo(rid, "referencia_escenario", p, [esc["id"] + "#ref"], fase=1, meta={
                "tipo": "escenario", "archivo": f"referencias/{rid}.png",
                "etiquetas": list(esc.get("etiquetas") or []) + ["vacío", "referencia"],
                "epoca": esc.get("epoca", ""), "tema": esc.get("tema", ""), "luz": esc.get("luz"),
                "descripcion": f"{esc.get('descripcion', esc['id'])} (vacío, referencia para ChatGPT)",
                "descripcion_en": esc.get("descripcion_en"), "de_escenario": esc["id"]})
        return rid

    for f in filas:
        tipo_n = f["tipo"]
        t = catalogo[tipo_n]
        t0 = _num(f.get("t0"))
        t0 = t_actual if t0 is None else t0
        t1 = _num(f.get("t1"))
        t1 = t0 + _num(f.get("duracion")) if t1 is None else t1
        t_actual = t1
        informe["por_tipo"][tipo_n] = informe["por_tipo"].get(tipo_n, 0) + 1
        pl = {"id": f["id"], "t0": round(t0, 3), "t1": round(t1, 3), "bloque": int(_num(f.get("bloque")) or 1),
              "tipo_plano": tipo_n, "camara": (f.get("camara") or t.get("camara") or "zoom").lower(),
              "encuadre_rel": encuadre_de(f.get("encuadre", "")), "nota": f.get("nota", "")}
        if f.get("texto"):
            pos = f.get("texto_pos") or t.get("cartela_pos") or "arriba_centro"
            lado = f.get("lado") or t.get("lado") or "izq"
            if pos == "opuesta":
                pos = "arriba_der" if lado == "izq" else "arriba_izq"
            pl["cartela"] = {"texto": f["texto"], "t0": 0.5, "pos": pos}
        gen = t.get("generador")
        if gen == "especial":
            mod = importlib.import_module(f"estilos.stickman.motor.especiales.{f['modulo']}")
            pl = mod.plano(f, {"plano": pl, "indice": indice, "cfg": cfg})
            pl["origen"] = "especial"
            informe["especiales"].append({"id": f["id"], "modulo": f["modulo"]})
        elif gen == "svg":
            pl.update({"escenario": f["escenario"], "tipo": "mapa" if tipo_n == "mapa" else "esquema",
                       "rotulos": _rotulos(f.get("etiqueta", "")) if tipo_n == "mapa" else []})
            pl["origen"] = "tabla"
        elif gen == "tarjeta":
            pl.update({"tarjeta": f["texto"], "tipo": "esquema", "origen": "tabla"})
            pl.pop("cartela", None)
        elif gen == "reutilizar":
            pl.update({"ilustracion_de": f["imagen"], "tipo": "ilustracion", "origen": "tabla"})
        else:  # chatgpt
            pl["tipo"], pl["origen"] = "ilustracion", "tabla"
            if f.get("imagen"):
                pl["ilustracion_de"] = f["imagen"]
            else:
                pers = personajes(f.get("personajes", ""))
                hoja = None
                hoja_de = None
                for c, _ in pers:
                    hoja = pedir_hoja(c)
                    if hoja:
                        hoja_de = c
                        break
                esc = ids.get(f.get("escenario", ""))
                ref = pedir_ref(esc, bool(pers)) if esc else None
                prompt = prompt_de(t, f, indice, cfg, hoja_de, bool(ref))
                clave = _clave(tipo_n, sorted(pers), f.get("escenario"), f.get("accion"), f.get("objetos"), f.get("lado"))
                existente = next((a for a in indice if a.get("tipo") == "ilustracion" and a.get("clave") == clave), None)
                if existente is None:
                    existente = _parecida(f, tipo_n, pers, indice, float(il.get("umbral_reutilizar", 0.75)))
                if existente:
                    pl["ilustracion"] = existente["id"]
                    informe["reutilizadas"].append({"fila": f["id"], "activo": existente["id"]})
                else:
                    iid = f"il_{_slug(f.get('escenario', 'x'))}_{_slug('_'.join(c for c, _ in pers) or 'objeto')}_{clave[:6]}"
                    if iid not in encargos:
                        encargos[iid] = Encargo(iid, tipo_n, prompt, [r for r in (hoja, ref) if r], meta={
                            "tipo": "ilustracion", "archivo": f"ilustraciones/{iid}.png", "clave": clave,
                            "tipo_plano": tipo_n, "personajes": [f"{c}:{e}" if e else c for c, e in pers],
                            "escenario": f.get("escenario"), "objetos": f.get("objetos", ""),
                            "etiquetas": [c for c, _ in pers] + [e for _, e in pers if e] + [f.get("escenario", ""), tipo_n],
                            "epoca": (esc or {}).get("epoca", ""), "tema": (esc or {}).get("tema", ""),
                            "descripcion": f.get("accion") or f.get("objetos") or tipo_n, "lado": f.get("lado") or t.get("lado")})
                    encargos[iid].filas.append(f["id"])
                    pl["ilustracion"] = iid
                    informe["nuevas"].append({"fila": f["id"], "activo": iid})
            if t.get("caras") == "sujeto":
                lado = f.get("lado") or t.get("lado") or "izq"
                pl["caras_rel"] = [(0.1, 0.04, 0.55, 0.62)] if lado == "izq" else [(0.45, 0.04, 0.9, 0.62)]
        sello_v = (f.get("sello") or "").strip().lower()
        if sello_v and sello_v != "ninguno":
            pl["sello"] = sello_v
            pl["sello_t0"] = _num(f.get("sello_t0")) or 0.0
        if f.get("etiqueta") and tipo_n != "mapa":
            lado = f.get("lado") or "centro"
            pl["etiquetas"] = [{"texto": f["etiqueta"], "t0": 0.6,
                                "pos_rel": ({"izq": 0.3, "der": 0.7}.get(lado, 0.5), 0.6)}]
        por_fila[f["id"]] = pl
        planos.append(pl)
    # «imagen = =N»: hereda la ilustración de la fila N
    for pl in planos:
        de = pl.pop("ilustracion_de", None)
        if de:
            if de.startswith("="):
                origen = por_fila[de[1:]]
                pl["ilustracion"] = origen.get("ilustracion")
                pl.setdefault("caras_rel", origen.get("caras_rel"))
                if origen.get("tarjeta"):
                    pl["tarjeta"] = origen["tarjeta"]
            else:
                pl["ilustracion"] = de
                informe["reutilizadas"].append({"fila": pl["id"], "activo": de})
    from .sello import validar_frecuencia
    informe["avisos"] = validar_frecuencia(planos)          # regla del sello: nunca seguidos, ≥ 90 s entre sellos
    informe["sellos"] = [{"fila": p["id"], "variante": p["sello"], "t": round(p["t0"] + p.get("sello_t0", 0.0), 3)}
                         for p in planos if p.get("sello")]
    informe["especial_pct"] = round(100 * len(informe["especiales"]) / max(1, len(filas)), 1)
    informe["tabla_pct"] = round(100 - informe["especial_pct"], 1)
    informe["encargos"] = len(encargos)
    return planos, list(encargos.values()), informe


def _parecida(f: dict, tipo_n: str, pers, indice: list[dict], umbral: float) -> dict | None:
    """Ilustración ya hecha con el mismo tipo, escenario y personajes (con expresión) y una acción parecida."""
    quiero = sorted(f"{c}:{e}" if e else c for c, e in pers)
    pedida = bib.palabras(f"{f.get('accion', '')} {f.get('objetos', '')}")
    mejor, mejor_p = None, 0.0
    for a in indice:
        if a.get("tipo") != "ilustracion" or a.get("tipo_plano") != tipo_n or a.get("escenario") != f.get("escenario"):
            continue
        if sorted(a.get("personajes") or []) != quiero:
            continue
        tiene = bib.palabras(f"{a.get('descripcion', '')} {a.get('objetos', '')}")
        p = len(pedida & tiene) / len(pedida | tiene) if (pedida | tiene) else 1.0
        if p > mejor_p:
            mejor, mejor_p = a, p
    return mejor if mejor is not None and mejor_p >= umbral else None


def _rotulos(celda: str) -> list[dict]:
    """«Núremberg@punto_nuremberg:derecha | Hof@punto_hof» → rótulos del mapa (separador «|»)."""
    out = []
    for parte in re.split(r"\|", celda or ""):
        parte = parte.strip()
        if not parte:
            continue
        txt, _, resto = parte.partition("@")
        punto, _, lado = resto.partition(":")
        r = {"texto": txt.strip()}
        if punto.strip():
            r["punto"] = punto.strip()
        if lado.strip():
            r["lado"] = lado.strip()
        out.append(r)
    return out


# ---------------------------------------------------------------- de borrador a plan del render

def _camara_raster(pl: dict, w: float, h: float) -> dict:
    """Encuadre y cámara en píxeles de la imagen (el render trata la imagen como un escenario de w×h)."""
    rel = pl.get("encuadre_rel")
    cx, cy, an = (rel if rel else (0.5, 0.5, 1.0))
    ancho = min(w, an * w, h * 16 / 9 * (an if rel else 1.0))
    out = {"encuadre": {"cx": cx * w, "cy": cy * h, "ancho": ancho}}
    cam = pl["camara"]
    if cam.startswith("pan_"):
        ancho = min(ancho, 0.82 * w)
        dx, dy = {"pan_der": (1, 0), "pan_izq": (-1, 0), "pan_arriba": (0, -1), "pan_abajo": (0, 1)}[cam]
        alto = ancho * 9 / 16
        x0 = cx * w - dx * (w - ancho) / 2 * (1 if not rel else 0.6)
        y0 = cy * h - dy * (h - alto) / 2 * (1 if not rel else 0.6)
        out["encuadre"] = {"cx": x0, "cy": y0, "ancho": ancho}
        out["pan"] = {"cx": x0 + dx * (w - ancho) * (1 if not rel else 0.6),
                      "cy": y0 + dy * (h - alto) * (1 if not rel else 0.6), "t": [0.1, 0.9]}
        out["camara"] = "pan"
    elif cam == "fijo":
        out["camara"], out["zoom"] = "zoom", 1.0
    else:
        out["camara"] = cam
    return out


def finalizar(planos: list[dict], indice: list[dict], tarjetas_dir: Path | None = None, cfg: dict | None = None) -> list[dict]:
    """Convierte los borradores en planos del render (con las ilustraciones ya en la biblioteca)."""
    from PIL import Image
    ids = {a["id"]: a for a in indice}
    out = []
    for pl in planos:
        p = {k: v for k, v in pl.items() if k not in ("encuadre_rel", "caras_rel")}
        if pl.get("tarjeta"):
            ruta = tarjeta_png(pl["tarjeta"], tarjetas_dir, cfg)
            p["imagen_archivo"] = str(ruta)
            p.update(_camara_raster(pl, 1920, 1080))
        elif pl.get("ilustracion"):
            a = ids.get(pl["ilustracion"])
            if not a or not a.get("archivo"):
                raise ValueError(f"plano {pl['id']}: la ilustración {pl['ilustracion']} aún no existe")
            ruta = bib.CARPETA / a["archivo"]
            w, h = Image.open(ruta).size
            p["escenario"] = a["id"]
            p.update(_camara_raster(pl, w, h))
            if pl.get("caras_rel"):
                p["caras"] = [(x0 * w, y0 * h, x1 * w, y1 * h) for x0, y0, x1, y1 in pl["caras_rel"]]
            for e in p.get("etiquetas") or []:
                fx, fy = e.pop("pos_rel", (0.5, 0.6))
                e["pos"] = (fx * w, fy * h)
        elif pl.get("escenario"):
            a = ids[pl["escenario"]]
            from . import svg as svgmod
            _, _, w, h = svgmod.viewbox(svgmod.leer(bib.CARPETA / a["archivo"]))
            rel = pl.get("encuadre_rel")
            if rel:
                p["encuadre"] = {"cx": rel[0] * w, "cy": rel[1] * h, "ancho": rel[2] * w}
            else:
                p["encuadre"] = {"cx": w / 2, "cy": h / 2, "ancho": w}
            if p["camara"].startswith("pan_") or p["camara"] == "fijo":
                p.update(_camara_raster(pl, w, h))
        out.append(p)
    return out


def tarjeta_png(texto: str, carpeta: Path | None, cfg: dict | None) -> Path:
    """Cartela a pantalla completa: papel crema con la frase grande (tipo tarjeta_texto)."""
    from PIL import Image, ImageDraw
    from . import texto as tx
    from .render import cargar_estilo
    cfg = cfg or cargar_estilo()
    carpeta = Path(carpeta or bib.CARPETA / "tarjetas")
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"tarjeta_{_clave(texto)}.png"
    if ruta.exists():
        return ruta
    c = cfg["cartela"]
    fondo = Image.new("RGB", (1920, 1080), cfg["paleta"].get("noche", "#101824") if "noche" in cfg["paleta"] else "#101824")
    d = ImageDraw.Draw(fondo)
    for k in range(0, 1080, 6):     # rayado fino de fondo, sin degradados
        d.line([(0, k), (1920, k)], fill="#141E2C", width=1)
    im = tx.cartela(texto, {**c, "tam": int(c.get("tam", 64) * 1.5), "max_ancho": 0.7}, 1920)
    fondo.paste(im, ((1920 - im.width) // 2, (1080 - im.height) // 2 - 40), im)
    fondo.save(ruta)
    return ruta
