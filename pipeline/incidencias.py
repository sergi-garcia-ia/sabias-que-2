"""Proceso de incidencias: un paso fijo más al hacer cada vídeo.

Cuando un vídeo o una fase no sale como se esperaba (fallo automático, excepción, control de
calidad o un aviso de Sergi desde el panel), se registra aquí ANTES de corregir nada. La causa
hay que escribirla primero: mientras falte, la incidencia sigue «abierta» y no puede pasar a
«en_arreglo». Luego se decide si el fallo fue puntual o una regla fija (docs/REGLAS_FIJAS.md).

Cada incidencia vive en <vídeo>/incidencias/<id>.json. El índice global (una línea por alta o
cambio) está en salida/incidencias.jsonl. Si no hay carpeta de vídeo (un proceso suelto), se
guarda en salida/incidencias/<id>.json.

    python -m pipeline.incidencias listar
    python -m pipeline.incidencias informar --video prueba/2026-12-01_titulo --fase guion \\
        --esperado "..." --ocurrido "..." --momento "paso guion, 19:22"
"""
from __future__ import annotations

import argparse
import json
import re
import secrets
import sys
from datetime import datetime
from pathlib import Path

import pipeline.video as video

ESTADOS = ("abierta", "en_arreglo", "cerrada")
DECISIONES = ("puntual", "regla_fija")
ORIGENES = ("automatico", "excepcion", "calidad", "panel", "regla")
FASES = ("guion", "verificacion", "voz", "montaje", "publicacion", "otro")

# Nombres y trozos que no deben quedar en el extracto del log ni en el JSON.
_SECRETOS_RE = re.compile(
    r"(?i)((?:(?:anthropic_|openai_|openspeaker_|xi[_-]?|xai[_-]?|github_)?"
    r"(?:api[_-]?key|oauth[_-]?token|access[_-]?token|secret|password|passwd|authorization)"
    r"|bearer|token|clave)['\"\s]*[=:]\s*)([^\s\"']+)"
)
_TOKEN_SUELTO_RE = re.compile(
    r"\b(sk-ant-api[0-9]{2}-[A-Za-z0-9_-]{8,}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|"
    r"github_pat_[A-Za-z0-9_]{20,}|xai-[A-Za-z0-9]{20,})\b"
)


def _ahora() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def redactar(texto: str | None, maximo: int = 4000) -> str:
    """Quita claves y tokens de un trozo de log antes de guardarlo."""
    t = texto or ""
    t = _SECRETOS_RE.sub(r"\1[REDACTADO]", t)
    t = _TOKEN_SUELTO_RE.sub("[REDACTADO]", t)
    t = t.replace("\x00", "")
    if len(t) > maximo:
        t = t[:maximo] + "\n…"
    return t


def indice_global() -> Path:
    return Path(video.CARPETA_SALIDA) / "incidencias.jsonl"


def _dir_video(carpeta: Path | None) -> Path:
    if carpeta is not None:
        return Path(carpeta) / "incidencias"
    return Path(video.CARPETA_SALIDA) / "incidencias"


def nuevo_id(cuando: datetime | None = None) -> str:
    cuando = cuando or datetime.now().astimezone()
    return f"inc-{cuando.strftime('%Y%m%dT%H%M%S')}-{secrets.token_hex(4)}"


def _momento(fase: str | None, paso: str | None = None, plano=None,
             marca_tiempo: str | None = None, hora_log: str | None = None,
             texto: str | None = None) -> dict:
    return {
        "fase": fase,
        "paso": paso or fase,
        "plano": plano,
        "marca_tiempo": marca_tiempo,
        "hora_log": hora_log or _ahora(),
        "texto": (texto or "").strip() or None,
    }


def _ruta_legible(carpeta: Path | None) -> str | None:
    if carpeta is None:
        return None
    try:
        return str(Path(carpeta).resolve().relative_to(Path(video.CARPETA_SALIDA).resolve()))
    except ValueError:
        return f"{Path(carpeta).parent.name}/{Path(carpeta).name}"


def _meta_video(carpeta: Path | None) -> dict:
    if carpeta is None:
        return {"canal": None, "titulo": None, "video": None}
    try:
        est = video.leer_estado(carpeta)
        return {"canal": est.get("canal"), "titulo": est.get("titulo"),
                "video": _ruta_legible(carpeta)}
    except (OSError, ValueError, FileNotFoundError):
        return {"canal": Path(carpeta).parent.name, "titulo": Path(carpeta).name,
                "video": _ruta_legible(carpeta)}


