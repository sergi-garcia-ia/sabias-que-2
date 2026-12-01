"""Carpeta propia para cada vídeo, con todos los archivos intermedios.

salida/<canal>/<AAAA-MM-DD>_<titulo-corto>/
    01_guion/  02_audio/  03_montaje/  04_video/  05_miniatura/  06_ficha/  07_subtitulos/
    estado.json   (qué pasos están hechos, cuándo, y copia de la config del canal usada)

Uso:  from pipeline.video import crear_carpeta_video, marcar_paso
      carpeta = crear_carpeta_video("prueba", "Cómo era vivir siendo verdugo")
      marcar_paso(carpeta, "guion")
"""
import json
import re
import unicodedata
from datetime import date, datetime
from pathlib import Path

from pipeline.canales import cargar_canal

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_SALIDA = RAIZ / "salida"

SUBCARPETAS = (
    "01_guion", "02_audio", "03_montaje", "04_video",
    "05_miniatura", "06_ficha", "07_subtitulos",
)
# paso -> subcarpeta donde deja sus archivos
PASOS = {
    "guion": "01_guion",
    "verificacion": "01_guion",
    "audio": "02_audio",
    "montaje": "03_montaje",
    "video": "04_video",
    "miniatura": "05_miniatura",
    "ficha": "06_ficha",
    "subtitulos": "07_subtitulos",
}
MAX_SLUG = 50


def slug(texto: str, maximo: int = MAX_SLUG) -> str:
    """«¿Cómo era vivir siendo verdugo?» -> «como-era-vivir-siendo-verdugo»."""
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii").lower()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    if len(t) > maximo:
        t = t[:maximo].rsplit("-", 1)[0] or t[:maximo]
    return t or "sin-titulo"


def _ahora() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def crear_carpeta_video(canal_id: str, titulo: str, fecha: date | None = None) -> Path:
    """Crea la carpeta del vídeo y su estado.json. Nunca sobrescribe: si ya existe, añade -2, -3..."""
    if not titulo or not titulo.strip():
        raise ValueError("El título del vídeo no puede estar vacío")
    canal = cargar_canal(canal_id)
    fecha = fecha or date.today()
    base = f"{fecha.isoformat()}_{slug(titulo)}"
    padre = CARPETA_SALIDA / canal_id
    padre.mkdir(parents=True, exist_ok=True)

    carpeta, n = padre / base, 2
    while True:
        try:
            carpeta.mkdir()  # falla si existe: así nunca se pisa una carpeta
            break
        except FileExistsError:
            carpeta, n = padre / f"{base}-{n}", n + 1

    for sub in SUBCARPETAS:
        (carpeta / sub).mkdir()
    estado = {
        "canal": canal_id,
        "titulo": titulo.strip(),
        "carpeta": carpeta.name,
        "creado": _ahora(),
        "config_canal": canal,  # copia de la config tal como estaba al crear el vídeo
        "pasos": {paso: {"hecho": False, "fecha": None} for paso in PASOS},
    }
    _guardar_estado(carpeta, estado)
    return carpeta


def leer_estado(carpeta: Path) -> dict:
    archivo = Path(carpeta) / "estado.json"
    if not archivo.exists():
        raise FileNotFoundError(f"No hay estado.json en {carpeta}")
    with open(archivo, encoding="utf-8") as f:
        return json.load(f)


def _guardar_estado(carpeta: Path, estado: dict) -> None:
    archivo = Path(carpeta) / "estado.json"
    tmp = archivo.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(estado, f, ensure_ascii=False, indent=2)
        f.write("\n")
    tmp.replace(archivo)


def marcar_paso(carpeta: Path, paso: str, hecho: bool = True) -> dict:
    """Marca un paso como hecho (con fecha) o lo desmarca (hecho=False). Devuelve el estado."""
    if paso not in PASOS:
        raise ValueError(f"Paso «{paso}» desconocido. Pasos: {', '.join(PASOS)}")
    estado = leer_estado(carpeta)
    estado["pasos"][paso] = {"hecho": hecho, "fecha": _ahora() if hecho else None}
    _guardar_estado(carpeta, estado)
    return estado


def marcar_error(carpeta: Path, paso: str, motivos: list[str]) -> dict:
    """Marca un paso como fallido (hecho=False, error=True) con los motivos. Devuelve el estado."""
    if paso not in PASOS:
        raise ValueError(f"Paso «{paso}» desconocido. Pasos: {', '.join(PASOS)}")
    estado = leer_estado(carpeta)
    estado["pasos"][paso] = {"hecho": False, "fecha": _ahora(), "error": True, "motivos": list(motivos)}
    _guardar_estado(carpeta, estado)
    return estado
