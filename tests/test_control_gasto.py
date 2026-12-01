"""Pruebas del control de gasto: máximo global de agentes, fragmentos, puntos de control, pausa por cuota y
estimación previa. No gasta nada ni llama a nadie (todo simulado).

python -m unittest tests.test_control_gasto -v
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

import pipeline.video as video
from panel import servidor, trabajos
from pipeline import agentes, checkpoints, costes, cuota, estimar, fragmentos
from pipeline.guion import claude

RAIZ = Path(__file__).resolve().parent.parent
try:
    from tests.test_voz import GUION, VOZ, ClienteFalso
except ImportError:  # lanzado con discover -s tests
    from test_voz import GUION, VOZ, ClienteFalso


class BaseSalida(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.salida = self.tmp / "salida"
        self.salida.mkdir()
        mock.patch.object(video, "CARPETA_SALIDA", self.salida).start()
        mock.patch.object(claude, "ARCHIVO_USO", self.salida / ".uso_claude.json").start()
        mock.patch.dict(os.environ, {"AGENTES_MAX_PARALELO": "", "CLAUDE_VENTANA_POR_USD": "",
                                     "OPENSPEAKER_EUR_POR_CREDITO": ""}).start()

    def tearDown(self):
        mock.patch.stopall()
        self._tmp.cleanup()


# --- 1. Máximo global de agentes ---------------------------------------------------------------------

class TestAgentes(BaseSalida):
    def test_maximo_por_defecto_env_y_panel(self):
        self.assertEqual(agentes.maximo(), 2)
        with mock.patch.dict(os.environ, {"AGENTES_MAX_PARALELO": "3"}):
            self.assertEqual(agentes.maximo(), 3)
            agentes.guardar_maximo(1)
            self.assertEqual(agentes.maximo(), 1)  # lo del panel manda
        trabajos.guardar_max_paralelo(4)  # no pisa la otra clave
        self.assertEqual(agentes.maximo(), 1)
        self.assertEqual(trabajos.leer_max_paralelo(), 4)

    def test_limite_entre_procesos(self):
        agentes.guardar_maximo(1)
        codigo = ("import sys,time; from pathlib import Path; import pipeline.video as v; "
                  f"v.CARPETA_SALIDA=Path({str(self.salida)!r}); from pipeline import agentes\n"
                  "with agentes.agente('claude','otro proceso'):\n"
                  "    print('dentro', flush=True); time.sleep(3)\n")
        p = subprocess.Popen([sys.executable, "-c", codigo], cwd=RAIZ, stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(p.stdout.readline().strip(), "dentro")
            est = agentes.estado()
            self.assertEqual(len(est["ocupados"]), 1)
            self.assertEqual(est["ocupados"][0]["tipo"], "claude")
            with self.assertRaises(agentes.SinHueco):
                with agentes.agente("codex", espera_max_s=0.5, intervalo_s=0.1):
                    pass
            t0 = time.time()
            with agentes.agente("codex", espera_max_s=20, intervalo_s=0.1):  # espera a que el otro suelte
                self.assertGreater(time.time() - t0, 0.5)
        finally:
            p.wait(10)
            p.stdout.close()
        self.assertEqual(agentes.estado()["ocupados"], [])

    def test_dos_huecos_y_reentrante(self):
        with agentes.agente("claude"):
            with agentes.agente("claude"):  # mismo hilo: no ocupa otro hueco
                self.assertEqual(len(agentes.estado()["ocupados"]), 1)
            listo = threading.Event()
            def otro():
                with agentes.agente("codex", espera_max_s=2):
                    listo.set()
            h = threading.Thread(target=otro)
            h.start()
            h.join(5)
            self.assertTrue(listo.is_set())  # máximo 2: el segundo entra

    def test_llamar_cli_ocupa_un_hueco(self):
        visto = {}
        def run(cmd, **kw):
            visto["ocupados"] = len(agentes.estado()["ocupados"])
            datos = {"type": "result", "structured_output": {"guion": "x"}, "num_turns": 1}
            return subprocess.CompletedProcess(cmd, 0, json.dumps(datos), "")
        with mock.patch.object(claude, "ruta_cli", return_value="claude"), \
             mock.patch.object(claude.subprocess, "run", side_effect=run):
            claude.llamar_cli("sistema", "usuario")
        self.assertEqual(visto["ocupados"], 1)
        self.assertEqual(agentes.estado()["ocupados"], [])

    def test_cli_estado(self):
        r = subprocess.run([sys.executable, "-m", "pipeline.agentes"], cwd=RAIZ, capture_output=True, text=True)
        self.assertIn("como máximo", r.stdout)


# --- 2. Leer solo lo necesario ------------------------------------------------------------------------

class TestFragmentos(BaseSalida):
    MD = "# A\nuno\n## A1\ndos\n# B\ntres\n"

    def test_seccion_lineas_campos(self):
        self.assertEqual(fragmentos.seccion_md(self.MD, "a"), "# A\nuno\n## A1\ndos")
        self.assertEqual(fragmentos.seccion_md(self.MD, "A1"), "## A1\ndos")
        self.assertEqual(fragmentos.seccion_md(self.MD, "zzz"), "")
        self.assertEqual(fragmentos.lineas(self.MD, 2, 3), "uno\n## A1")
        self.assertEqual(fragmentos.campos({"a": 1, "b": {"c": 2}, "d": 3}, ["a", "b.c", "x"]), {"a": 1, "b.c": 2})

    def test_leer_con_tope_no_lee_entero(self):
        f = self.tmp / "grande.txt"
        f.write_text("x" * 100_000, encoding="utf-8")
        self.assertEqual(len(fragmentos.leer(f, 500)), 500)

    def test_extracto_respeta_tope_y_guarda_inicio_y_final(self):
        parrafos = [f"Párrafo {i}. " + "texto " * 60 for i in range(30)]
        texto = "\n\n".join(parrafos)
        ex = fragmentos.extracto(texto, 4000)
        self.assertLessEqual(len(ex), 4000)
        self.assertIn("Párrafo 0.", ex)
        self.assertIn("Párrafo 29.", ex)
        self.assertIn("[…]", ex)
        self.assertEqual(fragmentos.extracto("corto", 4000), "corto")
        self.assertLessEqual(len(fragmentos.recortar("y" * 10_000, 1000)), 1000)

    def test_registro_de_prompts_y_costes(self):
        carpeta = video.crear_carpeta_video("prueba", "Prompts")
        with fragmentos.con_registro(carpeta, "ficha"):
            fragmentos.anotar_llamada("claude", "s" * 100, "u" * 300, {"tokens_entrada": 50, "turnos": 1})
        fragmentos.anotar_llamada("claude", "fuera", "de registro")  # sin registro activo: no se apunta
        filas = fragmentos.leer_registro(carpeta)
        self.assertEqual(len(filas), 1)
        self.assertEqual(filas[0]["caracteres_usuario"], 300)
        self.assertEqual(filas[0]["tokens_aprox"], 100)
        datos = costes.actualizar(carpeta)
        self.assertEqual(datos["prompts"]["ficha"]["caracteres"], 400)
        self.assertIn("Tamaño de lo enviado", (carpeta / "costes.md").read_text(encoding="utf-8"))

    def test_ficha_envia_extracto_si_el_guion_es_largo(self):
        from pipeline.ficha import generador
        guion = "\n\n".join(f"Párrafo {i}. " + "dato " * 80 for i in range(40))  # ~17.000 caracteres
        e = {"canal": {"nombre": "C", "reglas": {}}, "verificacion": {"resumen": "ok"}, "titulo": "T", "guion": guion}
        _, usuario = generador.construir_prompt(e)
        self.assertLess(len(usuario), generador.MAX_CAR_GUION + 1500)
        self.assertIn("Párrafo 39.", usuario)
        e["guion"] = "Guion corto entero."
        self.assertIn("Guion corto entero.", generador.construir_prompt(e)[1])


# --- 3. No empezar de cero: puntos de control y pausa por cuota ---------------------------------------

class TestCheckpoints(BaseSalida):
    def test_procesar_sigue_donde_se_quedo(self):
        hechas = []
        def unidad(n, fallar=False):
            def fn():
                if fallar:
                    raise cuota.PausaCuota("límite", "claude")
                hechas.append(n)
                return n * 10
            return fn
        with self.assertRaises(cuota.PausaCuota):
            checkpoints.procesar(self.tmp, "planos", [("p1", unidad(1)), ("p2", unidad(2, True)), ("p3", unidad(3))])
        r = checkpoints.procesar(self.tmp, "planos", [("p1", unidad(1)), ("p2", unidad(2)), ("p3", unidad(3))])
        self.assertEqual(hechas, [1, 2, 3])  # p1 no se repite
        self.assertEqual(r, {"p1": 10, "p2": 20, "p3": 30})
        self.assertEqual(checkpoints.resumen(self.tmp), {"planos": 3})

    def test_cuota_detectar_y_linea(self):
        self.assertEqual(cuota.detectar("HTTP 429: Too Many Requests"), "cuota")
        self.assertEqual(cuota.detectar("No se puede conectar con OpenSpeaker (timed out)"), "conexion")
        self.assertIsNone(cuota.detectar("HTTP 401 invalid key"))
        l = cuota.linea("claude", 1796145600, "ventana llena")
        self.assertEqual(cuota.leer_linea("bla\n" + l + "\n"),
                         {"proveedor": "claude", "reanudar_en": 1796145600.0, "motivo": "ventana llena"})
        self.assertAlmostEqual(cuota.reanudar_de_texto("try again in 20 minutes", 1000), 1000 + 1200)

    def test_limite_claude_es_pausa_con_hora(self):
        claude.ARCHIVO_USO.write_text(json.dumps({"ventanas": {"five_hour": {
            "utilization": 0.9, "resetsAt": time.time() + 3600}}}), encoding="utf-8")
        with self.assertRaises(cuota.PausaCuota) as cm:
            claude.comprobar_ventana()
        self.assertEqual(cm.exception.proveedor, "claude")
        self.assertGreater(cm.exception.reanudar_en, time.time())

    def test_guion_sale_con_codigo_de_pausa(self):
        from pipeline.guion import __main__ as m
        with mock.patch.object(m, "generar_guion", side_effect=claude.LimiteClaude("límite", 1796145600)), \
             mock.patch("sys.stderr") as err:
            self.assertEqual(m.main(["--canal", "prueba", "--titulo", "x"]), cuota.CODIGO_PAUSA)
        escrito = "".join(c.args[0] for c in err.write.call_args_list)
        self.assertIn("PAUSA_CUOTA proveedor=claude reanudar=1796145600", escrito)

    def test_voz_cortada_no_vuelve_a_pagar_los_trozos_hechos(self):
        from pipeline.voz import locutor
        canal = {"id": "prueba", "nombre": "Prueba", "voz": dict(VOZ), "reglas": {}}
        with mock.patch.object(video, "cargar_canal", return_value=canal), \
             mock.patch.object(locutor, "cargar_canal", return_value=canal), \
             mock.patch.dict(os.environ, {"VOZ_MAX_CARACTERES": "600", "CALLMEBOT_PHONE": "", "CALLMEBOT_API_KEY": ""}):
            carpeta = video.crear_carpeta_video("prueba", "Voz cortada")
            (carpeta / "01_guion" / "guion_verificado.md").write_text(GUION, encoding="utf-8")
            cli = ClienteFalso(self.tmp, [{}])
            original = cli.crear_tts
            def corta(texto, *a, **k):
                if len(cli.llamadas) == 2:  # el 3.er trozo se corta
                    raise locutor.ErrorOpenSpeaker("No se puede conectar con OpenSpeaker (timed out)")
                return original(texto, *a, **k)
            cli.crear_tts = corta
            with self.assertRaises(cuota.PausaCuota):
                locutor.generar_locucion(carpeta, cliente=cli, confirmado=True)
            self.assertEqual(len(cli.llamadas), 2)
            cli2 = ClienteFalso(self.tmp, [{}])
            r = locutor.generar_locucion(carpeta, cliente=cli2, confirmado=True)
            total = len(locutor.dividir_en_trozos(locutor.leer_texto(carpeta)[0], 600))
            self.assertEqual(len(cli2.llamadas), total - 2)  # solo los que faltaban
            self.assertTrue(r["meta"]["aceptado"])
            it = r["meta"]["intentos"][0]
            self.assertGreater(it["creditos_reutilizados_checkpoint"], 0)
            self.assertFalse((carpeta / "02_audio" / ".trozos").exists())  # se limpia al terminar
            lineas = costes.calcular(carpeta)["fases"]["voz"]["lineas"]
            self.assertTrue(any("ejecución cortada" in l["concepto"] for l in lineas))

    def test_verificacion_reutiliza_la_respuesta_si_se_corta_despues(self):
        from pipeline.verificacion import verificador
        carpeta = video.crear_carpeta_video("prueba", "Verif cortada")
        (carpeta / "01_guion" / "guion.md").write_text("Franz Schmidt fue verdugo en 1573.", encoding="utf-8")
        (carpeta / "01_guion" / "guion_meta.json").write_text(json.dumps({"palabras_objetivo": 7}), encoding="utf-8")
        video.marcar_paso(carpeta, "guion")
        datos = {"guion_verificado": "Franz Schmidt fue verdugo en 1573.", "afirmaciones": [], "resumen": "ok"}
        info = {"backend": "cli", "turnos": 1, "duracion_s": 1, "modelo": "m", "traza": {}}
        llamar = mock.Mock(side_effect=lambda *a, **k: (datos, dict(info), "{}"))
        with mock.patch.object(claude, "ruta_cli", return_value="claude"), \
             mock.patch.object(claude, "llamar_cli", llamar), \
             mock.patch.object(verificador, "comprobar_estilo", side_effect=[RuntimeError("apagón"),
                                                                             {"avisos": [], "palabras": 7, "minutos_estimados": 0.1}]):
            with self.assertRaises(RuntimeError):
                verificador.verificar_guion(carpeta, revisar_enlaces=False)
            verificador.verificar_guion(carpeta, revisar_enlaces=False)
        self.assertEqual(llamar.call_count, 1)  # la segunda vez no vuelve a llamar a Claude
        self.assertFalse((carpeta / ".checkpoints" / "verificacion.json").exists())


class TestPanelPausa(BaseSalida):
    def test_pausa_por_cuota_y_reanudacion_automatica(self):
        carpeta = video.crear_carpeta_video("prueba", "Pausa")
        llamadas = []
        def ejecutar(paso, c, estado, aprobado):
            llamadas.append(paso)
            if paso == "verificacion" and llamadas.count("verificacion") == 1:
                return False, "verificacion: límite", {"proveedor": "claude", "reanudar_en": time.time() + 3600}
            for clave, hechos, _ in trabajos.PASOS:
                if clave == paso:
                    for p in hechos:
                        video.marcar_paso(c, p)
            return True, ""
        q = trabajos.ColaTrabajos(ejecutar=ejecutar, max_paralelo=1, bloqueo=None)
        q.lanzar(carpeta, aprobar_pago=True)
        self.assertTrue(q.esperar())
        p = trabajos.info_panel(carpeta)
        self.assertEqual(p["estado"], trabajos.PAUSADO_CUOTA)
        self.assertIn("Pausado por cuota", p["motivo"])
        self.assertEqual(q.revisar_programados(), [])  # aún no es la hora
        self.assertEqual(q.revisar_programados(time.time() + 4000), [carpeta.resolve()])
        self.assertTrue(q.esperar())
        self.assertEqual(trabajos.info_panel(carpeta)["estado"], trabajos.COMPLETADO)
        self.assertEqual(llamadas.count("guion"), 1)  # el guion no se repite

    def test_ejecutar_paso_real_lee_la_pausa(self):
        carpeta = video.crear_carpeta_video("prueba", "Real")
        r = subprocess.CompletedProcess([], cuota.CODIGO_PAUSA, "", "PAUSADO: x\n" + cuota.linea("ai33", None, "429"))
        with mock.patch.object(trabajos.subprocess, "run", return_value=r):
            res = trabajos.ejecutar_paso_real("voz", carpeta, video.leer_estado(carpeta), True)
        self.assertFalse(res[0])
        self.assertEqual(res[2]["proveedor"], "ai33")

    def test_programado_se_lanza_a_su_hora(self):
        carpeta = video.crear_carpeta_video("prueba", "Luego")
        q = trabajos.ColaTrabajos(ejecutar=lambda *a: (True, ""), max_paralelo=1, bloqueo=None)
        q.programar(carpeta, time.time() + 600)
        self.assertEqual(trabajos.info_panel(carpeta)["estado"], trabajos.PROGRAMADO)
        self.assertEqual(q.revisar_programados(), [])
        q.programar(carpeta, None)  # sin hora: solo a mano
        self.assertEqual(q.revisar_programados(time.time() + 10**6), [])


# --- 4. Estimación antes de lanzar --------------------------------------------------------------------

class TestEstimar(BaseSalida):
    def test_estimacion_stickman_10_min_sin_historial(self):
        e = estimar.estimar("prueba", 10, estilo="stickman")
        self.assertEqual(e["minutos"], 10)
        self.assertFalse(any("stickman" in l["paso"] for l in e["claude"]))  # el montaje ya no llama a Claude
        self.assertGreater(e["claude_total"]["ventana_5h"], 0)              # guion / verificación / ficha sí
        self.assertGreater(e["pago"][0]["creditos"], 9000)
        il = [i for i in e["imagenes"] if "stickman" in i["paso"]]
        self.assertEqual(len(il), 1)
        self.assertEqual(il[0]["proveedor"], "ChatGPT (Codex)")
        self.assertEqual(il[0]["imagenes"], 50)           # 10 min × 5/min (supuesto)
        self.assertEqual(il[0]["llamadas"], 17)           # techo(50 / 3), perfil ahorro
        self.assertAlmostEqual(il[0]["ventana_5h_pct"], 25.0)  # 50 × 0,5 %
        txt = estimar.texto(e)
        self.assertIn("RECOMENDACIÓN", txt)
        self.assertIn("0.5 % de la ventana de 5 h", txt)
        self.assertEqual(e["fuente_ventana"], "supuesto (aún sin medir)")

    def test_reutilizado_cuenta_cero(self):
        carpeta = video.crear_carpeta_video("prueba", "Medio hecho")
        for p in ("guion", "verificacion", "audio"):
            video.marcar_paso(carpeta, p)
        e = estimar.estimar(carpeta=carpeta, minutos=10)
        por_paso = {l["paso"]: l for l in e["claude"]}
        self.assertEqual(por_paso["Guion"]["llamadas"], 0)
        self.assertEqual(por_paso["Verificación"]["ventana_5h"], 0)
        self.assertGreater(por_paso["Ficha (título, descripción, etiquetas)"]["llamadas"], 0)
        self.assertEqual(e["pago"][0]["creditos"], 0)

    def test_ventana_llena_recomienda_esperar(self):
        claude.ARCHIVO_USO.write_text(json.dumps({"ventanas": {"five_hour": {
            "utilization": 0.7, "resetsAt": time.time() + 3600}}, "anotado": time.time()}), encoding="utf-8")
        e = estimar.estimar("prueba", 10)
        self.assertEqual(e["recomendacion"], "esperar")
        self.assertIn("Se reinicia", e["motivo"])
        claude.ARCHIVO_USO.write_text(json.dumps({"ventanas": {"five_hour": {
            "utilization": 0.9, "resetsAt": time.time() - 10}}}), encoding="utf-8")  # ya reiniciada
        self.assertEqual(estimar.estimar("prueba", 5)["ventana_actual"]["uso"], 0.0)

    def test_usa_medias_del_historial(self):
        c = video.crear_carpeta_video("prueba", "Hist")
        (c / "01_guion" / "guion_meta.json").write_text(json.dumps({
            "backend": "cli (Claude Code, suscripción)", "coste_usd_orientativo": 0.5, "turnos": 5,
            "minutos_objetivo": 5, "uso_ventana_delta_5h": 0.05}), encoding="utf-8")
        e = estimar.estimar("prueba", 10)
        g = next(l for l in e["claude"] if l["paso"] == "Guion")
        self.assertAlmostEqual(g["usd"], 1.0)
        self.assertEqual(g["turnos"], 10)
        self.assertIn("media de 1", g["fuente"])

    def test_cli(self):
        r = subprocess.run([sys.executable, "-m", "pipeline.estimar", "--canal", "prueba", "--minutos", "10"],
                           cwd=RAIZ, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Claude Code", r.stdout)
        self.assertIn("ai33", r.stdout)


class TestPanelEstimar(BaseSalida):
    def setUp(self):
        super().setUp()
        self.q = trabajos.ColaTrabajos(ejecutar=lambda *a: (True, ""), max_paralelo=1, bloqueo=None)
        self.srv = servidor.crear_servidor(0, self.q)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        super().tearDown()

    def post(self, ruta, datos):
        req = urllib.request.Request(self.url + ruta, data=urllib.parse.urlencode(datos).encode())
        with urllib.request.urlopen(req) as r:
            return r.read().decode("utf-8")

    def test_formulario_pide_lanzar_o_esperar(self):
        html = self.post("/estimar", {"canal": "prueba", "titulo": "Uno", "minutos": "10"})
        self.assertIn("Lanzar ahora", html)
        self.assertIn("Esperar", html)
        self.assertIn("ventana de 5 h", html)
        self.assertEqual(list(self.salida.glob("*/*/estado.json")), [])  # aún no se ha creado nada
        html = self.post("/nuevo", {"canal": "prueba", "titulo": "Uno", "minutos": "10", "modo": "esperar",
                                    "cuando": "2099-01-01T10:00"})
        self.assertIn("en espera", html)
        carpeta = next(self.salida.glob("*/*/estado.json")).parent
        self.assertEqual(trabajos.info_panel(carpeta)["estado"], trabajos.PROGRAMADO)

    def test_ajuste_de_agentes_en_el_panel(self):
        html = self.post("/ajustes", {"agentes_max_paralelo": "3"})
        self.assertIn("agentes a la vez: 3", html)
        self.assertEqual(agentes.maximo(), 3)
        with urllib.request.urlopen(self.url + "/cola") as r:
            self.assertIn("Agentes trabajando", r.read().decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
