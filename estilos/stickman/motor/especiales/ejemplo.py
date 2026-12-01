"""Plantilla de plano especial: un escenario SVG de la biblioteca, fijo y sin personajes, con la cartela de la fila.

Úsalo como punto de partida (copia el archivo con otro nombre). La fila: `tipo=especial; modulo=ejemplo;
escenario=<id SVG>`.
"""
from __future__ import annotations


def plano(fila: dict, ctx: dict) -> dict:
    pl = dict(ctx["plano"])
    ids = {a["id"]: a for a in ctx["indice"]}
    esc = fila.get("escenario") or next(a["id"] for a in ctx["indice"] if a.get("tipo") == "diagrama")
    if esc not in ids:
        raise ValueError(f"especial/ejemplo: escenario «{esc}» no está en la biblioteca")
    pl.update({"escenario": esc, "tipo": "esquema", "camara": "zoom", "zoom": 1.0, "actores": []})
    return pl
