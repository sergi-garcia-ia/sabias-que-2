"""Registro de reglas fijas y comprobaciones automáticas.

Se ejecuta antes de cada fase y antes de publicar. Si una regla fija no se cumple, el
pipeline se niega a seguir (ReglaRota). Las reglas sembradas (R-01…R-09) tienen
comprobador en este módulo. Una incidencia marcada como regla_fija añade una entrada a
docs/REGLAS_FIJAS.md, a docs/reglas_fijas.json y un test de regresión.

    python -m pipeline.reglas --fase guion [--carpeta …]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import pipeline.video as video

RAIZ = Path(__file__).resolve().parent.parent
ARCHIVO_MD = RAIZ / "docs" / "REGLAS_FIJAS.md"
ARCHIVO_JSON = RAIZ / "docs" / "reglas_fijas.json"
ARCHIVO_TEST = RAIZ / "tests" / "test_reglas_generadas.py"
CARPETA_CAMBIOS = RAIZ / "docs" / "cambios"
PLANTILLA_IMPACTO = CARPETA_CAMBIOS / "IMPACTO.md"

# Rutas compartidas: un cambio aquí puede afectar a todos los canales o estilos.
PREFIJOS_COMPARTIDOS = (
    "pipeline/",
    "panel/",
    "canales/_plantilla.yaml",
    "estilos/base.py",
    "estilos/registro.yaml",
    "docs/REGLAS_FIJAS.md",
    "docs/reglas_fijas.json",
)
# Un estilo concreto o un canal concreto no cuenta como cambio compartido.

# Fases en las que aplica cada comprobador por defecto (se puede ampliar en el JSON).
FASES_CLAUDE_CHATGPT = {"guion", "verificacion", "ficha", "miniatura", "publicacion"}
FASES_VOZ = {"voz", "audio"}
FASES_MONTAJE = {"montaje", "video"}
FASES_NUEVO = {"guion"}  # un vídeo que aún no ha empezado
TODAS = None  # sentinela: todas las fases


class ReglaRota(RuntimeError):
    """Una regla fija no se cumple: no se sigue con la fase."""

    def __init__(self, regla_id: str, mensaje: str):
        super().__init__(f"{regla_id}: {mensaje}")
        self.regla_id = regla_id
        self.mensaje = mensaje


# ---------------------------------------------------------------- utilidades de rutas aisladas (pruebas)

def _salida() -> Path:
    return Path(video.CARPETA_SALIDA)


def _archivo_uso_claude() -> Path:
    """En producción coincide con claude.ARCHIVO_USO. En pruebas con salida aislada, solo se mira esa."""
    from pipeline.guion import claude
    oficial = Path(claude.ARCHIVO_USO)
    salida = _salida().resolve()
    try:
        oficial.resolve().relative_to(salida)
        return oficial
    except ValueError:
        return salida / ".uso_claude.json"


def _archivo_uso_chatgpt() -> Path:
    return _salida() / ".uso_chatgpt.json"


def _ahora_ts() -> float:
    import time
    return time.time()


# ---------------------------------------------------------------- comprobadores sembrados

def comprobar_ventana_uso(fase: str | None, carpeta: Path | None, contexto: dict) -> str | None:
    """R-01: no pasar del 60 % de las ventanas de Claude y ChatGPT."""
    from pipeline.guion import claude
    maximo = claude.uso_maximo()
    try:
        chatgpt_max = float(os.getenv("CHATGPT_USO_MAX") or maximo)
    except ValueError:
        chatgpt_max = maximo
    if not 0 < chatgpt_max <= 1:
        chatgpt_max = maximo

    ahora = _ahora_ts()
    mensajes = []
    try:
        uso = json.loads(_archivo_uso_claude().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        uso = {}
    for nombre, v in (uso.get("ventanas") or {}).items():
        util, reinicio = v.get("utilization"), v.get("resetsAt") or 0
        if util is not None and util >= maximo and (not reinicio or reinicio > ahora):
            hora = datetime.fromtimestamp(reinicio).strftime("%H:%M") if reinicio else "?"
            mensajes.append(
                f"La ventana de Claude ({nombre}) va por el {util:.0%} y el máximo es el "
                f"{maximo:.0%}. No se sigue hasta que se reinicie (hacia las {hora})."
            )

    try:
        uso_g = json.loads(_archivo_uso_chatgpt().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        uso_g = {}
    for nombre, v in (uso_g.get("ventanas") or {}).items():
        util, reinicio = v.get("utilization"), v.get("resetsAt") or 0
        if util is not None and util >= chatgpt_max and (not reinicio or reinicio > ahora):
            hora = datetime.fromtimestamp(reinicio).strftime("%H:%M") if reinicio else "?"
            mensajes.append(
                f"La ventana de ChatGPT ({nombre}) va por el {util:.0%} y el máximo es el "
                f"{chatgpt_max:.0%}. No se sigue hasta que se reinicie (hacia las {hora})."
            )
    return " ".join(mensajes) or None


def comprobar_suscripcion_no_api(fase: str | None, carpeta: Path | None, contexto: dict) -> str | None:
    """R-02: Claude y ChatGPT van por la suscripción, no por la API de pago."""
    backend = (contexto.get("backend") or os.getenv("CLAUDE_BACKEND") or "cli").strip().lower()
    if backend == "api":
        return ("CLAUDE_BACKEND=api usaría la API de pago de Anthropic. La regla es usar la "
                "suscripción (CLAUDE_BACKEND=cli, Claude Code).")
    if contexto.get("openai_api") or (os.getenv("OPENAI_API_KEY") and contexto.get("usar_openai_api")):
        return "Se intentaba usar la API de pago de OpenAI. ChatGPT va con la suscripción (Codex)."
    return None


def comprobar_ok_ai33(fase: str | None, carpeta: Path | None, contexto: dict) -> str | None:
    """R-03: gastar créditos de ai33 exige el OK de Sergi (--confirmar o aprobar pago en el panel)."""
    if fase not in FASES_VOZ and not contexto.get("gastar_ai33"):
        return None
    if contexto.get("gastar_ai33") or contexto.get("confirmado"):
        if contexto.get("confirmado"):
            return None
        return ("Iba a gastarse créditos de ai33 sin el OK de Sergi. Hace falta --confirmar "
                "en la terminal o «Aprobar pago» en el panel.")
    return None


def comprobar_biblioteca_stickman(fase: str | None, carpeta: Path | None, contexto: dict) -> str | None:
    """R-04: antes de crear un activo stickman, consultar la biblioteca."""
    if contexto.get("revisado_biblioteca") or contexto.get("reutilizar_ok"):
        return None
    if contexto.get("crear_activos") and not contexto.get("revisado_biblioteca"):
        return ("Se iban a crear activos stickman nuevos sin consultar la biblioteca. "
                "Hay que buscar antes un escenario, personaje u objeto ya existente.")
    if carpeta is None:
        return None
    # Si el motor ha dejado constancia, se respeta.
    for candidato in (Path(carpeta) / "03_montaje" / "consulta_biblioteca.json",
                      Path(carpeta) / "consulta_biblioteca.json"):
        if not candidato.is_file():
            continue
        try:
            d = json.loads(candidato.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if d.get("revisado") is False or d.get("sin_consultar"):
            return ("Hay activos nuevos sin haber consultado la biblioteca stickman "
                    f"({candidato.name}).")
        creados = d.get("crear") or d.get("creados") or []
        if creados and d.get("revisado") is not True:
            return "Se han marcado activos a crear sin dejar constancia de que se consultó la biblioteca."
    return None


def comprobar_ab_aprobada(fase: str | None, carpeta: Path | None, contexto: dict) -> str | None:
    """R-05: un cambio para abaratar el motor no se adopta sin A/B y el OK de Sergi."""
    pendientes = _leer_json(_salida() / ".ab_pendientes.json", [])
    aprobados = {x.get("id") for x in _leer_json(_salida() / ".ab_aprobados.json", []) if x.get("id")}
    aplicar = contexto.get("aplicar_ahorro") or contexto.get("perfil_ahorro")
    if not aplicar and not os.getenv("STICKMAN_PERFIL"):
        # Solo se bloquea si se intenta adoptar un ahorro pendiente como método por defecto.
        return None
    ident = str(aplicar or os.getenv("STICKMAN_PERFIL") or "").strip()
    if ident and ident not in {"", "defecto", "default", "actual", "calidad", "ahorro"} and ident not in aprobados:
        return (f"El perfil o cambio «{ident}» no tiene una prueba A/B aprobada por Sergi. "
                "Hay que generar las dos hojas de contacto y esperar su OK antes de adoptarlo.")
    for p in pendientes:
        pid = (p or {}).get("id")
        if pid and pid not in aprobados and (aplicar == pid or os.getenv("STICKMAN_PERFIL") == pid):
            return (f"El cambio «{pid}» sigue pendiente de A/B y de la aprobación de Sergi. "
                    "El método actual se queda hasta entonces.")
    return None


def comprobar_reanudar_checkpoint(fase: str | None, carpeta: Path | None, contexto: dict) -> str | None:
    """R-06: tras un corte, se reanuda; no se empieza de cero si hay puntos de control.

    --forzar (regenerar un resultado ya válido a propósito) no cuenta: eso es una decisión
    explícita, no un relanzamiento tras un corte.
    """
    if not contexto.get("desde_cero") and not contexto.get("ignorar_checkpoints"):
        return None
    if carpeta is None:
        return None
    from pipeline import checkpoints
    resumen = checkpoints.resumen(carpeta)
    paso = contexto.get("paso") or fase
    if not resumen:
        return None
    if paso and resumen.get(paso):
        return (f"Hay {resumen[paso]} unidad(es) ya hechas en el punto de control de «{paso}». "
                "No se rehace desde cero: hay que reanudar.")
    if contexto.get("desde_cero") and resumen:
        hechos = ", ".join(f"{k}: {v}" for k, v in resumen.items())
        return f"Este vídeo ya tiene puntos de control ({hechos}). No se empieza de cero."
    return None


def comprobar_max_agentes(fase: str | None, carpeta: Path | None, contexto: dict) -> str | None:
    """R-07: no superar el máximo de agentes en paralelo."""
    from pipeline import agentes
    try:
        est = agentes.estado()
    except Exception:  # noqa: BLE001 - un fallo al leer no debe tumbar la producción
        return None
    n, tope = len(est.get("ocupados") or []), est.get("maximo")
    if tope is None:
        return None
    if n > tope:
        return (f"Hay {n} agentes trabajando y el máximo es {tope}. "
                "Hay que esperar a que quede un hueco.")
    return None


def comprobar_secretos(fase: str | None, carpeta: Path | None, contexto: dict) -> str | None:
    """R-08: secretos solo en .env y nunca se imprimen."""
    gitignore = RAIZ / ".gitignore"
    try:
        gi = gitignore.read_text(encoding="utf-8")
    except OSError:
        gi = ""
    if gitignore.is_file() and not re.search(r"(?m)^\s*\.env\s*$", gi):
        return "El archivo .gitignore no ignora .env: las claves podrían subirse al repositorio."
    if carpeta is not None:
        for nombre in (".env", ".env.local", "secrets.txt", "auth.json"):
            p = Path(carpeta) / nombre
            if p.is_file():
                return (f"Hay un archivo de secretos ({nombre}) dentro de la carpeta del vídeo. "
                        "Las claves solo viven en el .env de la raíz, que no se sube.")
    texto = contexto.get("texto_a_revisar") or contexto.get("extracto_log") or ""
    if texto:
        from pipeline.incidencias import _TOKEN_SUELTO_RE, _SECRETOS_RE
        if _TOKEN_SUELTO_RE.search(texto) or _SECRETOS_RE.search(texto):
            return "Un log o una salida iba a contener una clave o un token. No se sigue ni se imprime."
    return None


def comprobar_anomalias_gasto(fase: str | None, carpeta: Path | None, contexto: dict) -> str | None:
    """R-09: gastos raros sin revisar bloquean vídeos nuevos (los ya en marcha siguen)."""
    if contexto.get("continuar_video_en_marcha"):
        return None
    # Solo al empezar un vídeo nuevo (fase guion sin pasos hechos, o sin carpeta).
    if fase and fase not in FASES_NUEVO and not contexto.get("video_nuevo"):
        return None
    if carpeta is not None:
        try:
            est = video.leer_estado(carpeta)
            if any((p or {}).get("hecho") for p in (est.get("pasos") or {}).values()):
                return None  # ya en marcha
        except (OSError, ValueError, FileNotFoundError):
            pass
    try:
        from pipeline import gastos
        pendientes = gastos.sin_revisar()
    except Exception:  # noqa: BLE001
        return None
    if pendientes:
        n = len(pendientes)
        return (f"Hay {n} gasto(s) que no encajan con lo normal y no se han revisado. "
                "No se empieza ningún vídeo nuevo hasta que Sergi los revise en el panel.")
    return None



# ---------------------------------------------------------------- R-10: impacto de un cambio

def es_compartido(ruta: str | Path) -> bool:
    """¿Este archivo, si se cambia, puede afectar a más de un canal o estilo?"""
    r = str(ruta).replace("\\", "/").lstrip("./")
    if r.startswith("estilos/") and r not in {"estilos/base.py", "estilos/registro.yaml"}:
        return False
    if r.startswith("canales/") and not r.startswith("canales/_plantilla"):
        return False
    return any(r == p or r.startswith(p) for p in PREFIJOS_COMPARTIDOS)


def _casilla_marcada(texto: str, *etiquetas: str) -> bool:
    """¿Hay un «- [x] etiqueta» (o [X]) en el markdown?"""
    bajas = texto.lower()
    for et in etiquetas:
        if re.search(rf"-\s*\[[xX]\]\s*{re.escape(et.lower())}", bajas):
            return True
    return False




def _seccion(texto: str, titulo: str) -> str:
    """Trozo de un markdown desde el encabezado que contiene `titulo` hasta el siguiente ##."""
    inicio = None
    for m in re.finditer(r"(?m)^#{2,3}\s+(.+)$", texto):
        if inicio is None and titulo.lower() in m.group(1).lower():
            inicio = m.start()
            continue
        if inicio is not None:
            return texto[inicio:m.start()]
    if inicio is not None:
        return texto[inicio:]
    return ""

