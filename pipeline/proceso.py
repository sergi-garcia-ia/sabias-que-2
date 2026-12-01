"""Enganche único del proceso de incidencias y de las reglas fijas en cada fase.

Los comandos del pipeline y la cola del panel llaman a preparar_fase() antes de trabajar
y a anotar_fallo() si algo sale mal (excepción, código distinto de 0, control de calidad).
Una pausa por cuota o conexión no es una incidencia: se reanuda.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

from pipeline import incidencias, reglas
from pipeline.reglas import ReglaRota

# Reexportado para que los __main__ y la cola importen de un solo sitio.
__all__ = ["ReglaRota", "preparar_fase", "anotar_fallo", "anotar_calidad", "vigilar"]


def preparar_fase(fase: str, carpeta: str | Path | None = None, **contexto) -> None:
    """Comprueba las reglas fijas. Si alguna falla, lanza ReglaRota y no se sigue."""
    reglas.exigir(fase, Path(carpeta) if carpeta else None, contexto)


def anotar_fallo(fase: str, carpeta: str | Path | None, motivo: str, *,
                 origen: str = "automatico", extracto_log: str | None = None,
                 plano=None, marca_tiempo: str | None = None, causa: str | None = None) -> dict:
    """Registra la incidencia (automática, excepción o regla rota) en la carpeta del vídeo."""
    carpeta = Path(carpeta) if carpeta else None
    log = extracto_log if extracto_log is not None else incidencias.extracto_de_log(carpeta)
    return incidencias.registrar_fallo(
        carpeta, fase, motivo, origen=origen, extracto_log=log,
        plano=plano, marca_tiempo=marca_tiempo, causa=causa,
    )


def anotar_calidad(fase: str, carpeta: str | Path | None, esperado: str, ocurrido: str, *,
                   plano=None, marca_tiempo: str | None = None, extracto_log: str | None = None) -> dict:
    carpeta = Path(carpeta) if carpeta else None
    return incidencias.registrar(
        esperado, ocurrido, carpeta=carpeta, fase=fase, paso=fase, plano=plano,
        marca_tiempo=marca_tiempo, extracto_log=extracto_log or incidencias.extracto_de_log(carpeta),
        origen="calidad",
    )


@contextmanager
def vigilar(fase: str, carpeta: str | Path | None = None, **contexto):
    """Antes: reglas fijas. Si algo salta (salvo una pausa de cuota), se anota la incidencia."""
    from pipeline.cuota import PausaCuota
    preparar_fase(fase, carpeta, **contexto)
    try:
        yield
    except PausaCuota:
        raise
    except ReglaRota as e:
        anotar_fallo(fase, carpeta, str(e), origen="regla", causa=str(e))
        raise
    except Exception as e:
        anotar_fallo(fase, carpeta, f"{type(e).__name__}: {e}", origen="excepcion")
        raise
