"""Generación del guion de un vídeo con Claude. El guion lo escribe SIEMPRE Claude.
Por defecto vía Claude Code con la suscripción de Sergi (CLAUDE_BACKEND=cli); la API de pago
de Anthropic es opcional (CLAUDE_BACKEND=api). Ver pipeline/guion/claude.py.

Uso:  from pipeline.guion import generar_guion
      carpeta = generar_guion("prueba", "Cómo era vivir siendo verdugo en la Edad Media", minutos=5)

Deja en <carpeta del vídeo>/01_guion/:
    guion.md            el texto que leerá la voz
    guion_meta.json     modelo, versión del prompt, palabras, minutos, pistola de Chéjov, avisos...
    prompt.md           el prompt exacto enviado (sistema + usuario)
    respuesta_cruda.txt la respuesta tal cual llegó de Claude (nunca contiene credenciales)
y marca el paso «guion» en estado.json. Solo genera: la verificación de datos es otro paso.
Si ya había un guion en la carpeta, lo guarda como guion.anterior-<fecha>.md (nunca lo pisa).
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from pipeline.canales import cargar_canal
from pipeline import fragmentos
from pipeline.guion import claude
from pipeline.guion.claude import ErrorGuion, LimiteClaude  # noqa: F401  (se reexportan)
from pipeline.guion.comprobacion import comprobar_estilo, contar_palabras
from pipeline.video import crear_carpeta_video, leer_estado, marcar_paso

CARPETA_PROMPTS = Path(__file__).resolve().parent
PROMPT_SISTEMA = CARPETA_PROMPTS / "prompt_sistema.md"
PROMPT_USUARIO = CARPETA_PROMPTS / "prompt_usuario.md"
FORMATO = {"cli": CARPETA_PROMPTS / "formato_cli.md", "api": CARPETA_PROMPTS / "formato_api.md"}

PALABRAS_POR_MINUTO = 150                # locución en español; un canal puede cambiarlo en reglas.extra.palabras_por_minuto
MINUTOS_POR_DEFECTO = 8                  # si el canal no tiene reglas.duracion_objetivo


# ---------------------------------------------------------------- duración

def minutos_de_regla(texto) -> float | None:
    """«8-10 min» -> 9, «5 min» -> 5, «60 s» -> 1, 7 -> 7. None si no se entiende."""
    if texto is None or isinstance(texto, bool):
        return None
    if isinstance(texto, (int, float)):
        return float(texto) if texto > 0 else None
    t = str(texto).lower().replace(",", ".")
    numeros = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", t)]
    if not numeros:
        return None
    valor = sum(numeros[:2]) / len(numeros[:2])  # rango -> punto medio
    if re.search(r"\d\s*(s|seg|segundos?)\b", t):
        valor /= 60
    return valor if valor > 0 else None


def palabras_por_minuto(canal: dict) -> int:
    extra = (canal.get("reglas") or {}).get("extra") or {}
    try:
        ppm = int(extra.get("palabras_por_minuto") or PALABRAS_POR_MINUTO)
    except (TypeError, ValueError):
        ppm = PALABRAS_POR_MINUTO
    return ppm if ppm > 0 else PALABRAS_POR_MINUTO


# ---------------------------------------------------------------- prompt

def version_prompt() -> str:
    m = re.match(r"\s*<!--\s*version:\s*([^\s>]+)\s*-->", PROMPT_SISTEMA.read_text(encoding="utf-8"))
    return m.group(1) if m else "sin-version"


def _plantilla(ruta: Path) -> str:
    texto = ruta.read_text(encoding="utf-8")
    return re.sub(r"<!--.*?-->\s*", "", texto, flags=re.S).strip()  # los comentarios no se envían


def _rellenar(plantilla: str, valores: dict) -> str:
    def sustituir(m):
        nombre = m.group(1)
        if nombre not in valores:
            raise KeyError(f"El prompt usa {{{{{nombre}}}}} pero no hay valor para ese campo")
        return str(valores[nombre])
    return re.sub(r"\{\{(\w+)\}\}", sustituir, plantilla)


def construir_prompt(canal: dict, titulo: str, minutos: float, backend: str = "cli") -> tuple[str, str, dict]:
    reglas = canal.get("reglas") or {}
    ppm = palabras_por_minuto(canal)
    prohibidas = reglas.get("palabras_prohibidas") or []
    cierre = (reglas.get("frase_cierre") or "").strip()
    valores = {
        "idioma": canal.get("idioma", "es"),
        "canal_nombre": canal.get("nombre", ""),
        "nicho": canal.get("nicho", ""),
        "tono": reglas.get("tono") or "narrativo, claro y sin sensacionalismo",
        "minutos": f"{minutos:g}",
        "palabras_objetivo": round(minutos * ppm),
        "palabras_por_minuto": ppm,
        "palabras_prohibidas": ", ".join(f"«{p}»" for p in prohibidas) if prohibidas else "(ninguna)",
        "frase_cierre": (f"termina el guion EXACTAMENTE con esta frase, literal: «{cierre}»"
                         if cierre else "(ninguna; termina con un cierre narrativo)"),
        "titulo": titulo.strip(),
    }
    sistema = _rellenar(_plantilla(PROMPT_SISTEMA), valores) + "\n\n" + _plantilla(FORMATO[backend])
    usuario = _rellenar(_plantilla(PROMPT_USUARIO), valores)
    return sistema, usuario, valores


# ---------------------------------------------------------------- principal

def _escribir(ruta: Path, texto: str) -> None:
    ruta.write_text(texto if texto.endswith("\n") else texto + "\n", encoding="utf-8")


def generar_guion(canal_id: str, titulo_o_idea: str, minutos: float | None = None,
                  carpeta: str | Path | None = None, cliente=None, modelo: str | None = None,
                  backend: str | None = None) -> dict:
    """Genera el guion y devuelve un resumen con la carpeta, la metadata y los avisos de estilo.

    - minutos: si no se indica, sale de reglas.duracion_objetivo del canal.
    - carpeta: carpeta de vídeo ya creada; si no se indica, se crea una nueva en salida/.
      Con carpeta existente se usa la config del canal guardada en su estado.json.
    - backend: «cli» (Claude Code, por defecto) o «api»; si no, CLAUDE_BACKEND de .env.
    - modelo: fuerza un modelo (si no, CLAUDE_MODEL / ANTHROPIC_MODEL de .env).
    - cliente: cliente de la API ya creado (solo vía api; útil en pruebas).
    """
    if not titulo_o_idea or not titulo_o_idea.strip():
        raise ValueError("El título o la idea del vídeo no puede estar vacío")
    backend = (backend or ("api" if cliente is not None else claude.backend_configurado())).lower()
    if backend not in claude.BACKENDS:
        raise ErrorGuion(f"Backend «{backend}» no válido; usa: {', '.join(claude.BACKENDS)}")

    if carpeta:
        carpeta = Path(carpeta).resolve()
        estado = leer_estado(carpeta)
        if estado.get("canal") != canal_id:
            raise ValueError(f"La carpeta {carpeta} es del canal «{estado.get('canal')}», no de «{canal_id}»")
        canal = estado.get("config_canal") or cargar_canal(canal_id)
    else:
        canal = cargar_canal(canal_id)  # valida antes de crear nada

    # Comprobar el acceso a Claude antes de crear la carpeta, para no dejar carpetas vacías.
    if backend == "cli":
        claude.ruta_cli()
    elif cliente is None:
        import anthropic  # noqa: F401  (falla aquí si no está instalado)
        cliente = anthropic.Anthropic(api_key=clave_api())

    if not carpeta:
        carpeta = crear_carpeta_video(canal_id, titulo_o_idea)

    if minutos is None:
        minutos = minutos_de_regla((canal.get("reglas") or {}).get("duracion_objetivo")) or MINUTOS_POR_DEFECTO
    if minutos <= 0:
        raise ValueError("Los minutos deben ser mayores que 0")

    sistema, usuario, valores = construir_prompt(canal, titulo_o_idea, minutos, backend)

    dir_guion = carpeta / "01_guion"
    dir_guion.mkdir(exist_ok=True)
    marca = datetime.now().strftime("%Y%m%d-%H%M%S")
    for nombre in ("guion.md", "guion_meta.json", "prompt.md", "respuesta_cruda.txt"):
        anterior = dir_guion / nombre
        if anterior.exists():
            anterior.rename(dir_guion / f"{anterior.stem}.anterior-{marca}{anterior.suffix}")

    _escribir(dir_guion / "prompt.md",
              f"# Prompt enviado a Claude\n\nVía: {backend}\nModelo pedido: {modelo or 'el configurado'}\n"
              f"Versión del prompt: {version_prompt()}\n\n## Sistema\n\n{sistema}\n\n## Usuario\n\n{usuario}\n")

    if backend == "cli":
        with fragmentos.con_registro(carpeta, "guion"):
            datos, info, crudo = claude.llamar_cli(sistema, usuario, modelo=modelo)
    else:
        datos, info, crudo = claude.llamar_api(sistema, usuario, modelo=modelo, cliente=cliente)
    traza = info.pop("traza", None) or {}
    _escribir(dir_guion / "respuesta_cruda.txt", crudo)

    guion = (datos.get("guion") or "").strip()
    if not guion:
        raise ErrorGuion("Claude ha devuelto un guion vacío. Revisa respuesta_cruda.txt.")
    _escribir(dir_guion / "guion.md", guion)

    reglas = canal.get("reglas") or {}
    ppm = valores["palabras_por_minuto"]
    pistola = datos.get("pistola_chejov") if isinstance(datos.get("pistola_chejov"), dict) else None
    estilo = comprobar_estilo(guion, reglas, valores["palabras_objetivo"], ppm, pistola)

    meta = {
        "canal": canal_id,
        "titulo_o_idea": titulo_o_idea.strip(),
        "titulo_propuesto": datos.get("titulo_propuesto") or datos.get("titulo"),
        "generado": datetime.now().astimezone().isoformat(timespec="seconds"),
        "escritor": "Claude",
        **info,
        "prompt_version": version_prompt(),
        "prompt_sha256": hashlib.sha256((sistema + "\n\n" + usuario).encode("utf-8")).hexdigest(),
        "minutos_objetivo": minutos,
        "palabras_por_minuto": ppm,
        "palabras_objetivo": valores["palabras_objetivo"],
        "palabras": contar_palabras(guion),
        "minutos_estimados": estilo["minutos_estimados"],
        "pistola_chejov": pistola,
        "afirmaciones": datos.get("afirmaciones", []),
        "comprobacion_estilo": {"avisos": estilo["avisos"], "desviacion_pct": estilo["desviacion_pct"]},
        "verificado": False,
        "uso_ventana": traza.get("ventana"),
    }
    if "error_meta" in datos:
        meta["error_meta"] = datos["error_meta"]
    _escribir(dir_guion / "guion_meta.json", json.dumps(meta, ensure_ascii=False, indent=2))
    marcar_paso(carpeta, "guion")
    return {"carpeta": carpeta, "guion": dir_guion / "guion.md", "meta": meta}


def clave_api() -> str:
    from pipeline.config import clave
    return clave("ANTHROPIC_API_KEY")