def validar_nota_impacto(ruta: str | Path) -> str | None:
    """None si la nota está completa. Si no, el motivo para no aplicar el cambio aún."""
    p = Path(ruta)
    if not p.is_file():
        return f"No está la nota de impacto «{p}». Copia docs/cambios/IMPACTO.md y rellénela."
    try:
        texto = p.read_text(encoding="utf-8")
    except OSError as e:
        return f"No se pudo leer la nota de impacto ({e})."
    if p.resolve() == Path(PLANTILLA_IMPACTO).resolve() or "[título corto del cambio]" in texto:
        return "Esa es la plantilla, no una nota rellenada. Cópiala a docs/cambios/YYYY-MM-DD_titulo.md."
    faltan = []
    for seccion in ("¿Afecta a otros canales o estilos", "¿Hay riesgo de romper algo", "Prueba aislada"):
        if seccion.lower() not in texto.lower():
            faltan.append(seccion)
    if faltan:
        return "A la nota de impacto le faltan las secciones: " + ", ".join(faltan) + "."
    riesgo = _seccion(texto, "¿Hay riesgo de romper algo")
    aislada = _seccion(texto, "Prueba aislada")
    hay_riesgo = _casilla_marcada(riesgo, "Sí:", "Sí")
    prueba_hecha = _casilla_marcada(aislada, "Hecha:", "Hecha")
    prueba_no_hace_falta = _casilla_marcada(aislada, "No hace falta")
    prueba_pendiente = _casilla_marcada(aislada, "Pendiente:")
    if hay_riesgo and not prueba_hecha:
        return ("Hay riesgo de romper algo y no consta una prueba aislada hecha "
                "(rama, flag o vídeo de prueba). No se aplica de forma general todavía.")
    if prueba_pendiente and not prueba_hecha:
        return "La prueba aislada sigue pendiente. No se aplica de forma general todavía."
    if hay_riesgo and prueba_no_hace_falta and not prueba_hecha:
        return ("Hay riesgo marcado, pero la nota dice que la prueba aislada no hace falta. "
                "Si hay riesgo, primero se prueba aislado.")
    return None


