"""Máximo GLOBAL de agentes trabajando a la vez (Claude Code, Codex/ChatGPT, navegador/Flow, cualquier LLM).

Vale entre procesos (panel + varios comandos del pipeline a la vez): un «semáforo» de archivos en
salida/.agentes/ con bloqueo del sistema operativo (fcntl en Linux/macOS, msvcrt en Windows). Si un proceso
muere, el sistema libera su bloqueo solo: nunca se queda un hueco ocupado para siempre.

Máximo: lo guardado desde el panel (salida/.panel.json, «agentes_max_paralelo») o AGENTES_MAX_PARALELO en .env
(por defecto 2). Es independiente de PANEL_MAX_PARALELO (vídeos a la vez).

Uso en código:
    from pipeline.agentes import agente
    with agente("claude", "guion: Cómo era…"):
        ...  # llamada a Claude Code / Codex / navegador
Desde la terminal (por ejemplo, para un trabajador de navegador):
    python -m pipeline.agentes                       (estado: huecos ocupados y por quién)
    python -m pipeline.agentes ejecutar --tipo navegador -- <comando …>
"""
import argparse
import contextlib
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import pipeline.config  # noqa: F401  (carga .env)
import pipeline.video as video

POR_DEFECTO = 2
TOPE = 8
ESPERA_MAX_S = 6 * 3600


_local = threading.local()


class SinHueco(TimeoutError):
    """No ha quedado ningún hueco libre en el tiempo de espera."""


def _dir() -> Path:
    d = Path(video.CARPETA_SALIDA) / ".agentes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _acotar(n) -> int:
    try:
        return max(1, min(TOPE, int(n)))
    except (TypeError, ValueError):
        return POR_DEFECTO


def _config() -> Path:
    return Path(video.CARPETA_SALIDA) / ".panel.json"


def maximo() -> int:
    try:
        return _acotar(json.loads(_config().read_text(encoding="utf-8"))["agentes_max_paralelo"])
    except (OSError, ValueError, KeyError, TypeError):
        return _acotar(os.getenv("AGENTES_MAX_PARALELO") or POR_DEFECTO)


def guardar_maximo(n) -> int:
    n = _acotar(n)
    try:
        datos = json.loads(_config().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        datos = {}
    datos["agentes_max_paralelo"] = n
    _config().parent.mkdir(parents=True, exist_ok=True)
    _config().write_text(json.dumps(datos) + "\n", encoding="utf-8")
    return n


# --- bloqueo de archivo multiplataforma -------------------------------------------------------------

def _bloquear(f) -> bool:
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _soltar(f) -> None:
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


def _intentar(i: int):
    f = open(_dir() / f"hueco_{i}.lock", "a+b")
    if _bloquear(f):
        return f
    f.close()
    return None


@contextlib.contextmanager
def agente(tipo: str, detalle: str = "", espera_max_s: float | None = ESPERA_MAX_S, intervalo_s: float = 2.0):
    """Ocupa un hueco de agente mientras dura el bloque. Si están todos ocupados, espera (sin gastar nada)."""
    if getattr(_local, "hueco", None) is not None:  # este hilo ya tiene hueco: no se ocupa otro
        yield _local.hueco
        return
    inicio, avisado = time.time(), False
    while True:
        n = maximo()
        for i in range(n):
            f = _intentar(i)
            if f:
                info = _dir() / f"hueco_{i}.json"
                info.write_text(json.dumps({"tipo": tipo, "detalle": detalle[:120], "pid": os.getpid(),
                                            "desde": datetime.now().astimezone().isoformat(timespec="seconds")},
                                           ensure_ascii=False), encoding="utf-8")
                _local.hueco = i
                try:
                    yield i
                finally:
                    _local.hueco = None
                    info.unlink(missing_ok=True)
                    _soltar(f)
                    f.close()
                return
        if espera_max_s is not None and time.time() - inicio > espera_max_s:
            raise SinHueco(f"No hay hueco de agente libre tras {espera_max_s:.0f} s (máximo {n} a la vez)")
        if not avisado:
            print(f"Esperando hueco de agente ({tipo}): ya hay {n} trabajando (AGENTES_MAX_PARALELO).",
                  file=sys.stderr, flush=True)
            avisado = True
        time.sleep(intervalo_s)


def estado() -> dict:
    """{"maximo", "ocupados": [{"hueco", "tipo", "detalle", "pid", "desde"}]} (sin bloquear a nadie)."""
    ocupados = []
    for lock in sorted(_dir().glob("hueco_*.lock")):
        i = int(lock.stem.split("_")[1])
        f = _intentar(i)
        if f:  # estaba libre
            _soltar(f)
            f.close()
            (_dir() / f"hueco_{i}.json").unlink(missing_ok=True)
            continue
        try:
            info = json.loads((_dir() / f"hueco_{i}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            info = {}
        ocupados.append({"hueco": i, **info})
    return {"maximo": maximo(), "ocupados": ocupados}


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Agentes trabajando a la vez (máximo global entre procesos).")
    sub = p.add_subparsers(dest="orden")
    e = sub.add_parser("ejecutar", help="ejecuta un comando ocupando un hueco de agente")
    e.add_argument("--tipo", default="otro")
    e.add_argument("comando", nargs=argparse.REMAINDER)
    m = sub.add_parser("maximo", help="cambia el máximo")
    m.add_argument("n", type=int)
    a = p.parse_args(argv)
    if a.orden == "maximo":
        print(f"Máximo de agentes a la vez: {guardar_maximo(a.n)}")
        return 0
    if a.orden == "ejecutar":
        cmd = a.comando[1:] if a.comando[:1] == ["--"] else a.comando
        if not cmd:
            p.error("falta el comando")
        with agente(a.tipo, " ".join(cmd)):
            return subprocess.call(cmd)
    est = estado()
    print(f"Agentes trabajando: {len(est['ocupados'])} de {est['maximo']} como máximo")
    for o in est["ocupados"]:
        print(f"  - hueco {o['hueco']}: {o.get('tipo', '?')} · {o.get('detalle', '')} (pid {o.get('pid')}, desde {o.get('desde')})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
