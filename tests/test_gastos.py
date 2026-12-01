"""Pruebas del resumen de gasto (7 y 30 días por canal y fase) y de los gastos raros (pipeline/gastos.py).

python -m unittest tests.test_gastos -v
"""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import pipeline.video as video
from pipeline import gastos
from panel import trabajos

AHORA = datetime.now().astimezone()


def escribir(ruta: Path, datos: dict):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(datos), encoding="utf-8")


class TestGastos(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = [mock.patch.object(video, "CARPETA_SALIDA", Path(self.tmp.name) / "salida"),
                  mock.patch.dict("os.environ", {"USD_EUR": "1", "OPENSPEAKER_EUR_POR_CREDITO": ""})]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in reversed(self.p):
            p.stop()
        self.tmp.cleanup()

    def video(self, titulo, hace_dias, creditos=1290, caracteres=1000, rechazado=False, grok_usd=None):
        c = video.crear_carpeta_video("prueba", titulo)
        f = (AHORA - timedelta(days=hace_dias)).isoformat(timespec="seconds")
        intentos = []
        if rechazado:
            intentos.append({"intento": 1, "ok": False, "inicio": f, "creditos_gastados": creditos})
        intentos.append({"intento": len(intentos) + 1, "ok": True, "inicio": f, "creditos_gastados": creditos})
        escribir(c / "02_audio" / "locucion.json", {"caracteres": caracteres, "intentos": intentos})
        if grok_usd is not None:
            escribir(c / "05_miniatura" / "miniatura.json", {"proveedor": "grok", "de_pago": True, "fondo": {
                "info": {"coste": grok_usd, "unidad": "USD (precio de lista)", "modelo": "grok-imagine-image-2.0"},
                "huella": {"fecha": f}}})
        return c

    def test_resumen_7_y_30_dias_por_canal_y_fase(self):
        self.video("reciente", 2, grok_usd=0.04)
        self.video("del mes", 20)
        self.video("antiguo", 45)
        r7, r30 = gastos.resumen(7), gastos.resumen(30)
        self.assertEqual(r7["canales"]["prueba"]["fases"]["voz"]["creditos"], 1290)
        self.assertEqual(r30["canales"]["prueba"]["fases"]["voz"]["creditos"], 2580)  # el de 45 días no cuenta
        self.assertAlmostEqual(r7["canales"]["prueba"]["fases"]["miniatura_ficha"]["eur"], 0.04)
        filas = gastos.tabla([r7, r30])
        self.assertEqual(filas[0], ["Canal", "Fase", "Gasto 7 días", "Gasto 30 días"])
        self.assertIn(["prueba", "Voz", "0,00 € + 1.290 cr. ai33", "0,00 € + 2.580 cr. ai33"], filas)
        out = io.StringIO()
        with redirect_stdout(out):
            gastos.main([])
        self.assertIn("Gasto 7 días", out.getvalue())
        self.assertIn("Gasto 30 días", out.getvalue())

    def test_gastos_raros_y_revisado(self):
        self.video("normal 1", 1)
        self.video("normal 2", 1)
        self.video("normal 3", 1)
        self.video("cara", 1, creditos=4000, caracteres=1000, rechazado=True, grok_usd=0.04)
        motivos = " | ".join(a["motivo"] for a in gastos.anomalias())
        self.assertIn("API de pago de Grok", motivos)
        self.assertIn("no pasó el control de calidad", motivos)
        self.assertIn("créditos por carácter", motivos)
        self.assertIn("mediana", motivos)
        self.assertTrue(all("cara" in a["titulo"] for a in gastos.anomalias()))
        self.assertTrue(gastos.sin_revisar())
        with redirect_stdout(io.StringIO()):
            gastos.main(["--revisado"])
        self.assertEqual(gastos.sin_revisar(), [])

    def test_la_cola_no_empieza_videos_nuevos_con_gastos_sin_revisar(self):
        self.video("cara", 1, grok_usd=0.04)
        llamadas = []
        q = trabajos.ColaTrabajos(ejecutar=lambda paso, c, e, a: (llamadas.append(paso), (False, "x"))[1],
                                  max_paralelo=1)
        nuevo = video.crear_carpeta_video("prueba", "siguiente")
        q.lanzar(nuevo, aprobar_pago=True)
        self.assertTrue(q.esperar())
        self.assertEqual(llamadas, [])  # en pausa
        self.assertTrue(q.resumen()["pausada"])
        gastos.marcar_revisados(a["id"] for a in gastos.sin_revisar())
        q.reanudar()
        self.assertTrue(q.esperar())
        self.assertEqual(llamadas, ["guion"])  # ya sigue (y falla en el guion falso, como se esperaba)


if __name__ == "__main__":
    unittest.main()
