"""Estilos visuales guardados (plastilina, tilt_shift): registro, visual.yaml, referencias y uso desde un canal."""
import unittest
from unittest import mock

from PIL import Image

from pipeline import estilos
from pipeline.ficha import generador as ficha


class PruebasEstilosVisuales(unittest.TestCase):
    def test_registrados_y_con_estilo_py(self):
        reg = estilos.registro()
        for nombre in ("plastilina", "tilt_shift"):
            self.assertIn(nombre, reg)
            self.assertTrue(hasattr(estilos.cargar_estilo(nombre), "generar"))

    def test_visual_yaml_completo_y_referencias_existen(self):
        for nombre, ref in (("plastilina", "fondo_21.png"), ("tilt_shift", "fondo_28.png")):
            v = estilos.estilo_visual(nombre)
            self.assertIn("{escena}", v["prompt_base"])
            self.assertEqual(v["proveedor_recomendado"], "nanobanana_flow")
            self.assertEqual(set(v["proveedores_alternativos"]), {"grok", "chatgpt"})
            self.assertTrue(v["negativo"])
            rutas = v["referencias_rutas"]
            self.assertEqual(rutas[0].name, ref)
            with Image.open(rutas[0]) as im:
                self.assertGreater(im.width, im.height)  # 16:9 horizontal

    def test_prompt_escena_generico_16_9_sin_texto(self):
        p = estilos.prompt_escena("plastilina", "a fisherman mending nets in a harbour.")
        self.assertIn("a fisherman mending nets in a harbour,", p)
        self.assertIn("16:9", p)
        self.assertIn("No text", p)
        self.assertNotIn("{escena}", p)
        self.assertNotIn("verdugo", p.lower())
        self.assertIn("Tilt-shift", estilos.prompt_escena("tilt_shift", "a busy port"))

    def test_estilo_sin_visual_devuelve_none_y_desconocido_falla(self):
        self.assertIsNone(estilos.estilo_visual("stickman"))
        with self.assertRaises(ValueError):
            estilos.estilo_visual("no_existe")
        with self.assertRaises(ValueError):
            estilos.prompt_escena("stickman", "x")

    def test_canal_puede_elegirlos(self):
        import yaml
        from pipeline import canales
        with open(canales.CARPETA_CANALES / "prueba.yaml", encoding="utf-8") as f:
            datos = yaml.safe_load(f)
        for nombre in ("plastilina", "tilt_shift"):
            canal = canales.validar_canal(dict(datos, estilo=nombre), "prueba")  # no lanza CanalInvalido
            self.assertEqual(canal["estilo"], nombre)

    def test_la_ficha_usa_el_estilo_visual(self):
        self.assertIn("claymation", ficha._estilo_visual("plastilina"))
        self.assertIn("tilt-shift", ficha._estilo_visual("tilt_shift"))
        self.assertEqual(ficha._estilo_visual("stickman"), ficha.ESTILOS_VISUALES["stickman"])


if __name__ == "__main__":
    unittest.main()
