"""python -m pipeline.verificacion --carpeta salida/<canal>/<carpeta-del-video>"""
import argparse
import sys

from pipeline import cuota
from pipeline.proceso import ReglaRota, anotar_fallo, preparar_fase
from pipeline.guion.claude import ErrorGuion, LimiteClaude
from pipeline.verificacion.verificador import verificar_guion
from pipeline.video import RAIZ


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Verifica con búsquedas web los datos del guion de un vídeo.")
    p.add_argument("--carpeta", required=True, help="carpeta del vídeo (salida/<canal>/<fecha>_<titulo>)")
    p.add_argument("--modelo", help="modelo de Claude (si no, CLAUDE_MODEL de .env)")
    p.add_argument("--esfuerzo", choices=["low", "medium", "high"],
                   help="si no, CLAUDE_VERIF_EFFORT o CLAUDE_EFFORT de .env (low por defecto)")
    p.add_argument("--sin-enlaces", action="store_true", help="no probar los enlaces de las fuentes")
    a = p.parse_args(argv)
    try:
        preparar_fase("verificacion", a.carpeta)
        print("Verificando datos con Claude y búsquedas web… (puede tardar varios minutos)", flush=True)
        r = verificar_guion(a.carpeta, modelo=a.modelo, esfuerzo=a.esfuerzo, revisar_enlaces=not a.sin_enlaces)
    except LimiteClaude as e:  # límite de uso: pausa (el panel lo reanuda solo cuando se reinicia)
        return cuota.salir(e)
    except (ErrorGuion, ValueError, RuntimeError, FileNotFoundError) as e:
        anotar_fallo("verificacion", a.carpeta, str(e),
                     origen="regla" if isinstance(e, ReglaRota) else "automatico",
                     causa=str(e) if isinstance(e, ReglaRota) else None)
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    d, m = r["datos"], r["datos"]["meta"]
    c = m["recuento"]
    print(f"Guion verificado: {r['guion_verificado'].relative_to(RAIZ)}")
    print(f"Informe: {r['informe'].relative_to(RAIZ)}")
    print(f"{sum(c.values())} afirmaciones: {c['verificada']} verificadas, {c['corregida']} corregidas, "
          f"{c['eliminada']} eliminadas | {m['busquedas']} búsquedas | {m['turnos']} turnos | {m['duracion_s']} s"
          + (f" | coste orientativo {m['coste_usd_orientativo']:.3f} USD" if m.get("coste_usd_orientativo") else ""))
    print(f"Palabras: {m['palabras_original']} -> {m['palabras_verificado']} (≈ {m['minutos_estimados']} min)")
    print(f"\nResumen: {d['resumen']}")
    if d.get("titulo_nota"):
        print(f"Título: {d['titulo_nota']} Sugerido: {d.get('titulo_sugerido')}")
    if m["avisos"]:
        print(f"\nAvisos ({len(m['avisos'])}):")
        for x in m["avisos"]:
            print(f"  - {x}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
