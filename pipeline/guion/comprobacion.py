"""Comprobación automática de estilo del guion (solo avisos, nunca bloquea).

Detecta: frases de narrador-instructor en primera persona o de tutorial, palabras prohibidas
del canal, desviación de la duración objetivo, si falta la frase de cierre y si el objeto de la
pistola de Chéjov no se plantea pronto y se cumple después. NO verifica datos: eso será el paso
«verificacion».
"""
from __future__ import annotations

import re
import unicodedata

# Frases típicas de instructor / tutorial. Se buscan sin distinguir mayúsculas ni acentos.
PATRONES_INSTRUCTOR = [
    r"\byo (har[ií]a|creo|pienso|recomiendo|te recomiendo|os recomiendo|opino)\b",
    r"\b(te|os) (voy|vamos) a (ensenar|explicar|contar|mostrar|ayudar|dar)\b",
    r"\bvoy a (ensenarte|explicarte|contarte|mostrarte|ensenaros|explicaros|contaros|mostraros)\b",
    r"\b(hoy|ahora) (te |os )?(vamos|voy) a (ver|hablar|aprender|descubrir)\b",
    r"\ben (este|el) (video|tutorial)( de hoy)?\b",
    r"\b(aprenderas|aprendereis|vas a aprender)\b",
    r"\bte (ensen[oe]|explico|cuento yo)\b",
    r"\bmi consejo\b",
    r"\b(hola a todos|bienvenidos? a)\b",
    r"\b(suscribete|dale (a )?like|activa la campanita)\b",
    r"\blo que tienes que saber\b",
    r"\bpaso (1|uno)\b",
]


def _plano(texto: str) -> str:
    """Minúsculas y sin acentos, para comparar sin depender de tildes."""
    t = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def contar_palabras(texto: str) -> int:
    return len(re.findall(r"\w+(?:[-']\w+)*", texto))


def _frase_alrededor(texto: str, inicio: int, fin: int, margen: int = 50) -> str:
    a, b = max(0, inicio - margen), min(len(texto), fin + margen)
    return ("…" if a else "") + texto[a:b].replace("\n", " ").strip() + ("…" if b < len(texto) else "")


def comprobar_estilo(guion: str, reglas: dict, palabras_objetivo: int,
                     palabras_por_minuto: int, pistola: dict | None = None) -> dict:
    """Devuelve {"avisos": [...], "palabras": n, "minutos_estimados": x, "desviacion_pct": d}."""
    avisos: list[str] = []
    frase_cierre = (reglas.get("frase_cierre") or "").strip()
    cuerpo = guion.replace(frase_cierre, " ") if frase_cierre else guion  # la frase fija del canal no cuenta
    plano = _plano(cuerpo)  # misma longitud que cuerpo en la mayoría de casos; solo para buscar

    for patron in PATRONES_INSTRUCTOR:
        for m in re.finditer(patron, plano):
            avisos.append(f"Frase de instructor/tutorial: «{_frase_alrededor(cuerpo, m.start(), m.end())}»")

    for palabra in reglas.get("palabras_prohibidas") or []:
        p = _plano(str(palabra)).strip()
        if p and re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", _plano(guion)):
            avisos.append(f"Palabra prohibida del canal: «{palabra}»")

    palabras = contar_palabras(guion)
    minutos = round(palabras / palabras_por_minuto, 1)
    desviacion = round((palabras - palabras_objetivo) / palabras_objetivo * 100) if palabras_objetivo else 0
    if abs(desviacion) > 15:
        avisos.append(
            f"Longitud: {palabras} palabras (~{minutos} min) frente a {palabras_objetivo} objetivo "
            f"({desviacion:+d} %)"
        )

    if frase_cierre and _plano(frase_cierre) not in _plano(guion[-max(400, len(frase_cierre) * 3):]):
        avisos.append("No termina con la frase de cierre del canal")

    if not pistola or not (pistola.get("objeto") and pistola.get("planteamiento") and pistola.get("cumplimiento")):
        avisos.append("Falta la metadata de la pistola de Chéjov (objeto, planteamiento, cumplimiento)")
    else:
        texto_plano = _plano(guion)
        pos = {}
        for parte in ("planteamiento", "cumplimiento"):
            i = texto_plano.find(_plano(pistola[parte]).strip(" .…«»\""))
            pos[parte] = i
            if i < 0:
                avisos.append(f"La frase de {parte} de la pistola de Chéjov no aparece literal en el guion")
        if pos["planteamiento"] >= 0 and pos["planteamiento"] > len(texto_plano) * 0.3:
            avisos.append("El planteamiento de la pistola de Chéjov llega tarde (después del primer 30 % del guion)")
        if pos["planteamiento"] >= 0 and pos["cumplimiento"] >= 0 and pos["cumplimiento"] <= pos["planteamiento"]:
            avisos.append("El cumplimiento de la pistola de Chéjov no va después del planteamiento")

    return {
        "avisos": avisos,
        "palabras": palabras,
        "minutos_estimados": minutos,
        "desviacion_pct": desviacion,
    }