def comprobar_impacto_cambio(fase: str | None, carpeta: Path | None, contexto: dict) -> str | None:
    """R-10: antes de aplicar un cambio, nota de impacto; si hay riesgo, prueba aislada.

    No actúa en la producción normal de un vídeo. Solo cuando el contexto declara que se
    aplica un cambio (`aplicar_cambio`, `cambio_general`) o lista archivos tocados.
    """
    archivos = [str(a) for a in (contexto.get("archivos_cambiados") or [])]
    aplica = bool(contexto.get("aplicar_cambio") or contexto.get("cambio_general"))
    if not aplica and not archivos:
        return None
    if not aplica and archivos and not any(es_compartido(a) for a in archivos):
        return None  # solo un estilo o un canal concreto, sin aplicarlo en general
    if contexto.get("impacto_ok") and contexto.get("prueba_aislada_ok"):
        return None
    nota = contexto.get("nota_impacto")
    if nota:
        return validar_nota_impacto(nota)
    if aplica or (archivos and any(es_compartido(a) for a in archivos) and contexto.get("cambio_general", aplica)):
        return ("Antes de aplicar este cambio hace falta una nota de impacto "
                "(copia docs/cambios/IMPACTO.md: si afecta a otros canales o estilos, "
                "si hay riesgo y, si lo hay, la prueba aislada).")
    # Lista de compartidos sin declarar aún que se aplica en general: aviso, no bloqueo.
    if archivos and any(es_compartido(a) for a in archivos) and not contexto.get("solo_revisar"):
        return ("Este cambio toca módulos compartidos (pipeline, panel u otro común). "
                "Antes de aplicarlo en general, rellena una nota de impacto "
                "(docs/cambios/IMPACTO.md) y, si hay riesgo, haz una prueba aislada.")
    return None


