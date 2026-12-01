"""Pruebas del proceso de incidencias (registro, causa antes de arreglar, panel y enganche a la cola).

python -m unittest tests.test_incidencias -v
"""
import json
import os
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

import pipeline.video as video
from panel import cola, servidor, trabajos
from pipeline import incidencias, reglas
from pipeline.guion import claude
from tests.test_panel import PasosFalsos


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.salida = self.root / "salida"
        self.salida.mkdir()
        self.docs = self.root / "docs"
        self.docs.mkdir()
        self.tests_dir = self.root / "tests"
        self.tests_dir.mkdir()
        (self.docs / "REGLAS_FIJAS.md").write_text("# Reglas fijas del sistema\n", encoding="utf-8")
        (self.docs / "reglas_fijas.json").write_text(json.dumps({"reglas": []}), encoding="utf-8")
        self._p = [
            mock.patch.object(video, "CARPETA_SALIDA", self.salida),
            mock.patch.object(claude, "ARCHIVO_USO", self.salida / ".uso_claude.json"),
            mock.patch.object(reglas, "ARCHIVO_MD", self.docs / "REGLAS_FIJAS.md"),
            mock.patch.object(reglas, "ARCHIVO_JSON", self.docs / "reglas_fijas.json"),
            mock.patch.object(reglas, "ARCHIVO_TEST", self.tests_dir / "test_reglas_generadas.py"),
            mock.patch.dict(os.environ, {"CLAUDE_BACKEND": "cli", "STICKMAN_PERFIL": ""}, clear=False),
        ]
        for p in self._p:
            p.start()

    def tearDown(self):
        for p in reversed(self._p):
            p.stop()
        self.tmp.cleanup()

    def nuevo(self, titulo="Cómo era vivir siendo verdugo"):
        return cola.crear_video("prueba", titulo).resolve()


class TestRegistro(Base):
    def test_alta_en_la_carpeta_y_en_el_indice(self):
        c = self.nuevo()
        inc = incidencias.registrar(
            "Que el guion tuviera 8 minutos.",
            "Ha salido de 3 minutos y el cierre no estaba.",
            carpeta=c, fase="guion", paso="guion",
            extracto_log="ANTHROPIC_API_KEY=sk-ant-api03-ABCDEFGH token=secretazo\nfallo",
            origen="panel", momento_texto="tras generar el guion, 19:22",
        )
        self.assertEqual(inc["estado"], "abierta")
        self.assertIsNone(inc["causa"])
        self.assertTrue((c / "incidencias" / f"{inc['id']}.json").is_file())
        lineas = (self.salida / "incidencias.jsonl").read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lineas), 1)
        self.assertEqual(json.loads(lineas[0])["id"], inc["id"])
        self.assertIn("[REDACTADO]", inc["extracto_log"])
        self.assertNotIn("secretazo", inc["extracto_log"])
        self.assertNotIn("sk-ant-api03-ABCDEFGH", inc["extracto_log"])
        self.assertIn(inc["id"], incidencias.texto(incidencias.leer(inc["id"])))

    def test_sin_causa_no_pasa_a_arreglo_ni_se_cierra(self):
        c = self.nuevo()
        inc = incidencias.registrar_fallo(c, "voz", "voz: ERROR simulado")
        with self.assertRaises(ValueError) as cm:
            incidencias.pasar_a_arreglo(inc["id"])
        self.assertIn("causa", str(cm.exception).lower())
        self.assertEqual(incidencias.leer(inc["id"])["estado"], "abierta")
        with self.assertRaises(ValueError):
            incidencias.cerrar(inc["id"])
        incidencias.poner_causa(inc["id"], "El modelo de voz no era el de ai33.")
        with self.assertRaises(ValueError) as cm:
            incidencias.cerrar(inc["id"])
        self.assertIn("decidir", str(cm.exception).lower())
        incidencias.decidir(inc["id"], "puntual")
        arreglada = incidencias.pasar_a_arreglo(inc["id"])
        self.assertEqual(arreglada["estado"], "en_arreglo")
        self.assertEqual(incidencias.cerrar(inc["id"])["estado"], "cerrada")
        self.assertEqual(incidencias.abiertas(), [])

    def test_regla_fija_documenta_y_crea_test_de_regresion(self):
        c = self.nuevo()
        inc = incidencias.registrar("Un plano especial debía usarse una vez.",
                                    "Salió en todos los planos.", carpeta=c, fase="montaje")
        incidencias.poner_causa(inc["id"], "No había una regla que limitara el recurso.")
        out = incidencias.decidir(
            inc["id"], "regla_fija",
            regla="El sello de mentira no puede aparecer más de una vez por bloque.",
            como_se_exige="Contar las apariciones del sello al montar y fallar si se pasa.",
            titulo="Un sello de mentira por bloque",
        )
        self.assertEqual(out["regla"]["id"], "R-01")  # registro aislado, vacío de entrada
        md = (self.docs / "REGLAS_FIJAS.md").read_text(encoding="utf-8")
        self.assertIn("R-01", md)
        self.assertIn(inc["id"], md)
        self.assertIn("El sello de mentira no puede aparecer más de una vez por bloque.", md)
        from datetime import date
        self.assertIn(date.today().isoformat(), md)
        js = json.loads((self.docs / "reglas_fijas.json").read_text(encoding="utf-8"))
        self.assertEqual(js["reglas"][0]["origen"], inc["id"])
        test = (self.tests_dir / "test_reglas_generadas.py").read_text(encoding="utf-8")
        self.assertIn("test_r_01_sigue_documentada", test)
        # Guardar otra vez no duplica
        incidencias.decidir(inc["id"], "regla_fija")
        self.assertEqual(len(json.loads((self.docs / "reglas_fijas.json").read_text(encoding="utf-8"))["reglas"]), 1)

    def test_listar_y_proceso_sin_video(self):
        inc = incidencias.registrar("El panel debía arrancar.", "No arrancó.", fase="otro",
                                    proceso="arranque del panel", origen="panel")
        self.assertTrue((self.salida / "incidencias" / f"{inc['id']}.json").is_file())
        self.assertEqual(len(incidencias.listar()), 1)
        self.assertEqual(len(incidencias.abiertas()), 1)


