"""Desglose de coste por vídeo: cuánto ha costado cada fase y el total.

Se guarda en la carpeta de cada vídeo:
    costes.json   (para el programa: líneas por fase, totales e historial de cambios)
    costes.md     (para leer, en español)

Se recalcula a partir de lo que cada paso ya deja guardado (guion_meta.json, verificacion.json, locucion.json,
montaje_costes.json, ficha_meta.json, miniatura.json, variantes.json, subtitulos.json). video.marcar_paso() lo llama al terminar cada
paso, así que siempre está al día. Como se recalcula entero (no se suma a lo anterior), relanzar un paso NO cuenta
dos veces: cada fase se sobrescribe y los cambios quedan en «historial».

Tipos de línea: «pago», «incluido en suscripción» (0 €, se apunta el uso), «reutilizado (0)» y «gratis (local)».
Precios: OPENSPEAKER_EUR_POR_CREDITO (si no está, la voz sale solo en créditos; no se inventa un precio) y
USD_EUR (tipo de cambio para los precios en dólares, p. ej. Grok Imagine por API).

Uso:  python -m pipeline.costes                    (último vídeo generado)
      python -m pipeline.costes --canal prueba     (último de ese canal)
      python -m pipeline.costes --video salida/prueba/<carpeta>
      python -m pipeline.costes --todos            (recalcula todos los vídeos)
"""
import argparse
import hashlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import pipeline.config  # noqa: F401  (carga .env)
import pipeline.video as video
from pipeline import fragmentos

PAGO, SUSCRIPCION, REUTILIZADO, GRATIS = "pago", "incluido en suscripción", "reutilizado (0)", "gratis (local)"
FASES = (
    ("guion", "Guion"),
    ("verificacion", "Verificación"),
    ("voz", "Voz"),
    ("montaje", "Montaje"),
    ("miniatura_ficha", "Miniatura / ficha"),
    ("subtitulos", "Subtítulos"),
)
CREDITOS_POR_CARACTER_AI33 = 1.29   # medido en la primera locución real (5.477 créditos / 4.253 caracteres)
USD_EUR_POR_DEFECTO = 0.86          # aproximado; cámbialo con USD_EUR en .env
SUSCRIPCION_PROVEEDORES = {"chatgpt": "ChatGPT (Codex, suscripción)",
                           "nanobanana_flow": "Nano Banana Lite (Flow, suscripción)",
                           "grok_imagine_web": "Grok Imagine web (suscripción)",
                           "manual": "Importación manual"}


def _num_env(nombre: str) -> float | None:
    try:
        v = float(str(os.getenv(nombre, "")).replace(",", "."))
    except ValueError:
        return None
    return v if v > 0 else None


def usd_eur() -> tuple[float, bool]:
    """(tipo de cambio, ¿configurado?)"""
    v = _num_env("USD_EUR")
    return (v, True) if v else (USD_EUR_POR_DEFECTO, False)


def eur_por_credito_ai33() -> float | None:
    return _num_env("OPENSPEAKER_EUR_POR_CREDITO")


def _leer(ruta: Path) -> dict | None:
    try:
        return json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _linea(concepto, proveedor, unidades="", tipo=SUSCRIPCION, eur=0.0, original=None, estimado=False, nota="",
           fecha=None):
    return {"concepto": concepto, "proveedor": proveedor, "unidades": unidades, "tipo": tipo,
            "coste_eur": None if eur is None else round(float(eur), 4),
            "coste_original": original, "estimado": bool(estimado), "nota": nota, "fecha": fecha}


def _usd(importe: float, concepto, proveedor, unidades, estimado=False, nota="", fecha=None) -> dict:
    tasa, configurada = usd_eur()
    if not configurada:
        nota = (nota + "; " if nota else "") + f"cambio aprox. {tasa} €/$ (USD_EUR)"
    return _linea(concepto, proveedor, unidades, PAGO, importe * tasa, {"importe": round(importe, 4), "moneda": "USD"},
                  estimado, nota, fecha)


def _claude(info: dict | None, concepto: str, fecha=None) -> dict | None:
    if not info:
        return None
    partes = []
    if info.get("tokens_entrada") or info.get("tokens_salida"):
        partes.append(f"{info.get('tokens_entrada', 0):,} tokens entrada + {info.get('tokens_salida', 0):,} salida"
                      .replace(",", "."))
    if info.get("turnos"):
        partes.append(f"{info['turnos']} turnos")
    nota = ""
    if info.get("coste_usd_orientativo"):
        nota = f"equivale a {info['coste_usd_orientativo']:.3f} $ de API (no se paga)"
    backend = str(info.get("backend") or "")
    if backend.startswith("api"):
        return _linea(concepto, f"Claude API ({info.get('modelo')})", ", ".join(partes), PAGO, None,
                      nota="API de Anthropic: coste según tokens, no calculado", fecha=fecha)
    return _linea(concepto, f"Claude Code ({info.get('modelo') or 'suscripción'})", ", ".join(partes) or "1 llamada",
                  SUSCRIPCION, 0.0, nota=nota, fecha=fecha)


