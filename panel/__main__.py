"""python -m panel [--puerto 8765] [--no-abrir] [--log archivo]  ->  http://127.0.0.1:8765 (solo este ordenador).

Sin consola (pythonw.exe, autoarranque de Windows) la salida va a salida/panel.log. Si ya hay un panel en el
puerto, esta copia sale sin error (código 0), así el autoarranque no duplica el panel.
"""
import argparse
import os
import signal
import sys
import threading
import webbrowser
from datetime import datetime
from pathlib import Path

LOG_POR_DEFECTO = Path(__file__).resolve().parent.parent / "salida" / "panel.log"
ARCHIVO_PID = LOG_POR_DEFECTO.with_name("panel.pid")  # lo usa desinstalar_autoarranque.ps1 para cerrarlo
MAX_LOG_BYTES = 5 * 1024 * 1024


def _abrir_log(ruta: Path):
    """Redirige stdout/stderr a un archivo (rota a .1 al pasar de 5 MB)."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    if ruta.exists() and ruta.stat().st_size > MAX_LOG_BYTES:
        ruta.replace(ruta.with_suffix(ruta.suffix + ".1"))
    f = open(ruta, "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = f
    return f


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Panel web local de producción (solo accesible desde este ordenador).")
    p.add_argument("--puerto", type=int, default=None)
    p.add_argument("--no-abrir", action="store_true", help="no abrir el navegador automáticamente")
    p.add_argument("--log", help="escribir la salida en este archivo (sin consola: salida/panel.log)")
    a = p.parse_args(argv)
    if a.log or sys.stdout is None or sys.stderr is None:  # pythonw.exe no tiene consola
        _abrir_log(Path(a.log) if a.log else LOG_POR_DEFECTO)
    elif hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    from panel.servidor import HOST, PUERTO, crear_servidor, panel_activo  # tras el log: los errores quedan escritos
    puerto = a.puerto or PUERTO
    url = f"http://{HOST}:{puerto}/"
    marca = datetime.now().astimezone().isoformat(timespec="seconds")
    if panel_activo(puerto):
        print(f"[{marca}] El panel ya está en marcha en {url}; esta copia no hace falta y se cierra.", flush=True)
        return 0
    try:
        servidor = crear_servidor(puerto)
    except OSError as ex:
        print(f"[{marca}] ERROR: no se pudo usar el puerto {puerto} ({ex}). "
              f"¿Otro programa lo usa? Prueba con --puerto 8766.", file=sys.stderr, flush=True)
        return 1
    from panel import servidor as _srv
    if _srv.COLA:
        _srv.COLA.iniciar_reloj()  # relanza solos los pausados por cuota y los programados cuando llega su hora
    def _parar(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, _parar)  # cierre limpio también con kill/Stop-ScheduledTask
    try:
        ARCHIVO_PID.write_text(str(os.getpid()), encoding="ascii")
    except OSError:
        pass
    print(f"[{marca}] Panel en {url}  (solo accesible desde este ordenador). Ctrl+C para cerrarlo.", flush=True)
    if not a.no_abrir:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nPanel cerrado.")
    finally:
        servidor.server_close()
        try:
            if ARCHIVO_PID.read_text(encoding="ascii").strip() == str(os.getpid()):
                ARCHIVO_PID.unlink()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
