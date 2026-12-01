"""Pruebas de las reglas fijas sembradas (R-01 a R-09) y de que el pipeline se niega a seguir.

python -m unittest tests.test_reglas -v
"""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import pipeline.video as video
from pipeline import checkpoints, reglas
from pipeline.guion import claude
from pipeline.reglas import ReglaRota


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.salida = Path(self.tmp.name) / "salida"
        self.salida.mkdir()
        self._p = [
            mock.patch.object(video, "CARPETA_SALIDA", self.salida),
            mock.patch.object(claude, "ARCHIVO_USO", self.salida / ".uso_claude.json"),
            mock.patch.dict(os.environ, {"CLAUDE_BACKEND": "cli", "CLAUDE_USO_MAX": "0.60",
                                         "CHATGPT_USO_MAX": "0.60", "STICKMAN_PERFIL": "",
                                         "OPENAI_API_KEY": ""}, clear=False),
        ]
        for p in self._p:
            p.start()

    def tearDown(self):
        for p in reversed(self._p):
            p.stop()
        self.tmp.cleanup()

    def carpeta(self, titulo="El verdugo del pueblo"):
        return video.crear_carpeta_video("prueba", titulo)

    def exigir(self, fase, carpeta=None, **ctx):
        reglas.exigir(fase, carpeta, ctx)

    def fallos(self, fase, carpeta=None, **ctx):
        return reglas.comprobar(fase, carpeta, ctx)


class TestRegistroSemilla(unittest.TestCase):
    def test_r01_a_r10_estan_en_el_registro_y_en_el_markdown(self):
        ids = [r["id"] for r in reglas.cargar_registro()]
        for n in range(1, 11):
            self.assertIn(f"R-{n:02d}", ids)
        md = Path(reglas.ARCHIVO_MD).read_text(encoding="utf-8")
        for n in range(1, 11):
            self.assertIn(f"R-{n:02d}", md)
        sembradas = [r for r in reglas.cargar_registro() if r["id"] in {f"R-{n:02d}" for n in range(1, 11)}]
        self.assertTrue(all(r.get("comprobador") for r in sembradas))
        self.assertTrue((reglas.PLANTILLA_IMPACTO).is_file())


class TestR01Ventana(Base):
    def _uso(self, util, en=3600, archivo="claude"):
        reinicio = time.time() + en
        datos = {"ventanas": {"five_hour": {"utilization": util, "resetsAt": reinicio}}}
        ruta = self.salida / (".uso_claude.json" if archivo == "claude" else ".uso_chatgpt.json")
        ruta.write_text(json.dumps(datos), encoding="utf-8")

    def test_bloquea_si_claude_supera_el_60_y_la_ventana_sigue(self):
        self._uso(0.86)
        with self.assertRaises(ReglaRota) as cm:
            self.exigir("guion")
        self.assertEqual(cm.exception.regla_id, "R-01")
        self.assertIn("86%", str(cm.exception))

    def test_pasa_si_la_ventana_ya_se_reinicio(self):
        self._uso(0.90, en=-60)
        self.exigir("guion")  # no lanza

    def test_bloquea_chatgpt_igual(self):
        self._uso(0.70, archivo="chatgpt")
        with self.assertRaises(ReglaRota) as cm:
            self.exigir("publicacion")
        self.assertEqual(cm.exception.regla_id, "R-01")


class TestR02Suscripcion(Base):
    def test_bloquea_backend_api(self):
        with mock.patch.dict(os.environ, {"CLAUDE_BACKEND": "api"}):
            with self.assertRaises(ReglaRota) as cm:
                self.exigir("guion")
            self.assertEqual(cm.exception.regla_id, "R-02")

    def test_cli_pasa(self):
        self.exigir("guion")


class TestR03Ai33(Base):
    def test_bloquea_gasto_sin_ok(self):
        with self.assertRaises(ReglaRota) as cm:
            self.exigir("voz", gastar_ai33=True, confirmado=False)
        self.assertEqual(cm.exception.regla_id, "R-03")

    def test_pasa_con_confirmado(self):
        self.exigir("voz", gastar_ai33=True, confirmado=True)

    def test_estimar_sin_gastar_no_bloquea(self):
        self.exigir("voz", confirmado=False, gastar_ai33=False)


