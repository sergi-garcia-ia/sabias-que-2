"""Resumen de gasto de los últimos días, por canal y por fase, y aviso de gastos que no encajan con lo normal.

Por defecto enseña dos campos lado a lado: «Gasto 7 días» y «Gasto 30 días».
    python -m pipeline.gastos                 (7 y 30 días; avisa de gastos raros)
    python -m pipeline.gastos --dias 90       (añade una columna de 90 días)
    python -m pipeline.gastos --revisado      (marca los gastos raros actuales como revisados y deja seguir la cola)

Cada línea de coste (pipeline/costes.py) cuenta el día en que se gastó (fecha de la generación). Lo reutilizado
no suma. Los créditos de ai33 van aparte mientras no haya OPENSPEAKER_EUR_POR_CREDITO.

Gastos raros (la cola del panel no empieza vídeos nuevos hasta que se marquen como revisados):
  - un pago donde lo normal es la suscripción (p. ej. la API de Grok en vez de Grok Imagine web, o la API de Claude);
  - créditos de ai33 gastados en intentos de voz rechazados por el control de calidad;
  - voz con más créditos por carácter de lo normal (> 1,6; lo normal es ~1,29);
  - una fase que cuesta más del doble que la mediana de esa fase en los demás vídeos del canal (con 3 o más vídeos).
"""
import argparse
import hashlib
import json
import statistics
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pipeline.video as video
from pipeline import costes

DIAS_POR_DEFECTO = (7, 30)
CREDITOS_POR_CARACTER_MAX = 1.6
FACTOR_MEDIANA = 2.0
MIN_VIDEOS_COMPARAR = 3
PROVEEDORES_RESERVA = {"grok": "la API de pago de Grok (lo normal es Grok Imagine web, incluido en la suscripción)"}


def _archivo_revisados() -> Path:
    return Path(video.CARPETA_SALIDA) / ".gastos_revisados.json"


def _fecha(texto, defecto: datetime) -> datetime:
    try:
        f = datetime.fromisoformat(str(texto))
        return f if f.tzinfo else f.astimezone()
    except (TypeError, ValueError):
        return defecto


def videos_con_costes() -> list[dict]:
    """Desglose de cada vídeo de salida/ (calculado al momento), con canal, carpeta y fecha de creación."""
    lista = []
    for est in sorted(Path(video.CARPETA_SALIDA).glob("*/*/estado.json")):
        carpeta = est.parent
        try:
            d = costes.calcular(carpeta)
            creado = _fecha(video.leer_estado(carpeta).get("creado"), datetime.fromtimestamp(est.stat().st_mtime).astimezone())
        except Exception:  # noqa: BLE001 - un vídeo roto no debe tumbar el resumen
            continue
        lista.append({"carpeta": carpeta, "canal": d["canal"] or carpeta.parent.name, "titulo": d["titulo"],
                      "creado": creado, "costes": d})
    return lista


def _vacio() -> dict:
    return {"eur": 0.0, "creditos": 0.0, "estimado": False, "sin_precio": 0}


def _sumar(celda: dict, l: dict) -> None:
    if l["tipo"] == costes.REUTILIZADO:
        return
    celda["eur"] += l["coste_eur"] or 0
    orig = l.get("coste_original") or {}
    if orig.get("moneda") == "créditos ai33":
        celda["creditos"] += orig["importe"]
    celda["estimado"] |= bool(l["estimado"])
    if l["coste_eur"] is None and orig.get("moneda") != "créditos ai33":
        celda["sin_precio"] += 1


def resumen(dias: int, vids: list[dict] | None = None, ahora: datetime | None = None) -> dict:
    """{"dias", "total", "canales": {canal: {"total", "fases": {fase: celda}}}} con lo gastado en los últimos N días."""
    vids = videos_con_costes() if vids is None else vids
    ahora = ahora or datetime.now().astimezone()
    desde = ahora - timedelta(days=dias)
    out = {"dias": dias, "total": _vacio(), "canales": {}}
    for v in vids:
        for clave, f in v["costes"]["fases"].items():
            for l in f["lineas"]:
                if not (desde <= _fecha(l.get("fecha"), v["creado"]) <= ahora + timedelta(minutes=5)):
                    continue
                canal = out["canales"].setdefault(v["canal"], {"total": _vacio(), "fases": {}})
                for celda in (canal["fases"].setdefault(clave, _vacio()), canal["total"], out["total"]):
                    _sumar(celda, l)
    return out