# --- Fases -------------------------------------------------------------------------------------------

def _fase_guion(c: Path) -> list[dict]:
    m = _leer(c / "01_guion" / "guion_meta.json")
    l = _claude(m, "Escritura del guion", (m or {}).get("generado"))
    return [l] if l else []


def _fase_verificacion(c: Path) -> list[dict]:
    m = _leer(c / "01_guion" / "verificacion.json")
    if not m:
        return []
    info = m.get("meta") or {}
    l = _claude(info, "Verificación de datos", info.get("generado"))
    if l and info.get("busquedas") is not None:
        l["unidades"] = (l["unidades"] + ", " if l["unidades"] else "") + f"{info['busquedas']} búsquedas"
    return [l] if l else []


def _creditos_ai33(creditos: float, concepto: str, estimado: bool, nota="", fecha=None) -> dict:
    precio = eur_por_credito_ai33()
    unidades = f"{round(creditos):,} créditos".replace(",", ".")
    if precio is None:
        nota = (nota + "; " if nota else "") + "sin precio por crédito (OPENSPEAKER_EUR_POR_CREDITO)"
    return _linea(concepto, "OpenSpeaker (ai33)", unidades, PAGO, None if precio is None else creditos * precio,
                  {"importe": round(creditos), "moneda": "créditos ai33"}, estimado, nota, fecha)


def _fase_voz(c: Path) -> list[dict]:
    m = _leer(c / "02_audio" / "locucion.json")
    if not m:
        return []
    lineas = []
    for it in m.get("intentos") or []:
        gastados = it.get("creditos_gastados")
        estimado = False
        nota = "medido con el saldo antes/después"
        if gastados is None:
            caracteres = sum(t.get("caracteres", 0) for t in it.get("trozos") or []) or m.get("caracteres", 0)
            gastados, estimado, nota = caracteres * CREDITOS_POR_CARACTER_AI33, True, "estimado por caracteres"
        if it.get("creditos_reutilizados_checkpoint"):
            lineas.append(_creditos_ai33(it["creditos_reutilizados_checkpoint"],
                                         f"Locución, trozos pagados en una ejecución cortada (reutilizados)", False,
                                         "pagados antes del corte; no se han vuelto a pagar",
                                         it.get("inicio") or m.get("generado")))
        estado_it = "aceptado" if it.get("ok") else "rechazado por el control de calidad"
        lineas.append(_creditos_ai33(gastados, f"Locución, intento {it.get('intento', len(lineas) + 1)} ({estado_it})",
                                     estimado, nota, it.get("inicio") or m.get("generado")))
    if not lineas and m.get("caracteres"):  # locución antigua sin intentos
        total = m.get("creditos_gastados_total")
        lineas.append(_creditos_ai33(total if total is not None else m["caracteres"] * CREDITOS_POR_CARACTER_AI33,
                                     "Locución", total is None, fecha=m.get("generado")))
    reus = m.get("reutilizaciones") or []
    if reus:
        lineas.append(_linea(f"Locución reutilizada ({len(reus)} vez/veces)", "OpenSpeaker (ai33)", "0 créditos",
                             REUTILIZADO, 0.0))
    return lineas


