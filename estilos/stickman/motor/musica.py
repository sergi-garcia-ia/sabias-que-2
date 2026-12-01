"""Música de fondo SINTETIZADA en local con numpy (regla de Sergi: nunca de bancos de música).

La música se elige según el tema del vídeo: `elegir_mood(texto_guion, moods)` busca las palabras de cada mood
(estilo.yaml → musica.moods) en el guion y devuelve el que más coincide. `sintetizar()` genera la pista
determinista (misma semilla = mismo resultado) con bordón, cuerdas, laúd, tambor de marco, campana, etc.
"""
from __future__ import annotations

import hashlib
import unicodedata
import wave
from pathlib import Path

import numpy as np

SR = 48000
MODOS = {
    "mayor": [0, 2, 4, 5, 7, 9, 11],
    "eolio": [0, 2, 3, 5, 7, 8, 10],
    "dorio": [0, 2, 3, 5, 7, 9, 10],
    "frigio": [0, 1, 3, 5, 7, 8, 10],
    "frigio_dominante": [0, 1, 4, 5, 7, 8, 10],
}
NOTAS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
ROMANOS = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7}


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def elegir_mood(texto: str, moods: dict, por_defecto: str = "misterio") -> tuple[str, dict]:
    """(mood, recuento de coincidencias por mood). Empate → el primero en estilo.yaml."""
    t = _norm(texto)
    cuentas = {m: sum(t.count(_norm(p)) for p in (cfg.get("palabras") or [])) for m, cfg in moods.items()}
    mejor = max(cuentas, key=lambda m: cuentas[m]) if cuentas else por_defecto
    if not cuentas or cuentas[mejor] == 0:
        mejor = por_defecto if por_defecto in moods else next(iter(moods))
    return mejor, cuentas


def midi(nombre: str) -> int:
    return 12 * (int(nombre[-1]) + 1) + NOTAS[nombre[0].upper()] + (1 if "#" in nombre else -1 if nombre[1:2] == "b" else 0)