def celda_texto(c: dict | None) -> str:
    if not c or (not c["eur"] and not c["creditos"] and not c["sin_precio"]):
        return "0,00 €"
    partes = [costes.eur(c["eur"])]
    if c["creditos"]:
        precio = costes.eur_por_credito_ai33()
        if precio is None:
            partes.append(f"+ {round(c['creditos']):,} cr. ai33".replace(",", "."))
    if c["sin_precio"]:
        partes.append(f"+ {c['sin_precio']} sin precio")
    return " ".join(partes) + (" (est.)" if c["estimado"] else "")


def tabla(resumenes: list[dict]) -> list[list[str]]:
    """Filas [canal, fase, gasto N1 días, gasto N2 días…]: una por canal y fase, el total del canal y el total."""
    nombres = dict(costes.FASES)
    canales = sorted({c for r in resumenes for c in r["canales"]})
    filas = [["Canal", "Fase"] + [f"Gasto {r['dias']} días" for r in resumenes]]
    for canal in canales:
        fases = [k for k, _ in costes.FASES if any(k in (r["canales"].get(canal) or {}).get("fases", {}) for r in resumenes)]
        for k in fases:
            filas.append([canal, nombres[k]] + [celda_texto(((r["canales"].get(canal) or {}).get("fases") or {}).get(k))
                                                for r in resumenes])
        filas.append([canal, "TOTAL canal"] + [celda_texto((r["canales"].get(canal) or {}).get("total")) for r in resumenes])
    filas.append(["TODOS", "TOTAL"] + [celda_texto(r["total"]) for r in resumenes])
    return filas


# --- Gastos raros ------------------------------------------------------------------------------------

def _id(*partes) -> str:
    return hashlib.sha256("|".join(str(p) for p in partes).encode()).hexdigest()[:16]


def _valor(celda: dict) -> float:
    """Para comparar fases: euros, o créditos si no hay euros."""
    return celda["eur"] if celda["eur"] else celda["creditos"]


def anomalias(vids: list[dict] | None = None, dias: int = 30, ahora: datetime | None = None) -> list[dict]:
    """Gastos que no encajan con lo normal en los últimos `dias` días. Cada uno: id, video, canal, fase, motivo."""
    vids = videos_con_costes() if vids is None else vids
    ahora = ahora or datetime.now().astimezone()
    desde = ahora - timedelta(days=dias)
    out = []

    def anadir(v, fase, motivo, *clave):
        out.append({"id": _id(v["carpeta"].name, fase, *clave), "video": video.ruta_legible(v["carpeta"]),
                    "titulo": v["titulo"], "canal": v["canal"], "fase": dict(costes.FASES)[fase], "motivo": motivo})

    totales = {}  # (canal, fase) -> [(video, valor)]
    for v in vids:
        for clave, f in v["costes"]["fases"].items():
            recientes = [l for l in f["lineas"] if _fecha(l.get("fecha"), v["creado"]) >= desde]
            celda = _vacio()
            for l in f["lineas"]:
                _sumar(celda, l)
            totales.setdefault((v["canal"], clave), []).append((v, _valor(celda), bool(recientes)))
            for l in recientes:
                if l["tipo"] != costes.PAGO:
                    continue
                orig = l.get("coste_original") or {}
                importe = f"{orig.get('importe')} {orig.get('moneda')}" if orig else costes.eur(l["coste_eur"])
                prov = str(l["proveedor"]).split()[0]
                if prov in PROVEEDORES_RESERVA:
                    anadir(v, clave, f"«{l['concepto']}»: {importe} con {PROVEEDORES_RESERVA[prov]}.",
                           l["concepto"], importe)
                elif str(l["proveedor"]).startswith("Claude API"):
                    anadir(v, clave, f"«{l['concepto']}» se hizo con la API de pago de Claude, no con la suscripción.",
                           l["concepto"])
                if "rechazado" in l["concepto"]:
                    anadir(v, clave, f"«{l['concepto']}»: {importe} gastados en una voz que no pasó el control de "
                                     "calidad.", l["concepto"], importe)
            if clave == "voz" and recientes:
                loc = costes._leer(v["carpeta"] / "02_audio" / "locucion.json") or {}
                car = loc.get("caracteres") or 0
                aceptados = [it for it in loc.get("intentos") or [] if it.get("ok") and it.get("creditos_gastados")]
                if car and aceptados and aceptados[-1]["creditos_gastados"] / car > CREDITOS_POR_CARACTER_MAX:
                    ratio = aceptados[-1]["creditos_gastados"] / car
                    anadir(v, clave, f"La voz gastó {ratio:.2f} créditos por carácter (lo normal es ~"
                                     f"{costes.CREDITOS_POR_CARACTER_AI33}).", "ratio", round(ratio, 2))
    for (canal, clave), lista in totales.items():
        for v, valor, reciente in lista:
            otros = [x for w, x, _ in lista if w is not v and x > 0]
            if not reciente or len(otros) < MIN_VIDEOS_COMPARAR or valor <= 0:
                continue
            mediana = statistics.median(otros)
            if valor > FACTOR_MEDIANA * mediana:
                anadir(v, clave, f"La fase costó {valor:g} frente a una mediana de {mediana:g} en los otros "
                                 f"{len(otros)} vídeos del canal (más del doble).", "mediana", round(valor, 4))
    return out


