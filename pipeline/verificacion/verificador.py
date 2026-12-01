"""Paso «verificacion»: comprueba con búsquedas web los datos del guion y deja un guion corregido.

Uso:  from pipeline.verificacion import verificar_guion
      r = verificar_guion("salida/prueba/2026-12-01_como-era-vivir-siendo-verdugo-en-la-edad-media")

Lo hace Claude vía Claude Code (suscripción) con WebSearch/WebFetch. Lee 01_guion/guion.md (nunca
lo modifica) y deja en 01_guion/:
    guion_verificado.md              guion con los datos corregidos o eliminados
    verificacion.json                cada afirmación con estado, corrección, fuentes y nota; resumen;
                                     búsquedas hechas; avisos (fuentes, enlaces, estilo)
    verificacion.md                  lo mismo, legible: resumen + tabla
    prompt_verificacion.md           el prompt exacto enviado
    respuesta_verificacion_cruda.jsonl  la salida de Claude Code tal cual
y marca el paso «verificacion» en estado.json.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlsplit

from pipeline import checkpoints, fragmentos
from pipeline.guion import claude
from pipeline.guion.claude import ErrorGuion
from pipeline.guion.comprobacion import comprobar_estilo, contar_palabras
from pipeline.guion.generador import PALABRAS_POR_MINUTO, _plantilla, _rellenar, palabras_por_minuto
from pipeline.video import leer_estado, marcar_paso

CARPETA = Path(__file__).resolve().parent
PROMPT_SISTEMA = CARPETA / "prompt_verificacion.md"
PROMPT_USUARIO = CARPETA / "prompt_verificacion_usuario.md"

HERRAMIENTAS = "WebSearch,WebFetch"
ESTADOS = ("verificada", "corregida", "eliminada")
MAX_TURNOS_POR_DEFECTO = 30
MAX_BUSQUEDAS_POR_DEFECTO = 12
MIN_BUSQUEDAS_POR_DEFECTO = 4
TIMEOUT_S = 900
ENLACES_A_COMPROBAR = 8

ESQUEMA = {
    "type": "object",
    "properties": {
        "afirmaciones": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "texto": {"type": "string"},
                    "grupo": {"type": "string"},
                    "estado": {"type": "string", "enum": list(ESTADOS)},
                    "correccion": {"type": "string"},
                    "fuentes": {"type": "array", "items": {"type": "string"}},
                    "nota": {"type": "string"},
                },
                "required": ["texto", "estado", "fuentes"],
            },
        },
        "guion_verificado": {"type": "string"},
        "pistola_chejov": {
            "type": "object",
            "properties": {"objeto": {"type": "string"}, "planteamiento": {"type": "string"},
                           "cumplimiento": {"type": "string"}},
            "required": ["objeto", "planteamiento", "cumplimiento"],
        },
        "titulo_nota": {"type": "string"},
        "titulo_sugerido": {"type": "string"},
        "resumen": {"type": "string"},
    },
    "required": ["afirmaciones", "guion_verificado", "pistola_chejov", "resumen"],
}


def version_prompt() -> str:
    m = re.match(r"\s*<!--\s*version:\s*([^\s>]+)\s*-->", PROMPT_SISTEMA.read_text(encoding="utf-8"))
    return m.group(1) if m else "sin-version"


def _entero_env(nombre: str, defecto: int) -> int:
    try:
        v = int(os.getenv(nombre) or defecto)
    except ValueError:
        v = defecto
    return v if v > 0 else defecto


def construir_prompt(canal: dict, titulo: str, guion: str, meta_guion: dict) -> tuple[str, str]:
    reglas = canal.get("reglas") or {}
    prohibidas = reglas.get("palabras_prohibidas") or []
    cierre = (reglas.get("frase_cierre") or "").strip()
    pc = meta_guion.get("pistola_chejov") or {}
    pista = meta_guion.get("afirmaciones") or []
    valores = {
        "tono": reglas.get("tono") or "narrativo, claro y sin sensacionalismo",
        "palabras_prohibidas": ", ".join(f"«{p}»" for p in prohibidas) if prohibidas else "(ninguna)",
        "frase_cierre": f"debe seguir terminando EXACTAMENTE con «{cierre}»" if cierre else "(ninguna)",
        "palabras": contar_palabras(guion),
        "max_busquedas": _entero_env("CLAUDE_VERIF_MAX_BUSQUEDAS", MAX_BUSQUEDAS_POR_DEFECTO),
        "min_busquedas": _entero_env("CLAUDE_VERIF_MIN_BUSQUEDAS", MIN_BUSQUEDAS_POR_DEFECTO),
        "anio": datetime.now().year,
        "canal_nombre": canal.get("nombre", ""),
        "nicho": canal.get("nicho", ""),
        "titulo": titulo,
        "chejov_objeto": pc.get("objeto") or "(no indicado)",
        "chejov_planteamiento": pc.get("planteamiento") or "(no indicado)",
        "chejov_cumplimiento": pc.get("cumplimiento") or "(no indicado)",
        "afirmaciones_pista": "\n".join(f"- {a}" for a in pista) or "(ninguna)",
        "guion": guion,
    }
    return _rellenar(_plantilla(PROMPT_SISTEMA), valores), _rellenar(_plantilla(PROMPT_USUARIO), valores)


# ---------------------------------------------------------------- comprobaciones en Python

def _normalizar_url(u: str) -> str:
    p = urlsplit(u.strip())
    host = p.netloc.lower().removeprefix("www.").removeprefix("m.")
    host = re.sub(r"^[a-z]{2}\.(wikipedia\.org)$", r"\1", host)  # es./en.wikipedia -> wikipedia
    return host + unquote(p.path).rstrip("/").lower()


def revisar_fuentes(afirmaciones: list[dict], urls_vistas: list[str]) -> list[str]:
    """Avisos: fuentes que no son URL, fuentes no vistas en las búsquedas, verificadas sin fuente."""
    avisos = []
    vistas = {_normalizar_url(u) for u in urls_vistas}
    for i, a in enumerate(afirmaciones, 1):
        fuentes = a.get("fuentes") or []
        if a.get("estado") not in ESTADOS:
            avisos.append(f"Afirmación {i}: estado «{a.get('estado')}» no válido")
        if a.get("estado") == "verificada" and not fuentes:
            avisos.append(f"Afirmación {i} marcada como verificada sin fuentes")
        if a.get("estado") in ("corregida", "eliminada") and not (a.get("nota") or "").strip():
            avisos.append(f"Afirmación {i} {a.get('estado')} sin explicar el motivo")
        for f in fuentes:
            if not re.match(r"https?://[^\s/]+\.[^\s/]+", f or ""):
                avisos.append(f"Afirmación {i}: la fuente «{f}» no es una URL")
            elif vistas and _normalizar_url(f) not in vistas:
                avisos.append(f"Afirmación {i}: la fuente {f} no aparece en lo que se vio en las búsquedas")
    return avisos


def comprobar_enlaces(urls: list[str], maximo: int = ENLACES_A_COMPROBAR, timeout: float = 8) -> dict:
    """Prueba rápida (HEAD, y GET si el servidor no admite HEAD) de unos cuantos enlaces. Solo avisa."""
    resultado = {}
    for url in list(dict.fromkeys(urls))[:maximo]:
        estado = None
        for metodo in ("HEAD", "GET"):
            try:
                req = urllib.request.Request(url, method=metodo, headers={"User-Agent": "Mozilla/5.0 (verificacion)"})
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    estado = r.status
                break
            except urllib.error.HTTPError as e:
                estado = e.code
                if e.code not in (403, 405, 429):
                    break
            except Exception as e:  # red, DNS, certificado...
                estado = f"error: {type(e).__name__}"
                break
        resultado[url] = estado
    return resultado


# ---------------------------------------------------------------- informe legible

def _celda(t) -> str:
    return str(t or "").replace("|", "\\|").replace("\n", " ").strip()


def informe_md(datos: dict, meta: dict) -> str:
    afs = datos.get("afirmaciones") or []
    cuenta = {e: sum(1 for a in afs if a.get("estado") == e) for e in ESTADOS}
    lineas = [
        f"# Verificación: {meta['titulo']}",
        "",
        f"{len(afs)} afirmaciones: {cuenta['verificada']} verificadas, {cuenta['corregida']} corregidas, "
        f"{cuenta['eliminada']} eliminadas. {meta['busquedas']} búsquedas, {meta['paginas_leidas']} páginas "
        f"abiertas, {meta['turnos']} turnos, {meta['duracion_s']} s, modelo {meta['modelo']}.",
        "",
        "## Resumen",
        "",
        (datos.get("resumen") or "").strip(),
        "",
    ]
    if datos.get("titulo_nota"):
        lineas += ["## Título", "", _celda(datos["titulo_nota"]),
                   "", f"Título sugerido: {_celda(datos.get('titulo_sugerido'))}", ""]
    lineas += ["## Afirmaciones", "", "| # | Grupo | Afirmación | Estado | Corrección / nota | Fuentes |",
               "|---|---|---|---|---|---|"]
    for i, a in enumerate(afs, 1):
        nota = " — ".join(x for x in (_celda(a.get("correccion")), _celda(a.get("nota"))) if x)
        fuentes = " ".join(f"<{f}>" for f in a.get("fuentes") or []) or "—"
        lineas.append(f"| {i} | {_celda(a.get('grupo'))} | {_celda(a.get('texto'))} | {a.get('estado')} | {nota or '—'} | {fuentes} |")
    avisos = meta.get("avisos") or []
    lineas += ["", "## Avisos automáticos", ""] + ([f"- {x}" for x in avisos] or ["- Ninguno."])
    if meta.get("busquedas_hechas"):
        lineas += ["", "## Búsquedas hechas", ""] + [f"- {q}" for q in meta["busquedas_hechas"]]
    return "\n".join(lineas) + "\n"


# ---------------------------------------------------------------- principal

def _escribir(ruta: Path, texto: str) -> None:
    ruta.write_text(texto if texto.endswith("\n") else texto + "\n", encoding="utf-8")


def verificar_guion(carpeta: str | Path, modelo: str | None = None, esfuerzo: str | None = None,
                    revisar_enlaces: bool = True) -> dict:
    carpeta = Path(carpeta).resolve()
    estado = leer_estado(carpeta)
    dir_guion = carpeta / "01_guion"
    archivo_guion = dir_guion / "guion.md"
    if not archivo_guion.exists():
        raise FileNotFoundError(f"No hay guion en {archivo_guion}. Genera antes el guion (python -m pipeline.guion).")
    guion = archivo_guion.read_text(encoding="utf-8").strip()
    try:
        meta_guion = json.loads((dir_guion / "guion_meta.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        meta_guion = {}
    canal = estado.get("config_canal") or {}
    titulo = estado.get("titulo") or meta_guion.get("titulo_o_idea") or ""
    claude.ruta_cli()  # que falle aquí, antes de tocar nada, si no hay Claude Code

    sistema, usuario = construir_prompt(canal, titulo, guion, meta_guion)
    marca = datetime.now().strftime("%Y%m%d-%H%M%S")
    salidas = ("guion_verificado.md", "verificacion.json", "verificacion.md",
               "prompt_verificacion.md", "respuesta_verificacion_cruda.jsonl")
    for nombre in salidas:
        anterior = dir_guion / nombre
        if anterior.exists():
            anterior.rename(dir_guion / f"{anterior.stem}.anterior-{marca}{anterior.suffix}")
    _escribir(dir_guion / "prompt_verificacion.md",
              f"# Prompt de verificación enviado a Claude\n\nVersión del prompt: {version_prompt()}\n"
              f"Herramientas: {HERRAMIENTAS}\n\n## Sistema\n\n{sistema}\n\n## Usuario\n\n{usuario}\n")

    max_turnos = _entero_env("CLAUDE_VERIF_MAX_TURNOS", MAX_TURNOS_POR_DEFECTO)
    # Punto de control: si la respuesta de Claude ya llegó en un intento anterior que se cortó después
    # (comprobación de enlaces, disco, apagón…), se reutiliza en vez de volver a gastar la ventana.
    cp = checkpoints.Checkpoint(carpeta, "verificacion")
    clave_cp = checkpoints.huella(sistema, usuario, modelo)
    guardado = cp.resultado(clave_cp)
    if guardado:
        datos, info, crudo = guardado["datos"], guardado["info"], guardado["crudo"]
        info["reanudada_desde_checkpoint"] = True
    else:
        with fragmentos.con_registro(carpeta, "verificacion"):
            datos, info, crudo = claude.llamar_cli(
                sistema, usuario, modelo=modelo, esfuerzo=esfuerzo or os.getenv("CLAUDE_VERIF_EFFORT") or None,
                esquema=ESQUEMA, herramientas=HERRAMIENTAS, max_turnos=max_turnos, timeout=TIMEOUT_S)
        cp.guardar(clave_cp, {"datos": datos, "info": info, "crudo": crudo})
    traza = info.pop("traza", None) or {}
    _escribir(dir_guion / "respuesta_verificacion_cruda.jsonl", crudo)

    verificado = (datos.get("guion_verificado") or "").strip()
    if not verificado:
        raise ErrorGuion("Claude no ha devuelto el guion verificado. Revisa respuesta_verificacion_cruda.jsonl.")
    afirmaciones = [a for a in datos.get("afirmaciones") or [] if isinstance(a, dict)]
    _escribir(dir_guion / "guion_verificado.md", verificado)

    avisos = revisar_fuentes(afirmaciones, traza.get("urls_vistas") or [])
    enlaces = {}
    if revisar_enlaces:
        todas = [f for a in afirmaciones for f in a.get("fuentes") or [] if str(f).startswith("http")]
        enlaces = comprobar_enlaces(todas)
        for url, st in enlaces.items():
            if not (isinstance(st, int) and st < 400):
                avisos.append(f"Enlace que no responde bien ({st}): {url}"
                              + (" (puede que solo bloquee programas)" if st in (403, 429) else ""))
    busquedas = traza.get("busquedas") or []
    grupos = {(a.get("grupo") or "").strip().lower() for a in afirmaciones} - {""}
    minimo = _entero_env("CLAUDE_VERIF_MIN_BUSQUEDAS", MIN_BUSQUEDAS_POR_DEFECTO)
    if len(busquedas) < min(minimo, max(1, len(grupos))):
        avisos.append(f"Solo se hicieron {len(busquedas)} búsquedas para {len(afirmaciones)} afirmaciones "
                      f"en {len(grupos)} grupos: la verificación puede ser superficial")
    reglas = canal.get("reglas") or {}
    ppm = meta_guion.get("palabras_por_minuto") or palabras_por_minuto(canal) or PALABRAS_POR_MINUTO
    objetivo = meta_guion.get("palabras_objetivo") or contar_palabras(guion)
    estilo = comprobar_estilo(verificado, reglas, objetivo, ppm, datos.get("pistola_chejov"))
    avisos += [f"Estilo: {a}" for a in estilo["avisos"]]

    cuenta = {e: sum(1 for a in afirmaciones if a.get("estado") == e) for e in ESTADOS}
    meta = {
        "titulo": titulo,
        "generado": datetime.now().astimezone().isoformat(timespec="seconds"),
        **info,
        "prompt_version": version_prompt(),
        "max_turnos": max_turnos,
        "busquedas": len(traza.get("busquedas") or []),
        "paginas_leidas": len(traza.get("paginas_leidas") or []),
        "busquedas_hechas": traza.get("busquedas") or [],
        "paginas_abiertas": traza.get("paginas_leidas") or [],
        "uso_ventana": traza.get("ventana"),
        "recuento": cuenta,
        "palabras_original": contar_palabras(guion),
        "palabras_verificado": estilo["palabras"],
        "minutos_estimados": estilo["minutos_estimados"],
        "avisos": avisos,
        "enlaces_comprobados": enlaces,
    }
    completo = {
        "resumen": datos.get("resumen", ""),
        "titulo_nota": datos.get("titulo_nota", ""),
        "titulo_sugerido": datos.get("titulo_sugerido", ""),
        "pistola_chejov": datos.get("pistola_chejov"),
        "afirmaciones": afirmaciones,
        "meta": meta,
    }
    _escribir(dir_guion / "verificacion.json", json.dumps(completo, ensure_ascii=False, indent=2))
    _escribir(dir_guion / "verificacion.md", informe_md({**datos, "afirmaciones": afirmaciones}, meta))
    marcar_paso(carpeta, "verificacion")
    cp.limpiar()
    return {"carpeta": carpeta, "guion_verificado": dir_guion / "guion_verificado.md",
            "informe": dir_guion / "verificacion.md", "datos": completo}