COMPROBADORES = {
    "ventana_uso": comprobar_ventana_uso,
    "suscripcion_no_api": comprobar_suscripcion_no_api,
    "ok_ai33": comprobar_ok_ai33,
    "biblioteca_stickman": comprobar_biblioteca_stickman,
    "ab_aprobada": comprobar_ab_aprobada,
    "reanudar_checkpoint": comprobar_reanudar_checkpoint,
    "max_agentes": comprobar_max_agentes,
    "secretos": comprobar_secretos,
    "anomalias_gasto": comprobar_anomalias_gasto,
    "impacto_cambio": comprobar_impacto_cambio,
}

FASES_DE = {
    "ventana_uso": FASES_CLAUDE_CHATGPT,
    "suscripcion_no_api": FASES_CLAUDE_CHATGPT,
    "ok_ai33": FASES_VOZ,
    "biblioteca_stickman": FASES_MONTAJE | {"publicacion"},
    "ab_aprobada": FASES_MONTAJE | {"publicacion"},
    "reanudar_checkpoint": TODAS,
    "max_agentes": TODAS,
    "secretos": TODAS,
    "anomalias_gasto": FASES_NUEVO,
    "impacto_cambio": TODAS,
}


def _leer_json(ruta: Path, defecto):
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return defecto


