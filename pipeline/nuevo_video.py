"""Crea la carpeta vacía de un vídeo nuevo (no genera contenido).

python -m pipeline.nuevo_video --canal prueba --titulo "Cómo era vivir siendo verdugo"
"""
import argparse
import sys

from pipeline.canales import CanalInvalido
from pipeline.video import PASOS, RAIZ, crear_carpeta_video


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Crea la carpeta de un vídeo nuevo en salida/<canal>/.")
    p.add_argument("--canal", required=True, help="id del canal (nombre del archivo en canales/ sin .yaml)")
    p.add_argument("--titulo", required=True, help="título del vídeo (entre comillas)")
    args = p.parse_args(argv)
    try:
        carpeta = crear_carpeta_video(args.canal, args.titulo)
    except (CanalInvalido, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    print(f"Carpeta creada: {carpeta.relative_to(RAIZ)}")
    print(f"Pasos pendientes: {', '.join(PASOS)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
