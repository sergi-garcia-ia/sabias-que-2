"""Cliente mínimo de OpenSpeaker (ai33), solo con la biblioteca estándar.

API: https://api.openspeaker.ai, cabecera xi-api-key (OPENSPEAKER_API_KEY en .env).
Texto a voz asíncrono: POST /v3/text-to-speech -> task_id; GET /v1/task/{task_id} hasta
status «done» (metadata.audio_url y, con transcripción, metadata.json_url / srt_url).
Gratis: GET /v1/credits, GET /v3/voices. La clave nunca se imprime.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from pipeline.config import clave

URL_BASE_POR_DEFECTO = "https://api.openspeaker.ai"
ESTADOS_FALLO = {"error", "failed", "fail", "cancelled", "canceled"}


class ErrorOpenSpeaker(RuntimeError):
    """La API de OpenSpeaker ha devuelto un error o no ha terminado a tiempo."""


class ClienteOpenSpeaker:
    def __init__(self, api_key: str | None = None, url_base: str | None = None, timeout: float = 60):
        self._clave = api_key or clave("OPENSPEAKER_API_KEY")
        self.url_base = (url_base or os.getenv("OPENSPEAKER_BASE_URL") or URL_BASE_POR_DEFECTO).rstrip("/")
        self.timeout = timeout

    def _peticion(self, metodo: str, ruta: str, datos: dict | None = None, consulta: dict | None = None) -> dict:
        url = self.url_base + ruta + (("?" + urllib.parse.urlencode(consulta)) if consulta else "")
        cuerpo = json.dumps(datos).encode("utf-8") if datos is not None else None
        req = urllib.request.Request(url, data=cuerpo, method=metodo, headers={
            "xi-api-key": self._clave, "Content-Type": "application/json", "Accept": "application/json",
            "User-Agent": "sabias-que-pipeline/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                respuesta = json.loads(r.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            try:
                respuesta = json.loads(e.read().decode("utf-8") or "{}")
            except json.JSONDecodeError:
                respuesta = {}
            msg = (respuesta.get("error") or {}).get("message") or respuesta.get("message") or str(e)
            raise ErrorOpenSpeaker(f"OpenSpeaker {metodo} {ruta}: HTTP {e.code}: {msg}") from e
        except urllib.error.URLError as e:
            raise ErrorOpenSpeaker(f"No se puede conectar con OpenSpeaker ({e.reason})") from e
        if respuesta.get("success") is False:
            err = respuesta.get("error") or {}
            raise ErrorOpenSpeaker(f"OpenSpeaker: {err.get('message') or respuesta.get('message') or respuesta}")
        return respuesta

    # --- gratis
    def creditos(self) -> int | None:
        return self._peticion("GET", "/v1/credits").get("credits")

    def voces(self, **filtros) -> list[dict]:
        filtros.setdefault("provider", "elevenlabs")
        return self._peticion("GET", "/v3/voices", consulta=filtros).get("data", [])

    # --- gasta créditos
    def crear_tts(self, texto: str, voice_id: str, velocidad: float = 1.0, modelo: str | None = None,
                  transcripcion: bool = True) -> str:
        datos = {"text": texto, "voice_id": voice_id, "speed": velocidad, "with_transcript": transcripcion}
        if modelo:
            datos["model_id"] = modelo
        r = self._peticion("POST", "/v3/text-to-speech", datos)
        if not r.get("task_id"):
            raise ErrorOpenSpeaker(f"OpenSpeaker no ha devuelto task_id: {r}")
        return r["task_id"]

    def tarea(self, task_id: str) -> dict:
        r = self._peticion("GET", f"/v1/task/{task_id}")
        return r.get("data", r) if isinstance(r.get("data"), dict) else r

    def esperar(self, task_id: str, limite_s: float = 900, intervalo_s: float = 3) -> dict:
        fin = time.monotonic() + limite_s
        while True:
            t = self.tarea(task_id)
            estado = str(t.get("status", "")).lower()
            if estado == "done":
                return t
            if estado in ESTADOS_FALLO:
                raise ErrorOpenSpeaker(f"La tarea {task_id} ha fallado en OpenSpeaker: "
                                       f"{t.get('error') or t.get('message') or estado}")
            if time.monotonic() > fin:
                raise ErrorOpenSpeaker(f"La tarea {task_id} no ha terminado en {limite_s:.0f} s (estado {estado})")
            time.sleep(intervalo_s)

    def descargar(self, url: str, destino: Path) -> Path:
        req = urllib.request.Request(url, headers={"User-Agent": "sabias-que-pipeline/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout * 3) as r, open(destino, "wb") as f:
                f.write(r.read())
        except urllib.error.URLError as e:
            raise ErrorOpenSpeaker(f"No se ha podido descargar el audio ({e})") from e
        return destino

    def descargar_json(self, url: str):
        req = urllib.request.Request(url, headers={"User-Agent": "sabias-que-pipeline/1.0"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(r.read().decode("utf-8"))
