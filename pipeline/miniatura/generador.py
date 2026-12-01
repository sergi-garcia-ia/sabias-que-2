"""Paso «miniatura»: imagen de fondo (proveedor enchufable) + texto grande (hook) -> 05_miniatura/miniatura.jpg.

Uso:  from pipeline.miniatura import generar_miniatura
      r = generar_miniatura("salida/prueba/<carpeta-del-video>")            # proveedor local (gratis)
      r = generar_miniatura(carpeta, proveedor="openspeaker", confirmado=True)  # de pago

Lee el hook (2-4 palabras), la palabra destacada y el prompt de imagen de 06_ficha/ficha_meta.json (los
propone Claude en el paso «ficha»; si no existe, ejecuta antes la ficha). Formato según
reglas.formato_miniatura del canal (16:9 por defecto -> 1280x720, JPG < 2 MB).

Deja en 05_miniatura/: fondo.png (imagen sin texto), miniatura.jpg (la que se sube) y miniatura.json
(proveedor, coste, prompt, hook, huellas). Marca el paso «miniatura».

Reutilización (docs/DECISIONES.md): el fondo de pago no se vuelve a pedir si fondo.png está intacto y se hizo
con el mismo prompt, proveedor y formato; si solo cambia el texto, se recompone gratis. Los proveedores de pago
necesitan confirmado=True (--confirmar); el local no.
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from pipeline.miniatura import proveedores
from pipeline.miniatura.componer import VERSION_PLANTILLA, componer
from pipeline.video import comprobar_reutilizable, huella_resultado, leer_estado, marcar_paso, sha256_texto


def _leer_json(ruta: Path) -> dict | None:
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _a_png(origen: Path, destino: Path) -> None:
    """Los proveedores devuelven PNG, JPG o WebP: se guarda siempre como PNG de verdad."""
    from PIL import Image
    with Image.open(origen) as im:
        im.convert("RGB").save(destino, "PNG")
    origen.unlink(missing_ok=True)


def _canal(estado: dict) -> dict:
    try:
        from pipeline.canales import cargar_canal
        return cargar_canal(estado["canal"])
    except Exception:
        return estado.get("config_canal") or {}


def elegir_proveedor(canal: dict, proveedor: str | None = None) -> str:
    reglas = canal.get("reglas") or {}
    return (proveedor or reglas.get("miniatura_proveedor") or os.getenv("MINIATURA_PROVEEDOR") or "local").lower()


def aspecto_canal(canal: dict) -> str:
    f = str((canal.get("reglas") or {}).get("formato_miniatura") or "16:9").strip()
    return f if f in proveedores.ASPECTOS else "16:9"


def plan(carpeta: str | Path, proveedor: str | None = None) -> dict:
    """Qué haría generar_miniatura, sin gastar: {"proveedor", "de_pago", "coste_estimado", "fondo_reutilizable", ...}."""
    carpeta = Path(carpeta).resolve()
    canal = _canal(leer_estado(carpeta))
    nombre = elegir_proveedor(canal, proveedor)
    prov = proveedores.obtener(nombre)
    ficha = _leer_json(carpeta / "06_ficha" / "ficha_meta.json") or {}
    d = carpeta / "05_miniatura"
    meta = _leer_json(d / "miniatura.json") or {}
    aspecto = aspecto_canal(canal)
    motivos = (comprobar_reutilizable(d, (meta.get("fondo") or {}).get("huella"),
                                      _entradas_fondo(prompt_final(ficha, canal), nombre, aspecto))
               if ficha else ["falta la ficha (06_ficha/ficha_meta.json)"])
    return {"proveedor": nombre, "de_pago": prov.de_pago, "coste_estimado": prov.coste_estimado,
            "aspecto": aspecto, "fondo_reutilizable": not motivos, "motivos_fondo": motivos, "hay_ficha": bool(ficha)}


def prompt_final(ficha: dict, canal: dict) -> str:
    prompt = ficha.get("prompt_imagen", "").strip()
    extra = (canal.get("reglas") or {}).get("miniatura_estilo_extra")
    if extra:
        prompt += ", " + extra
    return prompt + ". No text, no letters, no watermark. Leave empty dark space on the left third."


def _entradas_fondo(prompt: str, proveedor: str, aspecto: str) -> dict:
    return {"prompt_sha256": sha256_texto(prompt), "proveedor": proveedor, "aspecto": aspecto}


def generar_miniatura(carpeta: str | Path, proveedor: str | None = None, confirmado: bool = False,
                      forzar: bool = False) -> dict:
    carpeta = Path(carpeta).resolve()
    estado = leer_estado(carpeta)
    canal = _canal(estado)
    ficha = _leer_json(carpeta / "06_ficha" / "ficha_meta.json")
    if not ficha or not ficha.get("hook_miniatura") or not ficha.get("prompt_imagen"):
        raise FileNotFoundError("Falta la ficha con el texto y el prompt de la miniatura: ejecuta antes "
                                "python -m pipeline.ficha --carpeta … (o python -m pipeline.publicacion).")
    nombre = elegir_proveedor(canal, proveedor)
    prov = proveedores.obtener(nombre)
    aspecto = aspecto_canal(canal)
    d = carpeta / "05_miniatura"
    d.mkdir(exist_ok=True)
    meta_prev = _leer_json(d / "miniatura.json") or {}
    marca = datetime.now().strftime("%Y%m%d-%H%M%S")
    prompt = prompt_final(ficha, canal)
    ent_fondo = _entradas_fondo(prompt, nombre, aspecto)
    huella_fondo_prev = (meta_prev.get("fondo") or {}).get("huella")
    motivos_fondo = ["se ha pedido --forzar"] if forzar else comprobar_reutilizable(d, huella_fondo_prev, ent_fondo)
    fondo_reutilizado = not motivos_fondo
    if fondo_reutilizado:
        info_fondo = dict(meta_prev["fondo"]["info"], reutilizado=True)
        huella_fondo = huella_fondo_prev
    else:
        if prov.de_pago and not confirmado:
            raise PermissionError(f"Hay que generar el fondo de la miniatura con «{nombre}» ({'; '.join(motivos_fondo)}), "
                                  f"que cuesta {prov.coste_estimado}: hace falta --confirmar. "
                                  "Con --proveedor local se hace gratis.")
        if (d / "fondo.png").exists():
            (d / "fondo.png").rename(d / f"fondo.anterior-{marca}.png")
        tmp = d / ".fondo_nuevo.png"
        info_fondo = prov.generar(prompt, tmp, aspecto)
        _a_png(tmp, d / "fondo.png")
        info_fondo["reutilizado"] = False
        huella_fondo = huella_resultado(d / "fondo.png", ent_fondo)

    hook, destacada = ficha["hook_miniatura"], ficha.get("palabra_destacada", "")
    ent_mini = {"fondo_sha256": huella_fondo["sha256"], "hook": hook, "destacada": destacada,
                "plantilla": VERSION_PLANTILLA, "aspecto": aspecto}
    motivos_mini = ["se ha pedido --forzar"] if forzar else comprobar_reutilizable(d, meta_prev.get("huella"), ent_mini)
    if motivos_mini:
        if (d / "miniatura.jpg").exists():
            (d / "miniatura.jpg").rename(d / f"miniatura.anterior-{marca}.jpg")
        composicion = componer(d / "fondo.png", hook, destacada, d / "miniatura.jpg", aspecto)
        huella_mini = huella_resultado(d / "miniatura.jpg", ent_mini)
    else:
        composicion, huella_mini = meta_prev.get("composicion"), meta_prev["huella"]

    coste = 0 if fondo_reutilizado else info_fondo.get("coste")
    meta = {
        "actualizado": datetime.now().astimezone().isoformat(timespec="seconds"),
        "proveedor": nombre, "de_pago": prov.de_pago, "aspecto": aspecto,
        "hook": hook, "palabra_destacada": destacada, "prompt_imagen": prompt,
        "fondo": {"info": info_fondo, "huella": huella_fondo, "motivos_regenerar": motivos_fondo},
        "composicion": composicion, "huella": huella_mini,
        "recompuesta": bool(motivos_mini), "coste_esta_vez": coste, "unidad_coste": info_fondo.get("unidad"),
        "aviso": None if prov.de_pago else "Fondo generado en local (sin IA): sirve para ver la composición. "
                                           "Para una imagen real configura un proveedor de pago (ver README).",
    }
    (d / "miniatura.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    marcar_paso(carpeta, "miniatura", reutilizada=fondo_reutilizado and not motivos_mini, proveedor=nombre)
    return {"carpeta": carpeta, "miniatura": d / "miniatura.jpg", "meta": meta}