def cargar_registro() -> list[dict]:
    datos = _leer_json(ARCHIVO_JSON, {"reglas": []})
    return list(datos.get("reglas") or [])


def _aplica(regla: dict, fase: str | None) -> bool:
    if not fase:
        return True
    propias = regla.get("fases")
    if propias:
        return fase in propias
    comp = regla.get("comprobador")
    permitidas = FASES_DE.get(comp, TODAS)
    if permitidas is TODAS:
        return True
    return fase in permitidas


def _fn(regla: dict):
    nombre = regla.get("comprobador")
    if nombre in COMPROBADORES:
        return COMPROBADORES[nombre]
    extra = regla.get("funcion")
    if extra:
        modulo, _, attr = extra.rpartition(".")
        if modulo and attr:
            import importlib
            return getattr(importlib.import_module(modulo), attr)
    return None


def comprobar(fase: str | None = None, carpeta: Path | None = None, contexto: dict | None = None) -> list[dict]:
    """Devuelve la lista de fallos [{id, titulo, mensaje}] (vacía si todo bien)."""
    contexto = dict(contexto or {})
    carpeta = Path(carpeta) if carpeta else None
    fallos = []
    for regla in cargar_registro():
        if regla.get("activa") is False:
            continue
        if not _aplica(regla, fase):
            continue
        fn = _fn(regla)
        if fn is None:
            continue  # documentada, aún sin comprobador automático
        try:
            mensaje = fn(fase, carpeta, contexto)
        except ReglaRota:
            raise
        except Exception as e:  # noqa: BLE001 - un comprobador roto no debe tumbar el pipeline en silencio
            mensaje = f"El comprobador «{regla.get('id')}» ha fallado internamente: {type(e).__name__}: {e}"
        if mensaje:
            fallos.append({"id": regla.get("id"), "titulo": regla.get("titulo"), "mensaje": mensaje,
                           "comprobador": regla.get("comprobador")})
    return fallos


