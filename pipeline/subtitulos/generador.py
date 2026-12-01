"""Paso «subtitulos»: 07_subtitulos/subtitulos.<idioma>.srt y .vtt, gratis y sin volver a llamar a nadie.

Usa los tiempos por palabra de 02_audio/transcripcion.json (los da OpenSpeaker con la locución) y el texto
exacto que se locutó (02_audio/texto_locucion.txt), así la ortografía, las mayúsculas, la puntuación y las
cifras salen del guion y no de la transcripción automática. Las palabras del guion se emparejan con las
oídas (difflib); a las que no tienen pareja exacta («1578» frente a «mil quinientos setenta y ocho») se les
reparte el tiempo del tramo correspondiente.

Normas: como mucho 2 líneas de 42 caracteres, entre 1 y 7 segundos por subtítulo, cortes preferentemente
al final de frase o en una coma. Si Sergi retoca el .srt a mano, no se pisa (salvo forzar).
"""
from __future__ import annotations

import difflib
import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path

from pipeline.video import escribir_respetando_ediciones, leer_estado, marcar_paso

MAX_CARACTERES_LINEA = 42
MAX_LINEAS = 2
MIN_S, MAX_S = 1.0, 7.0
FIN_FRASE = re.compile(r"[.!?…»]$|[.!?…][»\"')]*$")


def _norm(p: str) -> str:
    p = unicodedata.normalize("NFKD", p.lower())
    return re.sub(r"[^a-z0-9ñ]", "", "".join(c for c in p if not unicodedata.combining(c)))


def alinear(texto: str, oidas: list[dict]) -> list[dict]:
    """[{texto, inicio, fin}] para cada palabra del guion, con tiempos sacados de las palabras oídas."""
    guion = texto.split()
    a = [_norm(w) for w in guion]
    b = [_norm(w["texto"]) for w in oidas]
    res: list[dict | None] = [None] * len(guion)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                w = oidas[j1 + k]
                res[i1 + k] = {"texto": guion[i1 + k], "inicio": w["inicio"], "fin": w["fin"]}
        elif op == "replace":
            ini, fin = oidas[j1]["inicio"], oidas[j2 - 1]["fin"]
            pesos = [max(1, len(a[i])) for i in range(i1, i2)]
            total, acum = sum(pesos), 0
            for k, i in enumerate(range(i1, i2)):
                t0 = ini + (fin - ini) * acum / total
                acum += pesos[k]
                res[i] = {"texto": guion[i], "inicio": round(t0, 3), "fin": round(ini + (fin - ini) * acum / total, 3)}
    # palabras del guion sin audio («delete»): se pegan a la anterior (o a la siguiente)
    for i, r in enumerate(res):
        if r is None:
            prev = next((res[j] for j in range(i - 1, -1, -1) if res[j]), None)
            nxt = next((res[j] for j in range(i + 1, len(res)) if res[j]), None)
            t = prev["fin"] if prev else (nxt["inicio"] if nxt else 0.0)
            res[i] = {"texto": guion[i], "inicio": t, "fin": t}
    return res  # type: ignore[return-value]


def _partir_lineas(texto: str) -> list[str]:
    if len(texto) <= MAX_CARACTERES_LINEA:
        return [texto]
    palabras = texto.split()
    mejor, nota = [texto], 1e9
    for i in range(1, len(palabras)):
        l1, l2 = " ".join(palabras[:i]), " ".join(palabras[i:])
        if len(l1) > MAX_CARACTERES_LINEA or len(l2) > MAX_CARACTERES_LINEA:
            continue
        n = abs(len(l1) - len(l2)) - (6 if l1.endswith((",", ";", ":")) else 0) - (12 if FIN_FRASE.search(l1) else 0)
        if n < nota:
            mejor, nota = [l1, l2], n
    return mejor


def cabe(texto: str) -> bool:
    return all(len(l) <= MAX_CARACTERES_LINEA for l in _partir_lineas(texto))


def construir_cues(palabras: list[dict]) -> list[dict]:
    cues, actual = [], []

    def cerrar():
        if actual:
            cues.append({"inicio": actual[0]["inicio"], "fin": actual[-1]["fin"],
                         "texto": " ".join(w["texto"] for w in actual)})
            actual.clear()

    for w in palabras:
        if actual:
            texto_con = " ".join(x["texto"] for x in actual + [w])
            if not cabe(texto_con) or w["fin"] - actual[0]["inicio"] > MAX_S:
                # mejor cortar en la última pausa natural (punto o coma) si deja algo razonable a cada lado
                corte = next((k for k in range(len(actual) - 2, 1, -1)
                              if actual[k]["texto"].endswith((",", ";", ":", ".", "?", "!", "…"))), None)
                if corte is not None:
                    resto = actual[corte + 1:]
                    del actual[corte + 1:]
                    cerrar()
                    actual.extend(resto)
                else:
                    cerrar()
        actual.append(w)
        texto = " ".join(x["texto"] for x in actual)
        dur = actual[-1]["fin"] - actual[0]["inicio"]
        if FIN_FRASE.search(w["texto"]) and dur >= MIN_S:
            cerrar()
        elif w["texto"].endswith((",", ";", ":")) and len(texto) >= 50 and dur >= MIN_S:
            cerrar()
    cerrar()
    # duraciones: mínimo 1 s (sin pisar el siguiente), máximo 7 s
    for i, c in enumerate(cues):
        sig = cues[i + 1]["inicio"] if i + 1 < len(cues) else None
        if c["fin"] - c["inicio"] < MIN_S:
            c["fin"] = c["inicio"] + MIN_S if sig is None else min(c["inicio"] + MIN_S, max(c["fin"], sig - 0.05))
        c["fin"] = min(c["fin"], c["inicio"] + MAX_S)
        if sig is not None and c["fin"] > sig:
            c["fin"] = sig
        c["lineas"] = _partir_lineas(c["texto"])
    return cues


