"""Configuración de canales: un archivo canales/<id>.yaml por canal.

Uso:  from pipeline.canales import listar_canales, cargar_canal
      canal = cargar_canal("prueba")
Desde la terminal:  python -m pipeline.canales   (lista y valida todos los canales)
Los archivos que empiezan por _ (como _plantilla.yaml) se ignoran.
"""
import sys
from pathlib import Path

import yaml

from pipeline.estilos import registro
from pipeline import marca_agua

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_CANALES = RAIZ / "canales"

PROVEEDORES_VOZ = ("openspeaker", "elevenlabs")
MODELO_VOZ_POR_DEFECTO = "eleven_multilingual_v2"
REGLAS_POR_DEFECTO = {
    "duracion_objetivo": None,
    "tono": None,
    "palabras_prohibidas": [],
    "frase_cierre": "",
    "subtitulos_quemados": False,
    "formato_miniatura": "16:9",
    "etiquetas_fijas": [],
    "miniatura_variantes": 10,
    "extra": {},
}


class CanalInvalido(ValueError):
    """La configuración de un canal no es válida."""


def listar_canales() -> list[str]:
    """Ids de todos los canales (nombre del archivo sin .yaml), sin los que empiezan por _."""
    return sorted(
        p.stem for p in CARPETA_CANALES.glob("*.yaml") if not p.name.startswith("_")
    )


def _texto(datos: dict, campo: str, errores: list, origen: str = "") -> None:
    valor = datos.get(campo)
    if not isinstance(valor, str) or not valor.strip():
        errores.append(f"falta «{origen}{campo}» o está vacío")


