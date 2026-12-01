"""python -m pipeline.guion --canal prueba --titulo "Cómo era vivir siendo verdugo" [--minutos 5]"""
import argparse
import sys

from pipeline.canales import CanalInvalido
from pipeline import cuota
from pipeline.proceso import ReglaRota, anotar_fallo, preparar_fase
from pipeline.guion.claude import ErrorGuion, LimiteClaude
from pipeline.guion.generador import generar_guion
from pipeline.video import RAIZ


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Genera el guion de un vídeo con Claude (sin verificación todavía).")
    p.add_argument("--canal", required=True, help="id del canal (archivo de canales/ sin .yaml)")
    p.add_argument("--titulo", required=True, help="título o idea del vídeo (entre comillas)")
    p.add_argument("--minutos", type=float, help="duración hablada objetivo; si no, la del canal")
    p.add_argument("--carpeta", help="carpeta de vídeo ya creada (si no, se crea una nueva)")
    p.add_argument("--backend", choices=["cli", "api"],
                   help="cli = Claude Code con la suscripción (por defecto); api = API de pago de Anthropic")
    p.add_argument("--modelo", help="modelo de Claude (si no, CLAUDE_MODEL / ANTHROPIC_MODEL de .env)")
    a = p.parse_args(argv)
    try:
        preparar_fase("guion", a.carpeta, backend=a.backend)
        print("Escribiendo el guion con Claude… (puede tardar unos minutos)", flush=True)
        r = generar_guion(a.canal, a.titulo, minutos=a.minutos, carpeta=a.carpeta,
                          modelo=a.modelo, backend=a.backend)
    except LimiteClaude as e:  # límite de uso: pausa (el panel lo reanuda solo cuando se reinicia)
        return cuota.salir(e)
    except (CanalInvalido, ValueError, ErrorGuion, RuntimeError, FileNotFoundError) as e:
        anotar_fallo("guion", a.carpeta, str(e), origen="regla" if isinstance(e, ReglaRota) else "automatico",
                     causa=str(e) if isinstance(e, ReglaRota) else None)
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    except Exception as e:  # errores de la API de Anthropic (clave, red, modelo...)
        anotar_fallo("guion", a.carpeta, f"{type(e).__name__}: {e}", origen="excepcion")
        print(f"ERROR al llamar a Claude ({type(e).__name__}): {e}", file=sys.stderr)
        if "Authentication" in type(e).__name__:
            print("Revisa ANTHROPIC_API_KEY en tu archivo .env.", file=sys.stderr)
        elif "NotFound" in type(e).__name__:
            print("Puede que el modelo no exista: revisa ANTHROPIC_MODEL en .env.", file=sys.stderr)
        return 1
    m = r["meta"]
    print(f"Guion: {r['guion'].relative_to(RAIZ)}")
    coste = m.get("coste_usd_orientativo")
    print(f"Vía: {m['backend']} | modelo: {m['modelo']} | prompt v{m['prompt_version']} | "
          f"{m.get('duracion_s')} s" + (f" | coste orientativo {coste:.3f} USD (no se cobra)" if coste else ""))
    print(f"Palabras: {m['palabras']} (objetivo {m['palabras_objetivo']}) ≈ {m['minutos_estimados']} min")
    pc = m.get("pistola_chejov") or {}
    if pc:
        print(f"Pistola de Chéjov: {pc.get('objeto')}")
    avisos = m["comprobacion_estilo"]["avisos"]
    if avisos:
        print(f"Avisos de estilo ({len(avisos)}):")
        for av in avisos:
            print(f"  - {av}")
    else:
        print("Comprobación de estilo: sin avisos.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