def _t(s: float, sep: str) -> str:
    ms = int(round(max(0.0, s) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    seg, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{seg:02d}{sep}{ms:03d}"


def a_srt(cues: list[dict]) -> str:
    return "\n".join(f"{i}\n{_t(c['inicio'], ',')} --> {_t(c['fin'], ',')}\n" + "\n".join(c["lineas"]) + "\n"
                     for i, c in enumerate(cues, 1))


def a_vtt(cues: list[dict]) -> str:
    return "WEBVTT\n\n" + "\n".join(f"{_t(c['inicio'], '.')} --> {_t(c['fin'], '.')}\n" + "\n".join(c["lineas"]) + "\n"
                                    for c in cues)


def revisar(cues: list[dict]) -> list[str]:
    avisos = []
    for i, c in enumerate(cues, 1):
        if len(c["lineas"]) > MAX_LINEAS or any(len(l) > MAX_CARACTERES_LINEA for l in c["lineas"]):
            avisos.append(f"Subtítulo {i} no cabe en {MAX_LINEAS} líneas de {MAX_CARACTERES_LINEA}: «{c['texto']}»")
        d = c["fin"] - c["inicio"]
        if d < MIN_S - 0.01 or d > MAX_S + 0.01:
            avisos.append(f"Subtítulo {i} dura {d:.2f} s (fuera de {MIN_S:g}-{MAX_S:g} s)")
    return avisos


def generar_subtitulos(carpeta: str | Path, forzar: bool = False) -> dict:
    carpeta = Path(carpeta).resolve()
    estado = leer_estado(carpeta)
    idioma = (estado.get("config_canal") or {}).get("idioma") or "es"
    a = carpeta / "02_audio"
    tr, texto_loc = a / "transcripcion.json", a / "texto_locucion.txt"
    if not tr.exists():
        raise FileNotFoundError("No hay 02_audio/transcripcion.json: los subtítulos salen de los tiempos de la "
                                "locución. Genera la locución con voz.transcripcion: true (python -m pipeline.voz).")
    datos = json.loads(tr.read_text(encoding="utf-8"))
    oidas = [w for w in datos.get("palabras") or [] if w.get("texto")]
    if not oidas:
        raise ValueError("transcripcion.json no trae tiempos por palabra")
    texto = texto_loc.read_text(encoding="utf-8") if texto_loc.exists() else datos.get("texto", "")
    palabras = alinear(texto, oidas)
    cues = construir_cues(palabras)
    avisos = revisar(cues)
    sm = difflib.SequenceMatcher(None, [_norm(w) for w in texto.split()], [_norm(w["texto"]) for w in oidas],
                                 autojunk=False)
    coincidencia = round(sum(b.size for b in sm.get_matching_blocks()) / max(1, len(texto.split())), 3)
    if coincidencia < 0.9:
        avisos.append(f"Solo el {coincidencia:.0%} de las palabras del guion se han emparejado con el audio: "
                      "revisa la sincronía")

    d = carpeta / "07_subtitulos"
    d.mkdir(exist_ok=True)
    meta_prev = {}
    try:
        meta_prev = json.loads((d / "subtitulos.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        pass
    prev = meta_prev.get("archivos_sha256") or {}
    nombres = {"srt": f"subtitulos.{idioma}.srt", "vtt": f"subtitulos.{idioma}.vtt"}
    escritos, estados = {}, {}
    for tipo, contenido in (("srt", a_srt(cues)), ("vtt", a_vtt(cues))):
        st, sha = escribir_respetando_ediciones(d / nombres[tipo], contenido, prev.get(nombres[tipo]), forzar)
        escritos[nombres[tipo]], estados[nombres[tipo]] = sha, st
        if st == "editado_a_mano":
            avisos.append(f"{nombres[tipo]} se ha retocado a mano: se conserva tu versión (--forzar para rehacerlo)")
    meta = {"actualizado": datetime.now().astimezone().isoformat(timespec="seconds"), "idioma": idioma,
            "subtitulos": len(cues), "duracion_s": round(cues[-1]["fin"], 2) if cues else 0,
            "palabras_guion": len(texto.split()), "palabras_oidas": len(oidas), "emparejadas": coincidencia,
            "max_caracteres_linea": max((len(l) for c in cues for l in c["lineas"]), default=0),
            "duracion_min_s": round(min((c["fin"] - c["inicio"] for c in cues), default=0), 2),
            "duracion_max_s": round(max((c["fin"] - c["inicio"] for c in cues), default=0), 2),
            "archivos_sha256": escritos, "archivos_estado": estados, "avisos": avisos, "coste": 0}
    (d / "subtitulos.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    marcar_paso(carpeta, "subtitulos")
    return {"carpeta": carpeta, "srt": d / nombres["srt"], "vtt": d / nombres["vtt"], "meta": meta}
