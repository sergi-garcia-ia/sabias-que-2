"""Audio del vídeo: tramo de la locución + música sintetizada por tema, con ducking y normalización a −13 LUFS.

Solo ffmpeg (loudnorm, sidechaincompress) y numpy. Nada de música descargada.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from . import musica


def _ff(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *args], capture_output=True, text=True)


def lufs(ruta: Path) -> float:
    r = _ff("-i", str(ruta), "-af", "ebur128=framelog=quiet", "-f", "null", "-")
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    return float(m[-1]) if m else float("nan")


def cortar_voz(audio: Path, inicio: float, fin: float, salida: Path, fundido: float = 0.15) -> Path:
    d = fin - inicio
    r = _ff("-y", "-ss", f"{inicio:.3f}", "-t", f"{d:.3f}", "-i", str(audio), "-af",
            f"afade=t=out:st={max(0.0, d - fundido):.3f}:d={fundido:.3f}", "-ar", "48000", "-ac", "2", str(salida))
    if r.returncode:
        raise RuntimeError(f"No se pudo cortar la voz: {r.stderr[-300:]}")
    return salida


def mezclar(voz: Path, pista: Path, salida: Path, cfg: dict, dur_total: float) -> dict:
    """Ajusta la música a `musica_bajo_voz_db` por debajo de la voz, ducking con la voz como sidechain,
    y normaliza la mezcla a `lufs_final` (dos pasadas de loudnorm)."""
    lv, lm = lufs(voz), lufs(pista)
    gan = (lv + float(cfg.get("musica_bajo_voz_db", -21))) - lm
    dk = cfg.get("ducking") or {}
    grafo = (f"[1:a]volume={gan:.2f}dB[m];[0:a]apad=whole_dur={dur_total:.3f},asplit=2[v][sc];"
             f"[m][sc]sidechaincompress=threshold={dk.get('umbral', 0.03)}:ratio={dk.get('ratio', 6)}:"
             f"attack={dk.get('ataque_ms', 30)}:release={dk.get('liberacion_ms', 450)}[md];"
             f"[v][md]amix=inputs=2:normalize=0:duration=first[mix]")
    previo = salida.with_suffix(".premezcla.wav")
    r = _ff("-y", "-i", str(voz), "-i", str(pista), "-filter_complex", grafo, "-map", "[mix]", "-t", f"{dur_total:.3f}",
            "-ar", "48000", str(previo))
    if r.returncode:
        raise RuntimeError(f"Fallo al mezclar: {r.stderr[-400:]}")
    objetivo, pico = float(cfg.get("lufs_final", -13)), float(cfg.get("pico_max_db", -1))
    r = _ff("-i", str(previo), "-af", f"loudnorm=I={objetivo}:TP={pico}:LRA=11:print_format=json", "-f", "null", "-")
    bloque = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr)
    if not bloque:
        raise RuntimeError(f"loudnorm no devolvió medidas: {r.stderr[-400:]}")
    med = json.loads(bloque[-1])
    filtro = (f"loudnorm=I={objetivo}:TP={pico}:LRA=11:measured_I={med['input_i']}:measured_TP={med['input_tp']}:"
              f"measured_LRA={med['input_lra']}:measured_thresh={med['input_thresh']}:offset={med['target_offset']}:linear=true")
    r = _ff("-y", "-i", str(previo), "-af", filtro, "-ar", "48000", "-c:a", "pcm_s16le", str(salida))
    if r.returncode:
        raise RuntimeError(f"Fallo al normalizar: {r.stderr[-400:]}")
    previo.unlink(missing_ok=True)
    return {"lufs_voz": round(lv, 1), "lufs_musica": round(lm, 1), "ganancia_musica_db": round(gan, 1),
            "lufs_final": round(lufs(salida), 1)}


def pista_musical(dur: float, texto_guion: str, cfg_musica: dict, semilla: str, salida: Path,
                  mood: str | None = None) -> dict:
    moods = cfg_musica["moods"]
    elegido, cuentas = (mood, {}) if mood else musica.elegir_mood(texto_guion, moods, cfg_musica.get("mood_por_defecto", "misterio"))
    x = musica.sintetizar(dur, moods[elegido], semilla)
    musica.guardar_wav(salida, x)
    return {"mood": elegido, "coincidencias": cuentas, "semilla": semilla}


def unir(video: Path, audio: Path, salida: Path) -> Path:
    r = _ff("-y", "-i", str(video), "-i", str(audio), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
            "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(salida))
    if r.returncode:
        raise RuntimeError(f"Fallo al unir audio y vídeo: {r.stderr[-300:]}")
    return salida


def anadir_golpes(mezcla: Path, eventos: list[tuple[float, str]], salida: Path, carpeta_sello: Path,
                  retraso_s: float = 0.1, ganancia_db: float = -4.0) -> dict:
    """Mezcla el golpe del sello (biblioteca/sello/golpe_<variante>.wav) en cada sello. El golpe cae en el
    fotograma 3 del estampado (0,1 s a 30 fps). Sin eventos, copia la mezcla tal cual."""
    if not eventos:
        if Path(salida) != Path(mezcla):
            shutil.copyfile(mezcla, salida)
        return {"golpes": 0}
    entradas, ramas = ["-i", str(mezcla)], []
    for i, (t, v) in enumerate(eventos, start=1):
        entradas += ["-i", str(Path(carpeta_sello) / f"golpe_{v}.wav")]
        ms = int(round((t + retraso_s) * 1000))
        ramas.append(f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={ganancia_db}dB,"
                     f"adelay={ms}|{ms}[g{i}]")
    grafo = ";".join(ramas) + ";[0:a]" + "".join(f"[g{i}]" for i in range(1, len(eventos) + 1)) + \
        f"amix=inputs={len(eventos) + 1}:normalize=0:duration=first[mix]"
    tmp = Path(salida).with_suffix(".golpes.wav")
    r = _ff("-y", *entradas, "-filter_complex", grafo, "-map", "[mix]", "-c:a", "pcm_s16le", str(tmp))
    if r.returncode != 0:
        raise RuntimeError("ffmpeg no ha podido mezclar el golpe del sello: " + r.stderr[-400:])
    tmp.replace(salida)
    return {"golpes": len(eventos), "momentos_s": [round(t + retraso_s, 2) for t, _ in eventos]}
