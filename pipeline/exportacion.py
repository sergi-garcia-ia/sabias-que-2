"""Paso «video» (04_video/): encode final compartido.

Quema en los píxeles la marca de agua (y, si se pide, los subtítulos) en UNA
sola pasada de ffmpeg, escribe el nombre del canal en los metadatos del archivo
y deja el resultado en 04_video/. No es una pista de superposición que se pueda
quitar recortando el contenedor.

Uso:
  python -m pipeline.exportacion --entrada video.mp4 --salida demo.mp4 --canal prueba
  python -m pipeline.exportacion --carpeta salida/<canal>/<video>   # escribe 04_video/
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from pipeline import marca_agua
from pipeline.canales import cargar_canal
from pipeline.video import marcar_paso, leer_estado, ruta_legible

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"


def info_video(ruta: Path) -> dict:
    """Ancho, alto, duración y si hay audio, vía ffprobe (JSON)."""
    r = subprocess.run(
        [FFPROBE, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(ruta)],
        capture_output=True, text=True,
    )
    if r.returncode:
        raise RuntimeError(f"ffprobe no pudo leer {ruta}: {(r.stderr or r.stdout)[-300:]}")
    datos = json.loads(r.stdout or "{}")
    video = next((s for s in datos.get("streams") or [] if s.get("codec_type") == "video"), None)
    audio = next((s for s in datos.get("streams") or [] if s.get("codec_type") == "audio"), None)
    if not video:
        raise RuntimeError(f"{ruta} no tiene pista de vídeo")
    dur = video.get("duration") or (datos.get("format") or {}).get("duration")
    return {
        "ancho": int(video["width"]),
        "alto": int(video["height"]),
        "duracion_s": float(dur or 0),
        "tiene_audio": audio is not None,
        "fps": _fps(video.get("r_frame_rate") or video.get("avg_frame_rate") or "30/1"),
    }


def _fps(frac: str) -> float:
    if "/" in frac:
        a, b = frac.split("/", 1)
        return float(a) / float(b) if float(b) else 30.0
    return float(frac or 30)


def comando_exportar(
    entrada: Path,
    salida: Path,
    canal: dict,
    *,
    titulo: str | None = None,
    srt: Path | None = None,
    semilla: str | int | None = None,
    duracion_s: float | None = None,
    ancho: int | None = None,
    alto: int | None = None,
    tiene_audio: bool | None = None,
    crf: int = 18,
    preset: str = "medium",
) -> tuple[list[str], dict]:
    """Construye el argv de ffmpeg y el informe (programa, filtro, metadatos, avisos).

    Si hay `srt`, subtítulos y marca van en el mismo -vf (una pasada). Si el
    vídeo de entrada ya tiene los subtítulos quemados, no pases `srt`.
    """
    entrada, salida = Path(entrada), Path(salida)
    if ancho is None or alto is None or duracion_s is None or tiene_audio is None:
        info = info_video(entrada)
        ancho = ancho or info["ancho"]
        alto = alto or info["alto"]
        duracion_s = duracion_s if duracion_s is not None else info["duracion_s"]
        tiene_audio = info["tiene_audio"] if tiene_audio is None else tiene_audio
    cfg = marca_agua.resolver(canal)
    semilla = semilla if semilla is not None else f"{canal.get('id', '')}|{titulo or ''}|{entrada.name}"
    programa = marca_agua.programar(duracion_s, semilla, cfg, ancho=ancho, alto=alto) if cfg["activa"] else []
    vf = marca_agua.filtro_video(cfg, programa, alto, srt=Path(srt) if srt else None)
    meta = marca_agua.argumentos_metadatos(canal, titulo=titulo)
    cmd = [FFMPEG, "-hide_banner", "-y", "-i", str(entrada)]
    if vf:
        cmd += ["-vf", vf, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", str(crf),
                "-preset", preset]
    else:
        cmd += ["-c:v", "copy"]
    if tiene_audio:
        cmd += ["-c:a", "copy", "-map", "0:v:0", "-map", "0:a:0"]
    else:
        cmd += ["-an", "-map", "0:v:0"]
    cmd += meta
    cmd += ["-movflags", "+faststart", str(salida)]
    informe = {
        "entrada": str(entrada),
        "salida": str(salida),
        "canal": canal.get("id"),
        "nombre_canal": cfg["nombre"],
        "texto_marca": cfg["texto"] if cfg["activa"] else None,
        "activa": cfg["activa"],
        "nombre_confirmado": bool(cfg.get("nombre_confirmado", True)),
        "avisos": list(cfg["avisos"]),
        "semilla": str(semilla),
        "duracion_s": duracion_s,
        "ancho": ancho,
        "alto": alto,
        "subtitulos_quemados_en_esta_pasada": bool(srt),
        "srt": str(srt) if srt else None,
        "programa": programa,
        "filtro": vf,
        "metadatos": meta,
        "url_youtube": cfg["url_youtube"],
    }
    return cmd, informe


def exportar(
    entrada: Path,
    salida: Path,
    canal: dict,
    *,
    titulo: str | None = None,
    srt: Path | None = None,
    semilla: str | int | None = None,
    crf: int = 18,
    preset: str = "medium",
) -> dict:
    """Ejecuta el encode final. Devuelve el informe (con returncode y ruta)."""
    entrada, salida = Path(entrada), Path(salida)
    salida.parent.mkdir(parents=True, exist_ok=True)
    cmd, informe = comando_exportar(
        entrada, salida, canal, titulo=titulo, srt=srt, semilla=semilla, crf=crf, preset=preset,
    )
    r = subprocess.run(cmd, capture_output=True, text=True)
    informe["comando"] = _comando_opaco(cmd)
    informe["returncode"] = r.returncode
    if r.returncode:
        err = (r.stderr or r.stdout or "")[-800:]
        raise RuntimeError(f"ffmpeg falló al exportar {salida}: {err}")
    if not salida.is_file() or salida.stat().st_size < 1000:
        raise RuntimeError(f"No se escribió un vídeo válido en {salida}")
    informe["bytes"] = salida.stat().st_size
    return informe


def _comando_opaco(cmd: list[str]) -> list[str]:
    """Copia del comando para el informe; el filtro completo ya va en «filtro»."""
    return list(cmd)


def _videos_montaje(carpeta: Path) -> list[Path]:
    montaje = Path(carpeta) / "03_montaje"
    if not montaje.is_dir():
        return []
    candidatos = []
    for p in montaje.glob("*.mp4"):
        n = p.name.lower()
        if ".mudo." in n or n.startswith("tramo_") or n.endswith(".tramo.mp4"):
            continue
        candidatos.append(p)
    # Prefiere el más grande (el montaje final suele serlo; los trozos auxiliares pesan menos).
    candidatos.sort(key=lambda p: p.stat().st_size, reverse=True)
    return candidatos


def exportar_video(carpeta: Path, *, forzar: bool = False, srt: Path | None = None,
                   preset: str = "medium") -> dict:
    """Paso «video»: toma el mp4 de 03_montaje/ y escribe 04_video/video_final.mp4."""
    carpeta = Path(carpeta)
    estado = leer_estado(carpeta)
    canal = estado.get("config_canal") or cargar_canal(estado["canal"])
    canal.setdefault("id", estado.get("canal"))
    entradas = _videos_montaje(carpeta)
    if not entradas:
        raise FileNotFoundError(f"No hay un mp4 de montaje en {carpeta / '03_montaje'}")
    entrada = entradas[0]
    dest = carpeta / "04_video" / "video_final.mp4"
    titulo = estado.get("titulo")
    semilla = f"{estado.get('canal')}|{titulo}|{carpeta.name}"
    # Subtítulos solo si el canal los quiere quemados Y se pide explícitamente un .srt
    # (si el estilo ya los quemó en el montaje, no hay que volver a quemarlos).
    informe = exportar(entrada, dest, canal, titulo=titulo, srt=srt, semilla=semilla, preset=preset)
    (carpeta / "04_video" / "exportacion.json").write_text(
        json.dumps({k: v for k, v in informe.items() if k != "comando"}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    marcar_paso(carpeta, "video", archivo=dest.name, avisos=informe.get("avisos") or [])
    informe["carpeta"] = str(carpeta)
    return informe


def leer_metadatos(ruta: Path) -> dict:
    """Etiquetas de formato que escribe ffmpeg (title, artist, copyright, comment)."""
    r = subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries", "format_tags", "-of", "json", str(ruta)],
        capture_output=True, text=True,
    )
    if r.returncode:
        raise RuntimeError(f"ffprobe no pudo leer metadatos de {ruta}: {(r.stderr or '')[-300:]}")
    return (json.loads(r.stdout or "{}").get("format") or {}).get("tags") or {}


def extraer_fotograma(video: Path, tiempo_s: float, salida: Path) -> Path:
    salida = Path(salida)
    salida.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(
        [FFMPEG, "-hide_banner", "-y", "-ss", f"{tiempo_s:.3f}", "-i", str(video),
         "-frames:v", "1", "-q:v", "2", str(salida)],
        capture_output=True, text=True,
    )
    if r.returncode or not salida.is_file():
        raise RuntimeError(f"No se pudo extraer el fotograma t={tiempo_s}s: {(r.stderr or '')[-300:]}")
    return salida


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(
        description="Encode final: marca de agua quemada (posición alterna) y metadatos del canal."
    )
    p.add_argument("--carpeta", help="Carpeta del vídeo (escribe 04_video/video_final.mp4)")
    p.add_argument("--entrada", help="Vídeo de origen (si no usas --carpeta)")
    p.add_argument("--salida", help="Vídeo de destino (obligatorio con --entrada)")
    p.add_argument("--canal", help="Id del canal (canales/<id>.yaml). Con --carpeta se lee de estado.json")
    p.add_argument("--titulo", help="Título del vídeo (metadato title); si no, el del estado o el nombre del canal")
    p.add_argument("--srt", help="Subtítulos .srt para quemarlos en la misma pasada (solo si aún no están en la imagen)")
    p.add_argument("--semilla", help="Semilla del ciclo de posiciones (si no, canal|título|archivo)")
    p.add_argument("--preset", default="medium", help="preset de x264 (medium por defecto; veryfast para pruebas)")
    p.add_argument("--forzar", action="store_true")
    a = p.parse_args(argv)
    try:
        if a.carpeta:
            inf = exportar_video(a.carpeta, forzar=a.forzar, srt=Path(a.srt) if a.srt else None, preset=a.preset)
            print(f"Vídeo final: {ruta_legible(Path(inf['salida']))} · marca «{inf['texto_marca']}» · "
                  f"{len(inf['programa'])} posiciones")
        else:
            if not a.entrada or not a.salida or not a.canal:
                p.error("con --entrada hace falta también --salida y --canal")
            canal = cargar_canal(a.canal)
            inf = exportar(
                a.entrada, a.salida, canal, titulo=a.titulo, srt=Path(a.srt) if a.srt else None,
                semilla=a.semilla, preset=a.preset,
            )
            print(f"Vídeo final: {ruta_legible(Path(inf['salida']))} · marca «{inf['texto_marca']}» · "
                  f"{len(inf['programa'])} posiciones")
        for av in inf.get("avisos") or []:
            print(f"  AVISO: {av}")
    except (ValueError, RuntimeError, FileNotFoundError, marca_agua.MarcaAguaInvalida) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