class TestR04Biblioteca(Base):
    def test_bloquea_crear_sin_consultar(self):
        with self.assertRaises(ReglaRota) as cm:
            self.exigir("montaje", crear_activos=True)
        self.assertEqual(cm.exception.regla_id, "R-04")

    def test_bloquea_si_el_informe_dice_que_no_se_consulto(self):
        c = self.carpeta()
        inf = c / "03_montaje" / "consulta_biblioteca.json"
        inf.parent.mkdir(parents=True, exist_ok=True)
        inf.write_text(json.dumps({"revisado": False, "crear": ["escena_nueva"]}), encoding="utf-8")
        with self.assertRaises(ReglaRota) as cm:
            self.exigir("montaje", c)
        self.assertEqual(cm.exception.regla_id, "R-04")

    def test_pasa_si_se_consulto(self):
        self.exigir("montaje", revisado_biblioteca=True, crear_activos=True)


class TestR05AB(Base):
    def test_bloquea_perfil_sin_aprobar(self):
        with mock.patch.dict(os.environ, {"STICKMAN_PERFIL": "modelo_barato"}):
            with self.assertRaises(ReglaRota) as cm:
                self.exigir("montaje")
            self.assertEqual(cm.exception.regla_id, "R-05")

    def test_pasa_si_esta_aprobado(self):
        (self.salida / ".ab_aprobados.json").write_text(
            json.dumps([{"id": "modelo_barato", "por": "Sergi"}]), encoding="utf-8")
        with mock.patch.dict(os.environ, {"STICKMAN_PERFIL": "modelo_barato"}):
            self.exigir("montaje")

    def test_ahorro_y_calidad_pasan_sin_archivo(self):
        """Sergi adoptó «ahorro» el 1 dic 2026; «calidad» es el método A, no un ahorro nuevo."""
        with mock.patch.dict(os.environ, {"STICKMAN_PERFIL": "ahorro"}):
            self.exigir("montaje")
        with mock.patch.dict(os.environ, {"STICKMAN_PERFIL": "calidad"}):
            self.exigir("montaje")


class TestR06Checkpoint(Base):
    def test_bloquea_empezar_de_cero_si_hay_avance(self):
        c = self.carpeta()
        cp = checkpoints.Checkpoint(c, "voz")
        cp.guardar("trozo-1", {"ok": True})
        with self.assertRaises(ReglaRota) as cm:
            self.exigir("voz", c, desde_cero=True)
        self.assertEqual(cm.exception.regla_id, "R-06")
        self.assertIn("punto de control", str(cm.exception).lower())
        self.assertIn("reanudar", str(cm.exception).lower())

    def test_reanudar_sin_desde_cero_pasa(self):
        c = self.carpeta()
        checkpoints.Checkpoint(c, "voz").guardar("trozo-1", {"ok": True})
        self.exigir("voz", c)  # relanzar normal: se reanuda


class TestR07Agentes(Base):
    def test_bloquea_si_hay_mas_ocupados_que_el_maximo(self):
        with mock.patch("pipeline.agentes.estado", return_value={"maximo": 1, "ocupados": [{}, {}]}):
            with self.assertRaises(ReglaRota) as cm:
                self.exigir("guion")
            self.assertEqual(cm.exception.regla_id, "R-07")


class TestR08Secretos(Base):
    def test_bloquea_env_dentro_del_video(self):
        c = self.carpeta()
        (c / ".env").write_text("ANTHROPIC_API_KEY=secreto\n", encoding="utf-8")
        with self.assertRaises(ReglaRota) as cm:
            self.exigir("publicacion", c)
        self.assertEqual(cm.exception.regla_id, "R-08")

    def test_bloquea_si_un_log_trae_un_token(self):
        with self.assertRaises(ReglaRota) as cm:
            self.exigir("publicacion", texto_a_revisar="Authorization: Bearer sk-ant-api03-ABCDEFGH1234567890abcd")
        self.assertEqual(cm.exception.regla_id, "R-08")


class TestR09Anomalias(Base):
    def test_bloquea_video_nuevo_si_hay_gastos_sin_revisar(self):
        with mock.patch("pipeline.gastos.sin_revisar", return_value=[{"id": "x"}]):
            with self.assertRaises(ReglaRota) as cm:
                self.exigir("guion")
            self.assertEqual(cm.exception.regla_id, "R-09")

    def test_un_video_ya_en_marcha_sigue(self):
        c = self.carpeta()
        video.marcar_paso(c, "guion")
        with mock.patch("pipeline.gastos.sin_revisar", return_value=[{"id": "x"}]):
            self.exigir("verificacion", c)


