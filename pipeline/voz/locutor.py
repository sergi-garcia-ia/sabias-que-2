"""Paso «audio»: convierte el guion verificado en locución con OpenSpeaker (ai33) y la revisa.

Uso:  from pipeline.voz import generar_locucion
      r = generar_locucion("salida/prueba/<carpeta-del-video>", confirmado=True)

- Texto: 01_guion/guion_verificado.md (si no existe, guion.md con aviso), limpio de markdown y
  notas visuales. Se trocea por párrafos/frases si supera VOZ_MAX_CARACTERES.
- Voz: la del canal (voz.id, modelo, velocidad) guardada en estado.json -> config_canal.
- Control de calidad automático (calidad.py). Si falla, se regenera UNA vez; si vuelve a fallar,
  se para, se marca el paso «audio» con error en estado.json y se avisa (pantalla + WhatsApp).
- 02_audio/: locucion.mp3 (la buena), locucion.fallido-N.mp3 (intentos rechazados),
  locucion.json (voz, modelo, caracteres, créditos, duraciones, control de calidad por intento),
  texto_locucion.txt (lo que se envió) y transcripcion.json (palabras con tiempos, si la hay).
Gasta créditos de OpenSpeaker: solo con confirmado=True (en la terminal, --confirmar).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from pipeline.voz import calidad
from pipeline.voz.alertas import avisar
from pipeline.voz.openspeaker import ClienteOpenSpeaker, ErrorOpenSpeaker
from pipeline.voz.texto import contar_palabras_habladas, dividir_en_trozos, limpiar_texto
from pipeline.canales import CanalInvalido, cargar_canal
from pipeline.video import leer_estado, marcar_error, marcar_paso

MAX_INTENTOS = 2                       # el primero + un reintento automático
MAX_CARACTERES_POR_DEFECTO = 20000     # OpenSpeaker admite 1.000.000; trozos más cortos = control por trozo
PALABRAS_POR_MINUTO_POR_DEFECTO = 150
# Coste medido (verdugo, 2026-12-01, eleven_multilingual_v2): 5477 créditos por 4253 caracteres con transcripción
# (714 de ellos de la transcripción) -> ~1,29 créditos/carácter en total.
CREDITOS_POR_CARACTER = 1.12                 # voz
CREDITOS_TRANSCRIPCION_POR_CARACTER = 0.17   # transcripción (si voz.transcripcion)


class LocucionFallida(RuntimeError):
    """La locución no ha pasado el control de calidad tras el reintento."""


def _entero_env(nombre: str, defecto: int) -> int:
    try:
        return max(200, int(os.getenv(nombre) or defecto))
    except ValueError:
        return defecto


def leer_texto(carpeta: Path) -> tuple[str, str, list[str]]:
    avisos = []
    g = carpeta / "01_guion"
    if (g / "guion_verificado.md").exists():
        origen = g / "guion_verificado.md"
    elif (g / "guion.md").exists():
        origen = g / "guion.md"
        avisos.append("No hay guion verificado: se usa guion.md SIN verificar")
    else:
        raise FileNotFoundError(f"No hay guion en {g}. Genera y verifica antes el guion.")
    texto = limpiar_texto(origen.read_text(encoding="utf-8"))
    if not texto:
        raise ValueError(f"{origen.name} está vacío después de quitar el markdown")
    return texto, origen.name, avisos


def ajustes_voz(canal: dict) -> dict:
    voz = canal.get("voz") or {}
    if voz.get("proveedor") != "openspeaker":
        raise ValueError(f"El canal usa la voz de «{voz.get('proveedor')}»; este paso solo sabe usar openspeaker (ai33)")
    if not voz.get("id") or "PENDIENTE" in str(voz.get("id")):
        raise ValueError("El canal no tiene voz asignada (voz.id en canales/<id>.yaml)")
    ppm = (voz.get("palabras_por_minuto") or ((canal.get("reglas") or {}).get("extra") or {}).get("palabras_por_minuto")
           or PALABRAS_POR_MINUTO_POR_DEFECTO)
    return {"voice_id": voz["id"], "modelo": voz.get("modelo") or "eleven_multilingual_v2",
            "velocidad": float(voz.get("velocidad", 1.0)), "transcripcion": bool(voz.get("transcripcion", True)),
            "palabras_por_minuto": float(ppm)}


def canal_actual(estado: dict) -> dict:
    """La voz se toma de la config ACTUAL del canal (se suele elegir después de crear el vídeo);
    si el canal ya no existe o no es válido, se usa la copia guardada en estado.json."""
    try:
        return cargar_canal(estado["canal"])
    except (CanalInvalido, KeyError):
        return estado.get("config_canal") or {}


def estimar(carpeta: str | Path) -> dict:
    """Lo que costaría generar la locución, sin gastar nada."""
    carpeta = Path(carpeta).resolve()
    canal = canal_actual(leer_estado(carpeta))
    texto, origen, avisos = leer_texto(carpeta)
    v = ajustes_voz(canal)
    caracteres = len(texto)
    por_intento = caracteres * (CREDITOS_POR_CARACTER + (CREDITOS_TRANSCRIPCION_POR_CARACTER if v["transcripcion"] else 0))
    return {"origen": origen, "avisos": avisos, "voz": v, "caracteres": caracteres,
            "palabras": contar_palabras_habladas(texto),
            "trozos": len(dividir_en_trozos(texto, _entero_env("VOZ_MAX_CARACTERES", MAX_CARACTERES_POR_DEFECTO))),
            "duracion_estimada_s": round(calidad.duracion_esperada(texto, v["palabras_por_minuto"], v["velocidad"])),
            "creditos_por_intento": round(por_intento), "creditos_maximo": round(por_intento * MAX_INTENTOS)}


def _concatenar(partes: list[Path], destino: Path) -> None:
    if len(partes) == 1:
        shutil.copyfile(partes[0], destino)
        return
    lista = destino.with_suffix(".lista.txt")
    lista.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in partes), encoding="utf-8")
    r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
                        "-i", str(lista), "-c:a", "libmp3lame", "-b:a", "128k", "-ar", "44100", str(destino)],
                       capture_output=True, text=True)
    lista.unlink(missing_ok=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg no ha podido unir los trozos: {r.stderr.strip()[:300]}")


def _transcripcion_de_tarea(cliente, tarea: dict) -> dict | None:
    url = (tarea.get("metadata") or {}).get("json_url")
    if not url:
        return None
    try:
        datos = cliente.descargar_json(url)
    except Exception:
        return None
    return datos[0] if isinstance(datos, list) and datos else (datos if isinstance(datos, dict) else None)


def _un_intento(cliente, trozos: list[str], v: dict, dir_audio: Path, n: int) -> dict:
    partes, info_trozos, palabras_tiempos, textos_oidos = [], [], [], []
    desfase = 0.0
    for i, trozo in enumerate(trozos, 1):
        task_id = cliente.crear_tts(trozo, v["voice_id"], v["velocidad"], v["modelo"], v["transcripcion"])
        tarea = cliente.esperar(task_id)
        meta = tarea.get("metadata") or {}
        if not meta.get("audio_url"):
            raise ErrorOpenSpeaker(f"La tarea {task_id} ha terminado sin audio_url")
        parte = dir_audio / f".intento{n}_trozo{i:02d}.mp3"
        cliente.descargar(meta["audio_url"], parte)
        dur = calidad.duracion_audio(parte)
        tr = _transcripcion_de_tarea(cliente, tarea) if v["transcripcion"] else None
        if tr:
            textos_oidos.append(tr.get("text", ""))
            for w in tr.get("words") or []:
                if w.get("type") == "word":
                    palabras_tiempos.append({"texto": w.get("text"), "inicio": round(w.get("start", 0) + desfase, 3),
                                             "fin": round(w.get("end", 0) + desfase, 3)})
        info_trozos.append({"task_id": task_id, "caracteres": len(trozo), "texto": trozo, "duracion": round(dur, 2),
                            "creditos": tarea.get("credit_cost"),
                            "creditos_transcripcion": meta.get("transcript_credit_cost"),
                            "modelo_real": (meta.get("data") or {}).get("model_id")})
        partes.append(parte)
        desfase += dur
    audio = dir_audio / f".intento{n}.mp3"
    _concatenar(partes, audio)
    for p in partes:
        p.unlink(missing_ok=True)
    return {"audio": audio, "trozos": info_trozos,
            "transcripcion": " ".join(textos_oidos) if v["transcripcion"] and textos_oidos else None,
            "palabras": palabras_tiempos}


def generar_locucion(carpeta: str | Path, cliente=None, confirmado: bool = False,
                     avisar_whatsapp: bool = True) -> dict:
    carpeta = Path(carpeta).resolve()
    estado = leer_estado(carpeta)
    canal = canal_actual(estado)
    texto, origen, avisos = leer_texto(carpeta)
    v = ajustes_voz(canal)
    if not confirmado:
        raise PermissionError("Generar la locución gasta créditos de OpenSpeaker: hace falta confirmarlo "
                              "(--confirmar en la terminal). Usa --estimar para ver el coste.")
    cliente = cliente or ClienteOpenSpeaker()
    umbrales = calidad.Umbrales.desde_env()
    trozos = dividir_en_trozos(texto, _entero_env("VOZ_MAX_CARACTERES", MAX_CARACTERES_POR_DEFECTO))

    dir_audio = carpeta / "02_audio"
    dir_audio.mkdir(exist_ok=True)
    (dir_audio / "texto_locucion.txt").write_text(texto + "\n", encoding="utf-8")
    marca = datetime.now().strftime("%Y%m%d-%H%M%S")
    for nombre in ("locucion.mp3", "locucion.json", "transcripcion.json"):
        if (dir_audio / nombre).exists():
            (dir_audio / nombre).rename(dir_audio / f"{Path(nombre).stem}.anterior-{marca}{Path(nombre).suffix}")
    previos = len(list(dir_audio.glob("locucion.fallido-*.mp3")))

    def _creditos():
        try:
            return cliente.creditos()
        except Exception:
            return None

    intentos, buena = [], None
    for n in range(1, MAX_INTENTOS + 1):
        antes = _creditos()
        registro = {"intento": n, "inicio": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "creditos_antes": antes}
        try:
            r = _un_intento(cliente, trozos, v, dir_audio, n)
            qc = calidad.evaluar(r["audio"], texto, v["palabras_por_minuto"], v["velocidad"],
                                 r["transcripcion"], umbrales,
                                 [{"texto": t["texto"], "duracion": t["duracion"]} for t in r["trozos"]])
            registro.update({"ok": qc["ok"], "fallos": qc["fallos"], "medidas": qc["medidas"],
                             "trozos": [{k: t[k] for k in t if k != "texto"} for t in r["trozos"]]})
        except (ErrorOpenSpeaker, RuntimeError) as e:
            r = None
            registro.update({"ok": False, "fallos": [f"Error al generar: {e}"]})
        despues = _creditos()
        registro["creditos_despues"] = despues
        registro["creditos_gastados"] = (antes - despues) if (antes is not None and despues is not None) else None
        intentos.append(registro)
        if registro["ok"]:
            r["audio"].replace(dir_audio / "locucion.mp3")
            buena = r
            break
        if r and r["audio"].exists():
            destino = dir_audio / f"locucion.fallido-{previos + n}.mp3"
            r["audio"].replace(destino)
            registro["archivo"] = destino.name
        if n < MAX_INTENTOS:
            print(f"Intento {n} rechazado: {'; '.join(registro['fallos'])}. Se regenera automáticamente…", flush=True)

    meta = {
        "generado": datetime.now().astimezone().isoformat(timespec="seconds"),
        "proveedor": "openspeaker (ai33)", "origen_texto": origen, "avisos": avisos,
        "voz": v["voice_id"], "modelo": v["modelo"], "velocidad": v["velocidad"],
        "caracteres": len(texto), "palabras": contar_palabras_habladas(texto), "trozos": len(trozos),
        "creditos_gastados_total": sum(i["creditos_gastados"] or 0 for i in intentos),
        "creditos_restantes": intentos[-1].get("creditos_despues"),
        "umbrales": umbrales.__dict__, "intentos": intentos, "aceptado": buena is not None,
    }
    if buena:
        meta["duracion_s"] = intentos[-1]["medidas"]["duracion_s"]
        if buena["palabras"]:
            (dir_audio / "transcripcion.json").write_text(json.dumps(
                {"texto": buena["transcripcion"], "palabras": buena["palabras"]}, ensure_ascii=False, indent=1),
                encoding="utf-8")
    (dir_audio / "locucion.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if buena:
        marcar_paso(carpeta, "audio")
        return {"carpeta": carpeta, "audio": dir_audio / "locucion.mp3", "meta": meta}
    motivos = [f"Intento {i['intento']}: {f}" for i in intentos for f in i["fallos"]]
    marcar_error(carpeta, "audio", motivos)
    titulo = estado.get("titulo", carpeta.name)
    resumen = (f"La locución de «{titulo}» ha fallado el control de calidad {MAX_INTENTOS} veces y se ha "
               f"parado (no se sigue con un audio defectuoso). Motivos: " + " | ".join(motivos))
    meta["aviso"] = avisar(resumen, whatsapp=avisar_whatsapp)
    (dir_audio / "locucion.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    raise LocucionFallida(resumen)