def _fondo_principal(c: Path) -> list[dict]:
    m = _leer(c / "05_miniatura" / "miniatura.json")
    if not m:
        return []
    info = (m.get("fondo") or {}).get("info") or {}
    prov = m.get("proveedor") or info.get("proveedor") or "?"
    fecha = ((m.get("fondo") or {}).get("huella") or {}).get("fecha") or m.get("actualizado")
    lineas = []
    coste, unidad = info.get("coste"), str(info.get("unidad") or "")
    if prov == "local":
        lineas.append(_linea("Fondo de la miniatura principal", "local (Pillow)", "1 imagen", GRATIS, 0.0))
    elif prov in SUSCRIPCION_PROVEEDORES:
        lineas.append(_linea("Fondo de la miniatura principal", SUSCRIPCION_PROVEEDORES[prov], "1 imagen", SUSCRIPCION, 0.0))
    elif "USD" in unidad and coste is not None:
        lineas.append(_usd(float(coste), "Fondo de la miniatura principal", f"{prov} ({info.get('modelo', '')})".strip(),
                           "1 imagen", estimado="estimado" in unidad, fecha=fecha))
    elif "crédito" in unidad and coste is not None:
        lineas.append(_creditos_ai33(float(coste), "Fondo de la miniatura principal", False, fecha=fecha))
    else:
        lineas.append(_linea("Fondo de la miniatura principal", prov, "1 imagen", PAGO if m.get("de_pago") else SUSCRIPCION,
                             None if m.get("de_pago") else 0.0, nota="coste desconocido" if m.get("de_pago") else "",
                             fecha=fecha))
    if info.get("reutilizado"):
        lineas.append(_linea("Fondo de la miniatura principal reutilizado", prov, "0", REUTILIZADO, 0.0))
    return lineas


def _variantes(c: Path) -> list[dict]:
    from pipeline.miniatura import proveedores  # import tardío: Pillow solo hace falta aquí
    lineas = []
    for archivo in sorted((c / "05_miniatura").glob("variantes_*/variantes.json")):
        m = _leer(archivo) or {}
        prov = m.get("proveedor") or archivo.parent.name.removeprefix("variantes_")
        vs = [v for v in m.get("variantes") or [] if v.get("archivo") or v.get("huella_fondo")]
        if not vs:
            continue
        reutilizadas = sum(1 for v in vs if v.get("reutilizado"))
        fechas = [(v.get("huella_fondo") or {}).get("fecha") for v in vs]
        fecha = max([f for f in fechas if f] or [m.get("actualizado")]) if (any(fechas) or m.get("actualizado")) else None
        nombre = f"Variantes de miniatura ({prov})"
        if prov in SUSCRIPCION_PROVEEDORES:
            lineas.append(_linea(nombre, SUSCRIPCION_PROVEEDORES[prov], f"{len(vs)} imágenes", SUSCRIPCION, 0.0))
        elif prov == "local":
            lineas.append(_linea(nombre, "local (Pillow)", f"{len(vs)} imágenes", GRATIS, 0.0))
        else:
            precio = getattr(proveedores, "Grok", None)
            precio = (getattr(precio, "PRECIOS", {}) or {}).get("grok-imagine-image-2.0") if prov == "grok" else None
            total_usd, estimado = 0.0, False
            for v in vs:
                if v.get("coste") and "USD" in str(v.get("unidad") or ""):
                    total_usd += float(v["coste"])
                elif precio is not None:  # reutilizada: se apuntó 0 en la última pasada; su generación costó el precio
                    total_usd, estimado = total_usd + precio, True
            if total_usd or precio is not None:
                lineas.append(_usd(total_usd, nombre, f"{prov} API", f"{len(vs)} imágenes", estimado,
                                   "precio de lista por imagen" if estimado else "", fecha))
            else:
                lineas.append(_linea(nombre, prov, f"{len(vs)} imágenes", PAGO, None, nota="coste desconocido",
                                     fecha=fecha))
        if reutilizadas:
            lineas.append(_linea(f"{nombre}: {reutilizadas} reutilizadas en la última pasada", prov, "0",
                                 REUTILIZADO, 0.0))
    return lineas


def _fase_miniatura_ficha(c: Path) -> list[dict]:
    lineas = []
    f = _leer(c / "06_ficha" / "ficha_meta.json")
    if f:
        l = _claude(f.get("claude"), "Ficha (título, descripción, etiquetas)", f.get("generado"))
        if l:
            lineas.append(l)
        if f.get("reutilizada"):
            lineas.append(_linea("Ficha reutilizada", "Claude Code", "0", REUTILIZADO, 0.0))
    if (c / "05_miniatura" / "lluvia_ideas.md").exists():
        lineas.append(_linea("Lluvia de ideas de miniaturas", "Claude Code (suscripción)", "1 llamada", SUSCRIPCION, 0.0))
    return lineas + _fondo_principal(c) + _variantes(c)


