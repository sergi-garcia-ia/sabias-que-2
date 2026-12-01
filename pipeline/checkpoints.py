"""Puntos de control DENTRO de un paso: si se corta (conexión, cuota, apagón), al relanzar se sigue
donde se quedó y no se vuelve a pagar/gastar lo ya hecho.

Cada paso tiene su archivo <vídeo>/.checkpoints/<paso>.json con una entrada por unidad terminada
(una afirmación, un trozo de voz, una variante de miniatura, una parte de la ficha, un plano del motor
stickman…). Escritura atómica: un corte a mitad nunca deja el archivo roto.

    cp = Checkpoint(carpeta, "voz")
    if cp.hecho(clave):  datos = cp.resultado(clave)
    else:                datos = hacer(); cp.guardar(clave, datos)
    ...
    cp.limpiar()        # cuando el paso entero ha salido bien (opcional)

o, para una lista de unidades:

    resultados = procesar(carpeta, "planos", [("p01", fn1), ("p02", fn2), …])

`huella(...)` sirve de clave: si cambia la entrada (texto, voz, prompt…), cambia la clave y se rehace.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable


def huella(*partes: Any) -> str:
    return hashlib.sha256(json.dumps(partes, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


class Checkpoint:
    def __init__(self, carpeta: str | Path, paso: str):
        self.dir = Path(carpeta) / ".checkpoints"
        self.ruta = self.dir / f"{paso}.json"
        self.paso = paso

    def _leer(self) -> dict:
        try:
            datos = json.loads(self.ruta.read_text(encoding="utf-8"))
            return datos if isinstance(datos, dict) else {}
        except (OSError, ValueError):
            return {}

    def _escribir(self, datos: dict) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.ruta.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        tmp.replace(self.ruta)

    def hecho(self, clave: str) -> bool:
        return clave in self._leer()

    def resultado(self, clave: str, defecto=None):
        return (self._leer().get(clave) or {}).get("resultado", defecto)

    def guardar(self, clave: str, resultado: Any = None) -> None:
        datos = self._leer()
        datos[clave] = {"resultado": resultado, "fecha": datetime.now().astimezone().isoformat(timespec="seconds")}
        self._escribir(datos)

    def claves(self) -> list[str]:
        return list(self._leer())

    def pendientes(self, claves: Iterable[str]) -> list[str]:
        hechas = self._leer()
        return [c for c in claves if c not in hechas]

    def quitar(self, clave: str) -> None:
        datos = self._leer()
        if datos.pop(clave, None) is not None:
            self._escribir(datos)

    def limpiar(self) -> None:
        self.ruta.unlink(missing_ok=True)


def procesar(carpeta: str | Path, paso: str, unidades: Iterable[tuple[str, Callable[[], Any]]]) -> dict:
    """Ejecuta cada unidad que no esté hecha y guarda su resultado nada más terminarla. Si una falla
    (o salta PausaCuota), la excepción sube y lo hecho queda guardado para la próxima vez."""
    cp = Checkpoint(carpeta, paso)
    out = {}
    for clave, fn in unidades:
        if cp.hecho(clave):
            out[clave] = cp.resultado(clave)
            continue
        out[clave] = fn()
        cp.guardar(clave, out[clave])
    return out


def resumen(carpeta: str | Path) -> dict:
    """{paso: unidades guardadas} de un vídeo (para el panel)."""
    d = Path(carpeta) / ".checkpoints"
    out = {}
    for f in sorted(d.glob("*.json")) if d.exists() else []:
        try:
            out[f.stem] = len(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return out
