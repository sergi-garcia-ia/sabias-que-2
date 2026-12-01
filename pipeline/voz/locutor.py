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

Reutilización: antes de llamar a OpenSpeaker se mira si 02_audio/locucion.mp3 ya es válida (pasó el control,
archivo intacto según su sha256, mismo texto y misma voz/modelo/velocidad). Si lo es, se reutiliza (0 créditos)
aunque se relance todo el proceso. forzar=True (--forzar) la rehace a propósito; la anterior queda como *.anterior-<fecha>.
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
from pipeline import checkpoints, cuota
from pipeline.cuota import PausaCuota
from pipeline.voz.openspeaker import ClienteOpenSpeaker, ErrorOpenSpeaker
from pipeline.voz.texto import contar_palabras_habladas, dividir_en_trozos, limpiar_texto
from pipeline.canales import CanalInvalido, cargar_canal
from pipeline.video import (comprobar_reutilizable, huella_resultado, leer_estado, marcar_error, marcar_paso,
                            sha256_texto)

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


def entradas_locucion(texto: str, v: dict) -> dict:
    """Lo que, si cambia, obliga a generar otra locución."""
    return {"texto_sha256": sha256_texto(texto), "voz": v["voice_id"], "modelo": v["modelo"],
            "velocidad": float(v["velocidad"])}