def hz(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def acorde(numeral: str, tonica: int, modo: list[int]) -> list[int]:
    """Tríada sobre el grado (las terceras salen del modo)."""
    g = ROMANOS[numeral.lower()] - 1
    notas = []
    for k in (0, 2, 4):
        idx = g + k
        notas.append(tonica + modo[idx % 7] + 12 * (idx // 7))
    return notas


# ---------------------------------------------------------------- instrumentos (vectorizados)

def _env(n: int, ataque: float, caida: float) -> np.ndarray:
    t = np.arange(n) / SR
    a = np.clip(t / max(ataque, 1e-3), 0, 1)
    r = np.clip((n / SR - t) / max(caida, 1e-3), 0, 1)
    return a * r


def _lowpass(x: np.ndarray, corte: float) -> np.ndarray:
    """Paso bajo por FFT (suave, sin bucles)."""
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    X *= 1 / np.sqrt(1 + (f / corte) ** 4)
    return np.fft.irfft(X, len(x))


def _saw(f: float, n: int, fase: float = 0.0) -> np.ndarray:
    t = np.arange(n) / SR
    return 2 * ((f * t + fase) % 1.0) - 1


def cuerdas(notas: list[int], dur: float, rng) -> np.ndarray:
    n = int(dur * SR)
    x = np.zeros(n)
    for m in notas:
        for cents in (-7, 0, 6):
            x += _saw(hz(m + cents / 100), n, rng.random())
    x = _lowpass(x, 900) * _env(n, dur * 0.35, dur * 0.35)
    t = np.arange(n) / SR
    return x * (1 + 0.08 * np.sin(2 * np.pi * 0.2 * t)) / (3 * len(notas))


def bordon(m: int, dur: float) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = sum(a * np.sin(2 * np.pi * hz(m + iv) * t) for iv, a in ((0, 1.0), (7, 0.5), (12, 0.35), (19, 0.12)))
    return x * (0.85 + 0.15 * np.sin(2 * np.pi * 0.07 * t)) * _env(n, 4.0, 4.0) / 2.0


def pulsada(m: int, dur: float, brillo: float = 1.0) -> np.ndarray:
    """Cuerda pulsada (laúd): armónicos con caída exponencial, los agudos caen antes."""
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = hz(m)
    x = np.zeros(n)
    for k in range(1, 9):
        if f * k > 9000:
            break
        x += (brillo ** k / k) * np.sin(2 * np.pi * f * k * t + k) * np.exp(-t * (2.2 + 1.6 * k))
    return x * np.clip(t / 0.004, 0, 1) * 0.6


def tambor(dur: float = 0.6, f0: float = 95, f1: float = 48, rng=None, fuerza: float = 1.0) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    fase = 2 * np.pi * np.cumsum(f1 + (f0 - f1) * np.exp(-t * 18)) / SR
    x = np.sin(fase) * np.exp(-t * 7)
    ruido = (rng.standard_normal(n) if rng is not None else np.random.default_rng(0).standard_normal(n))
    x += 0.25 * _lowpass(ruido, 1800) * np.exp(-t * 40)
    return x * fuerza * 0.8


def campana(m: int, dur: float = 5.0) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = hz(m)
    x = sum(a * np.sin(2 * np.pi * f * r * t) * np.exp(-t * d) for r, a, d in
            ((1, 1, 0.9), (2.76, 0.5, 1.6), (5.4, 0.25, 2.8), (8.9, 0.1, 4)))
    return x * np.clip(t / 0.003, 0, 1) * 0.35


def metales(notas: list[int], dur: float, rng) -> np.ndarray:
    n = int(dur * SR)
    x = sum(_saw(hz(m), n, rng.random()) for m in notas)
    return _lowpass(x, 1400) * _env(n, 0.6, 1.2) / (2.5 * len(notas))


def _mezclar(dst: np.ndarray, src: np.ndarray, inicio: float, gan: float = 1.0) -> None:
    i = int(inicio * SR)
    if i >= len(dst):
        return
    j = min(len(dst), i + len(src))
    dst[i:j] += gan * src[: j - i]


def _reverb(x: np.ndarray, dur_ir: float = 2.8, mezcla: float = 0.28, seed: int = 7) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(dur_ir * SR)
    t = np.arange(n) / SR
    ir = rng.standard_normal(n) * np.exp(-t * 3.2)
    ir = _lowpass(ir, 3500)
    ir /= np.sqrt((ir ** 2).sum())
    m = 1 << int(np.ceil(np.log2(len(x) + n)))
    y = np.fft.irfft(np.fft.rfft(x, m) * np.fft.rfft(ir, m), m)[: len(x)]
    return (1 - mezcla) * x + mezcla * y * 3


def sintetizar(dur: float, mood: dict, semilla: str = "", fundido_final: float = 3.0) -> np.ndarray:
    """Pista estéreo (n, 2) float32 en [-1, 1] de `dur` segundos."""
    rng = np.random.default_rng(int(hashlib.sha256(semilla.encode()).hexdigest()[:8], 16))
    tempo = float(mood.get("tempo", 64))
    beat = 60.0 / tempo
    compas = 4 * beat
    modo = MODOS[mood.get("modo", "eolio")]
    tonica = midi(mood.get("tonica", "D2"))
    acordes = mood.get("acordes") or ["i"]
    inst = set(mood.get("instrumentos") or ["bordon", "cuerdas"])
    n = int(dur * SR)
    L = np.zeros(n)
    R = np.zeros(n)
    dur_acorde = 2 * compas
    if "bordon" in inst:
        b = bordon(tonica, dur + 1)
        _mezclar(L, b, 0, 0.55)
        _mezclar(R, b, 0, 0.55)
    t, k = 0.0, 0
    while t < dur:
        notas = acorde(acordes[k % len(acordes)], tonica + 12, modo)
        if "cuerdas" in inst:
            c = cuerdas(notas, dur_acorde * 1.15, rng)
            _mezclar(L, c, t, 0.9)
            _mezclar(R, c, t + 0.011, 0.9)
        if "metales" in inst and k % 2 == 1:
            mt = metales([notas[0], notas[2]], dur_acorde, rng)
            _mezclar(L, mt, t, 0.45)
            _mezclar(R, mt, t, 0.45)
        if "laud" in inst or "pizzicato" in inst:
            arpegio = [notas[0] + 12, notas[1] + 12, notas[2] + 12, notas[1] + 12, notas[0] + 24, notas[2] + 12]
            paso = beat / (1 if "pizzicato" in inst and "laud" not in inst else 2)
            for j, s in enumerate(np.arange(0, dur_acorde, paso)):
                if rng.random() < (0.55 if k % 4 else 0.3):
                    m = arpegio[j % len(arpegio)]
                    p = pulsada(m, 1.6, 0.75 if "laud" in inst else 0.5)
                    pan = 0.35 + 0.3 * rng.random()
                    _mezclar(L, p, t + s, 0.32 * (1 - pan) * 2)
                    _mezclar(R, p, t + s, 0.32 * pan * 2)
        if "tambor_marco" in inst or "tambor_guerra" in inst:
            guerra = "tambor_guerra" in inst
            for c in range(2):
                base = t + c * compas
                golpes = [(0, 1.0), (2.5 * beat, 0.6)] if not guerra else [(0, 1.0), (beat, 0.5), (2 * beat, 0.8), (3.5 * beat, 0.5)]
                for off, f in golpes:
                    d = tambor(0.7, 110 if guerra else 95, 45, rng, f)
                    _mezclar(L, d, base + off, 0.5)
                    _mezclar(R, d, base + off, 0.5)
        if "campana" in inst and k % 2 == 0:
            cb = campana(tonica + 36 + modo[4], 5.0)
            _mezclar(L, cb, t + compas, 0.22)
            _mezclar(R, cb, t + compas + 0.02, 0.28)
        t += dur_acorde
        k += 1
    est = np.stack([_reverb(L, seed=3), _reverb(R, seed=5)], axis=1)
    tt = np.arange(n) / SR
    env = np.clip(tt / 2.5, 0, 1) * np.clip((dur - tt) / max(fundido_final, 1e-3), 0, 1)
    est *= env[:, None]
    pico = np.abs(est).max() or 1.0
    return (est / pico * 0.89).astype(np.float32)


def guardar_wav(ruta: Path, x: np.ndarray) -> Path:
    x16 = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(ruta), "wb") as w:
        w.setnchannels(x.shape[1] if x.ndim == 2 else 1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(x16.tobytes())
    return Path(ruta)