def _fase_montaje(c: Path) -> list[dict]:
    """03_montaje/montaje_costes.json (lo escribe el estilo al montar; p. ej. estilos/stickman)."""
    rutas = sorted(c.glob("0*_montaje/montaje_costes.json"))
    m = _leer(rutas[0]) if rutas else None
    if not m:
        return []
    fecha = m.get("generado")
    estilo = m.get("estilo") or "estilo"
    lineas = [_linea(f"Render del vídeo ({estilo})", "local (resvg + ffmpeg, música sintetizada)", "1 render", GRATIS,
                     float(m.get("coste_eur") or 0.0), nota=m.get("nota", ""), fecha=fecha)]
    if m.get("imagenes_chatgpt"):
        uso = (m.get("uso_chatgpt_5h") or {})
        ini, fin = (uso.get("inicio") or {}).get("cinco_horas"), (uso.get("fin") or {}).get("cinco_horas")
        nota = f"ventana 5 h: {ini:.0f} % → {fin:.0f} %" if ini is not None and fin is not None else ""
        lineas.append(_linea("Ilustraciones nuevas", SUSCRIPCION_PROVEEDORES["chatgpt"],
                             f"{m['imagenes_chatgpt']} imágenes, {m.get('llamadas_chatgpt', 0)} llamadas", SUSCRIPCION,
                             0.0, nota=nota, fecha=fecha))
    if m.get("activos_reutilizados"):
        lineas.append(_linea("Activos reutilizados de la biblioteca", "biblioteca del estilo",
                             f"{m['activos_reutilizados']} activos", REUTILIZADO, 0.0, fecha=fecha))
    if m.get("llamadas_claude_montaje"):
        lineas.append(_linea("Plan de planos", "Claude Code (suscripción)", f"{m['llamadas_claude_montaje']} llamadas",
                             SUSCRIPCION, 0.0, fecha=fecha))
    return lineas


def _fase_subtitulos(c: Path) -> list[dict]:
    m = _leer(c / "07_subtitulos" / "subtitulos.json")
    if not m:
        return []
    return [_linea("Subtítulos .srt/.vtt", "local (desde la transcripción)", f"{m.get('subtitulos', '')} bloques".strip(),
                   GRATIS, float(m.get("coste") or 0))]


CALCULOS = {"guion": _fase_guion, "verificacion": _fase_verificacion, "voz": _fase_voz,
            "montaje": _fase_montaje, "miniatura_ficha": _fase_miniatura_ficha, "subtitulos": _fase_subtitulos}


# --- Cálculo, guardado y texto -------------------------------------------------------------------

def _resumir(lineas: list[dict]) -> dict:
    eur = sum(l["coste_eur"] or 0 for l in lineas)
    sin_precio = [l for l in lineas if l["coste_eur"] is None]
    creditos = sum(l["coste_original"]["importe"] for l in lineas
                   if (l.get("coste_original") or {}).get("moneda") == "créditos ai33")
    return {"total_eur": round(eur, 4), "creditos_ai33": creditos, "lineas_sin_precio": len(sin_precio),
            "estimado": any(l["estimado"] for l in lineas)}


def calcular(carpeta: Path) -> dict:
    """Desglose actual (sin escribir nada)."""
    carpeta = Path(carpeta)
    est = video.leer_estado(carpeta)
    fases = {}
    for clave, nombre in FASES:
        lineas = CALCULOS[clave](carpeta)
        fases[clave] = {"nombre": nombre, "lineas": lineas, **_resumir(lineas)}
    todas = [l for f in fases.values() for l in f["lineas"]]
    tasa, configurada = usd_eur()
    return {"canal": est.get("canal"), "titulo": est.get("titulo"), "carpeta": carpeta.name,
            "fases": fases, "total": _resumir(todas),
            "prompts": fragmentos.resumen_registro(carpeta),
            "precios": {"usd_eur": tasa, "usd_eur_configurado": configurada,
                        "eur_por_credito_ai33": eur_por_credito_ai33()}}


