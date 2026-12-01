"""python -m pipeline.ficha --carpeta salida/<canal>/<video> [--forzar]"""
import argparse
import sys

from pipeline.ficha.generador import generar_ficha
from pipeline import cuota
from pipeline.guion.claude import ErrorGuion, LimiteClaude
from pipeline.video import ruta_legible


def mostrar(r) -> None:
    m = r["meta"]
    d = r["carpeta"] / "06_ficha"
    if r["reutilizada"]:
        print("Reutilizando la ficha de Claude (mismo guion, misma nota de título, mismo prompt): 0 llamadas a Claude")
    else:
        c = m.get("claude") or {}
        print(f"Ficha escrita por Claude ({c.get('modelo')}, esfuerzo {c.get('esfuerzo')}, {c.get('duracion_s')} s"
              + (f", coste orientativo {c['coste_usd_orientativo']:.3f} USD, no se cobra" if c.get("coste_usd_orientativo") else "") + ")")
    print(f"Título: {m['titulo']}")
    print(f"Etiquetas: {m['num_etiquetas']} · {m['caracteres_etiquetas']}/500 caracteres")
    print(f"Descripción: {m['caracteres_descripcion']} caracteres · {len(m['fuentes'])} fuentes")
    print(f"Miniatura: hook «{m['hook_miniatura']}» (destacada «{m['palabra_destacada']}»)")
    print(f"Archivos: {ruta_legible(d)}/titulo.txt, descripcion.txt, etiquetas.txt")
    for x in m["avisos"]:
        print(f"  AVISO: {x}")


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Título, descripción y etiquetas de YouTube (y textos de la miniatura).")
    p.add_argument("--carpeta", required=True)
    p.add_argument("--forzar", action="store_true", help="vuelve a pedirla a Claude y pisa también los .txt retocados")
    p.add_argument("--modelo")
    a = p.parse_args(argv)
    try:
        mostrar(generar_ficha(a.carpeta, forzar=a.forzar, modelo=a.modelo))
    except LimiteClaude as e:  # límite de uso: pausa (el panel lo reanuda solo cuando se reinicia)
        return cuota.salir(e)
    except (ErrorGuion, ValueError, RuntimeError, FileNotFoundError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
