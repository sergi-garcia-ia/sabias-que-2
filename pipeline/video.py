"""Carpeta propia para cada vídeo, con todos los archivos intermedios.

salida/<canal>/<AAAA-MM-DD>_<titulo-corto>/
    01_guion/  02_audio/  03_montaje/  04_video/  05_miniatura/  06_ficha/  07_subtitulos/
    estado.json   (qué pasos están hechos, cuándo, y copia de la config del canal usada)

Uso:  from pipeline.video import crear_carpeta_video, marcar_paso
      carpeta = crear_carpeta_video("prueba", "Cómo era vivir siendo verdugo")
      marcar_paso(carpeta, "guion")

Reutilizar resultados (regla del proyecto, ver docs/DECISIONES.md): un paso que cuesta dinero o tiempo guarda
en su .json la «huella» de lo que produjo (huella_resultado) y, antes de rehacerse, la compara con lo que pediría
ahora (comprobar_reutilizable). Si el archivo está intacto y las entradas son las mismas, se reutiliza.
"""
import hashlib
import json
import re
import sys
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


def marcar_paso(carpeta: Path, paso: str, hecho: bool = True, **extra) -> dict:
    """Marca un paso como hecho (con fecha) o lo desmarca (hecho=False). `extra` se guarda junto
    (p. ej. reutilizada=True). Devuelve el estado."""
    if paso not in PASOS:
        raise ValueError(f"Paso «{paso}» desconocido. Pasos: {', '.join(PASOS)}")
    estado = leer_estado(carpeta)
    estado["pasos"][paso] = {"hecho": hecho, "fecha": _ahora() if hecho else None, **extra}
    _guardar_estado(carpeta, estado)
    _actualizar_costes(carpeta)
    return estado


def _actualizar_costes(carpeta: Path) -> None:
    """Recalcula costes.json/costes.md del vídeo (pipeline/costes.py). Nunca hace fallar el paso."""
    try:
        from pipeline import costes
        costes.actualizar(Path(carpeta))
    except Exception as e:  # noqa: BLE001
        print(f"Aviso: no se pudo actualizar el desglose de costes ({type(e).__name__}: {e})", file=sys.stderr)


def marcar_error(carpeta: Path, paso: str, motivos: list[str]) -> dict:
    """Marca un paso como fallido (hecho=False, error=True) con los motivos. Devuelve el estado."""
    if paso not in PASOS:
        raise ValueError(f"Paso «{paso}» desconocido. Pasos: {', '.join(PASOS)}")
    estado = leer_estado(carpeta)
    estado["pasos"][paso] = {"hecho": False, "fecha": _ahora(), "error": True, "motivos": list(motivos)}
    _guardar_estado(carpeta, estado)
    _actualizar_costes(carpeta)  # un intento fallido de voz también gastó créditos
    return estado


def marcar_pendiente_importar(carpeta: Path, pendientes: dict) -> dict:
    """Guarda en estado.json qué imágenes faltan por importar a mano (proveedores de navegador):
    {"proveedor": {"faltan": N, "carpeta": "ruta donde dejar fondo_XX.png"}}. Vacío = no falta nada (se borra).
    El panel lo enseña como «Esperando imágenes» en vez de como error. Devuelve el estado."""
    estado = leer_estado(carpeta)
    if pendientes:
        estado["pendiente_importar"] = {k: dict(v) for k, v in pendientes.items()}
    else:
        estado.pop("pendiente_importar", None)
    _guardar_estado(carpeta, estado)
    _actualizar_costes(carpeta)
    return estado


# --- Reutilizar resultados ya pagados -------------------------------------------------------------

def sha256_archivo(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def sha256_texto(texto: str) -> str:
    """Huella de un texto, sin depender de espacios o saltos de línea sobrantes."""
    return hashlib.sha256(" ".join(texto.split()).encode("utf-8")).hexdigest()


def huella_resultado(archivo: Path, entradas: dict) -> dict:
    """Lo que un paso guarda de su resultado para poder reutilizarlo: archivo, tamaño, sha256 y entradas
    (lo que, si cambia, obliga a rehacerlo: huella del texto, voz, modelo…)."""
    archivo = Path(archivo)
    return {"archivo": archivo.name, "bytes": archivo.stat().st_size, "sha256": sha256_archivo(archivo),
            "entradas": dict(entradas), "fecha": _ahora()}


NOMBRES_ENTRADAS = {"texto_sha256": "el texto", "voz": "la voz", "modelo": "el modelo de voz",
                    "velocidad": "la velocidad"}


def comprobar_reutilizable(carpeta_paso: Path, huella: dict | None, entradas: dict) -> list[str]:
    """Motivos por los que NO se puede reutilizar el resultado guardado ([] = se puede)."""
    if not huella:
        return ["no hay huella del resultado anterior"]
    archivo = Path(carpeta_paso) / huella.get("archivo", "")
    if not huella.get("archivo") or not archivo.is_file():
        return [f"falta el archivo {huella.get('archivo') or '(sin nombre)'}"]
    motivos = []
    if archivo.stat().st_size != huella.get("bytes"):
        motivos.append(f"{archivo.name} ha cambiado de tamaño (dañado o sustituido)")
    elif sha256_archivo(archivo) != huella.get("sha256"):
        motivos.append(f"{archivo.name} no coincide con su huella sha256 (dañado o sustituido)")
    guardadas = huella.get("entradas") or {}
    for clave, valor in entradas.items():
        if guardadas.get(clave) != valor:
            nombre = NOMBRES_ENTRADAS.get(clave, clave)
            if clave == "texto_sha256":
                motivos.append("el texto ha cambiado desde que se generó")
            else:
                motivos.append(f"ha cambiado {nombre} ({guardadas.get(clave)} -> {valor})")
    return motivos


def escribir_respetando_ediciones(ruta: Path, contenido: str, sha_escrito: str | None,
                                  forzar: bool = False) -> tuple[str, str | None]:
    """Escribe un archivo de texto que Sergi puede retocar a mano (descripción, etiquetas, subtítulos…).
    Si ya existe y su sha256 no es el que escribió el programa la última vez (`sha_escrito`), se ha editado
    a mano: NO se pisa (salvo forzar; entonces se guarda la versión editada como *.editado-<fecha>).
    Devuelve (estado, sha) con estado «escrito», «igual» o «editado_a_mano»."""
    ruta = Path(ruta)
    nuevo = hashlib.sha256(contenido.encode("utf-8")).hexdigest()
    if ruta.exists():
        actual = sha256_archivo(ruta)
        if actual == nuevo:
            return "igual", nuevo
        if actual != sha_escrito:
            if not forzar:
                return "editado_a_mano", sha_escrito
            marca = datetime.now().strftime("%Y%m%d-%H%M%S")
            ruta.rename(ruta.with_name(f"{ruta.stem}.editado-{marca}{ruta.suffix}"))
    ruta.write_bytes(contenido.encode("utf-8"))  # bytes: mismo sha en Windows y Linux (sin \r\n)
    return "escrito", nuevo


def ruta_legible(ruta: Path) -> str:
    """Ruta relativa al proyecto si está dentro; si no, la absoluta."""
    try:
        return str(Path(ruta).resolve().relative_to(RAIZ))
    except ValueError:
        return str(ruta)
