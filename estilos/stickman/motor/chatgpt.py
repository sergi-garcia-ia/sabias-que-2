"""Ilustraciones del estilo stickman con ChatGPT a través de Codex (suscripción de Sergi, nunca API).

Mismo mecanismo que pipeline/miniatura/proveedores.py (ChatGPT): `codex exec --json` con CODEX_HOME de la cuenta,
sin leer nunca auth.json, más `-i` con las imágenes de referencia. Reglas (decisión de Sergi, 1 dic 2026):
  - cada llamada lleva UNA hoja de personaje y como mucho UNA referencia de escenario (con dos referencias de
    personajes los generadores duplican personajes); varias imágenes por llamada solo si comparten referencias;
  - hueco de agente global (AGENTES_MAX_PARALELO, 2 por defecto), así que como mucho 2 llamadas a la vez;
  - reanudar: cada imagen terminada se guarda en la biblioteca y se registra en el índice al momento; al relanzar
    no se repite (y el checkpoint del vídeo lo apunta);
  - cuota: antes de empezar se estima el % de la ventana de 5 h de ChatGPT y se para si se pasaría del 60 %;
    si salta el límite de uso, se para (LimiteChatGPT) sin reintentar.
El % de uso se lee de los registros de sesión de Codex (CODEX_HOME/sessions/**/rollout-*.jsonl → rate_limits),
solo el final de los archivos más recientes; nunca auth.json.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import biblioteca as bib
from .tabla import Encargo


def con_perfil(cfg: dict, perfil: str | None = None) -> dict:
    """cfg con `ilustracion` mezclado con su perfil (ahorro por defecto desde 1 dic 2026; STICKMAN_PERFIL o
    `perfil` lo cambian: `calidad` es el método A). Idempotente: si ya se aplicó un perfil, se respeta salvo
    que se pida otro explícitamente. `actual` se acepta como alias de `calidad`."""
    il = dict(cfg.get("ilustracion") or {})
    if il.get("_perfil") and not perfil:
        return cfg
    nombre = perfil or os.getenv("STICKMAN_PERFIL") or il.get("perfil") or "ahorro"
    if nombre == "actual":
        nombre = "calidad"          # alias del método A (antes del 1 dic 2026)
    perfiles = il.get("perfiles") or {}
    if perfiles and nombre not in perfiles:
        raise ValueError(f"perfil de ilustración «{nombre}» desconocido ({', '.join(perfiles)})")
    il.update(perfiles.get(nombre) or {})
    il["_perfil"] = nombre
    return {**cfg, "ilustracion": il}


class LimiteUso(RuntimeError):
    """Para antes de pasarse del tope de uso (o porque ChatGPT ha dado el límite)."""


def codex_home() -> Path:
    from pipeline.miniatura.proveedores import ChatGPT
    return Path(ChatGPT.entorno()["CODEX_HOME"])


def uso_chatgpt(home: Path | None = None, ahora: float | None = None) -> dict | None:
    """Último rate_limits visto en las sesiones de Codex: {"cinco_horas", "semana", "reinicio_5h", "reinicio_semana"}
    en %, con 0 si la ventana ya se reinició. None si no hay datos."""
    home = Path(home or codex_home())
    ahora = ahora or time.time()
    rutas = sorted((home / "sessions").glob("**/rollout-*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[:6]
    for r in rutas:
        with open(r, "rb") as fh:
            fh.seek(0, 2)
            n = fh.tell()
            fh.seek(max(0, n - 200_000))
            cola = fh.read().decode("utf-8", "replace")
        m = re.findall(r'"rate_limits":\s*(\{.*?"secondary":\s*\{[^}]*\}[^}]*\})', cola)
        if not m:
            continue
        try:
            rl = json.loads(m[-1] if m[-1].count("{") == m[-1].count("}") else m[-1] + "}")
        except ValueError:
            continue
        p, s = rl.get("primary") or {}, rl.get("secondary") or {}
        def pct(v):
            return 0.0 if (v.get("resets_at") or 0) < ahora else float(v.get("used_percent") or 0)
        return {"cinco_horas": pct(p), "semana": pct(s), "reinicio_5h": p.get("resets_at"),
                "reinicio_semana": s.get("resets_at"), "fuente": r.name}
    return None


def resolver_ref(ref: str, indice: list[dict]) -> Path:
    ids = {a["id"]: a for a in indice}
    aid, _, modo = ref.partition("#")
    a = ids.get(aid)
    if not a:
        raise KeyError(f"referencia «{ref}» no está en la biblioteca")
    rel = a.get("referencia") if modo == "ref" else a.get("archivo")
    if not rel:
        raise KeyError(f"la referencia «{ref}» no tiene archivo")
    return bib.CARPETA / rel


def lotes(encargos: list[Encargo], maximo: int) -> list[list[Encargo]]:
    """Agrupa por (fase, referencias) en lotes de como mucho `maximo` imágenes."""
    grupos: dict[tuple, list[Encargo]] = {}
    for e in encargos:
        grupos.setdefault(e.grupo, []).append(e)
    out = []
    for g in sorted(grupos, key=lambda k: k[0]):
        lst = grupos[g]
        for i in range(0, len(lst), maximo):
            out.append(lst[i:i + maximo])
    return out


def estimar(encargos: list[Encargo], cfg: dict, uso: dict | None) -> dict:
    cfg = con_perfil(cfg)
    il = cfg.get("ilustracion") or {}
    n = len(encargos)
    pct = float(il.get("pct_por_imagen", 0.5))
    actual = (uso or {}).get("cinco_horas")
    tope = float(il.get("uso_max_pct", 60))
    previsto = None if actual is None else round(actual + n * pct, 1)
    caben = n if actual is None else max(0, int((tope - actual) // pct))
    return {"perfil": il.get("_perfil"), "imagenes": n, "llamadas": len(lotes(encargos, int(il.get("max_por_llamada", 3)))), "pct_por_imagen": pct,
            "uso_actual_5h": actual, "uso_semana": (uso or {}).get("semana"), "previsto_5h": previsto, "tope": tope,
            "caben_ahora": min(n, caben), "recomendacion": "lanzar" if previsto is None or previsto <= tope else "esperar"}


def _prompt_lote(lote: list[Encargo], refs: list[Path], cfg: dict) -> tuple[str, list[str]]:
    il = cfg.get("ilustracion") or {}
    nombres = [f"{e.id}.png" for e in lote]
    partes = [f"Use your image generation tool to create {len(lote)} separate image(s), size "
              f"{il.get('tamano', '1536x1024 landscape')}, and save each one in the current directory with the exact "
              "file name given. Generate each image in its own separate call to the image tool."]
    if refs:
        partes.append(f"{len(refs)} reference image(s) are attached: " + "; ".join(
            f"attached image {i + 1} = {p.name}" for i, p in enumerate(refs)) +
            ". Pass them to the image tool as reference images for every image; follow each image's instructions "
            "about how to use them.")
    for nombre, e in zip(nombres, lote):
        partes.append(f"\n### {nombre}\n{e.prompt}")
    partes.append("\nDo not create or modify any other file. When done, reply only with the saved file names.")
    return "\n".join(partes), nombres


def _llamar(lote: list[Encargo], indice: list[dict], cfg: dict, registro: list) -> dict[str, Path]:
    from pipeline import agentes
    from pipeline.miniatura.proveedores import LIMITE_CHATGPT_RE, ChatGPT, LimiteChatGPT, reanudar_de_texto
    il = cfg.get("ilustracion") or {}
    prov = ChatGPT()
    env = prov.entorno()
    refs = [resolver_ref(r, indice) for r in lote[0].refs]
    with tempfile.TemporaryDirectory(prefix="stickman_chatgpt_") as tmp:
        locales = []
        for i, r in enumerate(refs):
            dst = Path(tmp) / f"ref{i + 1}_{r.name}"
            shutil.copyfile(r, dst)
            locales.append(dst)
        prompt, nombres = _prompt_lote(lote, locales, cfg)
        ultimo = Path(tmp) / "last_message.txt"
        cmd = [prov.ruta(), "exec", "--json", "-m", il.get("modelo") or os.getenv("CODEX_MODEL") or "gpt-6.1-sol",
               "-c", f"model_reasoning_effort={il.get('esfuerzo', 'medium')}", "-c", 'approval_policy="never"',
               "-s", "workspace-write", "--skip-git-repo-check", "-C", tmp, "-o", str(ultimo)]
        for p in locales:
            cmd += ["-i", str(p)]
        cmd += ["--", "-"]
        intentos = 1 + int(il.get("reintentos_tecnicos", 1))
        hechos: dict[str, Path] = {}
        for intento in range(intentos):
            t0 = time.time()
            with agentes.agente("codex", f"stickman: {len(lote)} ilustración(es)"):
                r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                   timeout=prov.TIMEOUT_S, env=env)
            texto = ((r.stderr or "") + "\n" + (r.stdout or ""))[-6000:]
            for e, n in zip(lote, nombres):
                p = Path(tmp) / n
                if p.exists() and e.id not in hechos:
                    destino = bib.CARPETA / e.meta["archivo"]
                    destino.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(p, destino)
                    hechos[e.id] = destino
            registro.append({"lote": [e.id for e in lote], "intento": intento + 1, "segundos": round(time.time() - t0, 1),
                             "codigo": r.returncode, "hechas": sorted(hechos), "refs": [p.name for p in refs]})
            if LIMITE_CHATGPT_RE.search(texto) and len(hechos) < len(lote):
                raise LimiteChatGPT("ChatGPT ha llegado al límite de uso; se para sin reintentar. "
                                    f"Detalle: {texto[-300:].strip()}", reanudar_en=reanudar_de_texto(texto))
            if len(hechos) == len(lote):
                break
        return hechos


def generar(encargos: list[Encargo], indice: list[dict], cfg: dict, video: str = "", carpeta_video: Path | None = None,
            paralelo: int | None = None, llamar=None, registrar: bool = True, perfil: str | None = None) -> dict:
    """Genera lo encargado (fase 1 y luego fase 2), respetando el tope de uso. Devuelve un informe.
    `llamar` permite inyectar un generador falso en las pruebas. `registrar=False` (prueba A/B) guarda las
    imágenes pero no toca el índice de la biblioteca."""
    from pipeline import agentes
    from pipeline.checkpoints import Checkpoint
    cfg = con_perfil(cfg, perfil)
    il = cfg.get("ilustracion") or {}
    llamar = llamar or _llamar
    cp = Checkpoint(carpeta_video, "ilustraciones") if carpeta_video else None
    pendientes = [e for e in encargos if not (bib.CARPETA / e.meta["archivo"]).exists()]
    ya = [e.id for e in encargos if e not in pendientes]
    for e in encargos:   # imagen en disco pero sin registrar (corte entre copiar y registrar): se registra ahora
        if registrar and e not in pendientes and not bib.buscar(indice, e.id):
            bib.registrar(indice, {"id": e.id, **e.meta}, video=video, coste="ChatGPT (Codex, suscripción)")
    uso0 = uso_chatgpt()
    est = estimar(pendientes, cfg, uso0)
    informe = {"perfil": il.get("_perfil"), "esfuerzo": il.get("esfuerzo"), "max_por_llamada": il.get("max_por_llamada"),
               "estimacion": est, "uso_inicio": uso0, "ya_hechas": ya, "hechas": [], "llamadas": [], "parado": None}
    if not pendientes:
        return informe
    tope = float(il.get("uso_max_pct", 60))
    lock = threading.Lock()
    n_par = max(1, min(paralelo or agentes.maximo(), 2))
    for fase in sorted({e.fase for e in pendientes}):
        de_fase = [e for e in pendientes if e.fase == fase]
        cola = lotes(de_fase, int(il.get("max_por_llamada", 3)))

        def una(lote):
            uso = uso_chatgpt()
            if uso and (uso["cinco_horas"] + len(lote) * float(il.get("pct_por_imagen", 0.5)) > tope or uso["semana"] > tope):
                raise LimiteUso(f"ChatGPT al {uso['cinco_horas']:.0f} % (5 h) / {uso['semana']:.0f} % (semana): "
                                f"el lote de {len(lote)} pasaría del {tope:.0f} %. Se para y se reanuda luego.")
            hechos = llamar(lote, indice, cfg, informe["llamadas"])
            with lock:
                for e in lote:
                    if e.id in hechos:
                        if registrar:
                            bib.registrar(indice, {"id": e.id, **e.meta}, video=video,
                                          coste=f"ChatGPT (Codex, suscripción), perfil {il.get('_perfil')}")
                            bib.guardar_indice(indice)
                        informe["hechas"].append(e.id)
                        if cp:
                            cp.guardar(e.id, {"archivo": e.meta["archivo"]})
            return hechos

        try:
            with ThreadPoolExecutor(n_par) as ex:
                list(ex.map(una, cola))
        except Exception as e:  # noqa: BLE001 - se informa y se relanza: lo hecho ya está guardado
            informe["parado"] = f"{type(e).__name__}: {e}"
            informe["uso_fin"] = uso_chatgpt()
            raise
    informe["uso_fin"] = uso_chatgpt()
    if informe["hechas"] and uso0 and informe["uso_fin"]:
        informe["pct_medido_por_imagen"] = round(
            max(0.0, informe["uso_fin"]["cinco_horas"] - uso0["cinco_horas"]) / len(informe["hechas"]), 2)
    return informe
