"""Prueba A/B de cambios para abaratar el motor (regla de Sergi, 1 dic 2026).

Ningún cambio pensado para ahorrar (modelo o razonamiento más barato, más imágenes por llamada, menos agentes…)
se adopta sin esto: se genera el MISMO fragmento (5-6 planos) con el método actual (A) y con el nuevo (B), se
montan las dos hojas de contacto lado a lado y Sergi elige. Hasta entonces el método actual sigue por defecto y el
nuevo queda como interruptor (estilo.yaml → ilustracion.perfiles / STICKMAN_PERFIL).

A: las ilustraciones de la biblioteca hechas con el perfil por defecto (si faltan, se generan y registran como
   siempre). B: las mismas filas con el otro perfil, guardadas aparte en <carpeta>/ab/<perfil>/ y SIN registrar en
   la biblioteca (no contaminan la reutilización). Respeta el mismo tope de uso y los huecos de agente.
"""
from __future__ import annotations

import json
import time
from dataclasses import replace
from pathlib import Path

from . import biblioteca as bib, chatgpt, tabla
from .render import cargar_estilo, gradacion


def encargos_de(filas_ids: list[str], filas: list[dict], indice: list[dict], cfg: dict) -> list[tabla.Encargo]:
    """Encargos de escena (fase 2) de esas filas, aunque A ya exista en la biblioteca: se compila sin las
    ilustraciones generadas por la tabla (las que tienen `clave`), así salen los mismos ids, prompts y referencias."""
    sin = [a for a in indice if not (a.get("tipo") == "ilustracion" and a.get("clave"))]
    _, enc, _ = tabla.compilar(filas, tabla.cargar_catalogo(), sin, cfg)
    quiero = set(map(str, filas_ids))
    return [e for e in enc if e.fase == 2 and quiero & set(e.filas)]


def _fuente(tam: int):
    from PIL import ImageFont
    try:
        return ImageFont.truetype(str(bib.CARPETA.parent / "fuentes" / "AlegreyaSans-Bold.ttf"), tam)
    except OSError:
        return ImageFont.load_default()


def _miniatura(ruta: Path, cfg: dict, rotulo: str, w: int = 640):
    from PIL import Image, ImageDraw
    im = gradacion(Image.open(ruta).convert("RGB"), (cfg.get("ilustracion") or {}).get("gradacion"))
    W, H = im.size
    h16 = int(W * 9 / 16)
    if h16 < H:
        y0 = (H - h16) // 2
        im = im.crop((0, y0, W, y0 + h16))
    im = im.resize((w, int(w * 9 / 16)), Image.LANCZOS)
    d = ImageDraw.Draw(im)
    f = _fuente(20)
    d.rectangle([0, 0, 16 + int(d.textlength(rotulo, font=f)), 30], fill="#101824")
    d.text((8, 4), rotulo, fill="#EFE6D2", font=f)
    return im