class TestColaAnota(Base):
    def test_un_paso_que_falla_deja_incidencia_abierta(self):
        pasos = PasosFalsos(fallar={"voz"})
        q = trabajos.ColaTrabajos(ejecutar=pasos, max_paralelo=1, bloqueo=lambda: [])
        c = self.nuevo()
        q.lanzar(c, aprobar_pago=True)
        self.assertTrue(q.esperar())
        self.assertEqual(trabajos.info_panel(c)["estado"], trabajos.ERROR)
        abiertas = incidencias.abiertas(c)
        self.assertEqual(len(abiertas), 1)
        self.assertEqual(abiertas[0]["fase"], "voz")
        self.assertIn("ERROR simulado", abiertas[0]["ocurrido"])
        self.assertEqual(abiertas[0]["estado"], "abierta")
        self.assertIsNone(abiertas[0]["causa"])

    def test_una_regla_rota_impide_el_paso_y_deja_la_causa(self):
        pasos = PasosFalsos()
        q = trabajos.ColaTrabajos(ejecutar=pasos, max_paralelo=1, bloqueo=lambda: [])
        c = self.nuevo()
        with mock.patch("panel.trabajos.preparar_fase", side_effect=reglas.ReglaRota("R-01", "ventana llena")):
            q.lanzar(c, aprobar_pago=False)
            self.assertTrue(q.esperar())
        self.assertEqual(trabajos.info_panel(c)["estado"], trabajos.ERROR)
        self.assertEqual(pasos.llamadas, [])  # no llegó a ejecutarse
        inc = incidencias.abiertas(c)[0]
        self.assertEqual(inc["origen"], "regla")
        self.assertIn("R-01", inc["causa"])


class TestPanel(Base):
    def setUp(self):
        super().setUp()
        self.pasos = PasosFalsos()
        self.q = trabajos.ColaTrabajos(ejecutar=self.pasos, max_paralelo=1, bloqueo=lambda: [])
        self.srv = servidor.crear_servidor(0, self.q)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        super().tearDown()

    def get(self, ruta):
        with urllib.request.urlopen(self.url + ruta) as r:
            return r.read().decode("utf-8")

    def post(self, ruta, datos):
        req = urllib.request.Request(self.url + ruta, data=urllib.parse.urlencode(datos).encode())
        with urllib.request.urlopen(req) as r:
            return r.read().decode("utf-8")

    def test_portada_tiene_formulario_y_muestra_abiertas(self):
        html = self.get("/")
        self.assertIn("Incidencias", html)
        self.assertIn("Informar de una incidencia", html)
        self.assertIn("Qué esperabas", html)
        self.assertIn("No hay incidencias abiertas", html)
        c = self.nuevo()
        inc = incidencias.registrar("Esperaba el sello de giro.", "No salió.", carpeta=c,
                                    fase="montaje", momento_texto="minuto 8, plano 14", origen="panel")
        html = self.get("/")
        self.assertIn(inc["id"], html)
        self.assertIn("falta la causa", html)
        self.assertIn("Esperaba el sello de giro", html)
        self.assertIn("minuto 8, plano 14", html)
        self.assertNotIn("KEY", html)

    def test_informar_y_bloqueo_de_arreglo_sin_causa(self):
        c = self.nuevo()
        vid = cola.id_video(c)
        html = self.post("/incidencias", {
            "video": vid, "fase": "verificacion",
            "esperado": "Que todas las afirmaciones se verificaran.",
            "ocurrido": "La afirmación 4 se coló sin fuente.",
            "momento": "verificación, afirmación 4, 19:40",
        })
        self.assertIn("Incidencia", html)
        self.assertIn("registrada", html.lower() + html)
        abiertas = incidencias.abiertas(c)
        self.assertEqual(len(abiertas), 1)
        inc_id = abiertas[0]["id"]
        self.assertIn(inc_id, self.get("/"))
        detalle = self.get("/incidencias?id=" + urllib.parse.quote(inc_id))
        self.assertIn("no se puede pasar a arreglo", detalle)
        # POST arreglo sin causa -> redirige con error, sigue abierta
        html = self.post("/incidencias/actualizar", {"id": inc_id, "accion": "en_arreglo", "causa": ""})
        self.assertIn("causa", html.lower())
        self.assertEqual(incidencias.leer(inc_id)["estado"], "abierta")
        html = self.post("/incidencias/actualizar", {
            "id": inc_id, "accion": "en_arreglo",
            "causa": "El comprobador de fuentes no rechazaba las URL vacías.",
            "decision": "puntual",
        })
        self.assertIn("en arreglo", html.lower())
        self.assertEqual(incidencias.leer(inc_id)["estado"], "en_arreglo")


if __name__ == "__main__":
    unittest.main()
