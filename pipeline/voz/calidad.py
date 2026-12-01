"""Control de calidad automático de la locución (antes de darla por buena).

Comprueba con ffmpeg/ffprobe y, si hay transcripción del audio, comparándola con el texto:
1. silencios raros al principio o al final;
2. cortes a mitad de frase: pausas internas demasiado largas, final que no coincide con el texto
   (transcripción) o trozos más cortos de lo que su texto exige;
3. duración total que no cuadra con la longitud del texto (palabras por minuto ± tolerancia).
Los umbrales se ajustan en .env (VOZ_*).
"""
from __future__ import annotations

import difflib
import os
import re
import subprocess
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from pipeline.voz.texto import contar_palabras_habladas


def _num(nombre: str, defecto: float) -> float:
    try:
        return float(os.getenv(nombre) or defecto)
    except ValueError:
        return defecto


@dataclass
class Umbrales:
    silencio_inicio_max: float = 1.0      # s de silencio al principio
    silencio_final_max: float = 1.5       # s de silencio al final
    pausa_interna_max: float = 2.5        # s de silencio en medio (corte / hueco raro)
    tolerancia_duracion: float = 0.20     # ±20 % sobre la duración esperada
    silencio_db: float = -40.0            # por debajo de esto cuenta como silencio
    silencio_min: float = 0.3             # duración mínima de un silencio para detectarlo
    cobertura_min: float = 0.90           # parte del texto que debe aparecer en la transcripción
    palabras_final: int = 5               # últimas palabras del texto que deben oírse al final

    @classmethod
    def desde_env(cls) -> "Umbrales":
        return cls(
            silencio_inicio_max=_num("VOZ_SILENCIO_INICIO_MAX", 1.0),
            silencio_final_max=_num("VOZ_SILENCIO_FINAL_MAX", 1.5),
            pausa_interna_max=_num("VOZ_PAUSA_INTERNA_MAX", 2.5),
            tolerancia_duracion=_num("VOZ_TOLERANCIA_DURACION", 0.20),
            silencio_db=_num("VOZ_SILENCIO_DB", -40.0),
            cobertura_min=_num("VOZ_COBERTURA_MIN", 0.90),
        )


