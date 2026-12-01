"""Estilo «stickman» (stickman avanzado). Cumple la interfaz de estilos/base.py.

Motor propio y determinista: SVG (biblioteca reutilizable) → resvg → cámara de montaje → ffmpeg.
Fuente de verdad del dibujo: skill stickman-avanzado. Decisiones: docs/ESTILO_STICKMAN.md y estilo.yaml.

generar(entrada):
  1. plan de planos, por orden de preferencia:
     a) TABLA DE PLANOS `<carpeta_salida>/planos.csv` (+ `montaje.yaml`): una fila por plano con un tipo del
        catálogo `biblioteca/tipos_plano.yaml`; las ilustraciones que falten se piden a ChatGPT (Codex, suscripción)
        con UNA hoja de personaje + como mucho UNA referencia de escenario (motor/tabla.py, motor/chatgpt.py);
     b) <carpeta_salida>/plan.json (escrito por Claude o a mano);
     c) el planificador automático desde los subtítulos (lo guarda para revisarlo y relanzar).
  2. comprueba el plan contra la biblioteca (reutilizar antes de crear) y apunta reutilizados/creados.
  3. renderiza el vídeo (sin audio), sintetiza la música según el tema, mezcla voz + música con ducking a −13 LUFS
     y une todo. Subtítulos quemados (decisión de Sergi) desde 07_subtitulos/subtitulos.<idioma>.srt.
  4. capturas (png), hoja de contactos y registro (render.json, activos.json/.md, montaje_costes.json).
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path

from estilos.base import EntradaEstilo, SalidaEstilo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))   # raíz del repo (carga por ruta)

from estilos.stickman.motor import audio, biblioteca, plan as planmod, render  # noqa: E402

import yaml  # noqa: E402


def _subtitulos(entrada: EntradaEstilo) -> Path | None:
    idioma = (entrada.canal or {}).get("idioma", "es")
    raiz_video = Path(entrada.audio).resolve().parent.parent
    for nombre in (f"subtitulos.{idioma}.srt", "subtitulos.srt"):
        r = raiz_video / "07_subtitulos" / nombre
        if r.exists():
            return r
    return None


def hoja_contactos(capturas: list[Path], salida: Path, columnas: int = 3) -> Path:
    from PIL import Image
    ims = [Image.open(c).convert("RGB").resize((640, 360)) for c in capturas]
    filas = (len(ims) + columnas - 1) // columnas
    hoja = Image.new("RGB", (columnas * 640 + (columnas + 1) * 16, filas * 360 + (filas + 1) * 16), "#101824")
    for i, im in enumerate(ims):
        hoja.paste(im, (16 + (i % columnas) * 656, 16 + (i // columnas) * 376))
    hoja.save(salida, quality=90)
    return salida


def _plan_desde_tabla(carpeta: Path, aux: Path, indice: list[dict], cfg: dict, video_id: str, generador=None,
                      perfil: str | None = None) -> tuple[dict, dict]:
    """planos.csv + montaje.yaml → plan del render. Pide a ChatGPT solo las ilustraciones que no existen."""
    from estilos.stickman.motor import chatgpt, tabla
    mont = yaml.safe_load((carpeta / "montaje.yaml").read_text(encoding="utf-8")) if (carpeta / "montaje.yaml").exists() else {}
    mont = mont or {}
    catalogo = tabla.cargar_catalogo()
    filas = tabla.leer_tabla(carpeta / "planos.csv")
    errores = tabla.validar_tabla(filas, catalogo, indice, cfg)
    if errores:
        raise ValueError("Tabla de planos no válida: " + "; ".join(errores[:10]))
    borr, encargos, inf = tabla.compilar(filas, catalogo, indice, cfg)
    uso = chatgpt.uso_chatgpt()
    est = chatgpt.estimar([e for e in encargos if not (biblioteca.CARPETA / e.meta["archivo"]).exists()], cfg, uso)
    (aux / "estimacion_ilustraciones.json").write_text(json.dumps(est, ensure_ascii=False, indent=2), encoding="utf-8")
    info_il = chatgpt.generar(encargos, indice, cfg, video=video_id, carpeta_video=carpeta, llamar=generador, perfil=perfil)
    (aux / "ilustraciones.json").write_text(json.dumps(info_il, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    indice[:] = biblioteca.cargar_indice()
    planos = tabla.finalizar(borr, indice, aux / "tarjetas", cfg)
    refs = sorted({r.partition("#")[0] for e in encargos for r in e.refs})
    usadas = sorted({p.get("escenario") for p in planos if p.get("escenario")})
    dur = float(mont.get("duracion_s") or planos[-1]["t1"])
    plan = {"version": 2, "autor": "tabla de planos (planos.csv) + catálogo de tipos", "duracion_s": dur,
            "fuente": mont.get("fuente") or {"inicio_s": 0.0, "fin_s": dur}, "mood": mont.get("mood"),
            "salida": mont.get("salida", "video_stickman.mp4"), "planos": planos, "referencias": refs}
    resumen = {"filas": inf["filas"], "por_tipo": inf["por_tipo"], "especiales": inf["especiales"],
               "tabla_pct": inf["tabla_pct"], "especial_pct": inf["especial_pct"], "encargos": inf["encargos"],
               "reutilizadas_de_biblioteca": inf["reutilizadas"],
               "ilustraciones_nuevas": info_il.get("hechas", []), "ilustraciones_ya_hechas": info_il.get("ya_hechas", []),
               "ilustraciones_usadas": [u for u in usadas if (biblioteca.buscar(indice, u) or {}).get("tipo") == "ilustracion"],
               "perfil": info_il.get("perfil"), "estimacion": est, "uso_chatgpt": {
                   "inicio": info_il.get("uso_inicio"), "fin": info_il.get("uso_fin"),
                   "pct_medido_por_imagen": info_il.get("pct_medido_por_imagen")},
               "llamadas_chatgpt": len(info_il.get("llamadas", []))}
    (aux / "plan_tabla.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    (aux / "tabla.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return plan, resumen


def generar(entrada: EntradaEstilo, capturas_s: list[float] | None = None, generador=None,
            perfil: str | None = None) -> SalidaEstilo:
    t_ini = time.time()
    cfg = render.cargar_estilo()
    carpeta = Path(entrada.carpeta_salida)
    carpeta.mkdir(parents=True, exist_ok=True)
    indice = biblioteca.cargar_indice()
    errores_bib = biblioteca.validar(indice)
    if errores_bib:
        raise ValueError("Biblioteca de activos con errores: " + "; ".join(errores_bib))
    srt = _subtitulos(entrada)
    subs = render.leer_srt(srt) if srt else []
    video_id = f"{Path(entrada.audio).resolve().parent.parent.parent.name}/{Path(entrada.audio).resolve().parent.parent.name}"
    mont = {}
    if (carpeta / "montaje.yaml").exists():
        mont = yaml.safe_load((carpeta / "montaje.yaml").read_text(encoding="utf-8")) or {}
    aux = carpeta / mont["auxiliares"] if mont.get("auxiliares") else carpeta   # archivos de apoyo de esta versión
    aux.mkdir(parents=True, exist_ok=True)

    resumen_tabla = None
    ruta_plan = aux / "plan.json"
    if (carpeta / "planos.csv").exists():
        plan, resumen_tabla = _plan_desde_tabla(carpeta, aux, indice, cfg, video_id, generador, perfil)
        ruta_plan = aux / "plan_tabla.json"
    elif ruta_plan.exists():
        plan = json.loads(ruta_plan.read_text(encoding="utf-8"))
    else:
        if not subs:
            raise ValueError("Sin plan.json ni subtítulos: no puedo planificar los planos")
        dur = subs[-1][1] + 1.5
        plan = planmod.planificar(subs, indice, dur)
        plan["fuente"] = {"inicio_s": 0.0, "fin_s": subs[-1][1] + 0.2}
        ruta_plan.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    from estilos.stickman.motor import sello as sello_mod
    avisos_sello = sello_mod.validar_frecuencia(plan["planos"])
    errores = planmod.validar(plan, indice, cfg)
    if errores:
        raise ValueError("Plan de planos no válido: " + "; ".join(errores[:8]))

    # reutilizar antes de crear: todo lo que usa el plan sale de la biblioteca; lo creado para este vídeo se marca
    usados = planmod.activos_del_plan(plan)
    creados = [i for i in usados if (biblioteca.buscar(indice, i) or {}).get("video_origen") == video_id
               and (resumen_tabla is None or "ChatGPT" in str((biblioteca.buscar(indice, i) or {}).get("coste", "")))]
    informe = biblioteca.informe_uso(usados, creados, indice)
    biblioteca.guardar_informe(aux, informe)

    fuente = plan.get("fuente") or {}
    ini, fin = float(fuente.get("inicio_s", 0.0)), float(fuente.get("fin_s", plan["duracion_s"]))
    dur = float(plan["duracion_s"])
    subs_corte = render.recortar_subtitulos(subs, ini, fin) if cfg["subtitulos"].get("quemados", True) else []

    nombre = plan.get("salida", "video_stickman.mp4")
    mudo = aux / (Path(nombre).stem + ".mudo.mp4")
    carpeta_capt = aux / "fotogramas"
    carpeta_capt.mkdir(exist_ok=True)
    capturas_s = capturas_s or [round(p["t0"] + 0.75 * (p["t1"] - p["t0"]), 2) for p in plan["planos"]][:: max(1, len(plan["planos"]) // 6)][:6]
    capturas = {t: carpeta_capt / f"fotograma_{int(t * 1000):06d}ms.png" for t in capturas_s}
    metricas = render.render(plan, mudo, render.Activos(indice), cfg, subs_corte, capturas)

    voz = audio.cortar_voz(Path(entrada.audio), ini, fin, aux / "voz_tramo.wav")
    texto_guion = Path(entrada.guion).read_text(encoding="utf-8") if Path(entrada.guion).exists() else ""
    info_musica = audio.pista_musical(dur, texto_guion, cfg["musica"], semilla=video_id, salida=aux / "musica.wav",
                                      mood=plan.get("mood"))
    info_mezcla = audio.mezclar(voz, aux / "musica.wav", aux / "mezcla.wav", cfg["musica"], dur)
    eventos = render.eventos_sello(plan)              # sello de lacre (docs/RECURSO_SELLO.md): su golpe al audio
    if eventos:
        from estilos.stickman.motor import sello as sello_mod
        info_mezcla["sello"] = audio.anadir_golpes(aux / "mezcla.wav", eventos, aux / "mezcla.wav",
                                                    sello_mod.CARPETA_ACTIVOS)
    video = audio.unir(mudo, aux / "mezcla.wav", carpeta / nombre)
    mudo.unlink(missing_ok=True)
    nombre_hoja = "hoja_contactos.jpg" if aux == carpeta else f"{Path(nombre).stem}_hoja_contactos.jpg"
    hoja = hoja_contactos(sorted(capturas.values()), carpeta / nombre_hoja)

    registro = {
        "generado": datetime.now().astimezone().isoformat(timespec="seconds"),
        "video": str(video.name), "tramo_voz_s": [ini, fin], "duracion_s": dur,
        "ritmo": planmod.resumen_ritmo(plan), "render": metricas, "musica": info_musica, "mezcla": info_mezcla,
        "subtitulos": {"quemados": bool(subs_corte), "archivo": str(srt) if srt else None, "bloques": len(subs_corte)},
        "activos": {"reutilizados": informe["n_reutilizados"], "creados": informe["n_creados"]},
        "segundos_totales": round(time.time() - t_ini, 1),
    }
    if resumen_tabla:
        registro["tabla"] = resumen_tabla
    registro["sello"] = {"eventos": [{"t": round(t, 2), "variante": v} for t, v in render.eventos_sello(plan)],
                         "avisos": avisos_sello}
    (aux / "render.json").write_text(json.dumps(registro, ensure_ascii=False, indent=2), encoding="utf-8")
    costes = {"fase": "montaje", "estilo": "stickman", "generado": registro["generado"], "coste_eur": 0.0, "tipo": "gratis (local)",
              "activos_reutilizados": informe["n_reutilizados"], "activos_creados": informe["n_creados"],
              "llamadas_claude_montaje": int(plan.get("llamadas_claude", 0)),
              "nota": "render local (resvg + ffmpeg); música sintetizada; sin imagen→vídeo de pago"}
    if resumen_tabla:
        costes.update({"imagenes_chatgpt": len(resumen_tabla["ilustraciones_nuevas"]),
                       "llamadas_chatgpt": resumen_tabla["llamadas_chatgpt"],
                       "uso_chatgpt_5h": resumen_tabla["uso_chatgpt"], "perfil_ilustracion": resumen_tabla["perfil"],
                       "tipo": "gratis (local) + ChatGPT incluido en suscripción",
                       "nota": "render local; ilustraciones con ChatGPT vía Codex (suscripción, sin API); música sintetizada"})
    (carpeta / "montaje_costes.json").write_text(json.dumps(costes, ensure_ascii=False, indent=2), encoding="utf-8")
    apoyo = [ruta_plan, aux / "render.json", aux / "activos.json", aux / "activos.md",
             carpeta / "montaje_costes.json", hoja, *sorted(capturas.values())]
    return SalidaEstilo(video=video, apoyo=apoyo)
