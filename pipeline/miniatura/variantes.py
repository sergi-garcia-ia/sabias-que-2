"""Variantes de miniatura: N conceptos distintos (imagen, encuadre, paleta, ambiente y texto) para elegir a ojo.

Uso:  python -m pipeline.miniatura --carpeta … --variantes 10 [--proveedor grok] [--estimar] [--confirmar]

Cada proveedor tiene su carpeta, 05_miniatura/variantes_<proveedor>/ (así se pueden comparar IAs con ideas
distintas). Los conceptos están en esa carpeta, en conceptos.json, una lista de
{"concepto", "hook", "destacada", "color", "prompt"} que se puede editar a mano. Si no existe (o tiene menos de
N), Claude los propone en una sola llamada (Claude Code, suscripción, esfuerzo low) con textos sacados del guion
verificado. Cada variante: fondo_XX.png (IA, sin texto) + miniatura_XX.jpg (texto puesto por el código).
Además hoja_contactos.jpg (todas numeradas) y variantes.json (prompts, coste, huellas).

No toca 05_miniatura/miniatura.jpg (la principal). Misma regla de reutilización: un fondo intacto hecho con el
mismo prompt, proveedor y formato no se vuelve a pagar; con un proveedor de pago, generar pide --confirmar.
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from pipeline import fragmentos
from pipeline.cuota import PausaCuota
from pipeline.miniatura import proveedores
from pipeline.miniatura.componer import COLORES, VERSION_PLANTILLA, _fuente, componer
from pipeline.miniatura.generador import _a_png, _canal, _entradas_fondo, _leer_json, aspecto_canal, elegir_proveedor
from pipeline.video import comprobar_reutilizable, huella_resultado, leer_estado, marcar_pendiente_importar, ruta_legible

SUFIJO = ". No text, no letters, no watermark. Main subject on the right half; leave the left third dark and empty."
ESQUEMA = {
    "type": "object",
    "properties": {"conceptos": {"type": "array", "items": {
        "type": "object",
        "properties": {"concepto": {"type": "string"}, "hook": {"type": "string"}, "destacada": {"type": "string"},
                       "color": {"type": "string", "enum": list(COLORES)}, "prompt": {"type": "string"}},
        "required": ["concepto", "hook", "destacada", "color", "prompt"]}}},
    "required": ["conceptos"],
}
SISTEMA = """Eres director de arte de miniaturas de YouTube para un canal de divulgación. Propón {n} conceptos de
miniatura MUY distintos entre sí (sujeto, encuadre, paleta de color y ambiente) para el vídeo indicado.
Para cada uno: "concepto" (una línea en español), "hook" (2-4 palabras en {idioma}, en mayúsculas, que provoquen
curiosidad; cada hook distinto; solo hechos que aparecen en el guion, nada inventado), "destacada" (una palabra del
hook), "color" de la palabra destacada y "prompt" (en inglés, imagen fotográfica o ilustrada SIN texto, 16:9,
sujeto en la mitad derecha y el tercio izquierdo oscuro y vacío, sin gore explícito)."""


def ruta(carpeta: Path, proveedor: str) -> Path:
    clase = proveedores.PROVEEDORES.get(proveedor)
    return carpeta / "05_miniatura" / f"variantes_{getattr(clase, 'carpeta', None) or proveedor}"


FORTALEZAS = {
    "grok": "fotografía y cine realista (luz, texturas, atmósfera)",
    "grok_imagine_web": "fotografía y cine realista (luz, texturas, atmósfera)",
    "chatgpt": "ilustración con estilos muy marcados (cómic, manuscrito iluminado, cartel, grabado, acuarela, tarot…)",
    "nanobanana_flow": "mezclas y materiales (plastilina, 3D, collage, vidriera, pop-art, doble exposición, maquetas…)",
    "gemini": "mezclas y materiales (plastilina, 3D, collage, vidriera, pop-art, doble exposición, maquetas…)",
    "openspeaker": "fotografía realista", "fal": "foto e ilustración", "local": "fondos abstractos",
}
ESQUEMA_LLUVIA = {
    "type": "object",
    "properties": {"conceptos": {"type": "array", "items": {
        "type": "object",
        "properties": {**ESQUEMA["properties"]["conceptos"]["items"]["properties"],
                       "proveedor": {"type": "string"}, "estilo": {"type": "string"}},
        "required": ["proveedor", "estilo", "concepto", "hook", "destacada", "color", "prompt"]}}},
    "required": ["conceptos"],
}
SISTEMA_LLUVIA = """Eres director de arte de miniaturas de YouTube para un canal de divulgación. Haz una lluvia de ideas
de {total} miniaturas para el vídeo indicado: {n} para cada IA de esta lista, aprovechando lo que mejor hace cada una:
{reparto}
TODAS con un estilo visual distinto (ningún estilo repetido, ni entre IAs ni con los ya usados que se indican) y con
encuadres, paletas y ambientes variados. Para cada una: "proveedor" (el nombre exacto de la IA), "estilo" (2-5
palabras en español), "concepto" (una línea en español), "hook" (2-4 palabras en {idioma}, en mayúsculas, que
provoquen curiosidad; todos distintos; solo hechos que aparecen en el guion, nada inventado), "destacada" (una palabra
del hook), "color" de la palabra destacada y "prompt" (en inglés, imagen SIN texto, 16:9, sujeto en la mitad derecha
y el tercio izquierdo oscuro y vacío, sin gore explícito)."""


MAX_CAR_GUION = 6000  # la miniatura solo necesita la historia a grandes rasgos


def _contexto(carpeta: Path) -> tuple[str, str]:
    canal = _canal(leer_estado(carpeta))
    ficha = _leer_json(carpeta / "06_ficha" / "ficha_meta.json") or {}
    titulo = carpeta / "06_ficha" / "titulo.txt"
    guion = carpeta / "01_guion" / "guion_verificado.md"
    usuario = (f"Título: {titulo.read_text(encoding='utf-8').strip() if titulo.exists() else ficha.get('titulo', '')}\n"
               f"Hook de la miniatura principal (no lo repitas): {ficha.get('hook_miniatura', '')}\n\nGuion verificado:\n"
               + (fragmentos.extracto(guion.read_text(encoding="utf-8"), MAX_CAR_GUION) if guion.exists() else ""))
    idioma = {"es": "español", "en": "inglés", "ca": "catalán"}.get(canal.get("idioma"), "español")
    return usuario, idioma


def conceptos_de(carpeta: Path, nombre: str) -> list[dict]:
    return (_leer_json(ruta(carpeta, nombre) / "conceptos.json") or {}).get("conceptos") or []


def preparar_lluvia(carpeta: Path, nombres: list[str], n: int, llamar=None) -> list[str]:
    """Deja conceptos.json (≥ N ideas) en la carpeta de cada proveedor. Los que faltan salen de UNA llamada a Claude
    con estilos distintos entre IAs y distintos de los ya usados. Numeración: proveedor en la posición p -> p*N+1…
    Devuelve los proveedores a los que se les han propuesto ideas ahora. Escribe 05_miniatura/lluvia_ideas.md."""
    from pipeline.guion import claude
    from pipeline.guion.claude import ErrorGuion
    carpeta = Path(carpeta).resolve()
    faltan = [p for p in nombres if len(conceptos_de(carpeta, p)) < n]
    if faltan:
        usados = [f"{c.get('estilo') or c.get('concepto')}" for p in nombres if p not in faltan
                  for c in conceptos_de(carpeta, p)]
        usuario, idioma = _contexto(carpeta)
        if usados:
            usuario = "Estilos ya usados (no los repitas):\n- " + "\n- ".join(usados) + "\n\n" + usuario
        reparto = "\n".join(f"- {p}: {FORTALEZAS.get(p, 'cualquier estilo')}" for p in faltan)
        with fragmentos.con_registro(carpeta, "miniatura (lluvia de ideas)"):
            datos, _info, _ = (llamar or claude.llamar_cli)(
                SISTEMA_LLUVIA.format(total=n * len(faltan), n=n, reparto=reparto, idioma=idioma), usuario,
                esfuerzo=os.getenv("CLAUDE_FICHA_EFFORT") or None, esquema=ESQUEMA_LLUVIA, herramientas="", timeout=600)
        if isinstance(_info, dict):  # para la estimación de cuota (medias reales por llamada)
            (carpeta / "05_miniatura").mkdir(parents=True, exist_ok=True)
            (carpeta / "05_miniatura" / "lluvia_meta.json").write_text(json.dumps(
                {"generado": datetime.now().astimezone().isoformat(timespec="seconds"),
                 **{k: v for k, v in _info.items() if k != "traza"}}, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8")
        todos = (datos or {}).get("conceptos") or []
        if len(todos) < n * len(faltan):
            raise ErrorGuion(f"Claude ha propuesto {len(todos)} ideas de {n * len(faltan)}")
        por_prov = {p: [c for c in todos if c.get("proveedor") == p] for p in faltan}
        if any(len(v) < n for v in por_prov.values()):  # si no ha respetado el reparto, se reparte en orden
            por_prov = {p: todos[k * n:(k + 1) * n] for k, p in enumerate(faltan)}
        marca = datetime.now().strftime("%Y%m%d-%H%M%S")
        for p in faltan:
            pos = nombres.index(p)
            lista = [{**c, "proveedor": p, "id": pos * n + k} for k, c in enumerate(por_prov[p][:n], 1)]
            d = ruta(carpeta, p)
            d.mkdir(parents=True, exist_ok=True)
            if (d / "conceptos.json").exists():
                (d / "conceptos.json").rename(d / f"conceptos.anterior-{marca}.json")
            (d / "conceptos.json").write_text(json.dumps({"proveedor": p, "conceptos": lista}, ensure_ascii=False,
                                                         indent=2) + "\n", encoding="utf-8")
    escribir_lluvia_md(carpeta, nombres)
    return faltan


def escribir_lluvia_md(carpeta: Path, nombres: list[str]) -> Path:
    filas = ["# Lluvia de ideas de miniaturas", "", "| # | IA | Estilo / concepto | Gancho (destacada) |", "|---|---|---|---|"]
    for p in nombres:
        for k, c in enumerate(conceptos_de(carpeta, p), 1):
            filas.append(f"| {c.get('id') or k} | {p} | {c.get('estilo') or ''} {c.get('concepto') or ''} | "
                         f"{c.get('hook')} ({c.get('destacada')}) |")
    destino = carpeta / "05_miniatura" / "lluvia_ideas.md"
    destino.parent.mkdir(exist_ok=True)
    destino.write_text("\n".join(filas) + "\n", encoding="utf-8")
    return destino


def escribir_prompts_manual(d: Path, prov, conceptos: list[dict], num) -> Path:
    """Para los proveedores de navegador (Grok Imagine web, Nano Banana en Flow): prompts listos para pegar."""
    (d / "importar").mkdir(parents=True, exist_ok=True)
    partes = [f"# Prompts para {prov.nombre}", "",
              "Pega cada prompt en la web (formato 16:9 horizontal) y guarda la imagen en "
              f"`{d.name}/importar/` como `fondo_XX.png` (XX = número de la idea). Después vuelve a lanzar la miniatura "
              "y el código pone el gancho.", ""]
    for i, c in enumerate(conceptos, 1):
        partes += [f"## {num(i)} · {c.get('estilo') or c.get('concepto') or ''} · gancho «{c['hook']}»",
                   "```", c["prompt"] + SUFIJO, "```", ""]
    destino = d / getattr(prov, "archivo_prompts", "prompts_manual.md")
    destino.write_text("\n".join(partes), encoding="utf-8")
    return destino


def cargar_conceptos(d: Path, carpeta: Path, n: int, llamar=None, nombre: str | None = None,
                     nombres: list[str] | None = None) -> tuple[list[dict], bool]:
    """(conceptos, propuestos_ahora). Respeta conceptos.json si tiene al menos N; si no, lluvia de ideas."""
    from pipeline.ficha.generador import limpiar_hook
    d.mkdir(parents=True, exist_ok=True)
    nuevos = False
    if len((_leer_json(d / "conceptos.json") or {}).get("conceptos") or []) < n:
        lista = nombres if nombres and nombre in nombres else [nombre]
        nuevos = bool(preparar_lluvia(carpeta, lista, n, llamar))
    previo = (_leer_json(d / "conceptos.json") or {}).get("conceptos") or []
    limpios = []
    for c in previo[:n]:
        hook, dest, _ = limpiar_hook(c["hook"], c.get("destacada", ""))
        limpios.append({**c, "hook": hook, "destacada": dest, "color": c.get("color") or "amarillo"})
    return limpios, nuevos


def plan_variantes(carpeta: str | Path, n: int, proveedor: str | None = None) -> dict:
    carpeta = Path(carpeta).resolve()
    canal = _canal(leer_estado(carpeta))
    nombre = elegir_proveedor(canal, proveedor)
    prov = proveedores.obtener(nombre)
    aspecto = aspecto_canal(canal)
    d = ruta(carpeta, nombre)
    conceptos = ((_leer_json(d / "conceptos.json") or {}).get("conceptos") or [])
    meta = _leer_json(d / "variantes.json") or {}
    previas = {v["n"]: v for v in meta.get("variantes", [])}
    a_generar = n
    if len(conceptos) >= n:
        a_generar = sum(1 for i, c in enumerate(conceptos[:n], 1) if _motivos(d, i, previas, c, nombre, aspecto))
    return {"proveedor": nombre, "de_pago": prov.de_pago, "coste_estimado": prov.coste_estimado,
            "a_generar": a_generar, "hay_conceptos": len(conceptos) >= n}


def _motivos(d: Path, i: int, previas: dict, c: dict, nombre: str, aspecto: str) -> list[str]:
    prev = previas.get(i) or {}
    return comprobar_reutilizable(d, prev.get("huella_fondo"), _entradas_fondo(c["prompt"] + SUFIJO, nombre, aspecto))


PROVEEDORES_POR_DEFECTO = ["grok_imagine_web", "chatgpt", "nanobanana_flow"]
VARIANTES_POR_DEFECTO = 10


def proveedores_canal(canal: dict) -> list[str]:
    lista = (canal.get("reglas") or {}).get("miniatura_proveedores")
    return [str(p).lower() for p in lista] if lista else list(PROVEEDORES_POR_DEFECTO)


def variantes_canal(canal: dict) -> int:
    return int((canal.get("reglas") or {}).get("miniatura_variantes") or VARIANTES_POR_DEFECTO)


def generar_todas(carpeta: str | Path, n: int | None = None, nombres: list[str] | None = None,
                  confirmado: bool = False, forzar: bool = False, llamar=None) -> dict:
    """Paso por defecto de la miniatura: N variantes (10) por cada IA del canal, con ideas distintas para cada una.
    Un proveedor que no puede (falta --confirmar, límite de ChatGPT, error) no para a los demás.
    Devuelve {proveedor: {"ok": bool, "resultado" | "error", "pendientes_importar"}}."""
    carpeta = Path(carpeta).resolve()
    canal = _canal(leer_estado(carpeta))
    n = n or variantes_canal(canal)
    nombres = nombres or proveedores_canal(canal)
    for p in nombres:
        proveedores.obtener(p)  # nombre desconocido -> error claro antes de gastar nada
    preparar_lluvia(carpeta, nombres, n, llamar)
    salida = {}
    for p in nombres:
        try:
            r = generar_variantes(carpeta, n, proveedor=p, confirmado=confirmado, forzar=forzar, llamar=llamar)
            salida[p] = {"ok": not any(v.get("error") for v in r["meta"]["variantes"]), "resultado": r,
                         "pendientes_importar": r["meta"]["pendientes_importar"]}
        except PausaCuota as e:  # límite de uso: no es un error; lo hecho queda guardado y se sigue luego
            salida[p] = {"ok": False, "error": f"{type(e).__name__}: {e}",
                         "pausa_cuota": {"proveedor": e.proveedor, "reanudar_en": e.reanudar_en}}
        except (PermissionError, proveedores.ErrorMiniatura, RuntimeError, ValueError) as e:
            salida[p] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    # Variantes de proveedores manuales sin importar: marca en estado.json (el panel espera, no da error).
    pendientes = {}
    for p, r in salida.items():
        if r.get("pendientes_importar"):
            dir_importar = Path(os.getenv("MINIATURA_MANUAL_DIR") or r["resultado"]["dir"] / "importar")
            pendientes[p] = {"faltan": r["pendientes_importar"], "carpeta": ruta_legible(dir_importar)}
    marcar_pendiente_importar(carpeta, pendientes)
    return salida


def generar_variantes(carpeta: str | Path, n: int, proveedor: str | None = None, confirmado: bool = False,
                      forzar: bool = False, llamar=None) -> dict:
    carpeta = Path(carpeta).resolve()
    canal = _canal(leer_estado(carpeta))
    nombre = elegir_proveedor(canal, proveedor)
    prov = proveedores.obtener(nombre)
    aspecto = aspecto_canal(canal)
    d = ruta(carpeta, nombre)
    conceptos, propuestos = cargar_conceptos(d, carpeta, n, llamar, nombre, proveedores_canal(canal))
    meta_prev = _leer_json(d / "variantes.json") or {}
    previas = {v["n"]: v for v in meta_prev.get("variantes", [])}
    motivos = {i: (["se ha pedido --forzar"] if forzar else _motivos(d, i, previas, c, nombre, aspecto))
               for i, c in enumerate(conceptos, 1)}
    pendientes = [i for i, m in motivos.items() if m]

    def num(i: int) -> int:  # número de la idea (campo "id" del concepto) para nombrar los archivos
        return int(conceptos[i - 1].get("id") or i)
    if pendientes and prov.de_pago and not confirmado:
        raise PermissionError(f"Hay que generar {len(pendientes)} fondos con «{nombre}» ({prov.coste_estimado} cada "
                              "uno): hace falta --confirmar.")
    marca = datetime.now().strftime("%Y%m%d-%H%M%S")
    resultado = {i: dict(previas.get(i) or {}) for i in motivos}
    unidad = next((v.get("unidad") for v in previas.values() if v.get("unidad")), None)

    def guardar(coste: float) -> dict:
        lista = [resultado[i] for i in sorted(resultado)]
        meta = {"actualizado": datetime.now().astimezone().isoformat(timespec="seconds"), "proveedor": nombre,
                "aspecto": aspecto, "plantilla": VERSION_PLANTILLA, "conceptos_propuestos_ahora": propuestos,
                "coste_esta_vez": round(coste, 4), "unidad_coste": unidad, "hoja_contactos": "hoja_contactos.jpg",
                "variantes": lista}
        (d / "variantes.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return meta

    if isinstance(prov, proveedores.Manual):
        escribir_prompts_manual(d, prov, conceptos, num)

    # 1) fondos: los que faltan, por tandas (ChatGPT hace 2-3 por llamada; el resto, de uno en uno)
    lote = max(1, int(os.getenv("CHATGPT_LOTE", "3"))) if hasattr(prov, "generar_lote") else 1
    coste = 0.0
    for k in range(0, len(pendientes), lote):
        tanda = pendientes[k:k + lote]
        trabajos = []
        for i in tanda:
            trabajos.append((i, conceptos[i - 1]["prompt"] + SUFIJO, d / f".fondo_nuevo_{num(i):02d}.png"))
        try:
            if lote > 1:
                with fragmentos.con_registro(carpeta, f"miniatura ({nombre})"):
                    infos = prov.generar_lote([(p, t) for _, p, t in trabajos], aspecto)
            else:
                infos = [prov.generar(trabajos[0][1], trabajos[0][2], aspecto)]
        except proveedores.LimiteChatGPT as e:  # límite de uso: se para aquí, lo hecho queda guardado
            for i, _, _ in trabajos:
                resultado[i] = {"n": i, "error": f"LimiteChatGPT: {e}"}
            guardar(coste)
            raise
        except proveedores.FondoPendiente as e:  # importación manual: aún no está el fondo en importar/
            infos = [{"pendiente": str(e)}]
        except Exception as e:  # una tanda fallida no tumba las demás
            infos = [{"error": f"{type(e).__name__}: {e}"}] * len(trabajos)
        for (i, prompt, tmp), info in zip(trabajos, infos):
            v = {"n": i, "prompt": prompt, "proveedor": nombre}
            if info.get("pendiente"):
                v["pendiente"] = info["pendiente"]
            elif info.get("error") or not tmp.exists():
                v["error"] = info.get("error") or "no se ha generado la imagen"
            else:
                fondo = d / f"fondo_{num(i):02d}.png"
                if fondo.exists():  # el anterior se guarda solo cuando el nuevo ya ha salido bien
                    fondo.rename(d / f"fondo_{num(i):02d}.anterior-{marca}.png")
                _a_png(tmp, fondo)
                v.update(huella_fondo=huella_resultado(d / f"fondo_{num(i):02d}.png", _entradas_fondo(prompt, nombre, aspecto)),
                         coste=info.get("coste") or 0, reutilizado=False)
                unidad = info.get("unidad") or unidad
                coste += float(v["coste"] or 0)
            resultado[i] = v
        guardar(coste)

    # 2) composición del texto (gratis) para todas las que tienen fondo
    for i, c in enumerate(conceptos, 1):
        v = resultado[i]
        v.update(n=i, id=num(i), concepto=c.get("concepto"), hook=c["hook"], destacada=c["destacada"], color=c["color"],
                 prompt=c["prompt"] + SUFIJO, proveedor=nombre)
        if i not in pendientes:
            v.update(coste=0, reutilizado=True)
            v.pop("error", None)
            v.pop("pendiente", None)
        if v.get("error") or v.get("pendiente"):
            v.pop("archivo", None)
            continue
        try:
            v["composicion"] = componer(d / f"fondo_{num(i):02d}.png", c["hook"], c["destacada"], d / f"miniatura_{num(i):02d}.jpg",
                                        aspecto, c["color"])
            v["archivo"] = f"miniatura_{num(i):02d}.jpg"
        except Exception as e:
            v["error"] = f"{type(e).__name__}: {e}"
    lista = [resultado[i] for i in sorted(resultado)]
    hoja = hoja_contactos([d / v["archivo"] if v.get("archivo") else None for v in lista], d / "hoja_contactos.jpg",
                          numeros=[num(v["n"]) for v in lista])
    meta = guardar(coste)
    meta["pendientes_importar"] = sum(1 for v in lista if v.get("pendiente"))
    return {"carpeta": carpeta, "dir": d, "hoja": hoja, "meta": meta}


def hoja_contactos(imagenes: list[Path | None], destino: Path, columnas: int = 2, ancho_celda: int = 640,
                   numeros: list[int] | None = None) -> Path:
    """Rejilla numerada (2 columnas) para comparar las variantes de un vistazo."""
    alto_celda = ancho_celda * 9 // 16
    margen = 16
    filas = max(1, -(-len(imagenes) // columnas))
    hoja = Image.new("RGB", (columnas * (ancho_celda + margen) + margen, filas * (alto_celda + margen) + margen),
                     (24, 24, 24))
    dibujo = ImageDraw.Draw(hoja)
    f = _fuente(44)
    for k, ruta_img in enumerate(imagenes):
        x = margen + (k % columnas) * (ancho_celda + margen)
        y = margen + (k // columnas) * (alto_celda + margen)
        if ruta_img and ruta_img.exists():
            with Image.open(ruta_img) as im:
                hoja.paste(ImageOps.fit(im.convert("RGB"), (ancho_celda, alto_celda)), (x, y))
        else:
            dibujo.rectangle([x, y, x + ancho_celda, y + alto_celda], fill=(60, 0, 0))
        bx, by = x + ancho_celda - 78, y + alto_celda - 62  # número abajo a la derecha, lejos del texto
        dibujo.rectangle([bx, by, bx + 78, by + 62], fill=(0, 0, 0))
        dibujo.text((bx + 39, by + 31), str(numeros[k] if numeros else k + 1), font=f, fill=(255, 212, 0), anchor="mm")
    hoja.save(destino, "JPEG", quality=88, optimize=True)
    return destino