def exigir(fase: str | None = None, carpeta: Path | None = None, contexto: dict | None = None) -> None:
    """Si alguna regla fija falla, lanza ReglaRota y no se sigue."""
    fallos = comprobar(fase, carpeta, contexto)
    if not fallos:
        return
    primero = fallos[0]
    extra = "" if len(fallos) == 1 else f" (y {len(fallos) - 1} regla(s) más)"
    raise ReglaRota(primero["id"], primero["mensaje"] + extra)


def _siguiente_id(reglas: list[dict]) -> str:
    n = 0
    for r in reglas:
        m = re.match(r"R-(\d+)$", str(r.get("id") or ""))
        if m:
            n = max(n, int(m.group(1)))
    return f"R-{n + 1:02d}"


def anadir_desde_incidencia(inc: dict, texto: str, como_se_exige: str, titulo: str | None = None) -> dict:
    """Añade la regla al JSON, al markdown y un test de regresión. Devuelve la entrada creada."""
    texto, como_se_exige = texto.strip(), como_se_exige.strip()
    if not texto or not como_se_exige:
        raise ValueError("Faltan el texto de la regla o cómo se exige")
    reglas = cargar_registro()
    rid = _siguiente_id(reglas)
    titulo = (titulo or texto).strip()
    if len(titulo) > 80:
        titulo = titulo[:77] + "…"
    fecha = datetime.now().astimezone().strftime("%Y-%m-%d")
    entrada = {
        "id": rid,
        "titulo": titulo,
        "fecha": fecha,
        "origen": inc.get("id"),
        "regla": texto,
        "como_se_exige": como_se_exige,
        "comprobador": None,
        "activa": True,
        "fases": None,
    }
    reglas.append(entrada)
    ARCHIVO_JSON.parent.mkdir(parents=True, exist_ok=True)
    tmp = ARCHIVO_JSON.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"reglas": reglas}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(ARCHIVO_JSON)
    _anexar_markdown(entrada, inc)
    _anexar_test_regresion(entrada, inc)
    return entrada