def revisados() -> set[str]:
    try:
        return set(json.loads(_archivo_revisados().read_text(encoding="utf-8")).get("revisados") or [])
    except (OSError, ValueError, AttributeError):
        return set()


def sin_revisar(lista: list[dict] | None = None) -> list[dict]:
    hechos = revisados()
    return [a for a in (anomalias() if lista is None else lista) if a["id"] not in hechos]


def marcar_revisados(ids) -> int:
    todos = revisados() | set(ids)
    archivo = _archivo_revisados()
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text(json.dumps({"revisados": sorted(todos),
                                   "actualizado": datetime.now().astimezone().isoformat(timespec="seconds")},
                                  indent=1) + "\n", encoding="utf-8")
    return len(todos)


# --- Texto / CLI ---------------------------------------------------------------------------------------

def texto(dias: tuple[int, ...] = DIAS_POR_DEFECTO) -> str:
    vids = videos_con_costes()
    filas = tabla([resumen(d, vids) for d in dias])
    anchos = [max(len(f[i]) for f in filas) for i in range(len(filas[0]))]
    lineas = ["  ".join(c.ljust(a) for c, a in zip(f, anchos)).rstrip() for f in filas]
    lineas.insert(1, "  ".join("-" * a for a in anchos))
    raros = anomalias(vids, max(dias))
    pendientes = sin_revisar(raros)
    out = ["Resumen de gasto (lo reutilizado no suma; «cr. ai33» = créditos de la voz sin precio en €)", ""] + lineas + [""]
    if pendientes:
        out.append(f"⚠ {len(pendientes)} gasto(s) que no encajan con lo normal (la cola no empieza vídeos nuevos "
                   "hasta revisarlos; después: python -m pipeline.gastos --revisado):")
        out += [f"  - [{a['canal']} · {a['fase']}] {a['titulo']}: {a['motivo']}" for a in pendientes]
    elif raros:
        out.append(f"Gastos raros: {len(raros)}, todos revisados.")
    else:
        out.append("Ningún gasto fuera de lo normal.")
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Gasto de los últimos 7 y 30 días por canal y fase, y gastos raros.")
    p.add_argument("--dias", type=int, action="append", help="añade otra columna de N días (se puede repetir)")
    p.add_argument("--revisado", action="store_true", help="marca como revisados los gastos raros actuales")
    a = p.parse_args(argv)
    if a.revisado:
        pendientes = sin_revisar()
        marcar_revisados(x["id"] for x in pendientes)
        print(f"{len(pendientes)} gasto(s) marcados como revisados. La cola puede seguir.")
        return 0
    dias = tuple(dict.fromkeys(list(DIAS_POR_DEFECTO) + [d for d in (a.dias or []) if d > 0]))
    print(texto(dias))
    return 0


if __name__ == "__main__":
    sys.exit(main())
