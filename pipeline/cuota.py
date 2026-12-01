"""Cortes por cuota o conexión: se PAUSA (no es un error) y se reanuda desde el último punto guardado.

- PausaCuota: excepción común (Claude Code, ChatGPT/Codex, ai33, conexión). Lleva proveedor y, si se sabe,
  la hora a la que se puede volver a intentar (reanudar_en, epoch).
- detectar(texto): ¿el texto de un error es un límite de uso / cuota / corte de conexión?
- Los comandos del pipeline, ante una pausa, imprimen una línea fija y salen con CODIGO_PAUSA (75):
      PAUSA_CUOTA proveedor=claude reanudar=1796127600 motivo=...
  El panel la lee, marca el vídeo «Pausado por cuota» y lo relanza solo cuando llega la hora
  (o tras CUOTA_REINTENTO_MIN minutos si no se sabe). Lo ya hecho se reutiliza (checkpoints).
"""
import os
import re
import sys
import time

CODIGO_PAUSA = 75  # EX_TEMPFAIL: «vuelve a intentarlo más tarde»
REINTENTO_MIN_POR_DEFECTO = 30

CUOTA_RE = re.compile(
    r"usage limit|rate.?limit|limit reached|too many requests|\b429\b|overloaded|quota|resets? at|"
    r"out of (extra )?usage|try again (in|at)|insufficient (credit|balance)|not enough credits|"
    r"créditos insuficientes|saldo insuficiente|límite de uso", re.I)
CONEXION_RE = re.compile(
    r"no se puede conectar|connection (reset|refused|aborted|error)|timed? ?out|temporarily unavailable|"
    r"name or service not known|getaddrinfo|network is unreachable|\b50[234]\b|remote end closed", re.I)
LINEA_RE = re.compile(r"^PAUSA_CUOTA proveedor=(\S+) reanudar=(\S+)(?: motivo=(.*))?$", re.M)
EN_MINUTOS_RE = re.compile(r"(?:try again|retry|resets?) in (\d+)\s*(min|minute|h|hour)", re.I)


class PausaCuota(RuntimeError):
    def __init__(self, mensaje: str, proveedor: str = "?", reanudar_en: float | None = None, tipo: str = "cuota"):
        super().__init__(mensaje)
        self.proveedor, self.reanudar_en, self.tipo = proveedor, reanudar_en, tipo


def detectar(texto: str) -> str | None:
    """«cuota», «conexion» o None."""
    texto = texto or ""
    if CUOTA_RE.search(texto):
        return "cuota"
    if CONEXION_RE.search(texto):
        return "conexion"
    return None


def reanudar_de_texto(texto: str, ahora: float | None = None) -> float | None:
    """«try again in 20 minutes» -> epoch. None si el texto no dice cuándo."""
    m = EN_MINUTOS_RE.search(texto or "")
    if not m:
        return None
    n = int(m.group(1)) * (60 if m.group(2).lower().startswith("h") else 1)
    return (ahora or time.time()) + n * 60


def reintento_por_defecto(ahora: float | None = None) -> float:
    try:
        minutos = float(os.getenv("CUOTA_REINTENTO_MIN") or REINTENTO_MIN_POR_DEFECTO)
    except ValueError:
        minutos = REINTENTO_MIN_POR_DEFECTO
    return (ahora or time.time()) + max(1.0, minutos) * 60


def linea(proveedor: str, reanudar_en: float | None, motivo: str = "") -> str:
    r = str(int(reanudar_en)) if reanudar_en else "?"
    return f"PAUSA_CUOTA proveedor={proveedor} reanudar={r} motivo={' '.join(str(motivo).split())[:300]}"


def salir(e: Exception, proveedor: str | None = None) -> int:
    """Para los __main__: imprime la línea de pausa y devuelve el código de salida."""
    prov = getattr(e, "proveedor", None) or proveedor or "?"
    print(f"PAUSADO: {e}", file=sys.stderr)
    print(linea(prov, getattr(e, "reanudar_en", None), str(e)), file=sys.stderr, flush=True)
    return CODIGO_PAUSA


def leer_linea(texto: str) -> dict | None:
    """Lo contrario de linea(): {"proveedor", "reanudar_en", "motivo"} o None."""
    m = None
    for m in LINEA_RE.finditer(texto or ""):
        pass
    if not m:
        return None
    r = m.group(2)
    return {"proveedor": m.group(1), "reanudar_en": float(r) if r.isdigit() else None, "motivo": (m.group(3) or "").strip()}
