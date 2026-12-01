"""Cola de trabajos del panel: lanza los pasos del pipeline de cada vídeo, con un máximo en paralelo.

- Cada vídeo recorre los PASOS en orden. Un paso ya hecho en estado.json NO se repite: al relanzar un vídeo
  (tras un error, un corte o reiniciar el PC) sigue desde el primer paso sin terminar. Además, los comandos del
  pipeline ya reutilizan lo pagado (huella sha256, comprobar_reutilizable), así que no se paga dos veces.
- Pasos de pago (voz de ai33…): solo se ejecutan si el vídeo se lanzó con «aprobar pasos de pago». Si no,
  el vídeo se para antes con estado «esperando_aprobacion».
- Si un vídeo falla, queda en «error» con el motivo en estado.json y la cola sigue con los demás.
- El estado de la cola de cada vídeo se guarda en estado.json, clave «panel». Solo se escribe cuando no hay un
  comando del pipeline corriendo para ese vídeo (antes y después de cada paso), así no se pisan escrituras.
- Al arrancar el panel, un vídeo que había quedado «en_curso» pasa a «interrumpido» (se puede relanzar).
- Si un paso se corta por cuota (Claude, ChatGPT, ai33) o conexión, el vídeo queda «pausado_cuota» con la hora
  de reanudar y el panel lo relanza solo a esa hora (sigue desde el punto de control, sin rehacer nada).
- «programado»: vídeo creado con «Esperar»; se lanza solo a la hora elegida (o cuando Sergi pulse Lanzar).
"""
import json
import os
import subprocess
import sys
import threading
from collections import deque
from datetime import datetime
from pathlib import Path

import pipeline.config  # noqa: F401  (carga .env para PANEL_MAX_PARALELO)
import pipeline.video as video
from pipeline import cuota
from pipeline.proceso import ReglaRota, anotar_fallo, preparar_fase

# (clave, pasos de estado.json que deja hechos, ¿de pago?)  — montaje aún no existe en el pipeline.
PASOS = (
    ("guion", ("guion",), False),
    ("verificacion", ("verificacion",), False),
    ("voz", ("audio",), True),
    ("publicacion", ("ficha", "miniatura", "subtitulos"), False),
)
PASOS_PENDIENTES_SIN_HERRAMIENTA = ("montaje",)

EN_COLA, EN_CURSO, ESPERANDO, ERROR, INTERRUMPIDO, COMPLETADO = (
    "en_cola", "en_curso", "esperando_aprobacion", "error", "interrumpido", "completado")
ESPERANDO_IMAGENES = "esperando_imagenes"
PAUSADO_CUOTA, PROGRAMADO = "pausado_cuota", "programado"
RELANZABLES = {None, ERROR, INTERRUMPIDO, ESPERANDO, COMPLETADO, ESPERANDO_IMAGENES, PAUSADO_CUOTA, PROGRAMADO}
MAX_PARALELO_TOPE = 8
TIEMPO_MAX_PASO_S = 3 * 3600


def _ahora() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


# --- Configuración del máximo en paralelo --------------------------------------------------------

def _archivo_config() -> Path:
    return Path(video.CARPETA_SALIDA) / ".panel.json"


def _acotar(n) -> int:
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = 1
    return max(1, min(MAX_PARALELO_TOPE, n))


def leer_max_paralelo() -> int:
    """Lo guardado desde el panel (salida/.panel.json) o, si no, PANEL_MAX_PARALELO de .env (por defecto 1)."""
    try:
        return _acotar(json.loads(_archivo_config().read_text(encoding="utf-8"))["max_paralelo"])
    except (OSError, ValueError, KeyError, TypeError):
        return _acotar(os.getenv("PANEL_MAX_PARALELO", "1"))


