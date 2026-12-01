"""Paso «ficha»: título final, descripción y etiquetas de YouTube (y los textos de la miniatura).

Uso:  from pipeline.ficha import generar_ficha
      r = generar_ficha("salida/prueba/<carpeta-del-video>")

Claude (Claude Code con la suscripción, esfuerzo low, sin herramientas) propone los textos a partir de
01_guion/guion_verificado.md; el código los limpia y comprueba:
- descripción sin adornos: sin emojis, hashtags, símbolos decorativos, viñetas ni enlaces; con las fuentes
  de la verificación al final (FICHA_FUENTES_EN_DESCRIPCION=0 para quitarlas);
- etiquetas sin «#», sin duplicados, con las etiquetas_fijas del canal primero y como mucho 500 caracteres
  en total (separadas por comas), recortando las que no quepan;
- título de 100 caracteres como mucho.
Deja en 06_ficha/: titulo.txt, descripcion.txt, etiquetas.txt, ficha_claude.json (respuesta de Claude),
ficha_meta.json (huella, avisos, coste orientativo) y prompt_ficha.md. Marca el paso «ficha».

Reutilización (docs/DECISIONES.md): si ficha_claude.json existe, está intacto y se hizo con el mismo guion,
la misma nota de título, la misma versión del prompt y las mismas reglas del canal, no se vuelve a llamar a
Claude. Los .txt que Sergi haya retocado a mano nunca se pisan (salvo forzar).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path

from pipeline import fragmentos
from pipeline.guion import claude
from pipeline.guion.claude import ErrorGuion
from pipeline.guion.generador import _plantilla, _rellenar
from pipeline.video import (comprobar_reutilizable, escribir_respetando_ediciones, huella_resultado, leer_estado,
                            marcar_paso, sha256_texto)

CARPETA = Path(__file__).resolve().parent
PROMPT_SISTEMA = CARPETA / "prompt_ficha.md"
PROMPT_USUARIO = CARPETA / "prompt_ficha_usuario.md"
MAX_ETIQUETAS_CARACTERES = 500       # límite de YouTube para el campo de etiquetas
MAX_TITULO = 100
MAX_DESCRIPCION = 5000
MAX_FUENTES = 6
TIMEOUT_S = 300
ESTILOS_VISUALES = {
    "realista": "photorealistic cinematic historical scene",
    "documental": "photorealistic documentary still, natural light",
    "tendencia": "bold high-contrast modern illustration",
    "stickman": "simple flat stickman illustration on plain background",
    "shorts": "photorealistic cinematic close-up, vertical composition",
    "testimonios": "photorealistic candid portrait-style scene",
}

ESQUEMA = {
    "type": "object",
    "properties": {
        "titulo": {"type": "string"},
        "descripcion": {"type": "string"},
        "etiquetas": {"type": "array", "items": {"type": "string"}},
        "hook_miniatura": {"type": "string"},
        "palabra_destacada": {"type": "string"},
        "prompt_imagen": {"type": "string"},
    },
    "required": ["titulo", "descripcion", "etiquetas", "hook_miniatura", "palabra_destacada", "prompt_imagen"],
}


def version_prompt() -> str:
    m = re.match(r"\s*<!--\s*version:\s*([^\s>]+)\s*-->", PROMPT_SISTEMA.read_text(encoding="utf-8"))
    return m.group(1) if m else "sin-version"


# ---------------------------------------------------------------- limpieza (sin Claude)

def _es_adorno(c: str) -> bool:
    cat = unicodedata.category(c)
    if c in "«»¿¡–—…·ºª€$%&()[]\"'/:;.,!?-+=@ \n\t" or c.isalnum():
        return False
    return cat in ("So", "Sk", "Cs", "Co") or 0x1F000 <= ord(c) <= 0x1FFFF or 0x2190 <= ord(c) <= 0x2BFF \
        or c in "*#~|_^<>`\u200d\ufe0f"


def limpiar_descripcion(texto: str) -> tuple[str, list[str]]:
    """Quita emojis, hashtags, viñetas, enlaces y decoraciones. Devuelve (texto, avisos)."""
    avisos = []
    original = texto
    texto = re.sub(r"https?://\S+", "", texto)
    texto = re.sub(r"(?<!\w)#(\w+)", r"\1", texto)
    lineas = []
    for l in texto.splitlines():
        l = re.sub(r"^\s*([-*•·>]+|\d+[.)])\s+", "", l)
        l = "".join(c for c in l if not _es_adorno(c))
        l = re.sub(r"([!?.])\1+", r"\1", l)
        l = re.sub(r"[ \t]{2,}", " ", l).strip()
        if l and not re.fullmatch(r"[\W_]+", l):
            lineas.append(l)
        elif not l:
            lineas.append("")
    limpio = re.sub(r"\n{3,}", "\n\n", "\n".join(lineas)).strip()
    if limpio != original.strip():
        avisos.append("Se han quitado adornos de la descripción (emojis, hashtags, viñetas, enlaces o símbolos)")
    return limpio, avisos


def _clave_etiqueta(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower())
    return re.sub(r"\s+", " ", "".join(c for c in t if not unicodedata.combining(c))).strip()


def preparar_etiquetas(propuestas: list[str], fijas: list[str] | None = None,
                       maximo: int = MAX_ETIQUETAS_CARACTERES) -> tuple[list[str], list[str]]:
    """Fijas primero, sin «#», sin comas internas, sin duplicados (ni por mayúsculas/acentos) y cabiendo en
    `maximo` caracteres separadas por «, ». Devuelve (etiquetas, descartadas)."""
    vistas, salida, descartadas = set(), [], []
    for t in list(fijas or []) + list(propuestas or []):
        t = str(t).replace("#", " ").replace(",", " ")
        t = re.sub(r"\s+", " ", "".join(c for c in t if not _es_adorno(c))).strip(" .;:-")
        if not t or _clave_etiqueta(t) in vistas:
            continue
        if len(", ".join(salida + [t])) > maximo:
            descartadas.append(t)
            continue
        vistas.add(_clave_etiqueta(t))
        salida.append(t)
    return salida, descartadas


def limpiar_titulo(t: str) -> str:
    t = "".join(c for c in t if not _es_adorno(c))
    t = re.sub(r"([!?.])\1+", r"\1", re.sub(r"\s+", " ", t)).strip().strip('"«»')
    if len(t) > MAX_TITULO:
        t = t[:MAX_TITULO].rsplit(" ", 1)[0]
    return t


def limpiar_hook(hook: str, destacada: str = "") -> tuple[str, str, list[str]]:
    avisos = []
    h = re.sub(r"\s+", " ", "".join(c for c in hook if not _es_adorno(c))).strip(" .")
    palabras = h.split()
    if len(palabras) > 4:
        avisos.append(f"El hook de la miniatura tenía {len(palabras)} palabras; se deja en 4")
        palabras = palabras[:4]
    if not palabras:
        raise ErrorGuion("Claude no ha propuesto texto para la miniatura")
    h = " ".join(palabras)
    d = destacada.strip() if _clave_etiqueta(destacada) in {_clave_etiqueta(p) for p in palabras} else palabras[-1]
    return h, d, avisos


def palabras_prohibidas_en(texto: str, prohibidas: list[str]) -> list[str]:
    t = _clave_etiqueta(texto)
    return [p for p in prohibidas or [] if _clave_etiqueta(p) and _clave_etiqueta(p) in t]


# ---------------------------------------------------------------- entradas

def leer_entradas(carpeta: Path) -> dict:
    estado = leer_estado(carpeta)
    g = carpeta / "01_guion"
    avisos = []
    if (g / "guion_verificado.md").exists():
        guion = (g / "guion_verificado.md").read_text(encoding="utf-8").strip()
    elif (g / "guion.md").exists():
        guion = (g / "guion.md").read_text(encoding="utf-8").strip()
        avisos.append("No hay guion verificado: la ficha se hace con guion.md SIN verificar")
    else:
        raise FileNotFoundError(f"No hay guion en {g}")
    try:
        verif = json.loads((g / "verificacion.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        verif = {}
    canal = estado.get("config_canal") or {}
    try:
        from pipeline.canales import cargar_canal
        canal = cargar_canal(estado["canal"])
    except Exception:
        pass
    return {"estado": estado, "canal": canal, "guion": guion, "verificacion": verif, "avisos": avisos,
            "titulo": estado.get("titulo") or ""}


def fuentes_verificacion(verif: dict, maximo: int = MAX_FUENTES) -> list[str]:
    urls = []
    for a in verif.get("afirmaciones") or []:
        if a.get("estado") in ("verificada", "corregida"):
            for f in a.get("fuentes") or []:
                f = str(f).strip()
                if f.startswith("http") and f not in urls:
                    urls.append(f)
    return urls[:maximo]


def entradas_ficha(e: dict) -> dict:
    reglas = e["canal"].get("reglas") or {}
    canal_sha = hashlib.sha256(json.dumps({
        "nombre": e["canal"].get("nombre"), "nicho": e["canal"].get("nicho"), "idioma": e["canal"].get("idioma"),
        "estilo": e["canal"].get("estilo"), "etiquetas_fijas": reglas.get("etiquetas_fijas"),
        "palabras_prohibidas": reglas.get("palabras_prohibidas"), "formato": reglas.get("formato_miniatura")},
        ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return {"texto_sha256": sha256_texto(e["guion"]), "titulo": e["titulo"],
            "titulo_nota": (e["verificacion"].get("titulo_nota") or "") + "|" + (e["verificacion"].get("titulo_sugerido") or ""),
            "prompt_version": version_prompt(), "canal_sha256": canal_sha}


def _estilo_visual(estilo: str | None) -> str:
    """Estilo de la imagen para la ficha: el visual.yaml del estilo si existe; si no, la tabla fija."""
    try:
        from pipeline.estilos import estilo_visual
        v = estilo_visual(estilo) if estilo else None
        if v:
            return v.get("resumen_ingles") or v["descripcion"]
    except Exception:
        pass
    return ESTILOS_VISUALES.get(estilo, ESTILOS_VISUALES["realista"])


MAX_CAR_GUION = 7000  # ~10 min de guion caben casi enteros; más largo -> extracto repartido


def _entero_env(nombre: str, defecto: int) -> int:
    try:
        v = int(os.getenv(nombre) or defecto)
    except ValueError:
        return defecto
    return v if v > 0 else defecto


def construir_prompt(e: dict) -> tuple[str, str]:
    canal, reglas, v = e["canal"], e["canal"].get("reglas") or {}, e["verificacion"]
    prohibidas = reglas.get("palabras_prohibidas") or []
    valores = {
        "canal_nombre": canal.get("nombre", ""), "nicho": canal.get("nicho", ""),
        "idioma": {"es": "español de España", "en": "inglés", "ca": "catalán"}.get(canal.get("idioma"), canal.get("idioma", "es")),
        "palabras_prohibidas": ", ".join(f"«{p}»" for p in prohibidas) or "(ninguna)",
        "titulo": e["titulo"], "titulo_nota": v.get("titulo_nota") or "(ninguna)",
        "titulo_sugerido": v.get("titulo_sugerido") or e["titulo"],
        "etiquetas_fijas": ", ".join(reglas.get("etiquetas_fijas") or []) or "(ninguna)",
        "formato": reglas.get("formato_miniatura") or "16:9",
        "estilo_visual": _estilo_visual(canal.get("estilo")),
        "resumen_verificacion": fragmentos.recortar(v.get("resumen") or "(sin verificación)", 1500),
        # Solo lo necesario: si el guion es largo, párrafos repartidos (inicio, final y del medio) hasta el tope.
        "guion": fragmentos.extracto(e["guion"], _entero_env("FICHA_MAX_CARACTERES_GUION", MAX_CAR_GUION)),
    }
    return _rellenar(_plantilla(PROMPT_SISTEMA), valores), _rellenar(_plantilla(PROMPT_USUARIO), valores)


# ---------------------------------------------------------------- paso

def _leer_json(ruta: Path) -> dict | None:
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def obtener_textos_claude(carpeta: Path, e: dict, forzar: bool = False, modelo: str | None = None,
                          llamar=None) -> tuple[dict, dict]:
    """Respuesta de Claude para la ficha: reutilizada si vale, o nueva. Devuelve (datos, info)."""
    d = carpeta / "06_ficha"
    d.mkdir(exist_ok=True)
    meta_prev = _leer_json(d / "ficha_meta.json") or {}
    entradas = entradas_ficha(e)
    motivos = ["se ha pedido --forzar"] if forzar else comprobar_reutilizable(d, meta_prev.get("huella"), entradas)
    if not motivos:
        datos = _leer_json(d / "ficha_claude.json")
        if datos:
            return datos, {"reutilizada": True, "meta_anterior": meta_prev}
        motivos = ["ficha_claude.json no se puede leer"]
    sistema, usuario = construir_prompt(e)
    (d / "prompt_ficha.md").write_text(f"# Prompt de la ficha enviado a Claude\n\nVersión: {version_prompt()}\n\n"
                                       f"## Sistema\n\n{sistema}\n\n## Usuario\n\n{usuario}\n", encoding="utf-8")
    llamar = llamar or claude.llamar_cli
    with fragmentos.con_registro(carpeta, "ficha"):
        datos, info, _crudo = llamar(sistema, usuario, modelo=modelo, esfuerzo=os.getenv("CLAUDE_FICHA_EFFORT") or None,
                                     esquema=ESQUEMA, herramientas="", timeout=TIMEOUT_S)
    if not isinstance(datos, dict) or not all(k in datos for k in ESQUEMA["required"]):
        raise ErrorGuion("Claude no ha devuelto todos los campos de la ficha")
    if (d / "ficha_claude.json").exists():
        marca = datetime.now().strftime("%Y%m%d-%H%M%S")
        (d / "ficha_claude.json").rename(d / f"ficha_claude.anterior-{marca}.json")
    (d / "ficha_claude.json").write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    info = {k: v for k, v in info.items() if k != "traza"} | {
        "uso_ventana": (info.get("traza") or {}).get("ventana"), "reutilizada": False, "motivos_regenerar": motivos,
        "huella": huella_resultado(d / "ficha_claude.json", entradas)}
    return datos, info


def generar_ficha(carpeta: str | Path, forzar: bool = False, modelo: str | None = None, llamar=None) -> dict:
    carpeta = Path(carpeta).resolve()
    e = leer_entradas(carpeta)
    d = carpeta / "06_ficha"
    datos, info = obtener_textos_claude(carpeta, e, forzar=forzar, modelo=modelo, llamar=llamar)
    meta_prev = info.get("meta_anterior") or _leer_json(d / "ficha_meta.json") or {}
    reglas = e["canal"].get("reglas") or {}
    avisos = list(e["avisos"])

    titulo = limpiar_titulo(datos["titulo"])
    descripcion, av = limpiar_descripcion(datos["descripcion"])
    avisos += av
    fuentes = fuentes_verificacion(e["verificacion"]) if os.getenv("FICHA_FUENTES_EN_DESCRIPCION", "1") != "0" else []
    if fuentes:
        descripcion += "\n\nFuentes:\n" + "\n".join(fuentes)
    descripcion = descripcion[:MAX_DESCRIPCION]
    etiquetas, descartadas = preparar_etiquetas(datos["etiquetas"], reglas.get("etiquetas_fijas"))
    if descartadas:
        avisos.append(f"Etiquetas que no caben en {MAX_ETIQUETAS_CARACTERES} caracteres y se quitan: {', '.join(descartadas)}")
    linea_etiquetas = ", ".join(etiquetas)
    hook, destacada, av = limpiar_hook(datos["hook_miniatura"], datos.get("palabra_destacada", ""))
    avisos += av
    for nombre, texto in (("título", titulo), ("descripción", descripcion), ("etiquetas", linea_etiquetas), ("hook", hook)):
        for p in palabras_prohibidas_en(texto, reglas.get("palabras_prohibidas")):
            avisos.append(f"Palabra prohibida «{p}» en {nombre}: revísalo")
    nota = (e["verificacion"].get("titulo_nota") or "").lower()
    if "edad media" in nota and "edad media" in titulo.lower():
        avisos.append("El título habla de la Edad Media y la verificación dice que no corresponde")

    escritos_prev = meta_prev.get("archivos_sha256") or {}
    escritos, estados = {}, {}
    for nombre, contenido in (("titulo.txt", titulo + "\n"), ("descripcion.txt", descripcion + "\n"),
                              ("etiquetas.txt", linea_etiquetas + "\n")):
        st, sha = escribir_respetando_ediciones(d / nombre, contenido, escritos_prev.get(nombre), forzar=forzar)
        escritos[nombre], estados[nombre] = sha, st
        if st == "editado_a_mano":
            avisos.append(f"{nombre} se ha retocado a mano: se conserva tu versión (usa --forzar para rehacerlo)")

    meta = {
        "generado": meta_prev.get("generado") if info["reutilizada"] else datetime.now().astimezone().isoformat(timespec="seconds"),
        "actualizado": datetime.now().astimezone().isoformat(timespec="seconds"),
        "prompt_version": version_prompt(),
        "reutilizada": info["reutilizada"],
        "claude": meta_prev.get("claude") if info["reutilizada"] else {
            k: info.get(k) for k in ("backend", "modelo", "esfuerzo", "coste_usd_orientativo", "duracion_s", "uso_ventana",
                      "tokens_entrada", "tokens_salida")},
        "motivos_regenerar": [] if info["reutilizada"] else info.get("motivos_regenerar"),
        "huella": meta_prev.get("huella") if info["reutilizada"] else info["huella"],
        "titulo": titulo, "hook_miniatura": hook, "palabra_destacada": destacada,
        "prompt_imagen": datos["prompt_imagen"].strip(),
        "caracteres_etiquetas": len(linea_etiquetas), "num_etiquetas": len(etiquetas),
        "caracteres_descripcion": len(descripcion), "fuentes": fuentes,
        "archivos_sha256": escritos, "archivos_estado": estados, "avisos": avisos,
    }
    (d / "ficha_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    marcar_paso(carpeta, "ficha", reutilizada=info["reutilizada"])
    return {"carpeta": carpeta, "meta": meta, "titulo": titulo, "descripcion": descripcion,
            "etiquetas": etiquetas, "reutilizada": info["reutilizada"]}