def hoja(rutas: list[tuple[str, Path]], salida: Path, titulo: str, cfg: dict, columnas: int = 3) -> Path:
    from PIL import Image, ImageDraw
    ims = [_miniatura(r, cfg, n) for n, r in rutas]
    filas = (len(ims) + columnas - 1) // columnas
    out = Image.new("RGB", (columnas * 640 + (columnas + 1) * 16, 48 + filas * 360 + (filas + 1) * 16), "#101824")
    ImageDraw.Draw(out).text((16, 8), titulo, fill="#EFE6D2", font=_fuente(32))
    for i, im in enumerate(ims):
        out.paste(im, (16 + (i % columnas) * 656, 48 + 16 + (i // columnas) * 376))
    salida.parent.mkdir(parents=True, exist_ok=True)
    out.save(salida, quality=90)
    return salida


def lado_a_lado(a: Path, b: Path, salida: Path) -> Path:
    from PIL import Image
    ia, ib = Image.open(a), Image.open(b)
    out = Image.new("RGB", (ia.width + ib.width + 24, max(ia.height, ib.height)), "#EFE6D2")
    out.paste(ia, (0, 0))
    out.paste(ib, (ia.width + 24, 0))
    out.save(salida, quality=90)
    return salida


def correr(carpeta: Path, filas_ids: list[str], perfil_b: str = "ahorro", llamar=None) -> dict:
    """Genera A (si falta) y B del fragmento y escribe las hojas en <carpeta>/ab/. Devuelve el informe."""
    cfg = cargar_estilo()
    indice = bib.cargar_indice()
    filas = tabla.leer_tabla(carpeta / "planos.csv")
    enc = encargos_de(filas_ids, filas, indice, cfg)
    if not enc:
        raise ValueError("esas filas no piden ninguna ilustración nueva: no hay nada que comparar")
    perfil_a = chatgpt.con_perfil(cfg)["ilustracion"]["_perfil"]
    if perfil_a == perfil_b:
        raise ValueError(f"el perfil B ({perfil_b}) es el mismo que el actual")
    destino = carpeta / "ab"
    t = time.time()
    # dependencias (hojas y referencias de fase 1) + A: como en el vídeo, se registran en la biblioteca
    sin = [a for a in indice if not (a.get("tipo") == "ilustracion" and a.get("clave"))]
    _, todos, _ = tabla.compilar(filas, tabla.cargar_catalogo(), sin, cfg)
    deps = {r.partition("#")[0] for e in enc for r in e.refs}
    fase1 = [e for e in todos if e.fase == 1 and e.id in deps]
    inf_a = chatgpt.generar(fase1 + enc, indice, cfg, video=str(carpeta), carpeta_video=carpeta, llamar=llamar)
    seg_a = round(time.time() - t, 1)
    indice = bib.cargar_indice()
    enc_b = [replace(e, meta={**e.meta, "archivo": str((destino / perfil_b / f"{e.id}.png").resolve())}) for e in enc]
    t = time.time()
    inf_b = chatgpt.generar(enc_b, indice, cfg, llamar=llamar, registrar=False, perfil=perfil_b)
    seg_b = round(time.time() - t, 1)
    filas_de = {e.id: ",".join(e.filas) for e in enc}
    ra = [(f"plano {filas_de[e.id]} · A {perfil_a}", bib.CARPETA / e.meta["archivo"]) for e in enc]
    rb = [(f"plano {filas_de[e.id]} · B {perfil_b}", Path(e.meta["archivo"])) for e in enc_b]
    ha = hoja(ra, destino / f"hoja_A_{perfil_a}.jpg", f"A - metodo actual ({perfil_a})", cfg)
    hb = hoja(rb, destino / f"hoja_B_{perfil_b}.jpg", f"B - candidato ({perfil_b})", cfg)
    ab = lado_a_lado(ha, hb, destino / "hoja_AB_lado_a_lado.jpg")

    def resumen(inf, seg):
        ll = inf.get("llamadas") or []
        return {"perfil": inf.get("perfil"), "esfuerzo": inf.get("esfuerzo"), "max_por_llamada": inf.get("max_por_llamada"),
                "imagenes_nuevas": len(inf.get("hechas") or []), "ya_hechas": len(inf.get("ya_hechas") or []),
                "llamadas": len(ll), "segundos_llamadas": round(sum(x.get("segundos", 0) for x in ll), 1),
                "segundos_reloj": seg, "uso_inicio": inf.get("uso_inicio"), "uso_fin": inf.get("uso_fin")}
    previas = []          # A hecho antes (en el vídeo): sus llamadas están en el ilustraciones.json del montaje
    for j in carpeta.glob("**/ilustraciones.json"):
        try:
            previas += json.loads(j.read_text(encoding="utf-8")).get("llamadas") or []
        except ValueError:
            pass
    ids_a = {e.id for e in enc}
    ll_a = [x for x in previas if ids_a & set(x.get("lote") or [])]
    informe = {"filas": list(map(str, filas_ids)), "imagenes": [e.id for e in enc], "A": resumen(inf_a, seg_a),
               "A_llamadas_en_el_video": {"llamadas": len(ll_a),
                                          "segundos_llamadas": round(sum(x.get("segundos", 0) for x in ll_a), 1)},
               "B": resumen(inf_b, seg_b), "hoja_A": str(ha), "hoja_B": str(hb), "lado_a_lado": str(ab),
               "decision": "PENDIENTE de Sergi: el perfil por defecto no cambia hasta que elija"}
    (destino / "ab.json").write_text(json.dumps(informe, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return informe
