"""Plan de planos: validación, planificador automático (sin IA) y paso de «reutilizar antes de crear».

Flujo de un vídeo nuevo (regla de Sergi, 1 dic 2026):
1. Se listan las NECESIDADES visuales del guion (escenarios, personajes, objetos, diagramas) → `Necesidad`.
2. `biblioteca.emparejar()` las cruza con la biblioteca; Claude solo juzga los casos dudosos (`juez_claude`).
3. Solo lo marcado «crear» se encarga a Claude con la skill stickman-avanzado (`encargo_dibujo()`), y al terminar
   se registra en biblioteca/indice.yaml con sus metadatos.
4. El plan de planos usa los ids de la biblioteca; `activos_del_plan()` alimenta el informe reutilizados/creados.
"""
from __future__ import annotations

import json
import re

from . import biblioteca as bib

CAMPOS = ("t0", "t1", "escenario")
CAMARAS = ("zoom", "zoom_out", "clave", "pan")


def validar(plan: dict, indice: list[dict], cfg: dict) -> list[str]:
    errores = []
    ids = {a["id"]: a for a in indice}
    planos = plan.get("planos") or []
    if not planos:
        return ["el plan no tiene planos"]
    if not plan.get("duracion_s"):
        errores.append("falta duracion_s")
    caras_ok = set(cfg["personaje"]["caras_permitidas"])
    previo = 0.0
    for p in planos:
        n = p.get("id", "?")
        faltan = [c for c in CAMPOS if c not in p and not (c == "escenario" and p.get("imagen_archivo"))]
        if faltan:
            errores.append(f"plano {n}: falta {', '.join(faltan)}")
            continue
        if p["t1"] <= p["t0"]:
            errores.append(f"plano {n}: t1 <= t0")
        if abs(p["t0"] - previo) > 0.05:
            errores.append(f"plano {n}: hueco o solape con el anterior ({previo:.2f} → {p['t0']:.2f})")
        previo = p["t1"]
        esc = ids.get(p.get("escenario"))
        if p.get("imagen_archivo"):          # tarjeta u otra imagen local fuera de la biblioteca
            pass
        elif not esc or esc["tipo"] not in ("escenario", "diagrama", "ilustracion"):
            errores.append(f"plano {n}: escenario «{p['escenario']}» no está en la biblioteca")
        if p.get("camara", "zoom") not in CAMARAS:
            errores.append(f"plano {n}: cámara desconocida {p.get('camara')}")
        for a in p.get("actores") or []:
            act = ids.get(a.get("id"))
            if not act or act["tipo"] not in ("personaje", "objeto"):
                errores.append(f"plano {n}: actor «{a.get('id')}» no está en la biblioteca")
            elif a.get("cara") and a["cara"] not in caras_ok:
                errores.append(f"plano {n}: cara «{a['cara']}» no permitida")
            for c in ("x", "y", "alto"):
                if c not in a:
                    errores.append(f"plano {n}: actor sin {c}")
        if p.get("cartela") and not p["cartela"].get("texto"):
            errores.append(f"plano {n}: cartela sin texto")
    if abs(previo - float(plan.get("duracion_s", previo))) > 0.05:
        errores.append(f"el último plano acaba en {previo:.2f} y la duración es {plan.get('duracion_s')}")
    return errores


def activos_del_plan(plan: dict) -> list[str]:
    usados = []
    for p in plan["planos"]:
        if p.get("escenario"):
            usados.append(p["escenario"])
        usados += [a["id"] for a in p.get("actores") or []]
    usados += list(plan.get("referencias") or [])      # hojas y referencias usadas para pedir las ilustraciones
    return list(dict.fromkeys(usados))


