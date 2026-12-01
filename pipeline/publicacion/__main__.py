"""python -m pipeline.publicacion --carpeta salida/<canal>/<video> [--proveedor-miniatura X] [--confirmar] [--forzar]

Prepara, en la carpeta del vídeo, todo lo que hace falta para subirlo a mano a YouTube (no sube nada):
  1. ficha       06_ficha/   titulo.txt, descripcion.txt, etiquetas.txt   (Claude, suscripción)
  2. miniatura   05_miniatura/miniatura.jpg + 10 variantes por IA en 05_miniatura/variantes_<ia>/ (para elegir)
  3. subtitulos  07_subtitulos/subtitulos.<idioma>.srt / .vtt              (gratis, desde la locución)
Cada paso reutiliza lo que ya esté hecho y siga valiendo (docs/DECISIONES.md). Si uno falla, los demás siguen
cuando pueden (los subtítulos no dependen de la ficha) y al final se resume qué falta.
"""
import argparse
import os
import sys
from pathlib import Path

from pipeline import cuota
from pipeline.proceso import anotar_fallo, preparar_fase
from pipeline.cuota import PausaCuota
from pipeline.ficha.__main__ import mostrar as mostrar_ficha
from pipeline.ficha.generador import generar_ficha
from pipeline.guion.claude import ErrorGuion
from pipeline.miniatura.__main__ import mostrar as mostrar_miniatura
from pipeline.miniatura.generador import generar_miniatura
from pipeline.miniatura.proveedores import ErrorMiniatura, FondoPendiente
from pipeline.subtitulos.__main__ import mostrar as mostrar_subtitulos
from pipeline.subtitulos.generador import generar_subtitulos
from pipeline.video import leer_estado, marcar_pendiente_importar, ruta_legible


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Ficha, miniatura y subtítulos del vídeo, listos para subir a mano.")
    p.add_argument("--carpeta", required=True)
    p.add_argument("--proveedor-miniatura", help="local (gratis), openspeaker, gemini o fal")
    p.add_argument("--confirmar", action="store_true", help="permite gastar en la imagen de la miniatura")
    p.add_argument("--forzar", action="store_true", help="rehace los tres pasos aunque lo guardado valga")
    p.add_argument("--sin-variantes", action="store_true", help="no hace las variantes de la miniatura")
    a = p.parse_args(argv)
    preparar_fase("publicacion", a.carpeta)
    fallos = []
    pausas = []  # límites de cuota: no son fallos, el panel lo reanuda solo
    pendiente_principal = None
    print("== 1/3 Ficha (título, descripción, etiquetas)")
    ficha_ok = False
    try:
        mostrar_ficha(generar_ficha(a.carpeta, forzar=a.forzar))
        ficha_ok = True
    except PausaCuota as e:
        pausas.append(e)
        print(f"PAUSADO: {e}", file=sys.stderr)
    except (ErrorGuion, ValueError, RuntimeError, FileNotFoundError) as e:
        fallos.append(f"ficha: {e}")
        print(f"ERROR: {e}", file=sys.stderr)
    print("\n== 2/3 Miniatura")
    try:
        mostrar_miniatura(generar_miniatura(a.carpeta, proveedor=a.proveedor_miniatura, confirmado=a.confirmar,
                                            forzar=a.forzar))
    except FondoPendiente as e:  # proveedor manual: falta importar el fondo; no es un fallo
        pendiente_principal = e
        print(f"PENDIENTE: {e} (impórtalo y vuelve a lanzar)")
    except (ErrorMiniatura, ValueError, RuntimeError, FileNotFoundError, PermissionError) as e:
        fallos.append(f"miniatura: {e}")
        print(f"ERROR: {e}" + ("" if ficha_ok else " (depende de la ficha)"), file=sys.stderr)
    if not a.sin_variantes:
        from pipeline.miniatura.variantes import generar_todas
        try:
            for prov, r in generar_todas(a.carpeta, confirmado=a.confirmar, forzar=a.forzar).items():
                if r.get("pausa_cuota"):
                    pausas.append(PausaCuota(r["error"], r["pausa_cuota"]["proveedor"], r["pausa_cuota"]["reanudar_en"]))
                    print(f"  variantes {prov}: PAUSADO por cuota ({r['error'][:200]})", file=sys.stderr)
                elif "error" in r:
                    fallos.append(f"variantes {prov}: {r['error']}")
                    print(f"  variantes {prov}: ERROR {r['error']}", file=sys.stderr)
                else:
                    m = r["resultado"]["meta"]
                    hechas = sum(1 for v in m["variantes"] if v.get("archivo"))
                    extra = f", {r['pendientes_importar']} por importar a mano" if r["pendientes_importar"] else ""
                    print(f"  variantes {prov}: {hechas}/{len(m['variantes'])} listas{extra}")
        except PausaCuota as e:
            pausas.append(e)
            print(f"PAUSADO variantes: {e}", file=sys.stderr)
        except (ErrorGuion, ErrorMiniatura, ValueError, RuntimeError, FileNotFoundError) as e:
            fallos.append(f"variantes: {e}")
            print(f"ERROR variantes: {e}", file=sys.stderr)
    pendientes = dict(leer_estado(a.carpeta).get("pendiente_importar") or {})
    if pendiente_principal is None and pendientes.pop("principal", None):
        marcar_pendiente_importar(a.carpeta, pendientes)
    if pendiente_principal is not None:
        dir_importar = Path(os.getenv("MINIATURA_MANUAL_DIR") or Path(a.carpeta) / "05_miniatura" / "importar")
        pendientes["principal"] = {"faltan": 1, "carpeta": ruta_legible(dir_importar), "archivo": "fondo_principal.png"}
        marcar_pendiente_importar(a.carpeta, pendientes)
    print("\n== 3/3 Subtítulos")
    try:
        mostrar_subtitulos(generar_subtitulos(a.carpeta, forzar=a.forzar))
    except (ValueError, RuntimeError, FileNotFoundError) as e:
        fallos.append(f"subtítulos: {e}")
        print(f"ERROR: {e}", file=sys.stderr)
    print()
    if fallos:
        print(f"Falta {len(fallos)} paso(s):")
        for f in fallos:
            print(f"  - {f}")
        try:
            anotar_fallo("publicacion", a.carpeta, " | ".join(fallos), origen="automatico")
        except Exception:  # noqa: BLE001
            pass
        return 1
    if pausas:  # todo lo demás bien: se pausa hasta que se reinicie la cuota más tardía
        horas = [x.reanudar_en for x in pausas if x.reanudar_en]
        e = PausaCuota("; ".join(str(x)[:200] for x in pausas), ",".join(sorted({x.proveedor for x in pausas})),
                       max(horas) if horas else None)
        return cuota.salir(e)
    if leer_estado(a.carpeta).get("pendiente_importar"):
        print("Falta importar imágenes a mano (ver arriba); después vuelve a lanzarlo y se completa.")
    else:
        print("Todo listo para revisar y subir a mano.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
