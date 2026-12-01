"""Acceso a Claude para escribir guiones. Dos vías (CLAUDE_BACKEND en .env):

- «cli» (por defecto): Claude Code (`claude -p`) con la suscripción de Sergi, sin API de pago.
  Credencial: token OAuth en el archivo CLAUDE_OAUTH_TOKEN_FILE (por defecto
  ~/.secrets/claude_oauth_token), que se pasa al proceso como CLAUDE_CODE_OAUTH_TOKEN.
  Si el archivo no existe (p. ej. en Windows), se usa la sesión iniciada del propio Claude Code.
  El token NUNCA se imprime ni se guarda en ningún archivo del proyecto.
- «api»: API de pago de Anthropic (ANTHROPIC_API_KEY), opcional.

Las dos devuelven lo mismo: (datos, info, crudo)
    datos = {"guion", "titulo_propuesto", "pistola_chejov": {...}, "afirmaciones": [...]}
    info  = {"backend", "modelo", "coste_usd", "duracion_s", ...}
    crudo = respuesta tal cual (para respuesta_cruda.txt)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from pipeline import agentes, fragmentos
from pipeline.config import clave
from pipeline.cuota import PausaCuota, reanudar_de_texto

BACKENDS = ("cli", "api")
MODELO_API_POR_DEFECTO = "claude-opus-5-5"
ESFUERZO_POR_DEFECTO = "low"   # regla de Sergi: ventana compartida; «medium» puede dar más calidad
TIMEOUT_CLI_S = 600
MAX_TOKENS_API = 16000

ESQUEMA = {
    "type": "object",
    "properties": {
        "guion": {"type": "string"},
        "titulo_propuesto": {"type": "string"},
        "pistola_chejov": {
            "type": "object",
            "properties": {
                "objeto": {"type": "string"},
                "planteamiento": {"type": "string"},
                "cumplimiento": {"type": "string"},
            },
            "required": ["objeto", "planteamiento", "cumplimiento"],
        },
        "afirmaciones": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["guion", "titulo_propuesto", "pistola_chejov", "afirmaciones"],
}

LIMITE_RE = re.compile(
    r"usage limit|rate.?limit|limit reached|too many requests|\b429\b|overloaded|quota|"
    r"resets? at|out of (extra )?usage", re.I)
SESION_RE = re.compile(r"not logged in|please run /login|invalid api key|authenticat|oauth", re.I)


class ErrorGuion(RuntimeError):
    """La generación del guion ha fallado."""


class LimiteClaude(ErrorGuion, PausaCuota):
    """Se ha llegado al límite de uso de la suscripción: se PAUSA y se reanuda más tarde (no es un error)."""

    def __init__(self, mensaje: str, reanudar_en: float | None = None):
        PausaCuota.__init__(self, mensaje, "claude", reanudar_en)


def _reinicio_ventana(ventana: dict | None, maximo: float | None = None) -> float | None:
    """Hora (epoch) a la que se reinicia la ventana que ha llegado al tope (la más tardía si hay varias)."""
    horas = []
    for v in ((ventana or {}).get("ventanas") or {}).values():
        util, reinicio = v.get("utilization"), v.get("resetsAt")
        if reinicio and (maximo is None or (util is not None and util >= maximo)):
            horas.append(float(reinicio))
    return max(horas) if horas else None


def backend_configurado() -> str:
    b = (os.getenv("CLAUDE_BACKEND") or "cli").strip().lower()
    if b not in BACKENDS:
        raise ErrorGuion(f"CLAUDE_BACKEND=«{b}» no es válido; usa: {', '.join(BACKENDS)}")
    return b


# ---------------------------------------------------------------- Claude Code (cli)

def ruta_cli() -> str:
    pedido = os.getenv("CLAUDE_CLI_PATH") or "claude"
    encontrado = shutil.which(pedido)
    if encontrado:
        return encontrado
    local = Path.home() / ".local" / "bin" / "claude"
    if not os.getenv("CLAUDE_CLI_PATH") and local.exists():
        return str(local)
    raise ErrorGuion(
        f"No encuentro Claude Code («{pedido}»). Instálalo (https://docs.anthropic.com/en/docs/claude-code) "
        "o pon su ruta en CLAUDE_CLI_PATH dentro de .env."
    )


def _entorno_cli() -> dict:
    env = dict(os.environ)
    # Si hubiera ANTHROPIC_API_KEY en .env, Claude Code la usaría y cobraría por API: se quita.
    env.pop("ANTHROPIC_API_KEY", None)
    if not env.get("CLAUDE_CODE_OAUTH_TOKEN"):
        archivo = Path(os.path.expanduser(
            os.getenv("CLAUDE_OAUTH_TOKEN_FILE") or "~/.secrets/claude_oauth_token"))
        if archivo.is_file():
            token = archivo.read_text(encoding="utf-8").strip()
            if token:
                env["CLAUDE_CODE_OAUTH_TOKEN"] = token
    return env


def _tokens_cli(datos: dict) -> dict:
    """Tokens que informa Claude Code en su JSON (para el desglose de costes; con la suscripción no se pagan)."""
    uso = datos.get("usage") if isinstance(datos.get("usage"), dict) else {}
    entrada = sum(int(uso.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    salida = int(uso.get("output_tokens") or 0)
    return {"tokens_entrada": entrada, "tokens_salida": salida} if (entrada or salida) else {}


def _modelo_de_respuesta(datos: dict) -> str | None:
    uso = datos.get("modelUsage")
    if isinstance(uso, dict) and uso:
        # el modelo que más tokens de salida ha generado es el que escribió la respuesta
        return max(uso, key=lambda m: (uso[m] or {}).get("outputTokens", 0) if isinstance(uso[m], dict) else 0)
    return datos.get("model")


# ---------------------------------------------------------------- ventana de uso compartida

USO_MAX_POR_DEFECTO = 0.60   # regla de Sergi: no pasar del 60 % de una ventana
ARCHIVO_USO = Path(__file__).resolve().parent.parent.parent / "salida" / ".uso_claude.json"


def uso_maximo() -> float:
    try:
        v = float(os.getenv("CLAUDE_USO_MAX") or USO_MAX_POR_DEFECTO)
    except ValueError:
        v = USO_MAX_POR_DEFECTO
    return v if 0 < v <= 1 else USO_MAX_POR_DEFECTO


def _guardar_uso(info: dict) -> None:
    try:
        ARCHIVO_USO.parent.mkdir(parents=True, exist_ok=True)
        ARCHIVO_USO.write_text(json.dumps({**info, "anotado": int(time.time())}), encoding="utf-8")
    except OSError:
        pass


def leer_uso() -> dict:
    """Última lectura guardada de la ventana de uso ({} si no hay)."""
    try:
        return json.loads(ARCHIVO_USO.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def delta_ventana(antes: dict | None, despues: dict | None, ventana: str = "five_hour") -> float | None:
    """Cuánto ha subido la ventana entre dos lecturas de la MISMA ventana (mismo resetsAt). Ojo: la ventana es
    compartida, así que incluye lo que gasten a la vez otros agentes; sirve como media, no como dato exacto."""
    a = ((antes or {}).get("ventanas") or {}).get(ventana) or {}
    d = ((despues or {}).get("ventanas") or {}).get(ventana) or {}
    if a.get("utilization") is None or d.get("utilization") is None or a.get("resetsAt") != d.get("resetsAt"):
        return None
    return round(max(0.0, d["utilization"] - a["utilization"]), 4)


def comprobar_ventana() -> None:
    """Antes de llamar: si la última lectura de la ventana superaba el máximo y aún no se ha
    reiniciado, para sin llamar (así no se gasta más de lo permitido)."""
    try:
        ultimo = json.loads(ARCHIVO_USO.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    ahora, maximo = time.time(), uso_maximo()
    for nombre, v in (ultimo.get("ventanas") or {}).items():
        util, reinicio = v.get("utilization"), v.get("resetsAt") or 0
        if util is not None and util >= maximo and reinicio > ahora:
            hora = time.strftime("%H:%M", time.localtime(reinicio))
            raise LimiteClaude(
                f"La ventana de uso de Claude ({nombre}) iba por el {util:.0%} y el máximo es el "
                f"{maximo:.0%}. No se llama a Claude hasta que se reinicie (hacia las {hora}). "
                "Luego vuelve a lanzar con --carpeta para reutilizar la misma carpeta.", reanudar_en=reinicio)


def _leer_ventana(evento: dict) -> dict | None:
    info = evento.get("rate_limit_info") or {}
    ventanas = info.get("unifiedWindows") or {}
    if not info:
        return None
    return {"estado": info.get("status"), "ventanas": {
        k: {"utilization": v.get("utilization"), "resetsAt": v.get("resetsAt")}
        for k, v in ventanas.items() if isinstance(v, dict)}}


# ---------------------------------------------------------------- llamada a Claude Code

URL_RE = re.compile(r"https?://[^\s\"'<>\]}\\]+")


def _limpiar_url(u: str) -> str:
    u = u.rstrip(".,;:")
    while u.endswith(")") and u.count(")") > u.count("("):
        u = u[:-1]
    return u


def _analizar_stream(salida: str) -> tuple[dict | None, dict]:
    """Lee la salida de --output-format stream-json (o json). Devuelve (evento result, traza)."""
    traza = {"busquedas": [], "paginas_leidas": [], "urls_vistas": [], "ventana": None}
    vistas: list[str] = []
    resultado = None
    try:  # salida json clásica: un único objeto
        unico = json.loads(salida)
        if isinstance(unico, dict):
            return unico, traza
    except json.JSONDecodeError:
        pass
    for linea in salida.splitlines():
        linea = linea.strip()
        if not linea.startswith("{"):
            continue
        try:
            e = json.loads(linea)
        except json.JSONDecodeError:
            continue
        tipo = e.get("type")
        if tipo == "result":
            resultado = e
        elif tipo == "rate_limit_event":
            traza["ventana"] = _leer_ventana(e) or traza["ventana"]
        elif tipo in ("assistant", "user"):
            contenido = (e.get("message") or {}).get("content")
            for c in contenido if isinstance(contenido, list) else []:
                if c.get("type") == "tool_use":
                    entrada = c.get("input") or {}
                    if c.get("name") == "WebSearch":
                        traza["busquedas"].append(entrada.get("query", ""))
                    elif c.get("name") == "WebFetch":
                        traza["paginas_leidas"].append(entrada.get("url", ""))
                        vistas.append(entrada.get("url", ""))
                elif c.get("type") == "tool_result":
                    contenido_res = c.get("content")
                    if not isinstance(contenido_res, str):
                        contenido_res = json.dumps(contenido_res, ensure_ascii=False)
                    vistas += URL_RE.findall(contenido_res)
    traza["urls_vistas"] = sorted({_limpiar_url(u) for u in vistas if u})
    return resultado, traza


def llamar_cli(sistema: str, usuario: str, modelo: str | None = None, esfuerzo: str | None = None,
               esquema: dict | None = None, herramientas: str = "", max_turnos: int | None = None,
               timeout: int = TIMEOUT_CLI_S) -> tuple[dict, dict, str]:
    """Una llamada a `claude -p`. herramientas="" = ninguna; "WebSearch,WebFetch" para verificar.
    Devuelve (objeto estructurado, info, salida cruda). info["traza"] trae búsquedas, páginas
    leídas, URLs vistas y la lectura de la ventana de uso."""
    with agentes.agente("claude", sistema[:60]):
        return _llamar_cli(sistema, usuario, modelo, esfuerzo, esquema, herramientas, max_turnos, timeout)


def _llamar_cli(sistema, usuario, modelo, esfuerzo, esquema, herramientas, max_turnos, timeout):
    comprobar_ventana()
    uso_antes = leer_uso()
    esfuerzo = esfuerzo or os.getenv("CLAUDE_EFFORT") or ESFUERZO_POR_DEFECTO
    modelo = modelo or os.getenv("CLAUDE_MODEL") or None
    cmd = [ruta_cli(), "-p", "--output-format", "stream-json", "--verbose",
           "--json-schema", json.dumps(esquema or ESQUEMA), "--system-prompt", sistema,
           "--tools", herramientas, "--no-session-persistence", "--effort", esfuerzo]
    if herramientas:
        cmd += ["--allowedTools", herramientas]
    if max_turnos:
        cmd += ["--max-turns", str(max_turnos)]
    if modelo:
        cmd += ["--model", modelo]
    t0 = time.time()
    try:
        r = subprocess.run(cmd, input=usuario, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", cwd=tempfile.gettempdir(), timeout=timeout,
                           env=_entorno_cli())
    except subprocess.TimeoutExpired as e:
        raise ErrorGuion(f"Claude Code no ha respondido en {timeout} s.") from e
    duracion = round(time.time() - t0, 1)
    salida, err = (r.stdout or "").strip(), (r.stderr or "").strip()
    datos, traza = _analizar_stream(salida)
    if traza["ventana"]:
        _guardar_uso(traza["ventana"])
    rechazado = (traza["ventana"] or {}).get("estado") == "rejected"
    fallo = r.returncode != 0 or not isinstance(datos, dict) or datos.get("is_error")
    if fallo or rechazado:
        detalle = ""
        if isinstance(datos, dict):
            detalle = str(datos.get("result") or datos.get("subtype") or "")
        texto = " ".join(x for x in (err, detalle) if x)[:400] or salida[-400:]
        if rechazado or LIMITE_RE.search(texto):
            raise LimiteClaude(
                "Se ha alcanzado el límite de uso de la suscripción de Claude (ventana compartida). "
                "No se reintenta: espera a que se reinicie la ventana y vuelve a lanzar con --carpeta "
                f"para reutilizar la misma carpeta. Detalle: {texto}",
                reanudar_en=_reinicio_ventana(traza["ventana"], uso_maximo()) or _reinicio_ventana(traza["ventana"])
                or reanudar_de_texto(texto))
        if isinstance(datos, dict) and datos.get("subtype") == "error_max_turns":
            raise ErrorGuion(f"Claude ha agotado el máximo de {max_turnos} turnos sin terminar. "
                             "Sube el máximo o vuelve a lanzarlo más tarde.")
        if SESION_RE.search(texto):
            raise ErrorGuion(
                "Claude Code no tiene sesión válida. Revisa el token en CLAUDE_OAUTH_TOKEN_FILE o inicia "
                f"sesión con «claude» en la terminal. Detalle: {texto}")
        raise ErrorGuion(f"Fallo de Claude Code (código {r.returncode}): {texto}")

    res = datos.get("structured_output")
    if not isinstance(res, dict):
        texto = datos.get("result") or ""
        m = re.search(r"\{.*\}", texto, re.S)
        try:
            res = json.loads(m.group(0)) if m else None
        except json.JSONDecodeError:
            res = None
        if not isinstance(res, dict):
            raise ErrorGuion("Claude Code no ha devuelto el JSON esperado. Revisa la respuesta cruda.")
    info = {
        "backend": "cli (Claude Code, suscripción)",
        "modelo": _modelo_de_respuesta(datos) or modelo or "por defecto de la cuenta",
        "esfuerzo": esfuerzo,
        "coste_usd_orientativo": datos.get("total_cost_usd"),
        "duracion_s": duracion,
        "turnos": datos.get("num_turns"),
        **_tokens_cli(datos),
        "traza": traza,
    }
    delta = delta_ventana(uso_antes, traza["ventana"])
    if delta is not None:
        info["uso_ventana_delta_5h"] = delta
    fragmentos.anotar_llamada("claude", sistema, usuario, info)
    return res, info, salida


# ---------------------------------------------------------------- API de Anthropic (api, opcional)

def separar_etiquetas(texto: str) -> dict:
    """Saca el guion de <guion>…</guion> y el JSON de <meta>…</meta> (formato de la vía api)."""
    m = re.search(r"<guion>\s*(.*?)\s*</guion>", texto, flags=re.S)
    if not m:
        raise ErrorGuion("La respuesta de Claude no trae el bloque <guion>. Revisa respuesta_cruda.txt.")
    datos: dict = {"guion": m.group(1).strip()}
    mm = re.search(r"<meta>\s*(.*?)\s*</meta>", texto, flags=re.S)
    if mm:
        bruto = re.sub(r"^```(?:json)?\s*|\s*```$", "", mm.group(1).strip())
        try:
            meta = json.loads(bruto)
            if isinstance(meta, dict):
                datos = {**meta, **datos}
        except json.JSONDecodeError:
            datos["error_meta"] = "el bloque <meta> no es JSON válido"
    return datos


def llamar_api(sistema: str, usuario: str, modelo: str | None = None, cliente=None) -> tuple[dict, dict, str]:
    modelo = modelo or os.getenv("ANTHROPIC_MODEL") or MODELO_API_POR_DEFECTO
    if cliente is None:
        try:
            import anthropic
        except ImportError as e:
            raise ErrorGuion("Para CLAUDE_BACKEND=api hace falta el paquete anthropic (pip install anthropic).") from e
        cliente = anthropic.Anthropic(api_key=clave("ANTHROPIC_API_KEY"))
    t0 = time.time()
    with cliente.messages.stream(model=modelo, max_tokens=MAX_TOKENS_API, system=sistema,
                                 messages=[{"role": "user", "content": usuario}]) as stream:
        mensaje = stream.get_final_message()
    texto = "".join(getattr(b, "text", "") for b in mensaje.content if getattr(b, "type", "") == "text")
    uso = getattr(mensaje, "usage", None)
    info = {
        "backend": "api (Anthropic, de pago)",
        "modelo": getattr(mensaje, "model", modelo),
        "coste_usd_orientativo": None,
        "duracion_s": round(time.time() - t0, 1),
        "tokens_entrada": getattr(uso, "input_tokens", None),
        "tokens_salida": getattr(uso, "output_tokens", None),
    }
    return separar_etiquetas(texto), info, texto