def resumen_ritmo(plan: dict) -> dict:
    d = sorted(p["t1"] - p["t0"] for p in plan["planos"])
    tipos = [p.get("tipo", "ilustracion") for p in plan["planos"]]
    return {"planos": len(d), "planos_por_minuto": round(len(d) / (plan["duracion_s"] / 60), 1),
            "mediana_s": round(d[len(d) // 2], 2), "min_s": round(d[0], 2), "max_s": round(d[-1], 2),
            "mapas_o_esquemas": round(sum(t != "ilustracion" for t in tipos) / len(tipos), 2)}


# ---------------------------------------------------------------- planificador automático (sin IA)

def agrupar(subs: list[tuple[float, float, str]], objetivo: float = 4.6, maximo: float = 8.0, minimo: float = 2.5):
    """Agrupa bloques de subtítulo en planos de ~4,6 s (cortes justo antes de cada frase)."""
    grupos, actual = [], []
    for s in subs:
        if actual and (s[1] - actual[0][0] > maximo or actual[-1][1] - actual[0][0] >= objetivo):
            grupos.append(actual)
            actual = []
        actual.append(s)
    if actual:
        if grupos and actual[-1][1] - actual[0][0] < minimo:
            grupos[-1] += actual
        else:
            grupos.append(actual)
    return grupos


def _mejor(texto: str, indice: list[dict], tipos: tuple[str, ...], n: int = 1) -> list[dict]:
    pal = bib.palabras(texto)
    ranking = []
    for a in indice:
        if a["tipo"] not in tipos:
            continue
        et = bib.palabras(a.get("etiquetas") or [])
        ranking.append((len(pal & et), a))
    ranking.sort(key=lambda x: -x[0])
    return [a for s, a in ranking[:n] if s > 0]


def planificar(subs, indice: list[dict], duracion: float, protagonista: str | None = None) -> dict:
    """Plan básico y determinista desde los subtítulos (sirve de partida; el bueno lo afina Claude o una persona)."""
    escenarios = [a for a in indice if a["tipo"] == "escenario"]
    if not escenarios:
        raise ValueError("La biblioteca no tiene escenarios")
    prot = protagonista or next((a["id"] for a in indice if "protagonista" in (a.get("etiquetas") or [])), None)
    camaras = ["zoom", "pan", "zoom", "clave", "zoom", "zoom_out", "zoom", "pan", "zoom", "zoom"]
    planos, esc_prev, t_prev = [], escenarios[0]["id"], 0.0
    grupos = agrupar(subs)
    for i, g in enumerate(grupos):
        texto = " ".join(s[2] for s in g)
        t1 = duracion if i == len(grupos) - 1 else g[-1][1] + 0.15
        diag = _mejor(texto, indice, ("diagrama",))
        esc = _mejor(texto, indice, ("escenario",))
        tipo = "ilustracion"
        if diag and (i % 4 == 2 or re.search(r"\b(1[0-9]{3})\b|ciudad|mapa|regi[oó]n", texto)):
            escenario, tipo = diag[0]["id"], "mapa"
        else:
            escenario = esc[0]["id"] if esc else esc_prev
        datos_esc = next(a for a in indice if a["id"] == escenario)
        p = {"id": i + 1, "t0": round(t_prev, 3), "t1": round(t1, 3), "bloque": 1, "escenario": escenario,
             "camara": camaras[i % len(camaras)], "tipo": tipo, "texto": texto, "actores": []}
        if tipo == "ilustracion":
            zonas = datos_esc.get("zonas_libres_x") or [[300, 1600]]
            z = zonas[i % len(zonas)]
            gente = [a["id"] for a in _mejor(texto, indice, ("personaje",), 2)] or ([prot] if prot else [])
            for k, gid in enumerate(gente[:2]):
                x = z[0] + (z[1] - z[0]) * (0.35 + 0.35 * k)
                p["actores"].append({"id": gid, "x": round(x), "y": 985, "alto": 700, "cara": "neutro",
                                     "voltear": k == 1})
            cx = sum(a["x"] for a in p["actores"]) / len(p["actores"]) if p["actores"] else (z[0] + z[1]) / 2
            p["encuadre"] = {"cx": round(cx), "ancho": 1600}
            if p["camara"] == "pan":
                p["pan"] = {"cx": round(cx + 200), "t": [0.2, 0.85]}
        num = re.search(r"\b(1[0-9]{3}|\d+ años)\b", texto)
        if num:
            p["cartela"] = {"texto": num.group(1), "t0": 0.4, "pos": "arriba_izq"}
        planos.append(p)
        esc_prev, t_prev = (escenario if tipo == "ilustracion" else esc_prev), t1
    return {"version": 1, "duracion_s": duracion, "planos": planos, "autor": "planificador automático (sin IA)"}


# ---------------------------------------------------------------- reutilizar antes de crear (con Claude opcional)

ESQUEMA_NECESIDADES = {
    "type": "object",
    "properties": {"necesidades": {"type": "array", "items": {"type": "object", "properties": {
        "tipo": {"type": "string", "enum": list(bib.TIPOS)}, "etiquetas": {"type": "array", "items": {"type": "string"}},
        "epoca": {"type": "string"}, "descripcion": {"type": "string"}, "id_sugerido": {"type": "string"}},
        "required": ["tipo", "etiquetas", "descripcion"]}}},
    "required": ["necesidades"],
}
ESQUEMA_JUEZ = {"type": "object", "properties": {"id": {"type": ["string", "null"]}, "motivo": {"type": "string"}},
                "required": ["id", "motivo"]}


def juez_claude(llamar=None):
    """Devuelve una función juez(necesidad, candidatos) -> id|None que pregunta a Claude (llamada corta, sin
    herramientas). `llamar` = pipeline.guion.claude.llamar_cli (inyectable en las pruebas)."""
    if llamar is None:
        from pipeline.guion.claude import llamar_cli as llamar

    def juez(nec: bib.Necesidad, candidatos: list[dict]) -> str | None:
        cand = [{k: c.get(k) for k in ("id", "tipo", "etiquetas", "epoca", "descripcion", "variantes")} for c in candidatos]
        usuario = ("Necesito este activo visual para un vídeo de estilo stickman avanzado:\n"
                   + json.dumps(bib.asdict(nec), ensure_ascii=False)
                   + "\nCandidatos de la biblioteca de vídeos anteriores:\n" + json.dumps(cand, ensure_ascii=False)
                   + "\n¿Alguno sirve tal cual (misma época/estética, el espectador no notaría incoherencia)? "
                     "Responde el id del que sirva o null si ninguno.")
        res, _, _ = llamar("Eres el director de arte. Reutilizar es prioritario: dibujar es lo más caro.", usuario,
                           esquema=ESQUEMA_JUEZ, esfuerzo="low")
        return res.get("id")

    return juez


def encargo_dibujo(nec: bib.Necesidad) -> str:
    """Texto del encargo para Claude (skill stickman-avanzado) de un activo que NO existe en la biblioteca."""
    carpeta = {"personaje": "personajes", "escenario": "escenarios", "diagrama": "diagramas", "objeto": "objetos"}[nec.tipo]
    return (f"ENCARGO ({nec.tipo}): {nec.descripcion}. Época: {nec.epoca or 'la del vídeo'}. "
            f"Etiquetas: {', '.join(nec.etiquetas)}. Archivo: estilos/stickman/biblioteca/{carpeta}/"
            f"{nec.id_sugerido or 'nuevo'}.svg. Sigue la skill stickman-avanzado y biblioteca/CONTRATO_ACTIVOS.md.")
