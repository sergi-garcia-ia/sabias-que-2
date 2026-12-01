"""python -m pipeline.voz --carpeta salida/<canal>/<video> [--estimar | --confirmar] [--forzar]
   python -m pipeline.voz --voces [--idioma es] [--acento peninsular] [--genero male]"""
import argparse
import sys

from pipeline.video import RAIZ
from pipeline import cuota
from pipeline.proceso import ReglaRota, anotar_calidad, anotar_fallo, preparar_fase
from pipeline.cuota import PausaCuota
from pipeline.voz.locutor import LocucionFallida, estimar, generar_locucion
from pipeline.voz.openspeaker import ClienteOpenSpeaker, ErrorOpenSpeaker


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Locución del guion con OpenSpeaker (ai33) y control de calidad.")
    p.add_argument("--carpeta", help="carpeta del vídeo (salida/<canal>/<fecha>_<titulo>)")
    p.add_argument("--estimar", action="store_true", help="solo calcula caracteres, duración y créditos (no gasta)")
    p.add_argument("--confirmar", action="store_true", help="genera de verdad (gasta créditos de OpenSpeaker)")
    p.add_argument("--forzar", action="store_true",
                   help="regenera aunque haya una locución válida (gasta; necesita --confirmar). La anterior se guarda como *.anterior-<fecha>")
    p.add_argument("--sin-whatsapp", action="store_true", help="si falla, avisar solo por pantalla")
    p.add_argument("--voces", action="store_true", help="lista voces de OpenSpeaker (no gasta)")
    p.add_argument("--idioma", default="es")
    p.add_argument("--acento", help="p. ej. peninsular")
    p.add_argument("--genero", help="male / female")
    a = p.parse_args(argv)
    try:
        if a.voces:
            filtros = {"language": a.idioma, "page_size": 100}
            if a.genero:
                filtros["gender"] = a.genero
            voces = ClienteOpenSpeaker().voces(**filtros)
            for v in voces:
                if a.acento and v.get("accent") != a.acento:
                    continue
                print(f"{v['voice_id']}  |  {v['name']}  |  {v.get('locale')} {v.get('accent')} {v.get('age')}  |  "
                      f"{', '.join(v.get('use_cases') or [])}")
            return 0
        if not a.carpeta:
            p.error("falta --carpeta (o --voces)")
        preparar_fase("voz", a.carpeta, confirmado=a.confirmar, gastar_ai33=bool(a.confirmar))
        e = estimar(a.carpeta)
        print(f"Texto: {e['origen']} | {e['caracteres']} caracteres, {e['palabras']} palabras, {e['trozos']} trozo(s)")
        print(f"Voz: {e['voz']['voice_id']} ({e['voz']['modelo']}, velocidad {e['voz']['velocidad']})")
        reutilizar = e["reutilizable"] and not a.forzar
        if not reutilizar:
            print(f"Duración estimada: ~{e['duracion_estimada_s'] / 60:.1f} min | créditos estimados: "
                  f"~{e['creditos_por_intento']} por intento, máximo ~{e['creditos_maximo']} con el reintento")
        for x in e["avisos"]:
            print(f"AVISO: {x}")
        if reutilizar:
            print("Hay una locución válida para este texto y esta voz: se reutiliza (0 créditos).")
        elif e["hay_anterior"] or a.forzar:
            motivos = ["se ha pedido --forzar"] if a.forzar else e["motivos_regenerar"]
            print("Hay que generar una locución nueva: " + "; ".join(motivos))
        if a.estimar:
            return 0
        if not reutilizar and not a.confirmar:
            print("\nNo se ha generado nada. Para generar (gasta créditos) añade --confirmar.")
            return 0
        if not reutilizar:
            print("Generando la locución con OpenSpeaker…", flush=True)
        r = generar_locucion(a.carpeta, confirmado=a.confirmar, avisar_whatsapp=not a.sin_whatsapp, forzar=a.forzar)
    except LocucionFallida as e:
        anotar_calidad("voz", a.carpeta,
                       "Que la locución pase el control de calidad (silencios, duración, transcripción).",
                       str(e))
        return 3
    except PausaCuota as e:  # cuota/conexión: pausa; al relanzar sigue desde el último trozo guardado
        return cuota.salir(e)
    except (ErrorOpenSpeaker, ValueError, RuntimeError, FileNotFoundError, PermissionError) as e:
        anotar_fallo("voz", a.carpeta, str(e),
                     origen="regla" if isinstance(e, ReglaRota) else "automatico",
                     causa=str(e) if isinstance(e, ReglaRota) else None)
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    if r["reutilizada"]:
        m = r["meta"]
        print(f"Reutilizando locución válida (0 créditos): {r['audio'].relative_to(RAIZ)}")
        print(f"Generada el {m.get('generado')} | duración {m.get('duracion_s', 0) / 60:.2f} min | "
              f"sha256 {m['huella']['sha256'][:12]}… comprobado")
        return 0
    m = r["meta"]
    ult = m["intentos"][-1]
    print(f"Locución aceptada: {r['audio'].relative_to(RAIZ)}")
    print(f"Duración {m['duracion_s'] / 60:.2f} min | intentos {len(m['intentos'])} | créditos gastados "
          f"{m['creditos_gastados_total']} | quedan {m['creditos_restantes']}")
    md = ult["medidas"]
    print(f"Control: silencio inicio {md['silencio_inicio_s']} s, final {md['silencio_final_s']} s, pausa interna máx "
          f"{md['pausa_interna_max_s']} s, duración {md['desvio_duracion']:+.0%} sobre lo esperado"
          + (f", transcripción {md['transcripcion']['cobertura']:.0%} del texto" if md.get("transcripcion") else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
