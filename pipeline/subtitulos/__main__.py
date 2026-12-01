"""python -m pipeline.subtitulos --carpeta salida/<canal>/<video> [--forzar]"""
import argparse
import sys

from pipeline.subtitulos.generador import generar_subtitulos
from pipeline.video import ruta_legible


def mostrar(r) -> None:
    m = r["meta"]
    print(f"Subtítulos ({m['idioma']}): {ruta_legible(r['srt'])} y .vtt · {m['subtitulos']} bloques · "
          f"{m['emparejadas']:.0%} de palabras emparejadas con el audio · líneas de hasta {m['max_caracteres_linea']} "
          f"caracteres · {m['duracion_min_s']}-{m['duracion_max_s']} s por bloque · 0 de coste")
    for x in m["avisos"]:
        print(f"  AVISO: {x}")


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Subtítulos .srt/.vtt desde los tiempos de la locución.")
    p.add_argument("--carpeta", required=True)
    p.add_argument("--forzar", action="store_true", help="pisa también los subtítulos retocados a mano")
    a = p.parse_args(argv)
    try:
        mostrar(generar_subtitulos(a.carpeta, forzar=a.forzar))
    except (ValueError, RuntimeError, FileNotFoundError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
