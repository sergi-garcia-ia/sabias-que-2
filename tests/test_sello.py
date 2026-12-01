"""Sello de lacre: parámetros fijos, tiempos, variantes, posición y frecuencia."""
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from estilos.stickman.motor import sello, svg


class PruebasSello(unittest.TestCase):
    def test_constantes_de_la_regla(self):
        self.assertEqual(sello.FPS, 30)
        self.assertAlmostEqual(sello.DURACION_S, 2.5)
        self.assertEqual(sello.ENTRADA_FOTOGRAMAS, 6)
        self.assertEqual(len(sello.ESCALA_ENTRADA), 6)
        self.assertAlmostEqual(sello.ESCALA_ENTRADA[0], 1.40)
        self.assertAlmostEqual(sello.ESCALA_ENTRADA[3], 0.94)  # sobreimpulso (pisa)
        self.assertAlmostEqual(sello.ESCALA_ENTRADA[-1], 1.00)
        self.assertEqual(sello.FOTOGRAMA_GOLPE, 3)
        self.assertEqual(sello.SACUDIDA_FOTOGRAMAS, 3)
        self.assertEqual(len(sello.SACUDIDA_PX), 3)
        self.assertAlmostEqual(sello.SALIDA_S, 0.6)
        self.assertEqual(sello.FOTOGRAMAS_TOTAL, 75)
        self.assertEqual(sello.FOTOGRAMAS_SALIDA, 18)
        self.assertEqual(sello.FOTOGRAMA_SALIDA, 57)
        self.assertAlmostEqual(sello.INTERVALO_MIN_S, 90.0)
        self.assertEqual(sello.VARIANTES, ("mentira", "giro"))
        self.assertEqual(sello.TINTA, "#030202")

    def test_escala_entrada_por_fotograma(self):
        for i, valor in enumerate(sello.ESCALA_ENTRADA):
            self.assertAlmostEqual(sello.escala_entrada(i), valor)
        self.assertAlmostEqual(sello.escala_entrada(6), 1.0)
        self.assertAlmostEqual(sello.escala_entrada(74), 1.0)

    def test_estado_ventana_y_fases(self):
        self.assertFalse(sello.estado(-0.001).visible)
        self.assertFalse(sello.estado(2.5).visible)
        self.assertFalse(sello.estado(3.0).visible)
        e0 = sello.estado(0.0, "mentira")
        self.assertTrue(e0.visible)
        self.assertAlmostEqual(e0.escala, 1.40)
        self.assertFalse(e0.grietas)
        self.assertEqual(e0.sacudida, (0, 0))
        self.assertEqual(e0.progreso_salida, 0.0)

        golpe = sello.estado(sello.FOTOGRAMA_GOLPE / sello.FPS, "mentira")
        self.assertTrue(golpe.grietas)
        self.assertEqual(golpe.sacudida, sello.SACUDIDA_PX[0])
        self.assertAlmostEqual(golpe.escala, 0.94)

        # Giro nunca agrieta, pero sí sacude en el golpe.
        g = sello.estado(sello.FOTOGRAMA_GOLPE / sello.FPS, "giro")
        self.assertFalse(g.grietas)
        self.assertEqual(g.sacudida, sello.SACUDIDA_PX[0])

        # Tras la sacudida, quieto y a escala 1.
        hold = sello.estado(1.0, "mentira")
        self.assertTrue(hold.visible)
        self.assertAlmostEqual(hold.escala, 1.0)
        self.assertEqual(hold.sacudida, (0, 0))
        self.assertTrue(hold.grietas)
        self.assertEqual(hold.progreso_salida, 0.0)

        # La salida ocupa exactamente los últimos 0,6 s.
        ini = sello.estado(1.9, "giro")
        self.assertTrue(ini.visible)
        self.assertAlmostEqual(ini.progreso_salida, 0.0, places=5)
        medio = sello.estado(1.9 + 0.3, "giro")
        self.assertGreater(medio.progreso_salida, 0.4)
        self.assertLess(medio.progreso_salida, 0.6)
        casi = sello.estado(2.5 - 1 / 30, "giro")
        self.assertTrue(casi.visible)
        self.assertGreater(casi.progreso_salida, 0.9)

    def test_svg_sin_texto_ni_estilos_prohibidos(self):
        for v in sello.VARIANTES:
            texto = sello.svg_sello(v)
            self.assertEqual(svg.revisar(texto), [], v)
            self.assertNotIn("<text", texto)
            self.assertNotIn("<text", texto.lower())
            self.assertIn(sello.TINTA, texto)
            self.assertIn(sello.SOMBRA_DURA, texto)
            self.assertIn(sello.COLORES[v]["lacre"], texto)
            self.assertIn(sello.COLORES[v]["lacre_sombra"], texto)
            self.assertIn('id="emblema"', texto)
            self.assertIn(f'id="sello_{v}"', texto)
            # Mentira canónica ya lleva grietas; giro no.
            if v == "mentira":
                self.assertIn('id="grietas"', texto)
                self.assertNotIn('display="none"', texto)
                sin = sello.svg_sello("mentira", grietas=False)
                self.assertIn('display="none"', sin)
            else:
                self.assertIn('display="none"', texto)

    def test_colores_distintos_en_las_dos_variantes(self):
        self.assertNotEqual(sello.COLORES["mentira"]["lacre"], sello.COLORES["giro"]["lacre"])
        # El de mentira es más claro (rojo lacado); el de giro, más oscuro (carmesí).
        def luma(h):
            h = h.lstrip("#")
            r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
            return 0.3 * r + 0.6 * g + 0.1 * b
        self.assertGreater(luma(sello.COLORES["mentira"]["lacre"]), luma(sello.COLORES["giro"]["lacre"]))

    def test_posicion_fija_y_no_tapa_subtitulos(self):
        W, H = 1920, 1080
        self.assertEqual(sello.diametro_px(H), 238)          # 0,22 × 1080
        self.assertEqual(sello.centro_px(W, H), (1574, 734))  # 0,82 × 1920, 0,68 × 1080
        x0, y0, x1, y1 = sello.caja_sello(W, H)
        cx, cy = sello.centro_px(W, H)
        self.assertLess(x0, cx)
        self.assertLess(cx, x1)
        self.assertLess(y0, cy)
        self.assertLess(cy, y1)
        self.assertGreater(x0, W * 2 / 3)                   # tercio derecho
        self.assertFalse(sello.solapa_subtitulos(W, H))
        self.assertLessEqual(y1, sello.margen_subtitulos_superior(H))
        # También a otra resolución, proporcional.
        self.assertFalse(sello.solapa_subtitulos(1280, 720))
        self.assertEqual(sello.diametro_px(720), round(0.22 * 720))

    def test_validar_frecuencia(self):
        bien = [
            {"id": "a", "t0": 10, "sello": "mentira"},
            {"id": "b", "t0": 40, "sello": ""},
            {"id": "c", "t0": 80, "sello": None},
            {"id": "d", "t0": 110, "sello": "giro"},
        ]
        self.assertEqual(sello.validar_frecuencia(bien), [])

        seguidos = [
            {"id": 1, "t0": 0, "sello": "mentira"},
            {"id": 2, "t0": 100, "sello": "giro"},
        ]
        avisos = sello.validar_frecuencia(seguidos)
        self.assertTrue(any("consecutivos" in a for a in avisos), avisos)

        cerca = [
            {"id": "p1", "t0": 0, "sello": "mentira"},
            {"id": "x", "t0": 30, "sello": ""},
            {"id": "p2", "t0": 80, "sello": "giro"},
        ]
        avisos = sello.validar_frecuencia(cerca)
        self.assertTrue(any("80.0 s" in a and "90" in a for a in avisos), avisos)
        self.assertFalse(any("consecutivos" in a for a in avisos))

        raro = [{"id": "z", "t0": 0, "sello": "exclamacion"}]
        avisos = sello.validar_frecuencia(raro)
        self.assertTrue(any("exclamacion" in a for a in avisos), avisos)

        vacios = [{"t0": 0, "sello": "ninguno"}, {"t0": 1, "sello": "  "}]
        self.assertEqual(sello.validar_frecuencia(vacios), [])

    def test_normalizar_variante(self):
        self.assertEqual(sello.normalizar_variante("Mentira"), "mentira")
        with self.assertRaises(ValueError):
            sello.normalizar_variante("otro")

    def test_golpe_determinista_y_corto(self):
        a = sello.sintetizar_golpe("mentira")
        b = sello.sintetizar_golpe("mentira")
        self.assertEqual(a.shape, b.shape)
        self.assertTrue((a == b).all())
        self.assertEqual(a.shape[1], 2)
        self.assertAlmostEqual(a.shape[0] / sello.SR, sello.GOLPE_DUR_S, places=3)
        self.assertLessEqual(float(abs(a).max()), 1.0)
        # Las dos variantes no suenan igual.
        c = sello.sintetizar_golpe("giro")
        self.assertFalse((a == c).all())

    def test_render_png_y_superponer_hold(self):
        for v in sello.VARIANTES:
            im = sello.imagen_sello(v, 200)
            self.assertEqual(im.mode, "RGBA")
            self.assertGreater(im.size[0], 200)  # la sombra suma un margen
            # Hay píxeles del lacre (rojo / carmesí) y tinta, y transparencia alrededor.
            px = list(im.getdata())
            self.assertTrue(any(p[3] == 0 for p in px))
            self.assertTrue(any(p[3] > 200 for p in px))

        fondo = Image.new("RGB", (1920, 1080), "#4A5566")
        hold = sello.superponer(fondo, "mentira", 1.0)
        self.assertEqual(hold.size, (1920, 1080))
        cx, cy = sello.centro_px(1920, 1080)
        # El centro lo cruza la pluma/tinta; el lacre se muestrea en el anillo exterior.
        r, g, b, a = hold.convert("RGBA").getpixel((cx - 100, cy))
        self.assertGreater(r, g + 20)
        self.assertGreater(r, b + 20)
        self.assertEqual(a, 255)
        # Y hay rojo de lacre en la caja del sello.
        x0, y0, x1, y1 = sello.caja_sello(1920, 1080)
        crop = hold.convert("RGB").crop((x0, y0, x1, y1))
        rojos = sum(1 for p in crop.getdata() if p[0] > p[1] + 30 and p[0] > p[2] + 30)
        self.assertGreater(rojos, 500)

        fuera = sello.superponer(fondo, "giro", -0.1)
        self.assertEqual(fuera.convert("RGB").getpixel((cx, cy)), (0x4A, 0x55, 0x66))

    def test_grietas_aparecen_en_el_golpe(self):
        sin = sello.imagen_sello("mentira", 400, grietas=False)
        con = sello.imagen_sello("mentira", 400, grietas=True)
        self.assertEqual(sin.size, con.size)
        diffs = sum(1 for a, b in zip(sin.getdata(), con.getdata()) if a != b)
        self.assertGreater(diffs, 200, f"las grietas apenas se ven ({diffs} px)")
        # Antes del golpe el overlay usa la versión sin grietas.
        self.assertFalse(sello.estado(2 / sello.FPS, "mentira").grietas)
        self.assertTrue(sello.estado(3 / sello.FPS, "mentira").grietas)

    def test_disolver_reduce_alfa(self):
        im = sello.imagen_sello("giro", 180, grietas=False)
        alfa0 = sum(p[3] for p in im.getdata())
        out = sello.disolver_tinta(im, 0.7, semilla=23)
        alfa1 = sum(p[3] for p in out.getdata())
        self.assertLess(alfa1, alfa0 * 0.5)
        mismo = sello.disolver_tinta(im, 0.0, semilla=23)
        self.assertEqual(list(mismo.getdata())[:20], list(im.convert("RGBA").getdata())[:20])

    def test_escribir_activos_en_temporal(self):
        with tempfile.TemporaryDirectory() as tmp:
            rutas = sello.escribir_activos(Path(tmp), diametro_png=120)
            for v in sello.VARIANTES:
                self.assertTrue(rutas[f"{v}.svg"].is_file())
                self.assertTrue(rutas[f"{v}.png"].is_file())
                self.assertTrue(rutas[f"golpe_{v}.wav"].is_file())
                self.assertGreater(rutas[f"{v}.png"].stat().st_size, 100)
                self.assertGreater(rutas[f"golpe_{v}.wav"].stat().st_size, 100)


if __name__ == "__main__":
    unittest.main()