def _anexar_markdown(entrada: dict, inc: dict) -> None:
    origen = entrada["origen"] or "incidencia"
    bloque = (
        f"\n## {entrada['id']}. {entrada['titulo']}\n"
        f"- **Fecha:** {entrada['fecha']}\n"
        f"- **Origen:** incidencia {origen}"
        + (f" (vídeo {inc.get('video')}, fase {inc.get('fase')})" if inc.get("video") or inc.get("fase") else "")
        + "\n"
        f"- **Regla:** {entrada['regla']}\n"
        f"- **Cómo se exige:** {entrada['como_se_exige']}\n"
    )
    ARCHIVO_MD.parent.mkdir(parents=True, exist_ok=True)
    if not ARCHIVO_MD.exists():
        ARCHIVO_MD.write_text("# Reglas fijas del sistema\n", encoding="utf-8")
    with open(ARCHIVO_MD, "a", encoding="utf-8") as f:
        f.write(bloque)


def _anexar_test_regresion(entrada: dict, inc: dict) -> None:
    """Añade un test que falla si la regla desaparece del registro o del markdown."""
    rid = entrada["id"]
    stub = f'''    def test_{rid.replace("-", "_").lower()}_sigue_documentada(self):
        """Regla {rid} (incidencia {inc.get("id")}): no borrar sin sustituto."""
        ids = {{r.get("id") for r in reglas.cargar_registro()}}
        self.assertIn({rid!r}, ids)
        md = Path(reglas.ARCHIVO_MD).read_text(encoding="utf-8")
        self.assertIn({rid!r}, md)
        self.assertIn({entrada["regla"]!r}, md)
'''
    if not ARCHIVO_TEST.exists():
        ARCHIVO_TEST.write_text(
            '"""Tests de regresión de las reglas fijas añadidas a partir de incidencias.\n\n'
            "Se generan solos al marcar una incidencia como regla_fija. No los borres a mano.\n"
            '"""\n'
            "import unittest\nfrom pathlib import Path\n\nfrom pipeline import reglas\n\n"
            "class TestReglasGeneradas(unittest.TestCase):\n",
            encoding="utf-8",
        )
    texto = ARCHIVO_TEST.read_text(encoding="utf-8")
    marca = f"def test_{rid.replace('-', '_').lower()}_sigue_documentada("
    if marca in texto:
        return
    if not texto.endswith("\n"):
        texto += "\n"
    ARCHIVO_TEST.write_text(texto + stub, encoding="utf-8")


def texto_fallos(fallos: list[dict]) -> str:
    return "\n".join(f"{f['id']}: {f['mensaje']}" for f in fallos)


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Comprueba las reglas fijas antes de una fase o de publicar.")
    p.add_argument("--fase", help="guion, verificacion, voz, montaje, publicacion…")
    p.add_argument("--carpeta", help="carpeta del vídeo")
    p.add_argument("--listar", action="store_true", help="enseña el registro y no comprueba")
    p.add_argument("--impacto", help="valida una nota de impacto (docs/cambios/…)")
    a = p.parse_args(argv)
    if a.impacto:
        motivo = validar_nota_impacto(a.impacto)
        if motivo:
            print(f"REGLA FIJA R-10: {motivo}", file=sys.stderr)
            return 1
        print(f"Nota de impacto ok: {a.impacto}")
        return 0
    if a.listar:
        for r in cargar_registro():
            estado = "activa" if r.get("activa", True) else "inactiva"
            print(f"{r.get('id')} [{estado}] {r.get('titulo')}  ·  comprobador: {r.get('comprobador') or '—'}")
        return 0
    fallos = comprobar(a.fase, Path(a.carpeta) if a.carpeta else None)
    if not fallos:
        print("Reglas fijas: ok" + (f" (fase {a.fase})" if a.fase else "") + ".")
        return 0
    print("REGLA FIJA: no se sigue.", file=sys.stderr)
    print(texto_fallos(fallos), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
