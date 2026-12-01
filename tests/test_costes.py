"""Pruebas del desglose de costes por vídeo (pipeline/costes.py). Sin llamadas reales.

python -m unittest tests.test_costes -v
"""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import pipeline.video as video
from pipeline import costes


def escribir(ruta: Path, datos: dict):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(datos), encoding="utf-8")


class TestCostes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.salida = Path(self.tmp.name) / "salida"
        self.p = [mock.patch.object(video, "CARPETA_SALIDA", self.salida),
                  mock.patch.dict("os.environ", {"USD_EUR": "0.9", "OPENSPEAKER_EUR_POR_CREDITO": ""})]
        for p in self.p:
            p.start()
        self.c = video.crear_carpeta_video("prueba", "Coste de prueba")

    def tearDown(self):
        for p in reversed(self.p):
            p.stop()
        self.tmp.cleanup()

    def preparar(self, reutilizada=False):
        c = self.c
        escribir(c / "01_guion" / "guion_meta.json", {"backend": "cli (Claude Code, suscripción)", "modelo": "m",
                                                      "coste_usd_orientativo": 0.09, "turnos": 2,
                                                      "tokens_entrada": 1200, "tokens_salida": 900})
        loc = {"caracteres": 1000, "intentos": [
            {"intento": 1, "ok": False, "creditos_gastados": 1300, "trozos": []},
            {"intento": 2, "ok": True, "trozos": [{"caracteres": 1000}]}]}  # sin medida -> estimado
        if reutilizada:
            loc["reutilizaciones"] = ["2026-12-01T10:00:00+01:00"]
        escribir(c / "02_audio" / "locucion.json", loc)
        escribir(c / "05_miniatura" / "miniatura.json", {"proveedor": "grok", "de_pago": True, "fondo": {"info": {
            "proveedor": "grok", "coste": 0.04, "unidad": "USD (precio de lista)", "modelo": "grok-imagine-image-2.0",
            "reutilizado": reutilizada}}})
        escribir(c / "05_miniatura" / "variantes_chatgpt" / "variantes.json", {"proveedor": "chatgpt", "variantes": [
            {"n": i, "archivo": f"m{i}.jpg", "coste": 0} for i in range(3)]})
        escribir(c / "07_subtitulos" / "subtitulos.json", {"subtitulos": 40, "coste": 0})

    def test_desglose_por_fase_y_total(self):
        self.preparar()
        d = costes.calcular(self.c)
        f = d["fases"]
        self.assertEqual(f["guion"]["lineas"][0]["tipo"], costes.SUSCRIPCION)
        self.assertIn("1.200 tokens", f["guion"]["lineas"][0]["unidades"])
        self.assertEqual(f["voz"]["creditos_ai33"], 1300 + 1290)  # medido + estimado (1,29/carácter)
        self.assertTrue(f["voz"]["lineas"][1]["estimado"])
        self.assertIsNone(f["voz"]["lineas"][0]["coste_eur"])  # sin precio por crédito: no se inventa
        self.assertAlmostEqual(f["miniatura_ficha"]["total_eur"], 0.036)  # 0,04 $ * 0,9
        self.assertEqual(f["montaje"]["lineas"], [])
        self.assertAlmostEqual(d["total"]["total_eur"], 0.036)
        with mock.patch.dict("os.environ", {"OPENSPEAKER_EUR_POR_CREDITO": "0.00001"}):
            self.assertAlmostEqual(costes.calcular(self.c)["fases"]["voz"]["total_eur"], 0.0259)

    def test_relanzar_no_cuenta_dos_veces_y_guarda_historial(self):
        self.preparar()
        d1 = costes.actualizar(self.c)
        self.assertTrue((self.c / "costes.md").exists())
        self.preparar(reutilizada=True)  # segunda pasada: todo reutilizado
        d2 = costes.actualizar(self.c)
        self.assertAlmostEqual(d1["total"]["total_eur"], d2["total"]["total_eur"])
        self.assertEqual(d1["total"]["creditos_ai33"], d2["total"]["creditos_ai33"])
        tipos = [l["tipo"] for l in d2["fases"]["voz"]["lineas"]]
        self.assertIn(costes.REUTILIZADO, tipos)
        guardado = json.loads((self.c / "costes.json").read_text(encoding="utf-8"))
        fases_hist = [h["fase"] for h in guardado["historial"]]
        self.assertEqual(fases_hist.count("voz"), 2)        # cambió (reutilización): nueva entrada
        self.assertEqual(fases_hist.count("subtitulos"), 1)  # no cambió: sin entrada nueva
        costes.actualizar(self.c)
        self.assertEqual(len(json.loads((self.c / "costes.json").read_text())["historial"]), len(fases_hist))

    def test_marcar_paso_actualiza_costes(self):
        self.preparar()
        video.marcar_paso(self.c, "subtitulos")
        self.assertIn("Subtítulos", (self.c / "costes.md").read_text(encoding="utf-8"))

    def test_cli_ultimo_video(self):
        self.preparar()
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            self.assertEqual(costes.main([]), 0)
        self.assertIn("Coste del vídeo: Coste de prueba", out.getvalue())
        self.assertIn("Total:", out.getvalue())
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(costes.main(["--canal", "no-existe"]), 1)


if __name__ == "__main__":
    unittest.main()
