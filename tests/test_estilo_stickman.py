"""Estilo «stickman»: motor (render pequeño), cámara, texto, música por tema, plan y biblioteca reutilizable."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from estilos.base import EntradaEstilo
from estilos.stickman.motor import biblioteca as bib
from estilos.stickman.motor import camara, musica, render, svg, texto
from estilos.stickman.motor import plan as planmod
from pipeline import estilos

CFG = render.cargar_estilo()
INDICE = bib.cargar_indice()
TIENE_FFMPEG = shutil.which("ffmpeg") is not None


def cfg_pequeno():
    c = json.loads(json.dumps(CFG))
    c["formato"].update({"ancho": 320, "alto": 180, "fps": 10, "preset": "ultrafast"})
    c["cartela"]["tam"] = 24
    c["cartela"]["tam_min"] = 12
    c["subtitulos"]["tam"] = 16
    c["subtitulos"]["contorno_px"] = 2
    c["subtitulos"]["margen_inferior"] = 10
    c["etiqueta"]["tam"] = 14
    return c


def plan_pequeno():
    return {"duracion_s": 2.0, "planos": [
        {"id": 1, "t0": 0.0, "t1": 1.0, "bloque": 1, "escenario": "plaza", "camara": "zoom",
         "encuadre": {"cx": 1300, "ancho": 1920},
         "actores": [{"id": "franz_pie", "x": 1250, "y": 960, "alto": 640, "cara": "serio"}],
         "cartela": {"texto": "Prueba *1578*", "t0": 0.1}, "etiquetas": [{"texto": "Franz", "actor": 0, "t0": 0.1}]},
        {"id": 2, "t0": 1.0, "t1": 2.0, "bloque": 2, "escenario": "mapa_imperio", "camara": "clave", "tipo": "mapa",
         "rotulos": [{"texto": "Núremberg", "punto": "punto_nuremberg"}]},
    ]}


class PruebasEstiloStickman(unittest.TestCase):
    def test_registrado_y_estilo_yaml(self):
        self.assertTrue(hasattr(estilos.cargar_estilo("stickman"), "generar"))
        self.assertEqual(CFG["paleta"]["tinta"], "#030202")
        self.assertEqual(CFG["paleta"]["cara"], "#FCFCFC")
        self.assertEqual(CFG["paleta"]["cara_sombra"], "#D7D6D4")
        self.assertEqual((CFG["trazo"]["primer_plano"], CFG["trazo"]["plano_medio"], CFG["trazo"]["fondo"]), (5, 4, 2))
        self.assertAlmostEqual(CFG["camara"]["zoom"], 1.055)
        self.assertEqual(CFG["canal"]["duracion_objetivo"], "8-12 min")
        self.assertTrue(CFG["subtitulos"]["quemados"])
        self.assertEqual(CFG["canal"]["musica"], "por_tema")

    def test_biblioteca_valida_y_sin_estilos_prohibidos(self):
        self.assertEqual(bib.validar(INDICE), [])
        for a in INDICE:
            if not str(a.get("archivo", "")).endswith(".svg"):
                continue        # hojas e ilustraciones PNG de ChatGPT y fichas solo de texto
            t = (bib.CARPETA / a["archivo"]).read_text(encoding="utf-8")
            self.assertEqual(svg.revisar(t), [], a["id"])
            if a["tipo"] == "personaje":
                self.assertTrue(svg.caras(t), f"{a['id']} sin caras intercambiables")
                self.assertEqual(svg.viewbox(t)[2:], (800.0, 1000.0))

    def test_con_cara_deja_solo_una_visible(self):
        t = (bib.CARPETA / "personajes/franz_pie.svg").read_text(encoding="utf-8")
        s = svg.con_cara(t, "triste")
        self.assertIn('id="cara_triste">', s.replace('id="cara_triste" ', 'id="cara_triste">'))
        self.assertEqual(s.count('display="none"'), len(svg.caras(t)) - 1)

    def test_camara_zoom_en_s_hasta_el_70(self):
        c = camara.Camara(cx0=960, cy0=540, ancho=1920)
        w = lambda u: 1920 / (c.ventana(u)[2] - c.ventana(u)[0])
        self.assertAlmostEqual(w(0), 1.0)
        self.assertAlmostEqual(w(0.7), 1.055, places=4)
        self.assertAlmostEqual(w(1.0), 1.055, places=4)
        self.assertAlmostEqual(w(0.35), 1.0275, places=3)       # mitad del recorrido a mitad del tramo
        self.assertLess(w(0.1) - 1, 0.01)                       # arranque suave
        self.assertAlmostEqual(c.quieta_desde(), 0.7)

    def test_camara_no_se_sale_del_escenario(self):
        c = camara.ajustar(camara.Camara(cx0=50, cy0=1000, ancho=1920, zoom_inicio=1.1, zoom=1.0), 3840, 1080)
        for u in (0, 0.5, 1):
            x0, y0, x1, y1 = c.ventana(u)
            self.assertGreaterEqual(x0, -0.01)
            self.assertGreaterEqual(y0, -0.01)
            self.assertLessEqual(y1, 1080.01)

    def test_cartela_y_subtitulo(self):
        a = texto.cartela("Núremberg, *1578*", CFG["cartela"])
        self.assertGreater(a.width, 200)
        px = np.array(a.convert("RGB"))
        self.assertTrue((np.abs(px.astype(int) - [0xB7, 0x32, 0x2B]).sum(axis=2) < 60).any())   # acento rojo
        s = texto.subtitulo("Una frase bastante larga que tiene que partirse en dos líneas para caber en pantalla bien",
                            CFG["subtitulos"])
        self.assertLessEqual(s.width, 1920 * CFG["subtitulos"]["max_ancho"] + 20)
        st = texto.pop(a, 0)
        self.assertIsNotNone(st)
        self.assertGreater(st[0].width, a.width)                # entra al 110 %
        self.assertEqual(texto.pop(a, 10)[0].size, a.size)

    def test_mood_por_tema(self):
        moods = CFG["musica"]["moods"]
        self.assertEqual(musica.elegir_mood("La vida del verdugo en la Edad Media", moods)[0], "medieval_oscuro")
        self.assertEqual(musica.elegir_mood("Un día en una legión romana antes de la batalla", moods)[0], "epico_antiguo")
        self.assertEqual(musica.elegir_mood("texto sin pistas", moods, "misterio")[0], "misterio")

    def test_musica_determinista_y_sin_saturar(self):
        m = CFG["musica"]["moods"]["medieval_oscuro"]
        a = musica.sintetizar(6, m, "x")
        b = musica.sintetizar(6, m, "x")
        self.assertEqual(a.shape, (6 * musica.SR, 2))
        self.assertTrue(np.array_equal(a, b))
        self.assertLessEqual(float(np.abs(a).max()), 0.9)
        self.assertGreater(float(np.abs(a).mean()), 0.01)

    def test_srt_recorte(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.srt"
            p.write_text("1\n00:00:01,000 --> 00:00:02,500\nHola\n\n2\n00:00:09,000 --> 00:00:11,000\nFin\n", encoding="utf-8")
            subs = render.leer_srt(p)
            self.assertEqual(subs[0], (1.0, 2.5, "Hola"))
            self.assertEqual(render.recortar_subtitulos(subs, 0, 10), [(1.0, 2.5, "Hola"), (9.0, 10.0, "Fin")])

    def test_plan_valida_y_planificador(self):
        self.assertEqual(planmod.validar(plan_pequeno(), INDICE, CFG), [])
        malo = plan_pequeno()
        malo["planos"][1]["t0"] = 1.5
        malo["planos"][0]["actores"][0]["id"] = "no_existe"
        errores = planmod.validar(malo, INDICE, CFG)
        self.assertTrue(any("hueco" in e for e in errores))
        self.assertTrue(any("no_existe" in e for e in errores))
        subs = [(i * 2.0, i * 2.0 + 1.8, f"frase {i} sobre el verdugo en la plaza") for i in range(12)]
        p = planmod.planificar(subs, INDICE, 25.0)
        self.assertEqual(planmod.validar(p, INDICE, CFG), [])
        r = planmod.resumen_ritmo(p)
        self.assertGreaterEqual(r["mediana_s"], 2.5)
        self.assertLessEqual(r["max_s"], 9.5)

    @unittest.skipUnless(TIENE_FFMPEG, "sin ffmpeg")
    def test_render_pequeno(self):
        cfg = cfg_pequeno()
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "v.mp4"
            cap = Path(d) / "c.png"
            m = render.render(plan_pequeno(), out, render.Activos(INDICE), cfg, [(0.2, 1.8, "Subtítulo")], {0.5: cap},
                              procesos=1)
            self.assertEqual(m["fotogramas"], 20)
            self.assertTrue(out.exists() and out.stat().st_size > 1000)
            im = Image.open(cap)
            self.assertEqual(im.size, (320, 180))
            arr = np.array(im)
            self.assertGreater(arr.std(), 20)                    # no es un fotograma vacío
            dur = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                  str(out)], capture_output=True, text=True).stdout
            self.assertAlmostEqual(float(dur), 2.0, delta=0.15)


    @unittest.skipUnless(TIENE_FFMPEG, "sin ffmpeg")
    def test_render_en_paralelo_une_los_tramos(self):
        cfg = cfg_pequeno()
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "v.mp4"
            cap = Path(d) / "c.png"
            m = render.render(plan_pequeno(), out, render.Activos(INDICE), cfg, [], {1.5: cap}, procesos=2)
            self.assertEqual((m["procesos"], m["fotogramas"]), (2, 20))
            self.assertTrue(cap.exists())
            self.assertFalse((Path(d) / "v.tramos").exists())
            n = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                                "stream=nb_read_frames", "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout
            self.assertEqual(int(n), 20)

    def test_repartir_planos(self):
        p = {"planos": [{"t0": i, "t1": i + 1} for i in range(10)]}
        t = render.repartir(p, 3, 30)
        self.assertEqual(t[0][0], 0)
        self.assertEqual(t[-1][1], 10)
        self.assertTrue(all(a[1] == b[0] for a, b in zip(t, t[1:])))
        self.assertEqual(len(t), 3)
        self.assertEqual(render.repartir(p, 50, 30)[-1], (9, 10))

    def test_cartela_no_tapa_caras(self):
        cfg = CFG
        act = render.Activos(INDICE)
        # primer plano centrado: la cartela de la derecha tapa la cara y no hay alternativa → aviso
        p = {"escenario": "plaza", "camara": "zoom", "encuadre": {"cx": 1250, "cy": 430, "ancho": 980},
             "actores": [{"id": "franz_pie", "x": 1250, "y": 990, "alto": 820}], "cartela": {"texto": "x", "pos": "arriba_der"}}
        base = render.fotograma_base(p, act, cfg)
        self.assertEqual(render.posicion_cartela(p, base, 900, 172, 1920), ("arriba_der", True))
        # el sujeto a la izquierda (tercio): la cartela de la derecha queda libre
        p["encuadre"]["cx"] = 1500
        base = render.fotograma_base(p, act, cfg)
        self.assertEqual(render.posicion_cartela(p, base, 900, 172, 1920), ("arriba_der", False))
        # pedida a la izquierda sobre la cara → el motor la mueve a la derecha
        p["cartela"]["pos"] = "arriba_izq"
        self.assertEqual(render.posicion_cartela(p, base, 900, 172, 1920), ("arriba_der", False))


class PruebasBibliotecaReutilizable(unittest.TestCase):
    """Regla de Sergi: antes de crear un activo, buscar en la biblioteca; solo se crea lo que no existe."""

    def test_reutiliza_lo_que_ya_existe(self):
        r = bib.emparejar([bib.Necesidad("personaje", ["verdugo", "capucha roja", "hacha"], "siglo XVI",
                                         "verdugo de pie con hacha")], INDICE)[0]
        self.assertEqual(r.decision, "reutilizar")
        self.assertEqual(r.activo["id"], "franz_pie")

    def test_escenario_parecido_se_reutiliza(self):
        r = bib.emparejar([bib.Necesidad("escenario", ["plaza", "mercado", "ciudad medieval"], "siglo XV",
                                         "plaza de mercado de una ciudad alemana")], INDICE)[0]
        self.assertEqual((r.decision, r.activo["id"]), ("reutilizar", "plaza"))

    def test_crea_lo_que_no_existe(self):
        r = bib.emparejar([bib.Necesidad("personaje", ["astronauta", "traje espacial"], "siglo XX",
                                         "astronauta en la luna")], INDICE)[0]
        self.assertEqual(r.decision, "crear")
        self.assertIsNone(r.activo)

    def test_tipo_distinto_nunca_coincide(self):
        r = bib.emparejar([bib.Necesidad("escenario", ["verdugo", "capucha roja"])], INDICE)[0]
        self.assertNotEqual((r.activo or {}).get("tipo"), "personaje")

    def test_dudoso_lo_decide_el_juez(self):
        activos = [{"id": "taberna", "tipo": "escenario", "archivo": "x", "etiquetas": ["taberna", "interior"],
                    "descripcion": "taberna de madera"}]
        nec = bib.Necesidad("escenario", ["taberna", "puerto", "barco", "muelle"], "", "")
        sin_juez = bib.emparejar([nec], activos, umbral=0.6, umbral_dudoso=0.1)[0]
        self.assertEqual(sin_juez.decision, "dudoso")
        llamadas = []
        con_juez = bib.emparejar([nec], activos, umbral=0.6, umbral_dudoso=0.1,
                                 juez=lambda n, c: llamadas.append(c) or "taberna")[0]
        self.assertEqual((con_juez.decision, con_juez.activo["id"]), ("reutilizar", "taberna"))
        self.assertEqual(len(llamadas), 1)
        rechazo = bib.emparejar([nec], activos, umbral=0.6, umbral_dudoso=0.1, juez=lambda n, c: None)[0]
        self.assertEqual(rechazo.decision, "crear")

    def test_juez_claude_con_llamada_inyectada(self):
        juez = planmod.juez_claude(llamar=lambda s, u, **k: ({"id": "plaza", "motivo": "sirve"}, {}, ""))
        self.assertEqual(juez(bib.Necesidad("escenario", ["calle"]), [{"id": "plaza"}]), "plaza")

    def test_registrar_e_informe(self):
        activos = [dict(a) for a in INDICE]
        n = len(activos)
        bib.registrar(activos, {"id": "galera", "tipo": "escenario", "archivo": "escenarios/galera.svg",
                                "etiquetas": ["barco"]}, video="canal/video2", coste="sesión de Claude")
        self.assertEqual(len(activos), n + 1)
        self.assertEqual(bib.buscar(activos, "galera")["video_origen"], "canal/video2")
        bib.registrar(activos, {"id": "galera", "tipo": "escenario", "archivo": "escenarios/galera.svg",
                                "etiquetas": ["barco", "remos"]})
        self.assertEqual(len(activos), n + 1)                    # no duplica
        inf = bib.informe_uso(["plaza", "franz_pie", "galera", "plaza"], ["galera"], activos)
        self.assertEqual((inf["n_reutilizados"], inf["n_creados"]), (2, 1))
        with tempfile.TemporaryDirectory() as d:
            j, md = bib.guardar_informe(Path(d), inf)
            self.assertIn("Reutilizados de la biblioteca: **2**", md.read_text(encoding="utf-8"))

    def test_indice_ida_y_vuelta(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "indice.yaml"
            bib.guardar_indice(INDICE, ruta)
            self.assertEqual(bib.cargar_indice(ruta), INDICE)


if __name__ == "__main__":
    unittest.main()