class TestR10Impacto(Base):
    def _nota(self, nombre, cuerpo):
        ruta = Path(self.tmp.name) / nombre
        ruta.write_text(cuerpo, encoding="utf-8")
        return ruta

    def test_no_bloquea_la_produccion_normal(self):
        self.exigir("guion")
        self.exigir("publicacion")

    def test_bloquea_aplicar_en_general_sin_nota(self):
        with self.assertRaises(ReglaRota) as cm:
            self.exigir("guion", aplicar_cambio=True)
        self.assertEqual(cm.exception.regla_id, "R-10")
        self.assertIn("nota de impacto", str(cm.exception).lower())

    def test_bloquea_cambio_compartido_sin_nota(self):
        with self.assertRaises(ReglaRota) as cm:
            self.exigir(None, archivos_cambiados=["pipeline/video.py", "panel/servidor.py"])
        self.assertEqual(cm.exception.regla_id, "R-10")

    def test_un_estilo_concreto_no_exige_nota(self):
        self.exigir(None, archivos_cambiados=["estilos/stickman/motor/ab.py"])

    def test_plantilla_no_sirve_como_nota(self):
        self.assertIsNotNone(reglas.validar_nota_impacto(reglas.PLANTILLA_IMPACTO))
        self.assertEqual(reglas.main(["--impacto", str(reglas.PLANTILLA_IMPACTO)]), 1)

    def test_riesgo_sin_prueba_aislada_bloquea(self):
        nota = self._nota("cambio.md", """# Impacto: prueba
## ¿Afecta a otros canales o estilos que ya funcionan?
- [x] Sí: el panel
## ¿Hay riesgo de romper algo?
- [x] Sí: podría romper la cola
## Prueba aislada (obligatoria si hay riesgo)
- [x] Pendiente: no aplicar de forma general todavía
## Decisión
- [ ] Aplicar de forma general
""")
        with self.assertRaises(ReglaRota) as cm:
            self.exigir(None, aplicar_cambio=True, nota_impacto=nota)
        self.assertEqual(cm.exception.regla_id, "R-10")
        self.assertIn("prueba aislada", str(cm.exception).lower())

    def test_pasa_si_la_nota_esta_completa_y_la_prueba_hecha(self):
        nota = self._nota("cambio-ok.md", """# Impacto: prueba aislada hecha
## ¿Afecta a otros canales o estilos que ya funcionan?
- [x] Sí: pipeline compartido
## ¿Hay riesgo de romper algo?
- [x] Sí: la cola del panel
## Prueba aislada (obligatoria si hay riesgo)
- [x] Hecha: vídeo de prueba en el canal prueba, sin roturas
## Decisión
- [x] Aplicar de forma general
""")
        self.exigir(None, aplicar_cambio=True, nota_impacto=nota)
        self.assertEqual(reglas.main(["--impacto", str(nota)]), 0)

    def test_pasa_si_no_hay_riesgo(self):
        nota = self._nota("sin-riesgo.md", """# Impacto: solo docs
## ¿Afecta a otros canales o estilos que ya funcionan?
- [x] Sí: se lee en todos los canales, pero solo es documentación
## ¿Hay riesgo de romper algo?
- [x] No / riesgo bajo: solo markdown
## Prueba aislada (obligatoria si hay riesgo)
- [x] No hace falta (sin riesgo o riesgo bajo)
## Decisión
- [x] Aplicar de forma general
""")
        self.exigir(None, cambio_general=True, nota_impacto=nota,
                    archivos_cambiados=["docs/REGLAS_FIJAS.md"])

    def test_es_compartido(self):
        self.assertTrue(reglas.es_compartido("pipeline/video.py"))
        self.assertTrue(reglas.es_compartido("panel/servidor.py"))
        self.assertTrue(reglas.es_compartido("canales/_plantilla.yaml"))
        self.assertTrue(reglas.es_compartido("estilos/registro.yaml"))
        self.assertFalse(reglas.es_compartido("estilos/stickman/motor/ab.py"))
        self.assertFalse(reglas.es_compartido("canales/prueba.yaml"))


class TestCli(Base):

    def test_listar_y_comprobar(self):
        self.assertEqual(reglas.main(["--listar"]), 0)
        self._uso = None
        self.assertEqual(reglas.main(["--fase", "guion"]), 0)
        (self.salida / ".uso_claude.json").write_text(json.dumps({
            "ventanas": {"five_hour": {"utilization": 0.9, "resetsAt": time.time() + 3600}}
        }), encoding="utf-8")
        self.assertEqual(reglas.main(["--fase", "guion"]), 1)


if __name__ == "__main__":
    unittest.main()
