"""Preparar el texto para la locución: solo lo que se dice en voz alta, y trocearlo si hace falta."""
from __future__ import annotations

import re


def limpiar_texto(guion: str) -> str:
    """Quita markdown y notas visuales ([VISUAL: …], (música), títulos, viñetas, negritas…)."""
    lineas = []
    for linea in guion.splitlines():
        l = linea.strip()
        if not l:
            lineas.append("")
            continue
        if re.match(r"^(#{1,6}\s|---+$|\*\*\*+$|```|>\s*\[)", l):
            continue  # títulos, separadores, bloques de código
        if re.match(r"^\*{0,2}\[(visual|imagen|plano|música|musica|sonido|sfx|nota|b-roll)[^\]]*\]\*{0,2}$", l, re.I):
            continue  # línea entera de acotación
        l = re.sub(r"\[(visual|imagen|plano|música|musica|sonido|sfx|nota|b-roll)[^\]]*\]", "", l, flags=re.I)
        l = re.sub(r"^\s*([-*•]|\d+[.)])\s+", "", l)          # viñetas
        l = re.sub(r"(\*\*|__|\*|_|`)(.+?)\1", r"\2", l)        # negritas / cursivas / código
        l = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", l)          # enlaces markdown
        l = re.sub(r"\s{2,}", " ", l).strip()
        if l:
            lineas.append(l)
    texto = "\n".join(lineas)
    return re.sub(r"\n{3,}", "\n\n", texto).strip()


def contar_palabras_habladas(texto: str) -> int:
    """Palabras que se pronuncian; un número (1578) cuenta como varias palabras al leerse."""
    palabras = re.findall(r"\w+(?:[-']\w+)*", texto)
    total = 0
    for p in palabras:
        if p.isdigit():
            total += 1 if len(p) <= 2 else (2 if len(p) == 3 else 4)
        else:
            total += 1
    return total


def dividir_en_trozos(texto: str, maximo: int) -> list[str]:
    """Trozos de como mucho `maximo` caracteres, cortando por párrafos y, si no basta, por frases."""
    if len(texto) <= maximo:
        return [texto]
    piezas: list[str] = []
    for parrafo in re.split(r"\n\s*\n", texto):
        if len(parrafo) <= maximo:
            piezas.append(parrafo)
            continue
        frases = re.split(r"(?<=[.!?…»])\s+", parrafo)
        for f in frases:
            while len(f) > maximo:  # frase enorme: se corta por la última coma o espacio
                corte = max(f.rfind(", ", 0, maximo), f.rfind(" ", 0, maximo))
                corte = corte if corte > 0 else maximo
                piezas.append(f[:corte + 1].strip())
                f = f[corte + 1:].strip()
            if f:
                piezas.append(f)
    trozos, actual = [], ""
    for p in piezas:
        candidato = f"{actual}\n\n{p}" if actual else p
        if len(candidato) <= maximo:
            actual = candidato
        else:
            trozos.append(actual)
            actual = p
    if actual:
        trozos.append(actual)
    return trozos