def _escribir(ruta: Path, datos: dict) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(ruta.suffix + ".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(ruta)


def _anotar_indice(inc: dict, evento: str) -> None:
    linea = {
        "evento": evento,
        "id": inc["id"],
        "video": inc.get("video"),
        "canal": inc.get("canal"),
        "titulo": inc.get("titulo"),
        "fase": inc.get("fase"),
        "estado": inc.get("estado"),
        "origen": inc.get("origen"),
        "decision": inc.get("decision"),
        "archivo": inc.get("archivo"),
        "cuando": _ahora(),
    }
    ruta = indice_global()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with open(ruta, "a", encoding="utf-8") as f:
        f.write(json.dumps(linea, ensure_ascii=False) + "\n")


def ruta_de(inc_id: str, carpeta: Path | None = None) -> Path | None:
    """Ruta del JSON de una incidencia, o None si no está."""
    if carpeta is not None:
        p = _dir_video(carpeta) / f"{inc_id}.json"
        return p if p.is_file() else None
    # Primero el índice (más rápido) y luego un recorrido de salida/.
    visto = set()
    ruta_idx = indice_global()
    if ruta_idx.is_file():
        for linea in ruta_idx.read_text(encoding="utf-8").splitlines():
            if not linea.strip():
                continue
            try:
                d = json.loads(linea)
            except ValueError:
                continue
            if d.get("id") != inc_id or not d.get("archivo"):
                continue
            p = Path(d["archivo"])
            if not p.is_absolute():
                p = Path(video.RAIZ) / p
            if p.is_file():
                return p
    raiz = Path(video.CARPETA_SALIDA)
    for p in list(raiz.glob("*/*/incidencias/*.json")) + list((raiz / "incidencias").glob("*.json")):
        if p.stem == inc_id and p.resolve() not in visto:
            return p
    return None


def leer(inc_id: str, carpeta: Path | None = None) -> dict:
    p = ruta_de(inc_id, carpeta)
    if p is None:
        raise FileNotFoundError(f"No hay una incidencia «{inc_id}»")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _relativa(ruta: Path) -> str:
    try:
        return str(ruta.resolve().relative_to(video.RAIZ))
    except ValueError:
        return str(ruta)


def registrar(esperado: str, ocurrido: str, *, carpeta: Path | None = None,
              proceso: str | None = None, fase: str | None = None, paso: str | None = None,
              plano=None, marca_tiempo: str | None = None, momento_texto: str | None = None,
              extracto_log: str | None = None, origen: str = "automatico",
              causa: str | None = None) -> dict:
    """Crea una incidencia «abierta». `causa` solo se rellena si ya se conoce (p. ej. una regla rota)."""
    esperado, ocurrido = (esperado or "").strip(), (ocurrido or "").strip()
    if not esperado or not ocurrido:
        raise ValueError("Hay que decir qué se esperaba y qué ha pasado")
    if origen not in ORIGENES:
        raise ValueError(f"Origen «{origen}» no válido; usa: {', '.join(ORIGENES)}")
    meta = _meta_video(carpeta)
    inc_id = nuevo_id()
    destino = _dir_video(carpeta) / f"{inc_id}.json"
    inc = {
        "id": inc_id,
        "video": meta["video"],
        "canal": meta["canal"],
        "titulo": meta["titulo"],
        "proceso": (proceso or (meta["titulo"] or fase or "proceso")).strip(),
        "fase": fase,
        "esperado": esperado,
        "ocurrido": ocurrido,
        "momento": _momento(fase, paso, plano, marca_tiempo, texto=momento_texto),
        "extracto_log": redactar(extracto_log),
        "origen": origen,
        "estado": "abierta",
        "causa": (causa or "").strip() or None,
        "decision": None,
        "regla": None,
        "creado": _ahora(),
        "actualizado": _ahora(),
        "archivo": _relativa(destino),
    }
    _escribir(destino, inc)
    _anotar_indice(inc, "alta")
    return inc


def registrar_fallo(carpeta: Path | None, fase: str, motivo: str, *,
                    origen: str = "automatico", extracto_log: str | None = None,
                    plano=None, marca_tiempo: str | None = None, causa: str | None = None) -> dict:
    """Alta automática cuando un paso falla o salta una excepción."""
    nombre = {"guion": "el guion", "verificacion": "la verificación", "voz": "la voz",
              "montaje": "el montaje", "publicacion": "la publicación"}.get(fase, f"el paso «{fase}»")
    return registrar(
        esperado=f"Que {nombre} termine bien y quede marcado como hecho.",
        ocurrido=(motivo or "falló sin más detalle").strip()[:2000],
        carpeta=carpeta, proceso=None, fase=fase, paso=fase, plano=plano,
        marca_tiempo=marca_tiempo, extracto_log=extracto_log, origen=origen, causa=causa,
    )


def extracto_de_log(carpeta: Path | None, lineas: int = 40) -> str:
    if carpeta is None:
        return ""
    ruta = Path(carpeta) / "panel.log"
    if not ruta.is_file():
        return ""
    try:
        trozos = ruta.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return redactar("\n".join(trozos[-lineas:]))


def listar(*, estado: str | None = None, carpeta: Path | None = None) -> list[dict]:
    """Incidencias, la más reciente primero. Si se pasa carpeta, solo las de ese vídeo."""
    found: dict[str, Path] = {}
    raiz = Path(video.CARPETA_SALIDA)
    rutas = list(raiz.glob("*/*/incidencias/*.json")) + list((raiz / "incidencias").glob("*.json"))
    if carpeta is not None:
        rutas = list(_dir_video(carpeta).glob("*.json"))
    for p in rutas:
        if p.name.endswith(".tmp") or p.stem.startswith("."):
            continue
        found[p.stem] = p
    out = []
    for p in found.values():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if estado and d.get("estado") != estado:
            continue
        out.append(d)
    out.sort(key=lambda d: d.get("creado") or "", reverse=True)
    return out


def abiertas(carpeta: Path | None = None) -> list[dict]:
    return listar(estado="abierta", carpeta=carpeta)


def _guardar(inc: dict) -> dict:
    archivo = inc.get("archivo")
    if not archivo:
        raise ValueError(f"La incidencia {inc.get('id')} no tiene archivo")
    ruta = Path(archivo)
    if not ruta.is_absolute():
        ruta = Path(video.RAIZ) / ruta
    inc["actualizado"] = _ahora()
    inc["archivo"] = _relativa(ruta)
    _escribir(ruta, inc)
    return inc


def poner_causa(inc_id: str, causa: str, carpeta: Path | None = None) -> dict:
    inc = leer(inc_id, carpeta)
    causa = (causa or "").strip()
    if not causa:
        raise ValueError("La causa no puede estar vacía")
    inc["causa"] = causa
    _guardar(inc)
    _anotar_indice(inc, "causa")
    return inc


def puede_pasar_a_arreglo(inc: dict) -> bool:
    return bool((inc.get("causa") or "").strip()) and inc.get("estado") == "abierta"


def pasar_a_arreglo(inc_id: str, carpeta: Path | None = None) -> dict:
    """Pasa a «en_arreglo» (el estado 'fix'). Exige causa; si falta, sigue «abierta»."""
    inc = leer(inc_id, carpeta)
    if inc.get("estado") == "cerrada":
        raise ValueError("Esa incidencia ya está cerrada")
    if inc.get("estado") == "en_arreglo":
        return inc
    if not (inc.get("causa") or "").strip():
        raise ValueError("Antes de corregir hay que explicar la causa. La incidencia sigue abierta.")
    inc["estado"] = "en_arreglo"
    _guardar(inc)
    _anotar_indice(inc, "en_arreglo")
    return inc


def decidir(inc_id: str, decision: str, *, regla: str | None = None,
            como_se_exige: str | None = None, titulo: str | None = None,
            carpeta: Path | None = None) -> dict:
    """puntual o regla_fija. Si es regla fija, se añade a docs/REGLAS_FIJAS.md y al registro."""
    inc = leer(inc_id, carpeta)
    if decision not in DECISIONES:
        raise ValueError(f"La decisión tiene que ser {' o '.join(DECISIONES)}")
    inc["decision"] = decision
    if decision == "regla_fija":
        if inc.get("regla") and inc["regla"].get("id"):
            pass  # ya está documentada; no se duplica al guardar otra vez
        else:
            texto = (regla or "").strip()
            exigencia = (como_se_exige or "").strip()
            if not texto or not exigencia:
                raise ValueError("Una regla fija necesita el texto de la regla y cómo se va a exigir")
            from pipeline import reglas
            inc["regla"] = reglas.anadir_desde_incidencia(inc, texto, exigencia, titulo=titulo)
    _guardar(inc)
    _anotar_indice(inc, "decision")
    return inc


def cerrar(inc_id: str, carpeta: Path | None = None) -> dict:
    inc = leer(inc_id, carpeta)
    if not (inc.get("causa") or "").strip():
        raise ValueError("Antes de cerrar hay que explicar la causa.")
    if inc.get("decision") not in DECISIONES:
        raise ValueError("Antes de cerrar hay que decidir si fue puntual o una regla fija.")
    inc["estado"] = "cerrada"
    _guardar(inc)
    _anotar_indice(inc, "cierre")
    return inc


def texto(inc: dict) -> str:
    mom = inc.get("momento") or {}
    partes_m = [x for x in (mom.get("fase") and f"fase {mom['fase']}",
                            mom.get("paso") and f"paso {mom['paso']}",
                            mom.get("plano") is not None and f"plano {mom['plano']}",
                            mom.get("marca_tiempo") and f"t={mom['marca_tiempo']}",
                            mom.get("hora_log")) if x]
    if mom.get("texto"):
        partes_m.append(mom["texto"])
    lineas = [
        f"{inc['id']}  [{inc.get('estado')}]  {inc.get('video') or 'sin vídeo'}  ·  {inc.get('fase') or '?'}",
        f"  Esperado: {inc.get('esperado')}",
        f"  Ocurrido: {inc.get('ocurrido')}",
        f"  Momento: {'; '.join(str(x) for x in partes_m) or '—'}",
        f"  Causa: {inc.get('causa') or '(aún no explicada: no se puede pasar a arreglo)'}",
        f"  Decisión: {inc.get('decision') or '(pendiente)'}",
    ]
    if inc.get("regla"):
        r = inc["regla"]
        lineas.append(f"  Regla fija {r.get('id')}: {r.get('titulo') or r.get('regla')}")
    return "\n".join(lineas)


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Incidencias de producción: listar, informar, causa, decisión.")
    sub = p.add_subparsers(dest="orden")

    ls_ = sub.add_parser("listar", help="todas, o solo las abiertas con --abiertas")
    ls_.add_argument("--abiertas", action="store_true")
    ls_.add_argument("--video", help="canal/carpeta")
    ab = sub.add_parser("abiertas", help="solo las que siguen abiertas")
    ab.add_argument("--video", help="canal/carpeta")

    inf = sub.add_parser("informar", help="Sergi (o el panel) informa de un fallo")
    inf.add_argument("--video", help="canal/carpeta del vídeo")
    inf.add_argument("--fase", default="otro")
    inf.add_argument("--esperado", required=True)
    inf.add_argument("--ocurrido", required=True)
    inf.add_argument("--momento", default="")
    inf.add_argument("--plano")
    inf.add_argument("--marca-tiempo", dest="marca_tiempo")

    m = sub.add_parser("mostrar", help="una incidencia")
    m.add_argument("id")

    c = sub.add_parser("causa", help="explica la causa (obligatorio antes de arreglar)")
    c.add_argument("id")
    c.add_argument("texto")

    d = sub.add_parser("decision", help="puntual o regla_fija")
    d.add_argument("id")
    d.add_argument("decision", choices=list(DECISIONES))
    d.add_argument("--regla", help="texto de la regla (si es fija)")
    d.add_argument("--exigencia", help="cómo se exige (si es fija)")
    d.add_argument("--titulo")

    a = sub.add_parser("arreglo", help="pasar a en_arreglo (exige causa)")
    a.add_argument("id")

    z = sub.add_parser("cerrar", help="cerrar (exige causa y decisión)")
    z.add_argument("id")

    args = p.parse_args(argv)
    if not args.orden:
        p.print_help()
        return 0

    def _carpeta(vid):
        if not vid:
            return None
        from panel import cola
        return cola.carpeta_de_id(vid)

    try:
        if args.orden in ("listar", "abiertas"):
            estado = "abierta" if args.orden == "abiertas" or getattr(args, "abiertas", False) else None
            carpeta = _carpeta(getattr(args, "video", None)) if getattr(args, "video", None) else None
            items = listar(estado=estado, carpeta=carpeta)
            if not items:
                print("No hay incidencias" + (" abiertas." if estado else "."))
                return 0
            for inc in items:
                print(texto(inc))
                print()
            return 0
        if args.orden == "informar":
            carpeta = _carpeta(args.video) if args.video else None
            inc = registrar(args.esperado, args.ocurrido, carpeta=carpeta, fase=args.fase,
                            plano=args.plano, marca_tiempo=args.marca_tiempo,
                            momento_texto=args.momento, origen="panel")
            print(texto(inc))
            return 0
        if args.orden == "mostrar":
            print(texto(leer(args.id)))
            return 0
        if args.orden == "causa":
            print(texto(poner_causa(args.id, args.texto)))
            return 0
        if args.orden == "decision":
            print(texto(decidir(args.id, args.decision, regla=args.regla,
                                como_se_exige=args.exigencia, titulo=args.titulo)))
            return 0
        if args.orden == "arreglo":
            print(texto(pasar_a_arreglo(args.id)))
            return 0
        if args.orden == "cerrar":
            print(texto(cerrar(args.id)))
            return 0
    except (ValueError, FileNotFoundError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
