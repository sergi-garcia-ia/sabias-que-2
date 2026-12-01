"""Estimación de cuota ANTES de lanzar un vídeo completo (no gasta nada, no llama a nadie).

    python -m pipeline.estimar --canal prueba --minutos 10
    python -m pipeline.estimar --canal prueba --minutos 10 --estilo stickman   (como si el canal fuera stickman)
    python -m pipeline.estimar --carpeta salida/prueba/<video>                 (lo que FALTA de un vídeo ya empezado)
    python -m pipeline.estimar ... --json

Qué estima, por paso (0 si el paso ya está hecho y se reutiliza):
- Claude Code (suscripción): llamadas, turnos, tokens y % de la ventana de 5 h. Con medias REALES del historial
  (metas de los vídeos anteriores en salida/); si aún no hay datos, valores por defecto marcados «supuesto».
- ChatGPT/Codex (suscripción): llamadas e imágenes; en stickman, también el % de la ventana de 5 h (0,5 % por imagen con el perfil ahorro, medido el 1 dic 2026).
- Flow / Grok Imagine web: imágenes a hacer en el navegador (incluidas en la suscripción).
- ai33 (OpenSpeaker): créditos y € (si OPENSPEAKER_EUR_POR_CREDITO está en .env).
- Grok API (solo si el canal la usa): $ y €.
Además enseña cómo va AHORA la ventana de Claude (última lectura) y si el vídeo cabe sin pasar del 60 %.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
import time
from pathlib import Path

import pipeline.config  # noqa: F401  (carga .env)
import pipeline.video as video
from pipeline import costes

RAIZ = Path(__file__).resolve().parent.parent

# Valores por defecto (solo si aún no hay historial). Medidos en el vídeo de prueba del 1/12/2026
# (verdugo, 5 min, Claude Code «low»): guion 0,091 $ / 2 turnos, verificación 0,297 $ / 7 turnos, ficha 0,059 $.
POR_DEFECTO = {
    "guion": {"usd_por_min": 0.018, "turnos_por_min": 0.4, "tokens_por_min": 9000, "fijo": False},
    "verificacion": {"usd_por_min": 0.061, "turnos_por_min": 1.4, "tokens_por_min": 40000, "fijo": False},
    "ficha": {"usd": 0.06, "turnos": 1, "tokens": 12000, "fijo": True},
    "lluvia": {"usd": 0.06, "turnos": 1, "tokens": 12000, "fijo": True},
}
# Qué parte de la ventana de 5 h gasta 1 $ de «equivalente API» (Claude Code lo informa en cada llamada). Se mide
# solo con las lecturas de la ventana antes/después de cada llamada; hasta tenerlas, este supuesto (configurable).
VENTANA_POR_USD_POR_DEFECTO = 0.10   # = 10 $ equivalentes llenan la ventana de 5 h (supuesto, plan Pro)
CAR_POR_PALABRA_POR_DEFECTO = 5.74   # medido en la locución de prueba (4.253 caracteres / 741 palabras)
# Motor stickman v2: las ilustraciones las hace ChatGPT (Codex, suscripción), no Claude.
# Coste por imagen medido el 1 dic 2026 en la A/B del verdugo, perfil «ahorro» (el por defecto desde esa fecha):
# ~0,5 % de la ventana de 5 h por imagen (el método «calidad» midió ~1 %). Recuento: 17 imágenes nuevas en
# 2,5 min de la primera prueba; en vídeos siguientes baja al reutilizar la biblioteca (supuesto: 5/min).
STICKMAN_POR_DEFECTO = {"ilustraciones_por_min": 5.0, "pct_por_imagen": 0.5, "max_por_llamada": 3}


def _leer(ruta: Path) -> dict | None:
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _num_env(nombre: str, defecto: float) -> float:
    try:
        return float(os.getenv(nombre) or defecto)
    except ValueError:
        return defecto


def _stickman_ilustracion(cfg_estilo: dict) -> dict:
    """Perfil y coste por imagen del motor stickman (estilo.yaml, tras aplicar el perfil por defecto)."""
    il = dict((cfg_estilo or {}).get("ilustracion") or {})
    nombre = os.getenv("STICKMAN_PERFIL") or il.get("perfil") or "ahorro"
    if nombre == "actual":
        nombre = "calidad"
    il.update((il.get("perfiles") or {}).get(nombre) or {})
    d = STICKMAN_POR_DEFECTO
    return {"perfil": nombre,
            "pct_por_imagen": float(il.get("pct_por_imagen") or _num_env("STICKMAN_PCT_POR_IMAGEN", d["pct_por_imagen"])),
            "max_por_llamada": int(il.get("max_por_llamada") or _num_env("STICKMAN_MAX_POR_LLAMADA", d["max_por_llamada"])),
            "ilustraciones_por_min": _num_env("STICKMAN_ILUSTRACIONES_POR_MIN", d["ilustraciones_por_min"]),
            "fuente": "medido 1 dic 2026 (A/B verdugo, perfil ahorro: 0,5 %/imagen; calidad: 1 %)"}


# --- historial ---------------------------------------------------------------------------------------

def historial(salida: Path | None = None) -> dict:
    """Muestras reales por paso: [{"usd", "turnos", "tokens", "minutos", "delta"}], y car/palabra y créditos/car de voz."""
    salida = Path(salida or video.CARPETA_SALIDA)
    m: dict = {"guion": [], "verificacion": [], "ficha": [], "lluvia": [], "voz": []}
    for est in salida.glob("*/*/estado.json"):
        c = est.parent
        g = _leer(c / "01_guion" / "guion_meta.json")
        v = (_leer(c / "01_guion" / "verificacion.json") or {}).get("meta")
        f = (_leer(c / "06_ficha" / "ficha_meta.json") or {}).get("claude")
        l = _leer(c / "05_miniatura" / "lluvia_meta.json")
        minutos = (g or {}).get("minutos_objetivo") or (g or {}).get("minutos_estimados")
        for paso, info in (("guion", g), ("verificacion", v), ("ficha", f), ("lluvia", l)):
            if info and str(info.get("backend", "")).startswith("cli") and info.get("coste_usd_orientativo"):
                m[paso].append({"usd": info["coste_usd_orientativo"], "turnos": info.get("turnos") or 1,
                                "tokens": (info.get("tokens_entrada") or 0) + (info.get("tokens_salida") or 0),
                                "minutos": minutos or (v or {}).get("minutos_estimados"),
                                "delta": info.get("uso_ventana_delta_5h")})
        voz = _leer(c / "02_audio" / "locucion.json")
        if voz and voz.get("aceptado") and voz.get("caracteres") and voz.get("palabras"):
            buenos = [i for i in voz.get("intentos") or [] if i.get("ok") and i.get("creditos_gastados")]
            m["voz"].append({"car_por_palabra": voz["caracteres"] / voz["palabras"],
                             "creditos_por_car": (buenos[0]["creditos_gastados"] / voz["caracteres"]) if buenos else None})
    return m


def _mediana(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def _ventana_por_usd(h: dict) -> tuple[float, str]:
    pares = [(s["delta"], s["usd"]) for paso in ("guion", "verificacion", "ficha", "lluvia") for s in h[paso]
             if s.get("delta") is not None and s.get("usd")]
    if len(pares) >= 3:
        return sum(d for d, _ in pares) / sum(u for _, u in pares), f"medido ({len(pares)} llamadas)"
    return _num_env("CLAUDE_VENTANA_POR_USD", VENTANA_POR_USD_POR_DEFECTO), "supuesto (aún sin medir)"


def ventana_actual(ahora: float | None = None) -> dict | None:
    """Última lectura de la ventana de 5 h de Claude: {"uso", "reinicio", "maximo", "edad_min"} (uso 0 si ya se reinició)."""
    from pipeline.guion import claude
    ahora = ahora or time.time()
    try:
        u = json.loads(claude.ARCHIVO_USO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    v = (u.get("ventanas") or {}).get("five_hour") or {}
    if v.get("utilization") is None:
        return None
    reinicio = v.get("resetsAt") or 0
    uso = v["utilization"] if reinicio > ahora else 0.0
    return {"uso": uso, "reinicio": reinicio if reinicio > ahora else None, "maximo": claude.uso_maximo(),
            "edad_min": round((ahora - (u.get("anotado") or ahora)) / 60)}


# --- estimación --------------------------------------------------------------------------------------

def _claude_paso(paso: str, minutos: float, h: dict) -> dict:
    d = POR_DEFECTO[paso]
    muestras = h.get(paso) or []
    if d["fijo"]:
        usd = _mediana([s["usd"] for s in muestras])
        turnos = _mediana([s["turnos"] for s in muestras])
        tokens = _mediana([s["tokens"] or None for s in muestras])
        fuente = f"media de {len(muestras)} vídeo(s)" if usd is not None else "supuesto"
        return {"llamadas": 1, "usd": usd if usd is not None else d["usd"],
                "turnos": round(turnos if turnos is not None else d["turnos"]),
                "tokens": round(tokens if tokens is not None else d["tokens"]), "fuente": fuente}
    con_min = [s for s in muestras if s.get("minutos")]
    upm = _mediana([s["usd"] / s["minutos"] for s in con_min])
    tpm = _mediana([s["turnos"] / s["minutos"] for s in con_min])
    kpm = _mediana([s["tokens"] / s["minutos"] for s in con_min if s["tokens"]])
    fuente = f"media de {len(con_min)} vídeo(s), escalada a {minutos:g} min" if upm is not None else "supuesto"
    return {"llamadas": 1, "usd": (upm if upm is not None else d["usd_por_min"]) * minutos,
            "turnos": max(1, round((tpm if tpm is not None else d["turnos_por_min"]) * minutos)),
            "tokens": round((kpm if kpm is not None else d["tokens_por_min"]) * minutos), "fuente": fuente}


def _estilo_yaml(estilo: str | None) -> dict | None:
    if not estilo:
        return None
    ruta = RAIZ / "estilos" / str(estilo) / "estilo.yaml"
    if not ruta.exists():
        return None
    import yaml
    try:
        return yaml.safe_load(ruta.read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001
        return None


def _minutos_canal(texto: str | None) -> float | None:
    """«8-12 min» -> 10 ; «60 s» -> 1."""
    import re
    if not texto:
        return None
    nums = [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d+)?", str(texto))]
    if not nums:
        return None
    v = sum(nums[:2]) / len(nums[:2])
    return v / 60 if re.search(r"\bs(eg)?\b", str(texto)) and "min" not in str(texto) else v


def estimar(canal_id: str | None = None, minutos: float | None = None, carpeta: Path | None = None,
            estilo: str | None = None, salida: Path | None = None) -> dict:
    from pipeline.canales import cargar_canal
    from pipeline.guion.generador import palabras_por_minuto
    from pipeline.miniatura import variantes
    from pipeline.voz import locutor

    estado = video.leer_estado(carpeta) if carpeta else {}
    canal_id = canal_id or estado.get("canal")
    canal = cargar_canal(canal_id)
    estilo = estilo or canal.get("estilo")
    cfg_estilo = _estilo_yaml(estilo) or {}
    minutos = float(minutos or estado.get("minutos_objetivo")
                    or _minutos_canal(((cfg_estilo.get("canal") or {}).get("duracion_objetivo")))
                    or _minutos_canal((canal.get("reglas") or {}).get("duracion_objetivo")) or 8)
    pasos_hechos = {k for k, v in (estado.get("pasos") or {}).items() if (v or {}).get("hecho")}
    h = historial(salida)
    lineas: list[dict] = []

    def hecho(*claves):
        return all(c in pasos_hechos for c in claves)

    # Claude Code
    for paso, nombre, claves in (("guion", "Guion", ("guion",)), ("verificacion", "Verificación", ("verificacion",)),
                                 ("ficha", "Ficha (título, descripción, etiquetas)", ("ficha",)),
                                 ("lluvia", "Miniatura: lluvia de ideas", ("miniatura",))):
        e = _claude_paso(paso, minutos, h)
        lineas.append({"paso": nombre, "proveedor": "Claude Code", "reutilizado": hecho(*claves), **e})
    # El montaje stickman (tabla + ChatGPT) no llama a Claude. Las ilustraciones se cuentan más abajo.
    ventana_usd, fuente_ventana = _ventana_por_usd(h)
    for l in lineas:
        if l["reutilizado"]:
            l.update(llamadas=0, usd=0.0, turnos=0, tokens=0)
        l["ventana_5h"] = l["usd"] * ventana_usd

    # Miniaturas por suscripción (ChatGPT/Codex) y navegador (Flow / Grok Imagine web)
    reglas = canal.get("reglas") or {}
    n_var = variantes.variantes_canal(canal)
    provs = variantes.proveedores_canal(canal)
    principal = str(reglas.get("miniatura_proveedor") or "local").lower()
    lote = max(1, int(os.getenv("CHATGPT_LOTE", "3")))
    miniatura_hecha = hecho("miniatura")
    imagenes = []
    if "chatgpt" in provs:
        imagenes.append({"paso": f"Variantes de miniatura ({n_var})", "proveedor": "ChatGPT (Codex)",
                         "imagenes": n_var, "llamadas": math.ceil(n_var / lote)})
    if principal == "chatgpt":
        imagenes.append({"paso": "Miniatura principal", "proveedor": "ChatGPT (Codex)", "imagenes": 1, "llamadas": 1})
    for p in provs:
        if p in ("grok_imagine_web", "nanobanana_flow"):
            imagenes.append({"paso": f"Variantes de miniatura ({n_var})",
                             "proveedor": {"grok_imagine_web": "Grok Imagine (web)", "nanobanana_flow": "Flow / Nano Banana (web)"}[p],
                             "imagenes": n_var, "llamadas": n_var})
    if principal in ("grok_imagine_web", "nanobanana_flow"):
        imagenes.append({"paso": "Miniatura principal", "proveedor": principal, "imagenes": 1, "llamadas": 1})
    if cfg_estilo and str(estilo).startswith("stickman"):
        sm = _stickman_ilustracion(cfg_estilo)
        n_img = max(1, int(round(minutos * sm["ilustraciones_por_min"])))
        n_ll = max(1, math.ceil(n_img / sm["max_por_llamada"]))
        imagenes.append({"paso": (f"Ilustraciones stickman (~{n_img} nuevas, perfil {sm['perfil']}, "
                                  f"~{sm['pct_por_imagen']:g} % de la ventana de 5 h por imagen)"),
                         "proveedor": "ChatGPT (Codex)", "imagenes": n_img, "llamadas": n_ll,
                         "ventana_5h_pct": round(n_img * sm["pct_por_imagen"], 1),
                         "reutilizado": hecho("montaje"),
                         "fuente": sm["fuente"]})
    for i in imagenes:
        if "reutilizado" not in i:
            i["reutilizado"] = miniatura_hecha
        if i["reutilizado"]:
            i.update(imagenes=0, llamadas=0)
            if "ventana_5h_pct" in i:
                i["ventana_5h_pct"] = 0

    # Pago: ai33 y Grok API
    ppm = palabras_por_minuto(canal)
    car_palabra = _mediana([s["car_por_palabra"] for s in h["voz"]]) or CAR_POR_PALABRA_POR_DEFECTO
    v = locutor.ajustes_voz(canal) if hasattr(locutor, "ajustes_voz") else {"transcripcion": True}
    cred_car = _mediana([s["creditos_por_car"] for s in h["voz"]]) or (
        locutor.CREDITOS_POR_CARACTER + (locutor.CREDITOS_TRANSCRIPCION_POR_CARACTER if v.get("transcripcion") else 0))
    caracteres = round(minutos * ppm * car_palabra)
    creditos = 0 if hecho("audio") else round(caracteres * cred_car)
    precio = costes.eur_por_credito_ai33()
    pago = [{"paso": "Voz (locución)", "proveedor": "OpenSpeaker (ai33)", "reutilizado": hecho("audio"),
             "creditos": creditos, "creditos_maximo": creditos * locutor.MAX_INTENTOS,
             "eur": None if precio is None else creditos * precio, "caracteres": caracteres,
             "fuente": f"{car_palabra:.2f} car/palabra · {cred_car:.2f} créditos/car"
                       + (" (medido)" if h["voz"] else " (supuesto)")}]
    if principal == "grok" and not miniatura_hecha:
        tasa, _ = costes.usd_eur()
        pago.append({"paso": "Miniatura principal", "proveedor": "Grok API", "reutilizado": False,
                     "usd": 0.04, "eur": 0.04 * tasa})

    claude_total = {k: sum(l[k] for l in lineas) for k in ("llamadas", "turnos", "tokens", "usd", "ventana_5h")}
    ahora = ventana_actual()
    recomendacion, motivo = "lanzar", "Cabe en la ventana actual de Claude sin pasar del máximo."
    if not claude_total["llamadas"]:
        motivo = "No le queda nada que use Claude."
    elif ahora:
        tras = ahora["uso"] + claude_total["ventana_5h"]
        if ahora["uso"] >= ahora["maximo"]:
            recomendacion, motivo = "esperar", (f"La ventana de 5 h de Claude ya va por el {ahora['uso']:.0%} "
                                                f"(máximo {ahora['maximo']:.0%}).")
        elif tras > ahora["maximo"]:
            recomendacion, motivo = "esperar", (f"Con este vídeo la ventana pasaría del {ahora['uso']:.0%} al ~{tras:.0%} "
                                                f"(máximo {ahora['maximo']:.0%}): se pausaría a mitad.")
        if recomendacion == "esperar" and ahora.get("reinicio"):
            motivo += " Se reinicia hacia las " + time.strftime("%H:%M", time.localtime(ahora["reinicio"])) + "."
    elif claude_total["ventana_5h"] > _num_env("CLAUDE_USO_MAX", 0.6):
        recomendacion, motivo = "esperar", "El vídeo solo ya pasaría del máximo de una ventana."
    return {"canal": canal_id, "estilo": estilo, "minutos": minutos, "carpeta": str(carpeta) if carpeta else None,
            "pasos_hechos": sorted(pasos_hechos), "claude": lineas, "claude_total": claude_total,
            "ventana_por_usd": ventana_usd, "fuente_ventana": fuente_ventana, "ventana_actual": ahora,
            "imagenes": imagenes, "pago": pago,
            "pago_total": {"creditos_ai33": sum(p.get("creditos", 0) for p in pago),
                           "eur": None if any(p.get("eur") is None and p.get("creditos") for p in pago)
                           else round(sum(p.get("eur") or 0 for p in pago), 2)},
            "recomendacion": recomendacion, "motivo": motivo}


def _miles(n) -> str:
    return f"{round(n):,}".replace(",", ".")


def texto(e: dict) -> str:
    out = [f"Estimación para un vídeo de {e['minutos']:g} min · canal {e['canal']}"
           + (f" · estilo {e['estilo']}" if e.get("estilo") else "")
           + (f" · ya hecho: {', '.join(e['pasos_hechos'])} (cuenta 0)" if e["pasos_hechos"] else ""), ""]
    out.append("Claude Code (suscripción):")
    for l in e["claude"]:
        if l["reutilizado"]:
            out.append(f"  - {l['paso']}: 0 (ya hecho, se reutiliza)")
        else:
            out.append(f"  - {l['paso']}: {l['llamadas']} llamada(s), ~{l['turnos']} turnos, ~{_miles(l['tokens'])} tokens, "
                       f"~{l['ventana_5h']:.0%} de la ventana de 5 h  [{l['fuente']}]")
    t = e["claude_total"]
    out.append(f"  TOTAL Claude: {t['llamadas']} llamadas, ~{t['turnos']} turnos, ~{_miles(t['tokens'])} tokens, "
               f"~{t['ventana_5h']:.0%} de la ventana de 5 h (≈{t['usd']:.2f} $ equivalentes de API, no se pagan; "
               f"conversión {e['fuente_ventana']})")
    a = e.get("ventana_actual")
    if a:
        if a.get("reinicio"):
            out.append(f"  Ventana ahora: {a['uso']:.0%} (máximo {a['maximo']:.0%}; se reinicia a las "
                       f"{time.strftime('%H:%M', time.localtime(a['reinicio']))}; lectura de hace {a['edad_min']} min)")
        else:
            out.append(f"  Ventana ahora: reiniciada desde la última lectura (hace {a['edad_min']} min): 0 % de "
                       f"{a['maximo']:.0%} como máximo")
    else:
        out.append("  Ventana ahora: sin lectura todavía (se lee en cada llamada a Claude)")
    out.append("")
    out.append("Imágenes por suscripción (sin coste extra):")
    for i in e["imagenes"] or [{"paso": "—", "proveedor": "ninguna", "imagenes": 0, "llamadas": 0, "reutilizado": False}]:
        extra = " (ya hecho)" if i["reutilizado"] else ""
        cuota = (f", ~{i['ventana_5h_pct']:g} % de la ventana de 5 h de ChatGPT" if i.get("ventana_5h_pct") else "")
        out.append(f"  - {i['proveedor']}: {i['imagenes']} imagen(es) en {i['llamadas']} llamada(s){cuota}{extra} — {i['paso']}")
    out.append("  (el % de ChatGPT de las ilustraciones stickman está medido; el de miniaturas y el de Flow/Grok web, no)")
    out.append("")
    out.append("De pago:")
    for p in e["pago"]:
        if p.get("creditos") is not None:
            eur = f"{p['eur']:.2f} €" if p.get("eur") is not None else "sin precio en € (OPENSPEAKER_EUR_POR_CREDITO)"
            hecho = " (ya hecho, se reutiliza)" if p["reutilizado"] else ""
            out.append(f"  - {p['proveedor']}: ~{_miles(p['creditos'])} créditos ({_miles(p['caracteres'])} caracteres; "
                       f"hasta {_miles(p['creditos_maximo'])} si el control de calidad pide repetir) · {eur}{hecho}  [{p['fuente']}]")
        else:
            out.append(f"  - {p['proveedor']}: {p['usd']:.2f} $ (~{p['eur']:.2f} €) — {p['paso']}")
    out.append("")
    out.append(("RECOMENDACIÓN: LANZAR AHORA. " if e["recomendacion"] == "lanzar" else "RECOMENDACIÓN: ESPERAR. ")
               + e["motivo"])
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Estimación de cuota antes de lanzar un vídeo (no gasta nada).")
    p.add_argument("--canal")
    p.add_argument("--minutos", type=float)
    p.add_argument("--carpeta", help="vídeo ya empezado: estima solo lo que falta")
    p.add_argument("--estilo", help="estimar como si el canal usara este estilo (p. ej. stickman)")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    if not a.canal and not a.carpeta:
        p.error("indica --canal (y --minutos) o --carpeta")
    e = estimar(a.canal, a.minutos, Path(a.carpeta).resolve() if a.carpeta else None, a.estilo)
    print(json.dumps(e, ensure_ascii=False, indent=2, default=str) if a.json else texto(e), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