def _leer_meta(dir_audio: Path) -> dict | None:
    try:
        return json.loads((dir_audio / "locucion.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _guardar_meta(dir_audio: Path, meta: dict) -> None:
    (dir_audio / "locucion.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _rellenar_huella(dir_audio: Path, meta: dict) -> dict | None:
    """Locuciones generadas antes de existir la huella: si pasaron el control y el mp3 dura lo mismo que se
    apuntó, se calcula su huella con el texto enviado (texto_locucion.txt) y la voz apuntada."""
    audio, texto_env = dir_audio / "locucion.mp3", dir_audio / "texto_locucion.txt"
    if not (meta.get("aceptado") and audio.is_file() and texto_env.is_file() and meta.get("duracion_s")):
        return None
    try:
        if abs(calidad.duracion_audio(audio) - float(meta["duracion_s"])) > 0.1:
            return None
    except RuntimeError:
        return None
    entradas = {"texto_sha256": sha256_texto(texto_env.read_text(encoding="utf-8")), "voz": meta.get("voz"),
                "modelo": meta.get("modelo"), "velocidad": float(meta.get("velocidad", 1.0))}
    return {**huella_resultado(audio, entradas), "rellenada": True}


def revisar_existente(carpeta: Path, texto: str, v: dict, guardar: bool = True) -> dict:
    """¿Se puede reutilizar la locución guardada? {"reutilizable", "motivos", "hay_anterior", "meta"}."""
    dir_audio = Path(carpeta) / "02_audio"
    meta = _leer_meta(dir_audio)
    hay = meta is not None or (dir_audio / "locucion.mp3").exists()
    if not hay:
        return {"reutilizable": False, "motivos": ["no hay ninguna locución anterior"], "hay_anterior": False,
                "meta": None}
    if meta is None:
        return {"reutilizable": False, "motivos": ["falta locucion.json (no consta que pasara el control)"],
                "hay_anterior": True, "meta": None}
    if not meta.get("aceptado"):
        return {"reutilizable": False, "motivos": ["la última locución no pasó el control de calidad"],
                "hay_anterior": True, "meta": meta}
    huella = meta.get("huella")
    if huella is None:
        huella = _rellenar_huella(dir_audio, meta)
        if huella and guardar:
            meta["huella"] = huella
            _guardar_meta(dir_audio, meta)
    motivos = comprobar_reutilizable(dir_audio, huella, entradas_locucion(texto, v))
    return {"reutilizable": not motivos, "motivos": motivos, "hay_anterior": True, "meta": meta}


def estimar(carpeta: str | Path) -> dict:
    """Lo que costaría generar la locución, sin gastar nada."""
    carpeta = Path(carpeta).resolve()
    canal = canal_actual(leer_estado(carpeta))
    texto, origen, avisos = leer_texto(carpeta)
    v = ajustes_voz(canal)
    caracteres = len(texto)
    por_intento = caracteres * (CREDITOS_POR_CARACTER + (CREDITOS_TRANSCRIPCION_POR_CARACTER if v["transcripcion"] else 0))
    rev = revisar_existente(carpeta, texto, v, guardar=False)
    return {"origen": origen, "avisos": avisos, "voz": v, "caracteres": caracteres,
            "reutilizable": rev["reutilizable"], "motivos_regenerar": [] if rev["reutilizable"] else rev["motivos"],
            "hay_anterior": rev["hay_anterior"],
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


def _checkpoint_voz(carpeta: Path):
    return checkpoints.Checkpoint(carpeta, "voz"), carpeta / "02_audio" / ".trozos"


def _limpiar_checkpoint_voz(carpeta: Path) -> None:
    cp, d = _checkpoint_voz(carpeta)
    cp.limpiar()
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)


def _un_intento(cliente, trozos: list[str], v: dict, dir_audio: Path, n: int) -> dict:
    """Genera los trozos. Cada trozo terminado se guarda en 02_audio/.trozos/ (punto de control): si se corta
    la conexión o la cuota a mitad, al relanzar NO se vuelven a pagar los trozos que ya estaban hechos."""
    partes, info_trozos, palabras_tiempos, textos_oidos = [], [], [], []
    desfase = 0.0
    cp, dir_cp = _checkpoint_voz(dir_audio.parent)
    for i, trozo in enumerate(trozos, 1):
        clave = checkpoints.huella(i, trozo, v["voice_id"], v["modelo"], v["velocidad"], v["transcripcion"])
        guardado = cp.resultado(clave)
        parte = dir_audio / f".intento{n}_trozo{i:02d}.mp3"
        if guardado and (dir_cp / f"{clave}.mp3").exists():
            shutil.copyfile(dir_cp / f"{clave}.mp3", parte)
            task_id, tarea, tr = guardado["task_id"], guardado["tarea"], guardado.get("transcripcion")
            meta = tarea.get("metadata") or {}
            reutilizado = True
        else:
            task_id = cliente.crear_tts(trozo, v["voice_id"], v["velocidad"], v["modelo"], v["transcripcion"])
            tarea = cliente.esperar(task_id)
            meta = tarea.get("metadata") or {}
            if not meta.get("audio_url"):
                raise ErrorOpenSpeaker(f"La tarea {task_id} ha terminado sin audio_url")
            cliente.descargar(meta["audio_url"], parte)
            tr = _transcripcion_de_tarea(cliente, tarea) if v["transcripcion"] else None
            dir_cp.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(parte, dir_cp / f"{clave}.mp3")
            cp.guardar(clave, {"task_id": task_id, "transcripcion": tr,
                               "tarea": {"credit_cost": tarea.get("credit_cost"),
                                         "metadata": {k: meta.get(k) for k in ("transcript_credit_cost", "data")}}})
            reutilizado = False
        dur = calidad.duracion_audio(parte)
        if tr:
            textos_oidos.append(tr.get("text", ""))
            for w in tr.get("words") or []:
                if w.get("type") == "word":
                    palabras_tiempos.append({"texto": w.get("text"), "inicio": round(w.get("start", 0) + desfase, 3),
                                             "fin": round(w.get("end", 0) + desfase, 3)})
        info_trozos.append({"task_id": task_id, "caracteres": len(trozo), "texto": trozo, "duracion": round(dur, 2),
                            "creditos": tarea.get("credit_cost"),
                            "creditos_transcripcion": meta.get("transcript_credit_cost"),
                            "modelo_real": (meta.get("data") or {}).get("model_id"),
                            **({"reutilizado_checkpoint": True} if reutilizado else {})})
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
                     avisar_whatsapp: bool = True, forzar: bool = False) -> dict:
    """Devuelve {"carpeta", "audio", "meta", "reutilizada", "motivos_regenerar"}. Si ya hay una locución
    válida para este texto y esta voz, la reutiliza sin llamar a OpenSpeaker (salvo forzar=True)."""
    carpeta = Path(carpeta).resolve()
    estado = leer_estado(carpeta)
    canal = canal_actual(estado)
    texto, origen, avisos = leer_texto(carpeta)
    v = ajustes_voz(canal)
    dir_audio = carpeta / "02_audio"
    if forzar:
        motivos_regenerar = ["se ha pedido regenerarla (--forzar)"]
    else:
        rev = revisar_existente(carpeta, texto, v)
        if rev["reutilizable"]:
            meta = rev["meta"]
            ahora = datetime.now().astimezone().isoformat(timespec="seconds")
            meta.setdefault("reutilizaciones", []).append(ahora)
            _guardar_meta(dir_audio, meta)
            marcar_paso(carpeta, "audio", reutilizada=True, generada=meta.get("generado"))
            return {"carpeta": carpeta, "audio": dir_audio / "locucion.mp3", "meta": meta, "reutilizada": True,
                    "motivos_regenerar": [], "creditos_gastados": 0}
        motivos_regenerar = rev["motivos"]
    if not confirmado:
        raise PermissionError("Hay que generar la locución (" + "; ".join(motivos_regenerar) + ") y eso gasta "
                              "créditos de OpenSpeaker: hace falta confirmarlo (--confirmar en la terminal). "
                              "Usa --estimar para ver el coste.")
    cliente = cliente or ClienteOpenSpeaker()
    umbrales = calidad.Umbrales.desde_env()
    trozos = dividir_en_trozos(texto, _entero_env("VOZ_MAX_CARACTERES", MAX_CARACTERES_POR_DEFECTO))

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
            tipo = cuota.detectar(str(e))
            if tipo:  # corte de cuota o de conexión: se pausa; los trozos hechos quedan guardados
                raise PausaCuota(f"OpenSpeaker (ai33): {e}", "ai33", cuota.reanudar_de_texto(str(e)), tipo) from e
            r = None
            registro.update({"ok": False, "fallos": [f"Error al generar: {e}"]})
        despues = _creditos()
        registro["creditos_despues"] = despues
        registro["creditos_gastados"] = (antes - despues) if (antes is not None and despues is not None) else None
        if r:
            registro["creditos_reutilizados_checkpoint"] = sum(
                (t.get("creditos") or 0) + (t.get("creditos_transcripcion") or 0)
                for t in r["trozos"] if t.get("reutilizado_checkpoint"))
        intentos.append(registro)
        _limpiar_checkpoint_voz(carpeta)  # intento evaluado: el siguiente (si lo hay) se genera de nuevo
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
    meta["motivo_generacion"] = motivos_regenerar
    if buena:
        meta["duracion_s"] = intentos[-1]["medidas"]["duracion_s"]
        meta["huella"] = huella_resultado(dir_audio / "locucion.mp3", entradas_locucion(texto, v))
        if buena["palabras"]:
            (dir_audio / "transcripcion.json").write_text(json.dumps(
                {"texto": buena["transcripcion"], "palabras": buena["palabras"]}, ensure_ascii=False, indent=1),
                encoding="utf-8")
    (dir_audio / "locucion.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if buena:
        marcar_paso(carpeta, "audio")
        return {"carpeta": carpeta, "audio": dir_audio / "locucion.mp3", "meta": meta, "reutilizada": False,
                "motivos_regenerar": motivos_regenerar, "creditos_gastados": meta["creditos_gastados_total"]}
    motivos = [f"Intento {i['intento']}: {f}" for i in intentos for f in i["fallos"]]
    marcar_error(carpeta, "audio", motivos)
    titulo = estado.get("titulo", carpeta.name)
    resumen = (f"La locución de «{titulo}» ha fallado el control de calidad {MAX_INTENTOS} veces y se ha "
               f"parado (no se sigue con un audio defectuoso). Motivos: " + " | ".join(motivos))
    meta["aviso"] = avisar(resumen, whatsapp=avisar_whatsapp)
    (dir_audio / "locucion.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    raise LocucionFallida(resumen)