def validar_canal(datos, canal_id: str = "?") -> dict:
    """Comprueba la configuración y devuelve una copia con las reglas por defecto rellenadas."""
    if not isinstance(datos, dict):
        raise CanalInvalido(f"Canal «{canal_id}»: el archivo está vacío o no es un diccionario YAML")
    errores: list[str] = []
    for campo in ("nombre", "idioma", "nicho"):
        _texto(datos, campo, errores)

    voz = datos.get("voz")
    if not isinstance(voz, dict):
        errores.append("falta «voz» (con proveedor, id y velocidad)")
    else:
        if voz.get("proveedor") not in PROVEEDORES_VOZ:
            errores.append(
                f"«voz.proveedor» es «{voz.get('proveedor')}»; debe ser uno de: {', '.join(PROVEEDORES_VOZ)}"
            )
        _texto(voz, "id", errores, "voz.")
        vel = voz.get("velocidad", 1.0)
        tope = 1.5 if voz.get("proveedor") == "openspeaker" else 2.0  # OpenSpeaker admite 0.5–1.5
        if isinstance(vel, bool) or not isinstance(vel, (int, float)) or not 0.5 <= vel <= tope:
            errores.append(f"«voz.velocidad» es «{vel}»; debe ser un número entre 0.5 y {tope}")
        if "modelo" in voz and (not isinstance(voz["modelo"], str) or not voz["modelo"].strip()):
            errores.append("«voz.modelo» debe ser un texto (p. ej. eleven_multilingual_v2)")
        ppm = voz.get("palabras_por_minuto")
        if ppm is not None and (isinstance(ppm, bool) or not isinstance(ppm, (int, float)) or not 60 <= ppm <= 300):
            errores.append(f"«voz.palabras_por_minuto» es «{ppm}»; debe ser un número entre 60 y 300")
        if "transcripcion" in voz and not isinstance(voz["transcripcion"], bool):
            errores.append("«voz.transcripcion» debe ser true o false")

    estilo = datos.get("estilo")
    estilos = registro()
    if not estilo:
        errores.append("falta «estilo»")
    elif estilo not in estilos:
        errores.append(
            f"el estilo «{estilo}» no existe en estilos/registro.yaml. Disponibles: {', '.join(estilos)}"
        )

    reglas = datos.get("reglas") or {}
    if not isinstance(reglas, dict):
        errores.append("«reglas» debe ser un diccionario (clave: valor)")
        reglas = {}
    for lista in ("palabras_prohibidas", "etiquetas_fijas"):
        if lista in reglas and not isinstance(reglas[lista], list):
            errores.append(f"«reglas.{lista}» debe ser una lista")
    if "subtitulos_quemados" in reglas and not isinstance(reglas["subtitulos_quemados"], bool):
        errores.append("«reglas.subtitulos_quemados» debe ser true o false")
    if "miniatura_variantes" in reglas and not (isinstance(reglas["miniatura_variantes"], int)
                                                and 1 <= reglas["miniatura_variantes"] <= 30):
        errores.append("«reglas.miniatura_variantes» debe ser un número entre 1 y 30")
    if "miniatura_proveedores" in reglas:
        from pipeline.miniatura.proveedores import PROVEEDORES
        lista = reglas["miniatura_proveedores"]
        if not isinstance(lista, list) or not lista:
            errores.append("«reglas.miniatura_proveedores» debe ser una lista, p. ej. [grok_imagine_web, chatgpt]")
        else:
            malos = [str(x) for x in lista if str(x).lower() not in PROVEEDORES]
            if malos:
                errores.append(f"«reglas.miniatura_proveedores»: no existe {', '.join(malos)}. "
                               f"Disponibles: {', '.join(PROVEEDORES)}")
    if "extra" in reglas and not isinstance(reglas["extra"], dict):
        errores.append("«reglas.extra» debe ser un diccionario (clave: valor)")

    if "marca_agua" in datos:
        marca_agua.validar_bloque(datos.get("marca_agua"), errores)
    for campo_url in ("url_youtube", "youtube"):
        if campo_url in datos:
            marca_agua.validar_url_youtube(datos.get(campo_url), errores, campo_url)
            break

    if errores:
        raise CanalInvalido(
            f"Canal «{canal_id}» no válido (canales/{canal_id}.yaml):\n  - " + "\n  - ".join(errores)
        )

    canal = dict(datos)
    canal["id"] = canal_id
    canal["voz"] = {"modelo": MODELO_VOZ_POR_DEFECTO, "transcripcion": True, "palabras_por_minuto": None,
                    **voz, "velocidad": voz.get("velocidad", 1.0)}
    canal["reglas"] = {**REGLAS_POR_DEFECTO, **reglas}
    ma = datos.get("marca_agua") if isinstance(datos.get("marca_agua"), dict) else {}
    canal["marca_agua"] = {**marca_agua.POR_DEFECTO, **ma}
    url = (datos.get("url_youtube") or datos.get("youtube") or "")
    canal["url_youtube"] = url.strip() if isinstance(url, str) else ""
    return canal


def cargar_canal(canal_id: str) -> dict:
    """Lee y valida canales/<canal_id>.yaml. Lanza CanalInvalido con un mensaje claro si algo falla."""
    if canal_id.startswith("_"):
        raise CanalInvalido(f"«{canal_id}» es una plantilla, no un canal")
    archivo = CARPETA_CANALES / f"{canal_id}.yaml"
    if not archivo.exists():
        disponibles = ", ".join(listar_canales()) or "(ninguno)"
        raise CanalInvalido(f"No existe el canal «{canal_id}» ({archivo.name}). Disponibles: {disponibles}")
    try:
        with open(archivo, encoding="utf-8") as f:
            datos = yaml.safe_load(f)
    except yaml.YAMLError as e:
        raise CanalInvalido(f"Canal «{canal_id}»: el YAML tiene un error de formato:\n{e}") from e
    return validar_canal(datos, canal_id)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ids = listar_canales()
    if not ids:
        print("No hay canales en canales/ (copia canales/_plantilla.yaml como canales/<id>.yaml).")
        return 1
    fallos = 0
    for canal_id in ids:
        try:
            c = cargar_canal(canal_id)
            print(f"[OK]    {canal_id}: {c['nombre']} | {c['idioma']} | estilo {c['estilo']} | "
                  f"voz {c['voz']['proveedor']}:{c['voz']['id']}")
        except CanalInvalido as e:
            fallos += 1
            print(f"[ERROR] {e}")
    print(f"\n{len(ids) - fallos} de {len(ids)} canales válidos.")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