def guardar_max_paralelo(n) -> int:
    n = _acotar(n)
    archivo = _archivo_config()
    archivo.parent.mkdir(parents=True, exist_ok=True)
    try:
        datos = json.loads(archivo.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        datos = {}
    datos["max_paralelo"] = n  # se conservan las demás claves (agentes_max_paralelo…)
    archivo.write_text(json.dumps(datos) + "\n", encoding="utf-8")
    return n


# --- Estado de la cola dentro de estado.json ------------------------------------------------------

def info_panel(carpeta: Path) -> dict:
    return video.leer_estado(carpeta).get("panel") or {}


def _guardar_panel(carpeta: Path, **cambios) -> dict:
    est = video.leer_estado(carpeta)
    panel = {**(est.get("panel") or {}), **cambios, "actualizado": _ahora()}
    est["panel"] = panel
    video._guardar_estado(carpeta, est)
    return panel


def paso_hecho(estado: dict, pasos_estado: tuple) -> bool:
    pasos = estado.get("pasos") or {}
    if "miniatura" in pasos_estado and estado.get("pendiente_importar"):
        return False  # faltan imágenes por importar a mano: al relanzar se repite (reutiliza lo hecho, gratis)
    return all((pasos.get(p) or {}).get("hecho") for p in pasos_estado)


def texto_pendiente_importar(pendientes: dict) -> str:
    partes = [f"{prov}: faltan {d.get('faltan')} → deja {d.get('archivo') or 'fondo_XX.png'} en {d.get('carpeta')}"
              for prov, d in (pendientes or {}).items()]
    return "Esperando imágenes (importar). " + " | ".join(partes) + ". Después pulsa Relanzar."


def pasos_pendientes(estado: dict) -> list[str]:
    """Pasos que faltan, en orden (los hechos y validados se saltan)."""
    return [clave for clave, hechos, _ in PASOS if not paso_hecho(estado, hechos)]


# --- Ejecución real de un paso (comandos del pipeline) -------------------------------------------

def comando_paso(paso: str, carpeta: Path, estado: dict, aprobado: bool) -> list[str]:
    py = [sys.executable, "-m"]
    c = str(carpeta)
    if paso == "guion":
        cmd = py + ["pipeline.guion", "--canal", estado["canal"], "--titulo", estado["titulo"], "--carpeta", c]
        if estado.get("minutos_objetivo"):
            cmd += ["--minutos", f"{estado['minutos_objetivo']:g}"]
        return cmd
    if paso == "verificacion":
        return py + ["pipeline.verificacion", "--carpeta", c]
    if paso == "voz":
        return py + ["pipeline.voz", "--carpeta", c] + (["--confirmar"] if aprobado else ["--estimar"])
    if paso == "publicacion":
        return py + ["pipeline.publicacion", "--carpeta", c] + (["--confirmar"] if aprobado else [])
    raise ValueError(f"Paso desconocido: {paso}")


def ejecutar_paso_real(paso: str, carpeta: Path, estado: dict, aprobado: bool) -> tuple[bool, str]:
    """Lanza el comando del paso. Devuelve (ok, motivo). La salida completa queda en <carpeta>/panel.log."""
    cmd = comando_paso(paso, carpeta, estado, aprobado)
    entorno = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    try:
        r = subprocess.run(cmd, cwd=video.RAIZ, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=TIEMPO_MAX_PASO_S, env=entorno,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # Windows: sin ventanas
    except subprocess.TimeoutExpired:
        return False, f"{paso}: tardó más de {TIEMPO_MAX_PASO_S // 3600} h y se cortó"
    try:
        with open(Path(carpeta) / "panel.log", "a", encoding="utf-8") as log:
            log.write(f"\n===== {_ahora()} {paso} (código {r.returncode})\n{r.stdout}\n{r.stderr}\n")
    except OSError:
        pass
    if r.returncode == 0:
        return True, ""
    pausa = cuota.leer_linea((r.stderr or "") + "\n" + (r.stdout or ""))
    if r.returncode == cuota.CODIGO_PAUSA or pausa:
        return False, f"{paso}: {(pausa or {}).get('motivo') or 'límite de uso'}"[:500], pausa or {"proveedor": "?"}
    lineas = [l.strip() for l in (r.stderr or r.stdout).splitlines() if l.strip()]
    errores = [l for l in lineas if l.startswith(("ERROR", "PARADO"))]
    motivo = " | ".join((errores or lineas)[-3:]) or f"terminó con código {r.returncode}"
    return False, f"{paso}: {motivo[:500]}"


def texto_pausa(paso: str, pausa: dict, reanudar_en: float) -> str:
    hora = datetime.fromtimestamp(reanudar_en).strftime("%d/%m %H:%M")
    sabida = "" if pausa.get("reanudar_en") else " (hora no conocida: se reintenta entonces)"
    return (f"Pausado por cuota ({pausa.get('proveedor', '?')}) en «{paso}». Se reanuda solo hacia las {hora}"
            f"{sabida}, desde donde se quedó. {pausa.get('motivo', '')}")[:600]


# --- La cola ---------------------------------------------------------------------------------------

def gastos_sin_revisar() -> list[dict]:
    """Gastos raros sin revisar (pipeline/gastos.py). Si hay alguno, la cola no empieza vídeos nuevos."""
    try:
        from pipeline import gastos
        return gastos.sin_revisar()
    except Exception as e:  # noqa: BLE001 - un fallo aquí no debe parar la producción
        print(f"[panel] no se pudieron revisar los gastos: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        return []


class ColaTrabajos:
    def __init__(self, ejecutar=ejecutar_paso_real, max_paralelo: int | None = None, bloqueo=gastos_sin_revisar):
        self.ejecutar = ejecutar
        self.bloqueo = bloqueo  # -> lista de motivos; si no está vacía, no se empiezan vídeos nuevos
        self.pausada: list = []
        self.max_paralelo = _acotar(max_paralelo) if max_paralelo else leer_max_paralelo()
        self._pendientes: deque[Path] = deque()
        self._corriendo: dict[Path, threading.Thread] = {}
        self._lock = threading.RLock()

    # -- arranque
    def recuperar(self) -> list[Path]:
        """Al arrancar: «en_curso» -> «interrumpido» (relanzable); «en_cola» vuelve a la cola."""
        recolocados = []
        for archivo in sorted(Path(video.CARPETA_SALIDA).glob("*/*/estado.json")):
            carpeta = archivo.parent.resolve()
            try:
                estado_cola = info_panel(carpeta).get("estado")
            except (OSError, ValueError):
                continue
            if estado_cola == EN_CURSO:
                _guardar_panel(carpeta, estado=INTERRUMPIDO,
                               motivo="El panel se cerró con el vídeo en marcha. Relánzalo: sigue donde iba.")
            elif estado_cola == EN_COLA:
                recolocados.append(carpeta)
        with self._lock:
            self._pendientes.extend(c for c in recolocados if c not in self._pendientes)
        self._despachar()
        return recolocados

    # -- acciones
    def ocupado(self, carpeta: Path) -> bool:
        carpeta = Path(carpeta).resolve()
        with self._lock:
            return carpeta in self._corriendo or carpeta in self._pendientes

    def lanzar(self, carpeta: Path, aprobar_pago: bool | None = None) -> None:
        """Pone un vídeo en la cola (también sirve para reintentar/relanzar). aprobar_pago=None mantiene lo que
        tuviera; True lo aprueba. Nunca rehace pasos ya hechos."""
        carpeta = Path(carpeta).resolve()
        with self._lock:
            if self.ocupado(carpeta):
                raise ValueError("Ese vídeo ya está en la cola o en marcha")
            actual = info_panel(carpeta)
            if actual.get("estado") not in RELANZABLES and actual.get("estado") != EN_COLA:
                raise ValueError(f"No se puede lanzar en estado «{actual.get('estado')}»")
            aprobado = bool(actual.get("aprobado_pago")) if aprobar_pago is None else bool(aprobar_pago)
            _guardar_panel(carpeta, estado=EN_COLA, paso=None, motivo=None, aprobado_pago=aprobado, reanudar_en=None)
            self._pendientes.append(carpeta)
        self._despachar()

    def cambiar_max_paralelo(self, n) -> int:
        with self._lock:
            self.max_paralelo = guardar_max_paralelo(n)
        self._despachar()
        return self.max_paralelo

    def resumen(self) -> dict:
        with self._lock:
            return {"max_paralelo": self.max_paralelo, "en_marcha": len(self._corriendo),
                    "en_espera": len(self._pendientes), "pausada": len(self.pausada)}

    def programar(self, carpeta: Path, cuando: float | None = None, motivo: str = "") -> None:
        """«Esperar»: el vídeo no se lanza ahora. Con hora, se lanza solo entonces; sin hora, al pulsar Lanzar."""
        carpeta = Path(carpeta).resolve()
        with self._lock:
            if self.ocupado(carpeta):
                raise ValueError("Ese vídeo ya está en la cola o en marcha")
            _guardar_panel(carpeta, estado=PROGRAMADO, paso=None, reanudar_en=cuando,
                           motivo=motivo or ("En espera: se lanzará solo el "
                                             + datetime.fromtimestamp(cuando).strftime("%d/%m a las %H:%M")
                                             if cuando else "En espera: pulsa Lanzar cuando quieras."))

    def revisar_programados(self, ahora: float | None = None) -> list[Path]:
        """Relanza los vídeos «pausado_cuota» o «programado» cuya hora ya ha llegado. Lo llama un reloj cada minuto."""
        ahora = ahora or datetime.now().timestamp()
        lanzados = []
        for archivo in sorted(Path(video.CARPETA_SALIDA).glob("*/*/estado.json")):
            carpeta = archivo.parent.resolve()
            try:
                p = info_panel(carpeta)
            except (OSError, ValueError):
                continue
            if p.get("estado") in (PAUSADO_CUOTA, PROGRAMADO) and p.get("reanudar_en") and p["reanudar_en"] <= ahora:
                try:
                    self.lanzar(carpeta)
                    lanzados.append(carpeta)
                except ValueError:
                    pass
        return lanzados

    def iniciar_reloj(self, intervalo_s: float = 60) -> threading.Thread:
        def bucle():
            while True:
                try:
                    self.revisar_programados()
                except Exception as e:  # noqa: BLE001
                    print(f"[panel] reloj: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
                threading.Event().wait(intervalo_s)
        h = threading.Thread(target=bucle, daemon=True, name="reloj-cola")
        h.start()
        return h

    def reanudar(self) -> None:
        """Tras revisar los gastos raros: vuelve a intentar empezar lo que espera."""
        self._despachar()

    def esperar(self, timeout: float = 10) -> bool:
        """Para pruebas: espera a que no quede nada en marcha ni (si no está en pausa) esperando."""
        fin = datetime.now().timestamp() + timeout
        while datetime.now().timestamp() < fin:
            with self._lock:
                hilos = list(self._corriendo.values())
                vacia = not hilos and (not self._pendientes or bool(self.pausada))
            if vacia:
                return True
            for h in hilos:
                h.join(0.05)
        return False

    # -- interno
    def _despachar(self) -> None:
        with self._lock:
            if not self._pendientes or len(self._corriendo) >= self.max_paralelo:
                return
        pausa = self.bloqueo() if self.bloqueo else []
        with self._lock:
            self.pausada = list(pausa)
            if self.pausada:
                return  # gastos raros sin revisar: lo que está en marcha sigue, lo nuevo espera
            while self._pendientes and len(self._corriendo) < self.max_paralelo:
                carpeta = self._pendientes.popleft()
                hilo = threading.Thread(target=self._trabajar, args=(carpeta,), daemon=True,
                                        name=f"video-{carpeta.name}")
                self._corriendo[carpeta] = hilo
                hilo.start()

    def _trabajar(self, carpeta: Path) -> None:
        try:
            self._recorrer(carpeta)
        except Exception as e:  # noqa: BLE001 - un fallo inesperado no debe tumbar la cola
            print(f"[panel] fallo inesperado con {carpeta}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
            try:
                _guardar_panel(carpeta, estado=ERROR, motivo=f"fallo inesperado del panel: {e}")
            except Exception:  # noqa: BLE001
                pass
            try:
                anotar_fallo(info_panel(carpeta).get("paso") or "otro", carpeta,
                             f"fallo inesperado del panel: {type(e).__name__}: {e}", origen="excepcion")
            except Exception:  # noqa: BLE001
                pass
        finally:
            with self._lock:
                self._corriendo.pop(carpeta, None)
            self._despachar()

    def _recorrer(self, carpeta: Path) -> None:
        aprobado = bool(info_panel(carpeta).get("aprobado_pago"))
        for clave, hechos, de_pago in PASOS:
            estado = video.leer_estado(carpeta)
            if paso_hecho(estado, hechos):
                continue  # hecho y validado: no se repite
            if de_pago and not aprobado:
                _guardar_panel(carpeta, estado=ESPERANDO, paso=clave,
                               motivo=f"«{clave}» cuesta dinero: aprueba los pasos de pago para seguir.")
                return
            try:
                preparar_fase(clave, carpeta, confirmado=bool(aprobado) if clave == "voz" else False)
            except ReglaRota as ex:
                anotar_fallo(clave, carpeta, str(ex), origen="regla", causa=str(ex))
                _guardar_panel(carpeta, estado=ERROR, paso=clave, motivo=str(ex)[:500])
                return
            _guardar_panel(carpeta, estado=EN_CURSO, paso=clave, motivo=None)
            r = self.ejecutar(clave, carpeta, estado, aprobado)
            ok, motivo = r[0], r[1]
            pausa = r[2] if len(r) > 2 else None
            if pausa is not None:  # cuota o conexión: no es un error; se reanuda solo
                reanudar = pausa.get("reanudar_en") or cuota.reintento_por_defecto()
                _guardar_panel(carpeta, estado=PAUSADO_CUOTA, paso=clave, reanudar_en=reanudar,
                               motivo=texto_pausa(clave, {**pausa, "motivo": pausa.get("motivo") or motivo}, reanudar))
                return
            pendientes = video.leer_estado(carpeta).get("pendiente_importar")
            if ok and pendientes and clave == "publicacion":
                _guardar_panel(carpeta, estado=ESPERANDO_IMAGENES, paso=clave,
                               motivo=texto_pendiente_importar(pendientes))
                return
            if ok and not paso_hecho(video.leer_estado(carpeta), hechos):
                ok, motivo = False, f"{clave}: el comando terminó pero el paso no quedó marcado como hecho"
            if not ok:
                try:
                    anotar_fallo(clave, carpeta, motivo or f"{clave}: falló", origen="automatico")
                except Exception:  # noqa: BLE001 - registrar no debe impedir marcar el error
                    pass
                _guardar_panel(carpeta, estado=ERROR, paso=clave, motivo=motivo or f"{clave}: falló")
                return
        _guardar_panel(carpeta, estado=COMPLETADO, paso=None,
                       motivo="Montaje pendiente: aún no está en el pipeline." if PASOS_PENDIENTES_SIN_HERRAMIENTA
                       else None)
