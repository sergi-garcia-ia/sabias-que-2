"""Pruebas del panel web local y de su cola de trabajos (pasos simulados: no gasta ni llama a Claude).

python -m unittest tests.test_panel -v
"""
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

import pipeline.video as video
from panel import cola, servidor, trabajos


class PasosFalsos:
    """Sustituye a los comandos del pipeline: marca los pasos como hechos y registra qué se ejecutó."""

    def __init__(self, fallar=None):
        self.llamadas = []
        self.fallar = set(fallar or ())
        self.lock = threading.Lock()

    def __call__(self, paso, carpeta, estado, aprobado):
        with self.lock:
            self.llamadas.append((Path(carpeta).name, paso, aprobado))
        if paso in self.fallar:
            return False, f"{paso}: ERROR simulado"
        for clave, hechos, _ in trabajos.PASOS:
            if clave == paso:
                for p in hechos:
                    video.marcar_paso(carpeta, p)
        return True, ""

    def pasos(self, nombre=None):
        return [p for n, p, _ in self.llamadas if nombre is None or n == nombre]


class BaseSalida(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.salida = Path(self.tmp.name) / "salida"
        self.p = mock.patch.object(video, "CARPETA_SALIDA", self.salida)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def nuevo(self, titulo="Cómo era vivir siendo verdugo", minutos=None):
        return cola.crear_video("prueba", titulo, minutos).resolve()


class TestCola(BaseSalida):
    def test_canales_sin_plantilla(self):
        ids = [c["id"] for c in cola.canales()]
        self.assertIn("prueba", ids)
        self.assertNotIn("_plantilla", ids)

    def test_crear_y_etapa_actual(self):
        carpeta = self.nuevo(minutos="5,5")
        est = video.leer_estado(carpeta)
        self.assertEqual(est["minutos_objetivo"], 5.5)
        v = cola.videos()[0]
        self.assertEqual(v["actual"], "guion")
        self.assertIn("--minutos 5.5", cola.siguiente_comando(v))
        for p in ("guion", "verificacion", "audio", "miniatura", "ficha", "subtitulos"):
            video.marcar_paso(carpeta, p)
        v = cola.videos()[0]
        self.assertEqual(v["actual"], "montaje")  # montaje aún no existe: queda pendiente
        video.marcar_paso(carpeta, "montaje")
        video.marcar_paso(carpeta, "video")
        self.assertEqual(cola.videos()[0]["actual"], cola.LISTO)

    def test_errores_de_entrada(self):
        with self.assertRaises(ValueError):
            cola.crear_video("no-existe", "x")
        with self.assertRaises(ValueError):
            cola.crear_video("prueba", "x", "abc")
        with self.assertRaises(ValueError):
            cola.carpeta_de_id("../../etc")


class TestTrabajos(BaseSalida):
    def test_falla_en_paso_3_y_relanzar_sigue_desde_el_3(self):
        pasos = PasosFalsos(fallar={"voz"})
        q = trabajos.ColaTrabajos(ejecutar=pasos, max_paralelo=1)
        carpeta = self.nuevo()
        q.lanzar(carpeta, aprobar_pago=True)
        self.assertTrue(q.esperar())
        info = trabajos.info_panel(carpeta)
        self.assertEqual(info["estado"], trabajos.ERROR)
        self.assertEqual(info["paso"], "voz")
        self.assertIn("ERROR simulado", info["motivo"])
        self.assertEqual(pasos.pasos(), ["guion", "verificacion", "voz"])

        pasos.llamadas.clear()
        pasos.fallar.clear()
        q.lanzar(carpeta)  # reintentar: conserva la aprobación
        self.assertTrue(q.esperar())
        self.assertEqual(pasos.pasos(), ["voz", "publicacion"])  # 1 y 2 no se repiten
        self.assertEqual(trabajos.info_panel(carpeta)["estado"], trabajos.COMPLETADO)

    def test_sin_aprobacion_se_para_antes_de_pagar(self):
        pasos = PasosFalsos()
        q = trabajos.ColaTrabajos(ejecutar=pasos, max_paralelo=1)
        carpeta = self.nuevo()
        q.lanzar(carpeta, aprobar_pago=False)
        self.assertTrue(q.esperar())
        self.assertEqual(pasos.pasos(), ["guion", "verificacion"])
        self.assertEqual(trabajos.info_panel(carpeta)["estado"], trabajos.ESPERANDO)
        q.lanzar(carpeta, aprobar_pago=True)
        self.assertTrue(q.esperar())
        self.assertEqual(pasos.pasos(), ["guion", "verificacion", "voz", "publicacion"])
        self.assertTrue(all(ap for _, p, ap in pasos.llamadas if p in ("voz", "publicacion")))

    def test_un_error_no_bloquea_a_los_demas_y_respeta_el_maximo(self):
        activos, pico, lock = [0], [0], threading.Lock()
        base = PasosFalsos()

        def lento(paso, carpeta, estado, aprobado):
            with lock:
                activos[0] += 1
                pico[0] = max(pico[0], activos[0])
            try:
                threading.Event().wait(0.02)
                if "malo" in Path(carpeta).name and paso == "guion":
                    return False, "guion: ERROR simulado"
                return base(paso, carpeta, estado, aprobado)
            finally:
                with lock:
                    activos[0] -= 1

        q = trabajos.ColaTrabajos(ejecutar=lento, max_paralelo=2)
        carpetas = [self.nuevo("video malo")] + [self.nuevo(f"video bueno {i}") for i in range(3)]
        for c in carpetas:
            q.lanzar(c, aprobar_pago=True)
        self.assertTrue(q.esperar())
        self.assertLessEqual(pico[0], 2)
        self.assertEqual(trabajos.info_panel(carpetas[0])["estado"], trabajos.ERROR)
        for c in carpetas[1:]:
            self.assertEqual(trabajos.info_panel(c)["estado"], trabajos.COMPLETADO)

    def test_al_arrancar_en_curso_pasa_a_interrumpido(self):
        carpeta = self.nuevo()
        video.marcar_paso(carpeta, "guion")
        trabajos._guardar_panel(carpeta, estado=trabajos.EN_CURSO, paso="verificacion", aprobado_pago=False)
        pasos = PasosFalsos()
        q = trabajos.ColaTrabajos(ejecutar=pasos, max_paralelo=1)
        q.recuperar()
        self.assertEqual(trabajos.info_panel(carpeta)["estado"], trabajos.INTERRUMPIDO)
        self.assertEqual(pasos.llamadas, [])  # no se relanza solo
        q.lanzar(carpeta)
        self.assertTrue(q.esperar())
        self.assertEqual(pasos.pasos(), ["verificacion"])  # sigue donde iba; se para antes de la voz

    def test_imagenes_por_importar_espera_sin_error_y_relanzar_completa(self):
        base = PasosFalsos()
        importadas = [False]

        def pasos(paso, carpeta, estado, aprobado):
            ok, motivo = base(paso, carpeta, estado, aprobado)
            if paso == "publicacion":
                video.marcar_pendiente_importar(carpeta, {} if importadas[0] else {
                    "nanobanana_flow": {"faltan": 10, "carpeta": "salida/x/05_miniatura/variantes_nanobanana/importar"}})
            return ok, motivo

        q = trabajos.ColaTrabajos(ejecutar=pasos, max_paralelo=1)
        carpeta = self.nuevo()
        q.lanzar(carpeta, aprobar_pago=True)
        self.assertTrue(q.esperar())
        info = trabajos.info_panel(carpeta)
        self.assertEqual(info["estado"], trabajos.ESPERANDO_IMAGENES)
        self.assertIn("variantes_nanobanana/importar", info["motivo"])
        self.assertEqual(cola.videos()[0]["actual"], "montaje")  # miniatura/ficha sale pendiente, no hecha
        self.assertEqual([e["estado"] for e in cola.videos()[0]["etapas"]][-1], "pendiente")
        filas = servidor.filas_cola()
        self.assertIn("Esperando imágenes (importar)", filas)
        self.assertIn("Relanzar", filas)
        self.assertNotIn("ERROR", filas)

        base.llamadas.clear()
        importadas[0] = True
        q.lanzar(carpeta)
        self.assertTrue(q.esperar())
        self.assertEqual(base.pasos(), ["publicacion"])  # solo se repite la publicación (reutiliza lo hecho)
        self.assertEqual(trabajos.info_panel(carpeta)["estado"], trabajos.COMPLETADO)

    def test_max_paralelo_configurable(self):
        with mock.patch.dict("os.environ", {"PANEL_MAX_PARALELO": "3"}):
            self.assertEqual(trabajos.leer_max_paralelo(), 3)
            trabajos.guardar_max_paralelo(99)
            self.assertEqual(trabajos.leer_max_paralelo(), trabajos.MAX_PARALELO_TOPE)


class TestServidor(BaseSalida):
    def setUp(self):
        super().setUp()
        self.pasos = PasosFalsos()
        self.q = trabajos.ColaTrabajos(ejecutar=self.pasos, max_paralelo=1)
        self.srv = servidor.crear_servidor(0, self.q)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        super().tearDown()

    def get(self, ruta, host=None):
        req = urllib.request.Request(self.url + ruta, headers={"Host": host} if host else {})
        with urllib.request.urlopen(req) as r:
            return r.read().decode("utf-8")

    def post(self, ruta, datos):
        req = urllib.request.Request(self.url + ruta, data=urllib.parse.urlencode(datos).encode())
        with urllib.request.urlopen(req) as r:  # sigue la redirección 303
            return r.read().decode("utf-8")

    def test_solo_escucha_en_localhost(self):
        self.assertEqual(self.srv.server_address[0], "127.0.0.1")
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.get("/", host="ataque.example.com")
        self.assertEqual(cm.exception.code, 403)

    def test_pagina_crear_y_cola(self):
        html = self.get("/")
        self.assertIn("Panel de producción", html)
        self.assertIn("prueba", html)
        html = self.post("/nuevo", {"canal": "prueba", "titulo": "Vídeo uno\nVídeo dos", "lanzar": "1"})
        self.assertIn("2 vídeo(s) creado(s)", html)
        self.assertTrue(self.q.esperar())
        filas = self.get("/cola")
        self.assertIn("Vídeo uno", filas)
        self.assertIn("Esperando aprobación", filas)
        datos = json.loads(self.get("/api/cola"))
        self.assertEqual({d["cola"]["estado"] for d in datos}, {trabajos.ESPERANDO})
        vid = cola.id_video(cola.videos()[0]["carpeta"])
        self.post("/accion", {"video": vid, "accion": "aprobar"})
        self.assertTrue(self.q.esperar())
        self.assertIn("Completado", self.get("/cola"))
        self.assertNotIn("KEY", self.get("/"))

    def test_coste_en_la_cola_y_pagina_de_desglose(self):
        carpeta = self.nuevo()
        video.marcar_paso(carpeta, "guion")  # escribe costes.json
        self.assertIn("/costes?video=", self.get("/cola"))
        html = self.get("/costes?video=" + urllib.parse.quote(cola.id_video(carpeta)))
        self.assertIn("Total:", html)
        self.assertIn("Montaje", html)
        with self.assertRaises(urllib.error.HTTPError):
            self.get("/costes?video=../../etc")

    def test_ajustes(self):
        self.post("/ajustes", {"max_paralelo": "2"})
        self.assertEqual(self.q.max_paralelo, 2)
        self.assertEqual(trabajos.leer_max_paralelo(), 2)


if __name__ == "__main__":
    unittest.main()