def duracion_audio(ruta: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", str(ruta)], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError as e:
        raise RuntimeError(f"No se puede leer la duración de {ruta} (¿audio dañado?): {r.stderr.strip()[:200]}") from e


def silencios(ruta: Path, umbrales: Umbrales) -> list[tuple[float, float | None]]:
    """[(inicio, fin)] de cada silencio; fin None si dura hasta el final del archivo."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(ruta), "-af",
                        f"silencedetect=noise={umbrales.silencio_db}dB:d={umbrales.silencio_min}",
                        "-f", "null", "-"], capture_output=True, text=True)
    lista, inicio = [], None
    for linea in r.stderr.splitlines():
        m = re.search(r"silence_start: (-?[\d.]+)", linea)
        if m:
            inicio = max(0.0, float(m.group(1)))
        m = re.search(r"silence_end: ([\d.]+)", linea)
        if m and inicio is not None:
            lista.append((inicio, float(m.group(1))))
            inicio = None
    if inicio is not None:
        lista.append((inicio, None))
    return lista


def _palabras_planas(texto: str) -> list[str]:
    t = unicodedata.normalize("NFKD", texto.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return [w for w in re.findall(r"[a-zñ]+", t)]  # sin cifras: la transcripción las escribe en letra


def comparar_transcripcion(texto: str, transcripcion: str, umbrales: Umbrales) -> dict:
    esperado, oido = _palabras_planas(texto), _palabras_planas(transcripcion)
    if not esperado:
        return {"cobertura": 1.0, "final_ok": True}
    sm = difflib.SequenceMatcher(None, esperado, oido, autojunk=False)
    cubiertas = sum(b.size for b in sm.get_matching_blocks())
    final = esperado[-umbrales.palabras_final:]
    cola = oido[-(len(final) + 6):]
    coinciden = sum(1 for w in final if w in cola)
    return {"cobertura": round(cubiertas / len(esperado), 3),
            "final_ok": coinciden >= max(1, len(final) - 1),
            "final_esperado": " ".join(final), "final_oido": " ".join(oido[-len(final):])}


def duracion_esperada(texto: str, palabras_por_minuto: float, velocidad: float = 1.0) -> float:
    return contar_palabras_habladas(texto) / (palabras_por_minuto * velocidad) * 60


def evaluar(ruta: Path, texto: str, palabras_por_minuto: float, velocidad: float = 1.0,
            transcripcion: str | None = None, umbrales: Umbrales | None = None,
            trozos: list[dict] | None = None) -> dict:
    """Devuelve {"ok", "fallos": [...], "medidas": {...}}. trozos: [{"texto", "duracion"}] por trozo."""
    u = umbrales or Umbrales.desde_env()
    fallos: list[str] = []
    dur = duracion_audio(ruta)
    sil = silencios(ruta, u)
    inicio = next((f - i for i, f in sil if i <= 0.05 and f is not None), 0.0)
    if sil and sil[-1][1] is None:
        final = dur - sil[-1][0]
    elif sil and sil[-1][1] is not None and sil[-1][1] >= dur - 0.05:
        final = sil[-1][1] - sil[-1][0]
    else:
        final = 0.0
    internas = [round((f or dur) - i, 2) for i, f in sil if i > 0.05 and f is not None and f < dur - 0.05]
    largas = [p for p in internas if p > u.pausa_interna_max]
    esperada = duracion_esperada(texto, palabras_por_minuto, velocidad)
    desvio = (dur - esperada) / esperada if esperada else 0.0

    if inicio > u.silencio_inicio_max:
        fallos.append(f"Silencio al principio de {inicio:.1f} s (máximo {u.silencio_inicio_max:g} s)")
    if final > u.silencio_final_max:
        fallos.append(f"Silencio al final de {final:.1f} s (máximo {u.silencio_final_max:g} s)")
    if largas:
        fallos.append(f"{len(largas)} pausa(s) internas demasiado largas ({', '.join(f'{p:.1f} s' for p in largas[:5])}); "
                      "posible corte o hueco a mitad de frase")
    if abs(desvio) > u.tolerancia_duracion:
        fallos.append(f"Duración {dur:.0f} s frente a ~{esperada:.0f} s esperados ({desvio:+.0%}; tolerancia "
                      f"±{u.tolerancia_duracion:.0%})" + (": parece cortado" if desvio < 0 else ""))
    for i, t in enumerate(trozos or [], 1):
        esp = duracion_esperada(t["texto"], palabras_por_minuto, velocidad)
        if esp and t.get("duracion") is not None and (t["duracion"] - esp) / esp < -u.tolerancia_duracion:
            fallos.append(f"El trozo {i} dura {t['duracion']:.0f} s y su texto pide ~{esp:.0f} s: parece cortado")

    medidas = {"duracion_s": round(dur, 2), "duracion_esperada_s": round(esperada, 1),
               "desvio_duracion": round(desvio, 3), "silencio_inicio_s": round(inicio, 2),
               "silencio_final_s": round(final, 2), "pausa_interna_max_s": max(internas, default=0.0),
               "pausas_largas": largas, "palabras_por_minuto_usadas": palabras_por_minuto}
    if transcripcion is not None:
        comp = comparar_transcripcion(texto, transcripcion, u)
        medidas["transcripcion"] = comp
        if comp["cobertura"] < u.cobertura_min:
            fallos.append(f"La transcripción solo recoge el {comp['cobertura']:.0%} del texto "
                          f"(mínimo {u.cobertura_min:.0%}): faltan partes")
        if not comp["final_ok"]:
            fallos.append(f"El audio no termina con el final del texto (esperado «…{comp['final_esperado']}», "
                          f"se oye «…{comp['final_oido']}»): corte a mitad de frase")
    return {"ok": not fallos, "fallos": fallos, "medidas": medidas}