def _huella_fase(f: dict) -> str:
    return hashlib.sha256(json.dumps(f["lineas"], sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def actualizar(carpeta: Path) -> dict:
    """Recalcula y guarda costes.json y costes.md. Las fases se sobrescriben (sin doble conteo); cada cambio de una
    fase se apunta en «historial» con su total de entonces."""
    carpeta = Path(carpeta)
    datos = calcular(carpeta)
    previo = _leer(carpeta / "costes.json") or {}
    historial = list(previo.get("historial") or [])
    ahora = datetime.now().astimezone().isoformat(timespec="seconds")
    for clave, f in datos["fases"].items():
        f["huella"] = _huella_fase(f)
        antes = ((previo.get("fases") or {}).get(clave) or {}).get("huella")
        if f["lineas"] and f["huella"] != antes:
            historial.append({"fecha": ahora, "fase": clave, "total_eur": f["total_eur"],
                              "creditos_ai33": f["creditos_ai33"], "lineas": len(f["lineas"])})
    datos["actualizado"] = ahora
    datos["historial"] = historial[-200:]
    tmp = carpeta / "costes.json.tmp"
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(carpeta / "costes.json")
    (carpeta / "costes.md").write_text(texto(datos), encoding="utf-8")
    return datos


def eur(v: float | None) -> str:
    return "—" if v is None else f"{v:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def total_corto(datos: dict) -> str:
    t = datos["total"]
    partes = [eur(t["total_eur"])]
    if t["creditos_ai33"] and eur_por_credito_ai33() is None:
        partes.append(f"+ {round(t['creditos_ai33']):,} créditos ai33".replace(",", "."))
    return " ".join(partes) + (" (estimado)" if t["estimado"] else "")


def texto(datos: dict) -> str:
    out = [f"# Coste del vídeo: {datos.get('titulo')}", "",
           f"Canal: {datos.get('canal')} · carpeta: {datos.get('carpeta')}", ""]
    for clave, f in datos["fases"].items():
        out.append(f"## {f['nombre']}: {eur(f['total_eur'])}"
                   + (f" + {round(f['creditos_ai33']):,} créditos ai33".replace(",", ".")
                      if f["creditos_ai33"] and eur_por_credito_ai33() is None else ""))
        if not f["lineas"]:
            out.append("- Sin datos (paso no hecho o aún no existe en el pipeline)." if clave != "montaje"
                       else "- Aún no existe en el pipeline.")
        for l in f["lineas"]:
            orig = l.get("coste_original") or {}
            extra = f" ({orig['importe']} {orig['moneda']})" if orig.get("moneda") == "USD" else ""
            detalle = " · ".join(x for x in (l["unidades"], l["nota"]) if x)
            out.append(f"- {l['concepto']} — {l['proveedor']} — {l['tipo']}: {eur(l['coste_eur'])}{extra}"
                       + (" [estimado]" if l["estimado"] else "") + (f" — {detalle}" if detalle else ""))
        out.append("")
    out.append(f"**Total: {total_corto(datos)}**")
    if datos.get("prompts"):
        out.append("")
        out.append("## Tamaño de lo enviado a los LLM (prompts)")
        for paso, r in datos["prompts"].items():
            out.append(f"- {paso}: {r['llamadas']} llamada(s), {r['caracteres']:,} caracteres (~{r['tokens_aprox']:,} tokens), "
                       f"la mayor de {r['mayor']:,}".replace(",", "."))
    p = datos["precios"]
    out.append("")
    out.append(f"Precios usados: {p['usd_eur']} €/$" + ("" if p["usd_eur_configurado"] else " (aproximado; USD_EUR en .env)")
               + " · ai33: " + (f"{p['eur_por_credito_ai33']} €/crédito" if p["eur_por_credito_ai33"]
                                else "sin precio por crédito (OPENSPEAKER_EUR_POR_CREDITO en .env)"))
    out.append(f"Actualizado: {datos.get('actualizado', '')}")
    return "\n".join(out) + "\n"


def ultimo_video(canal: str | None = None) -> Path | None:
    """El vídeo con actividad más reciente (estado.json modificado más tarde)."""
    patron = f"{canal}/*/estado.json" if canal else "*/*/estado.json"
    archivos = list(Path(video.CARPETA_SALIDA).glob(patron))
    return max(archivos, key=lambda a: a.stat().st_mtime).parent if archivos else None


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Desglose de coste por fase de un vídeo (y lo guarda en su carpeta).")
    p.add_argument("--video", help="carpeta del vídeo (si no, el último generado)")
    p.add_argument("--canal", help="el último vídeo de este canal")
    p.add_argument("--todos", action="store_true", help="recalcula y guarda el desglose de todos los vídeos")
    p.add_argument("--json", action="store_true", help="salida en JSON")
    a = p.parse_args(argv)
    if a.todos:
        for est in sorted(Path(video.CARPETA_SALIDA).glob("*/*/estado.json")):
            d = actualizar(est.parent)
            print(f"{video.ruta_legible(est.parent)}: {total_corto(d)}")
        return 0
    carpeta = Path(a.video) if a.video else ultimo_video(a.canal)
    if not carpeta or not (carpeta / "estado.json").is_file():
        print("ERROR: no hay ningún vídeo" + (f" en el canal {a.canal}" if a.canal else "") + " (o la carpeta no existe).",
              file=sys.stderr)
        return 1
    d = actualizar(carpeta)
    print(json.dumps(d, ensure_ascii=False, indent=2) if a.json else texto(d))
    print(f"Guardado en {video.ruta_legible(carpeta)}/costes.md y costes.json", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
