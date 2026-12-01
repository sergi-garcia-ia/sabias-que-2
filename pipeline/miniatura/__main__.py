"""python -m pipeline.miniatura --carpeta salida/<canal>/<video> [--estimar] [--confirmar] [--forzar]
       [--proveedor P] [--variantes N] [--proveedores a,b,c] [--sin-variantes | --solo-variantes]

Por defecto hace la miniatura principal y, además, N variantes (reglas.miniatura_variantes, 10) con cada IA de
reglas.miniatura_proveedores (grok_imagine_web, chatgpt, nanobanana_flow), cada una con ideas de estilos distintos.
Con --variantes N --proveedor P, solo las variantes de ese proveedor."""
import argparse
import sys

from pipeline.miniatura.generador import generar_miniatura, plan
from pipeline.miniatura.proveedores import ErrorMiniatura
from pipeline.video import ruta_legible


def mostrar(r) -> None:
    m = r["meta"]
    f = m["fondo"]
    if f["info"].get("reutilizado"):
        print(f"Fondo reutilizado ({m['proveedor']}): 0 de coste")
    else:
        print(f"Fondo nuevo con «{m['proveedor']}»: coste {m['coste_esta_vez']} {m.get('unidad_coste') or ''}".rstrip())
    c = m["composicion"] or {}
    print(f"Miniatura: {ruta_legible(r['miniatura'])} ({c.get('ancho')}x{c.get('alto')}, "
          f"{(c.get('bytes') or 0) / 1024:.0f} KB) · texto «{' / '.join(c.get('lineas') or [m['hook']])}»")
    if m.get("aviso"):
        print(f"  AVISO: {m['aviso']}")


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Miniatura del vídeo: fondo + texto grande.")
    p.add_argument("--carpeta", required=True)
    p.add_argument("--proveedor", help="proveedor de la principal (local, grok, chatgpt…); si no, el del canal o MINIATURA_PROVEEDOR")
    p.add_argument("--estimar", action="store_true", help="dice qué haría y cuánto costaría, sin generar")
    p.add_argument("--confirmar", action="store_true", help="permite gastar con un proveedor de pago")
    p.add_argument("--forzar", action="store_true", help="rehace el fondo y la composición aunque sean válidos")
    p.add_argument("--variantes", type=int, metavar="N",
                   help="número de variantes por IA (si no, reglas.miniatura_variantes o 10); con --proveedor, solo esa IA")
    p.add_argument("--proveedores", help="IAs para las variantes, separadas por comas (si no, las del canal)")
    p.add_argument("--sin-variantes", action="store_true", help="solo la miniatura principal")
    p.add_argument("--solo-variantes", action="store_true", help="solo las variantes (no toca la principal)")
    a = p.parse_args(argv)
    try:
        if a.variantes and a.proveedor:
            return _variantes(a)
        codigo = 0
        if not a.solo_variantes:
            codigo = _principal(a)
        if not a.sin_variantes:
            codigo = max(codigo, _todas(a))
        return codigo
    except (ErrorMiniatura, ValueError, RuntimeError, FileNotFoundError, PermissionError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1


def _principal(a) -> int:
    print("== Miniatura principal")
    try:
        pl = plan(a.carpeta, a.proveedor)
        if a.estimar:
            if pl["fondo_reutilizable"] and not a.forzar:
                print(f"Proveedor «{pl['proveedor']}»: el fondo actual vale, se reutilizaría (0 de coste).")
            else:
                print(f"Proveedor «{pl['proveedor']}»: hay que generar el fondo ({'; '.join(pl['motivos_fondo'])}). "
                      f"Coste: {pl['coste_estimado']}.")
            return 0
        mostrar(generar_miniatura(a.carpeta, proveedor=a.proveedor, confirmado=a.confirmar, forzar=a.forzar))
    except (ErrorMiniatura, ValueError, RuntimeError, FileNotFoundError, PermissionError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    return 0


def _todas(a) -> int:
    from pathlib import Path
    from pipeline.miniatura.generador import _canal
    from pipeline.miniatura.variantes import generar_todas, plan_variantes, proveedores_canal, variantes_canal
    from pipeline.video import leer_estado
    canal = _canal(leer_estado(Path(a.carpeta).resolve()))
    n = a.variantes or variantes_canal(canal)
    nombres = [p.strip() for p in a.proveedores.split(",")] if a.proveedores else proveedores_canal(canal)
    print(f"\n== Variantes: {n} por IA con {', '.join(nombres)}")
    if a.estimar:
        for p in nombres:
            pl = plan_variantes(a.carpeta, n, p)
            extra = "" if pl["hay_conceptos"] else " (ideas por proponer: 1 llamada a Claude para todas las IAs)"
            print(f"  {p}: {n if a.forzar else pl['a_generar']} fondos por hacer de {n} · {pl['coste_estimado']} cada uno{extra}")
        return 0
    codigo = 0
    for p, r in generar_todas(a.carpeta, n=n, nombres=nombres, confirmado=a.confirmar, forzar=a.forzar).items():
        if "error" in r:
            print(f"  {p}: ERROR {r['error']}", file=sys.stderr)
            codigo = 1
            continue
        m, d = r["resultado"]["meta"], r["resultado"]["dir"]
        hechas = sum(1 for v in m["variantes"] if v.get("archivo"))
        linea = f"  {p}: {hechas}/{n} listas · coste {m['coste_esta_vez']} · {ruta_legible(d)}/hoja_contactos.jpg"
        if r["pendientes_importar"]:
            prompts = next(d.glob("prompts_*.md"), None)
            linea += (f" · {r['pendientes_importar']} por importar: prompts en {prompts.name if prompts else '?'}, "
                      f"fondos en {d.name}/importar/")
        print(linea)
        if not r["ok"]:
            codigo = 1
    return codigo


def _variantes(a) -> int:
    from pipeline.miniatura.variantes import generar_variantes, plan_variantes
    pl = plan_variantes(a.carpeta, a.variantes, a.proveedor)
    if a.estimar:
        n = a.variantes if a.forzar else pl["a_generar"]
        extra = "" if pl["hay_conceptos"] else " (antes Claude propondría los conceptos: 1 llamada con la suscripción)"
        print(f"Variantes con «{pl['proveedor']}»: {n} fondos por generar de {a.variantes}. "
              f"Coste: {pl['coste_estimado']} cada uno{extra}.")
        return 0
    r = generar_variantes(a.carpeta, a.variantes, proveedor=a.proveedor, confirmado=a.confirmar, forzar=a.forzar)
    m = r["meta"]
    for v in m["variantes"]:
        estado = ("ERROR " + v["error"] if v.get("error") else "por importar" if v.get("pendiente")
                  else "reutilizada" if v.get("reutilizado") else "nueva")
        print(f"{v.get('id') or v['n']:2d}. «{v['hook']}» · {v.get('concepto') or ''} · {estado}")
    print(f"Coste esta vez: {m['coste_esta_vez']} {m.get('unidad_coste') or ''}".rstrip())
    print(f"Carpeta: {ruta_legible(r['dir'])} · hoja de contactos: {r['hoja'].name}")
    return 1 if any(v.get("error") for v in m["variantes"]) else 0


if __name__ == "__main__":
    sys.exit(main())
