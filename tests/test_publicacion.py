"""Pruebas de ficha, miniatura, subtítulos y del comando de publicación (Claude y proveedores simulados).

python -m unittest tests.test_publicacion -v
"""
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from PIL import Image

import pipeline.video as video
from pipeline.ficha import generador as ficha
from pipeline.miniatura import generador as mini
from pipeline.miniatura import proveedores
from pipeline.subtitulos import generador as subs

GUION = ("Imagina que naces con un oficio que nadie quiere. Eres hijo de un verdugo.\n\n"
         "En 1578 Franz Schmidt entró al servicio de Núremberg, una de las ciudades más ricas del Sacro Imperio, "
         "y allí trabajó durante cuarenta años, con un cuaderno siempre a mano.\n\n"
         "Y tú, ¿habrías sobrevivido en esa época? Te leo en los comentarios.")
CANAL = {"id": "prueba", "nombre": "Prueba", "idioma": "es", "nicho": "historia", "estilo": "realista",
         "voz": {"proveedor": "openspeaker", "id": "x"},
         "reglas": {"etiquetas_fijas": ["historia", "curiosidades históricas", "cómo era vivir"],
                    "palabras_prohibidas": ["increíble"], "formato_miniatura": "16:9"}}


def respuesta_claude(**cambios):
    r = {"titulo": "Cómo era vivir siendo verdugo en el siglo XVI 🔥",
         "descripcion": "🔥 Franz Schmidt fue verdugo de Núremberg. #historia\n\n- Llevó un cuaderno.\n"
                        "Más en https://ejemplo.com\n★★★★★\n\nTrabajó cuarenta años!!!",
         "etiquetas": ["#Franz Schmidt", "verdugo", "Verdugo", "Historia", "Núremberg, Alemania", "siglo XVI"],
         "hook_miniatura": "El diario del verdugo", "palabra_destacada": "diario",
         "prompt_imagen": "A worn notebook on a wooden table, candle light"}
    r.update(cambios)
    return r


class ClaudeFalso:
    def __init__(self, respuesta=None):
        self.respuesta = respuesta or respuesta_claude()
        self.llamadas = []

    def __call__(self, sistema, usuario, **kw):
        self.llamadas.append({"sistema": sistema, "usuario": usuario, **kw})
        return dict(self.respuesta), {"backend": "cli", "modelo": "falso", "esfuerzo": kw.get("esfuerzo") or "low",
                                      "duracion_s": 0.1, "coste_usd_orientativo": 0.01, "traza": {}}, "{}"


class ProveedorFalso:
    nombre, de_pago, coste_estimado = "falso", True, "1 crédito"

    def __init__(self):
        self.llamadas = 0

    def generar(self, prompt, destino, aspecto="16:9"):
        self.llamadas += 1
        Image.new("RGB", (1344, 768), (90, 40, 20)).save(destino, "PNG")
        return {"proveedor": "falso", "coste": 550, "unidad": "créditos"}


def transcripcion_de(texto: str) -> dict:
    """Simula la transcripción: cifras en letra, sin puntuación, 0,4 s por palabra."""
    oido = texto.replace("1578", "mil quinientos setenta y ocho")
    palabras, t = [], 0.3
    for w in oido.split():
        limpio = w.strip(".,¿?!:;«»")
        palabras.append({"texto": limpio, "inicio": round(t, 3), "fin": round(t + 0.32, 3)})
        t += 0.4 + (0.5 if w.endswith((".", "?")) else 0)
    return {"texto": oido, "palabras": palabras}


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        mock.patch.object(video, "CARPETA_SALIDA", self.tmp / "salida").start()
        mock.patch.object(video, "cargar_canal", side_effect=lambda _id: json.loads(json.dumps(CANAL))).start()
        self.canal = json.loads(json.dumps(CANAL))
        mock.patch("pipeline.canales.cargar_canal", side_effect=lambda _id: self.canal).start()
        mock.patch.dict(os.environ, {"MINIATURA_PROVEEDOR": "", "FICHA_FUENTES_EN_DESCRIPCION": "1"}).start()
        self.carpeta = video.crear_carpeta_video("prueba", "Cómo era vivir siendo verdugo en la Edad Media")
        g = self.carpeta / "01_guion"
        (g / "guion_verificado.md").write_text(GUION, encoding="utf-8")
        (g / "verificacion.json").write_text(json.dumps({
            "resumen": "15 datos revisados", "titulo_nota": "Fue en la Edad Moderna, no en la Edad Media.",
            "titulo_sugerido": "Cómo era vivir siendo verdugo en el siglo XVI",
            "afirmaciones": [{"estado": "verificada", "fuentes": ["https://en.wikipedia.org/wiki/Franz_Schmidt"]},
                             {"estado": "eliminada", "fuentes": ["https://no-debe-salir.example"]}]}), encoding="utf-8")
        a = self.carpeta / "02_audio"
        (a / "texto_locucion.txt").write_text(GUION + "\n", encoding="utf-8")
        (a / "transcripcion.json").write_text(json.dumps(transcripcion_de(GUION)), encoding="utf-8")

    def tearDown(self):
        mock.patch.stopall()
        self._tmp.cleanup()

    def estado(self):
        return json.loads((self.carpeta / "estado.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- ficha

class PruebasLimpieza(unittest.TestCase):
    def test_etiquetas_sin_hashtags_sin_duplicados_fijas_primero_y_maximo_500(self):
        muchas = [f"etiqueta número {i}" for i in range(80)]
        tags, fuera = ficha.preparar_etiquetas(["#Verdugo", "verdugo", "Historia", "Núremberg, Alemania"] + muchas,
                                               ["historia", "cómo era vivir"])
        linea = ", ".join(tags)
        self.assertLessEqual(len(linea), 500)
        self.assertEqual(tags[:2], ["historia", "cómo era vivir"])
        self.assertNotIn("#", linea)
        self.assertEqual(sum(1 for t in tags if t.lower() == "verdugo"), 1)
        self.assertNotIn("Historia", tags)                       # duplicado de la fija
        self.assertIn("Núremberg Alemania", tags)                 # sin coma interna
        self.assertTrue(fuera)

    def test_duplicados_por_acentos(self):
        tags, _ = ficha.preparar_etiquetas(["Núremberg", "nuremberg", "NUREMBERG"])
        self.assertEqual(tags, ["Núremberg"])

    def test_descripcion_sin_adornos(self):
        t, avisos = ficha.limpiar_descripcion(respuesta_claude()["descripcion"])
        for prohibido in ("🔥", "#", "http", "★", "- ", "!!!"):
            self.assertNotIn(prohibido, t)
        self.assertIn("Franz Schmidt fue verdugo de Núremberg. historia", t)
        self.assertIn("Llevó un cuaderno.", t)
        self.assertTrue(avisos)

    def test_descripcion_limpia_no_se_toca(self):
        limpio = "Franz Schmidt fue verdugo de Núremberg entre 1578 y 1617.\n\nLlevó un cuaderno: 361 ejecuciones."
        self.assertEqual(ficha.limpiar_descripcion(limpio), (limpio, []))

    def test_hook_de_mas_de_cuatro_palabras(self):
        h, d, avisos = ficha.limpiar_hook("El terrible diario secreto del verdugo", "verdugo")
        self.assertEqual(len(h.split()), 4)
        self.assertEqual(d, "secreto")                            # la destacada ya no está: la última
        self.assertTrue(avisos)


class PruebasFicha(Base):
    def test_genera_archivos_limpios(self):
        cl = ClaudeFalso()
        r = ficha.generar_ficha(self.carpeta, llamar=cl)
        d = self.carpeta / "06_ficha"
        self.assertEqual(len(cl.llamadas), 1)
        self.assertEqual(cl.llamadas[0]["herramientas"], "")
        self.assertIn("Edad Moderna", cl.llamadas[0]["sistema"])  # la nota del título llega a Claude
        self.assertIn("Te leo en los comentarios", cl.llamadas[0]["usuario"])
        titulo = (d / "titulo.txt").read_text(encoding="utf-8").strip()
        self.assertEqual(titulo, "Cómo era vivir siendo verdugo en el siglo XVI")
        desc = (d / "descripcion.txt").read_text(encoding="utf-8")
        self.assertNotIn("🔥", desc)
        self.assertIn("Fuentes:\nhttps://en.wikipedia.org/wiki/Franz_Schmidt", desc)
        self.assertNotIn("no-debe-salir", desc)                   # fuentes de datos eliminados, no
        etiquetas = (d / "etiquetas.txt").read_text(encoding="utf-8").strip()
        self.assertTrue(etiquetas.startswith("historia, curiosidades históricas, cómo era vivir, Franz Schmidt"))
        self.assertNotIn("#", etiquetas)
        self.assertLessEqual(len(etiquetas), 500)
        self.assertEqual(r["meta"]["caracteres_etiquetas"], len(etiquetas))
        self.assertTrue(self.estado()["pasos"]["ficha"]["hecho"])

    def test_reutiliza_sin_llamar_a_claude(self):
        ficha.generar_ficha(self.carpeta, llamar=ClaudeFalso())
        cl = ClaudeFalso()
        r = ficha.generar_ficha(self.carpeta, llamar=cl)
        self.assertTrue(r["reutilizada"])
        self.assertEqual(cl.llamadas, [])
        self.assertTrue(self.estado()["pasos"]["ficha"]["reutilizada"])

    def test_si_cambia_el_guion_vuelve_a_llamar(self):
        ficha.generar_ficha(self.carpeta, llamar=ClaudeFalso())
        g = self.carpeta / "01_guion" / "guion_verificado.md"
        g.write_text(GUION.replace("cuarenta", "treinta y nueve"), encoding="utf-8")
        cl = ClaudeFalso()
        r = ficha.generar_ficha(self.carpeta, llamar=cl)
        self.assertFalse(r["reutilizada"])
        self.assertEqual(len(cl.llamadas), 1)
        self.assertIn("el texto ha cambiado", " ".join(r["meta"]["motivos_regenerar"]))

    def test_si_cambian_las_reglas_del_canal_vuelve_a_llamar(self):
        ficha.generar_ficha(self.carpeta, llamar=ClaudeFalso())
        self.canal["reglas"]["etiquetas_fijas"] = ["otra"]
        cl = ClaudeFalso()
        ficha.generar_ficha(self.carpeta, llamar=cl)
        self.assertEqual(len(cl.llamadas), 1)

    def test_respeta_retoques_a_mano_y_forzar_los_guarda(self):
        ficha.generar_ficha(self.carpeta, llamar=ClaudeFalso())
        d = self.carpeta / "06_ficha"
        (d / "descripcion.txt").write_text("Mi descripción retocada.\n", encoding="utf-8")
        r = ficha.generar_ficha(self.carpeta, llamar=ClaudeFalso())
        self.assertEqual((d / "descripcion.txt").read_text(encoding="utf-8"), "Mi descripción retocada.\n")
        self.assertTrue(any("retocado a mano" in a for a in r["meta"]["avisos"]))
        r = ficha.generar_ficha(self.carpeta, llamar=ClaudeFalso())   # sigue detectándolo en la siguiente
        self.assertEqual((d / "descripcion.txt").read_text(encoding="utf-8"), "Mi descripción retocada.\n")
        cl = ClaudeFalso()
        ficha.generar_ficha(self.carpeta, llamar=cl, forzar=True)
        self.assertEqual(len(cl.llamadas), 1)
        self.assertNotEqual((d / "descripcion.txt").read_text(encoding="utf-8"), "Mi descripción retocada.\n")
        self.assertTrue(list(d.glob("descripcion.editado-*.txt")))

    def test_palabra_prohibida_avisa(self):
        r = ficha.generar_ficha(self.carpeta, llamar=ClaudeFalso(respuesta_claude(hook_miniatura="Una vida increíble")))
        self.assertTrue(any("increíble" in a for a in r["meta"]["avisos"]))


# ---------------------------------------------------------------- miniatura

class PruebasMiniatura(Base):
    def setUp(self):
        super().setUp()
        ficha.generar_ficha(self.carpeta, llamar=ClaudeFalso())
        self.falso = ProveedorFalso()
        mock.patch.dict(proveedores.PROVEEDORES, {"falso": lambda: self.falso}).start()

    def test_local_gratis_1280x720_menos_de_2mb(self):
        r = mini.generar_miniatura(self.carpeta)
        with Image.open(r["miniatura"]) as img:
            self.assertEqual(img.size, (1280, 720))
            self.assertEqual(img.format, "JPEG")
        self.assertLess(r["miniatura"].stat().st_size, 2 * 1024 * 1024)
        self.assertEqual(r["meta"]["coste_esta_vez"], 0)
        self.assertEqual(r["meta"]["composicion"]["lineas"], ["EL DIARIO", "DEL VERDUGO"])
        self.assertTrue(self.estado()["pasos"]["miniatura"]["hecho"])

    def test_de_pago_sin_confirmar_no_gasta(self):
        with self.assertRaises(PermissionError):
            mini.generar_miniatura(self.carpeta, proveedor="falso")
        self.assertEqual(self.falso.llamadas, 0)

    def test_de_pago_una_vez_y_despues_reutiliza(self):
        r = mini.generar_miniatura(self.carpeta, proveedor="falso", confirmado=True)
        self.assertEqual(self.falso.llamadas, 1)
        self.assertEqual(r["meta"]["coste_esta_vez"], 550)
        with Image.open(r["miniatura"]) as img:
            self.assertEqual(img.size, (1280, 720))                      # 1344x768 recortada
        r = mini.generar_miniatura(self.carpeta, proveedor="falso")       # sin confirmar: no hace falta
        self.assertEqual(self.falso.llamadas, 1)
        self.assertEqual(r["meta"]["coste_esta_vez"], 0)
        self.assertTrue(self.estado()["pasos"]["miniatura"]["reutilizada"])

    def test_si_solo_cambia_el_texto_se_recompone_gratis(self):
        mini.generar_miniatura(self.carpeta, proveedor="falso", confirmado=True)
        m = json.loads((self.carpeta / "06_ficha" / "ficha_meta.json").read_text(encoding="utf-8"))
        m["hook_miniatura"], m["palabra_destacada"] = "Sangre y honor", "honor"
        (self.carpeta / "06_ficha" / "ficha_meta.json").write_text(json.dumps(m), encoding="utf-8")
        r = mini.generar_miniatura(self.carpeta, proveedor="falso")
        self.assertEqual(self.falso.llamadas, 1)
        self.assertTrue(r["meta"]["recompuesta"])
        self.assertTrue(list((self.carpeta / "05_miniatura").glob("miniatura.anterior-*.jpg")))

    def test_si_cambia_el_prompt_pide_otro_fondo(self):
        mini.generar_miniatura(self.carpeta, proveedor="falso", confirmado=True)
        m = json.loads((self.carpeta / "06_ficha" / "ficha_meta.json").read_text(encoding="utf-8"))
        m["prompt_imagen"] = "An executioner's sword"
        (self.carpeta / "06_ficha" / "ficha_meta.json").write_text(json.dumps(m), encoding="utf-8")
        with self.assertRaises(PermissionError):
            mini.generar_miniatura(self.carpeta, proveedor="falso")
        mini.generar_miniatura(self.carpeta, proveedor="falso", confirmado=True)
        self.assertEqual(self.falso.llamadas, 2)

    def test_fondo_danado_se_regenera(self):
        mini.generar_miniatura(self.carpeta, proveedor="falso", confirmado=True)
        (self.carpeta / "05_miniatura" / "fondo.png").write_bytes(b"roto")
        mini.generar_miniatura(self.carpeta, proveedor="falso", confirmado=True)
        self.assertEqual(self.falso.llamadas, 2)

    def test_forzar(self):
        mini.generar_miniatura(self.carpeta, proveedor="falso", confirmado=True)
        mini.generar_miniatura(self.carpeta, proveedor="falso", confirmado=True, forzar=True)
        self.assertEqual(self.falso.llamadas, 2)
        self.assertTrue(list((self.carpeta / "05_miniatura").glob("fondo.anterior-*.png")))

    def test_formato_vertical(self):
        self.canal["reglas"]["formato_miniatura"] = "9:16"
        r = mini.generar_miniatura(self.carpeta)
        with Image.open(r["miniatura"]) as img:
            self.assertEqual(img.size, (720, 1280))

    def test_sin_ficha_avisa(self):
        (self.carpeta / "06_ficha" / "ficha_meta.json").unlink()
        with self.assertRaises(FileNotFoundError):
            mini.generar_miniatura(self.carpeta)

    def test_proveedor_del_canal_y_desconocido(self):
        self.canal["reglas"]["miniatura_proveedor"] = "falso"
        self.assertEqual(mini.plan(self.carpeta)["proveedor"], "falso")
        with self.assertRaises(proveedores.ErrorMiniatura):
            mini.generar_miniatura(self.carpeta, proveedor="no-existe")

    def test_openspeaker_espera_la_tarea_y_mide_creditos(self):
        cli = mock.Mock()
        cli.creditos.side_effect = [1000, 450]
        cli._peticion.return_value = {"task_id": "t1"}
        cli.esperar.return_value = {"status": "done", "metadata": {"images": [{"url": "https://cdn.x/img.png?dl=1"}]}}
        p = proveedores.OpenSpeaker()
        with mock.patch.object(p, "_cliente", return_value=cli), \
             mock.patch.object(proveedores, "_descargar", side_effect=lambda u, d: d.write_bytes(b"png")) as dl:
            info = p.generar("prompt", self.tmp / "f.png")
        self.assertEqual(info["coste"], 550)
        self.assertEqual(dl.call_args[0][0], "https://cdn.x/img.png?dl=1")
        self.assertEqual(cli._peticion.call_args[0][1], "/v3/image/generate")


# ---------------------------------------------------------------- subtítulos

class PruebasSubtitulos(Base):
    def test_srt_y_vtt_con_normas(self):
        r = subs.generar_subtitulos(self.carpeta)
        srt = r["srt"].read_text(encoding="utf-8")
        self.assertEqual(r["srt"].name, "subtitulos.es.srt")
        self.assertTrue(r["vtt"].read_text(encoding="utf-8").startswith("WEBVTT"))
        self.assertIn("1578", srt)                                # cifra del guion, no «mil quinientos…»
        self.assertNotIn("quinientos", srt)
        self.assertIn("¿habrías sobrevivido", srt)                # puntuación del guion
        for c in subs.construir_cues(subs.alinear(GUION, transcripcion_de(GUION)["palabras"])):
            self.assertLessEqual(len(c["lineas"]), 2)
            self.assertTrue(all(len(l) <= 42 for l in c["lineas"]))
            self.assertGreaterEqual(round(c["fin"] - c["inicio"], 2), 1.0)
            self.assertLessEqual(c["fin"] - c["inicio"], 7.0)
        self.assertEqual(r["meta"]["avisos"], [])
        self.assertTrue(self.estado()["pasos"]["subtitulos"]["hecho"])

    def test_tiempos_crecientes_y_sin_solapes(self):
        cues = subs.construir_cues(subs.alinear(GUION, transcripcion_de(GUION)["palabras"]))
        for a, b in zip(cues, cues[1:]):
            self.assertLessEqual(a["fin"], b["inicio"])
            self.assertLess(a["inicio"], a["fin"])

    def test_formato_de_tiempo(self):
        self.assertEqual(subs._t(3725.5, ","), "01:02:05,500")

    def test_sin_transcripcion_lo_dice(self):
        (self.carpeta / "02_audio" / "transcripcion.json").unlink()
        with self.assertRaises(FileNotFoundError) as ctx:
            subs.generar_subtitulos(self.carpeta)
        self.assertIn("transcripcion", str(ctx.exception))

    def test_respeta_retoque_a_mano(self):
        r = subs.generar_subtitulos(self.carpeta)
        r["srt"].write_text("1\n00:00:00,000 --> 00:00:02,000\nRetocado\n", encoding="utf-8")
        r2 = subs.generar_subtitulos(self.carpeta)
        self.assertIn("Retocado", r["srt"].read_text(encoding="utf-8"))
        self.assertTrue(any("retocado a mano" in a for a in r2["meta"]["avisos"]))


# ---------------------------------------------------------------- comando completo

class PruebasPublicacion(Base):
    def test_hace_los_tres_pasos_y_al_relanzar_no_gasta(self):
        from pipeline.publicacion import __main__ as pub
        cl = ClaudeFalso()
        with mock.patch.object(ficha.claude, "llamar_cli", cl), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(pub.main(["--carpeta", str(self.carpeta), "--sin-variantes"]), 0)
            self.assertEqual(pub.main(["--carpeta", str(self.carpeta), "--sin-variantes"]), 0)
        self.assertEqual(len(cl.llamadas), 1)
        self.assertIn("Reutilizando la ficha", out.getvalue())
        pasos = self.estado()["pasos"]
        self.assertTrue(all(pasos[p]["hecho"] for p in ("ficha", "miniatura", "subtitulos")))
        for f in ("05_miniatura/miniatura.jpg", "06_ficha/descripcion.txt", "06_ficha/etiquetas.txt",
                  "06_ficha/titulo.txt", "07_subtitulos/subtitulos.es.srt"):
            self.assertTrue((self.carpeta / f).exists(), f)

    def test_por_defecto_hace_tambien_las_variantes_de_cada_ia(self):
        from pipeline.publicacion import __main__ as pub
        from pipeline.miniatura import variantes
        self.canal["reglas"] = {"miniatura_variantes": 2, "miniatura_proveedores": ["local", "nanobanana_flow"]}
        ideas = {"conceptos": [{"proveedor": p, "estilo": f"e{p}{k}", "concepto": "c", "hook": f"HOOK {k}",
                                "destacada": "HOOK", "color": "rojo", "prompt": f"s {p} {k}"}
                               for p in ("local", "nanobanana_flow") for k in range(2)]}
        original = variantes.generar_todas
        llamadas = []

        def todas(carpeta, **kw):
            llamadas.append(kw)
            return original(carpeta, llamar=lambda *a, **k: (ideas, {}, ""), **kw)
        with mock.patch.object(ficha.claude, "llamar_cli", ClaudeFalso()), \
             mock.patch.object(variantes, "generar_todas", todas), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(pub.main(["--carpeta", str(self.carpeta)]), 0)
        self.assertEqual(len(llamadas), 1)
        self.assertIn("variantes nanobanana_flow: 0/2 listas, 2 por importar", out.getvalue())
        self.assertTrue((variantes.ruta(self.carpeta, "local") / "miniatura_02.jpg").exists())

    def test_si_falla_la_ficha_los_subtitulos_salen_igual(self):
        from pipeline.publicacion import __main__ as pub
        from pipeline.guion.claude import LimiteClaude
        with mock.patch.object(ficha.claude, "llamar_cli", side_effect=LimiteClaude("límite")), \
             redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(pub.main(["--carpeta", str(self.carpeta)]), 1)
        self.assertTrue((self.carpeta / "07_subtitulos" / "subtitulos.es.srt").exists())
        self.assertFalse(self.estado()["pasos"]["ficha"]["hecho"])


class PruebasGrokYChatGPT(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _png_b64(self):
        import base64
        buf = io.BytesIO()
        Image.new("RGB", (1344, 768), (10, 10, 10)).save(buf, "PNG")
        return base64.b64encode(buf.getvalue()).decode()

    def test_grok_pide_16_9_y_guarda_la_imagen(self):
        with mock.patch.dict(os.environ, {"XAI_API_KEY": "clave-falsa", "GROK_IMAGE_MODEL": ""}), \
             mock.patch.object(proveedores, "_http", return_value={"data": [{"b64_json": self._png_b64()}],
                                                                   "model": "grok-imagine-image-2.0"}) as h:
            info = proveedores.Grok().generar("a notebook", self.tmp / "f.png", "16:9")
        url, cuerpo, cab = h.call_args[0]
        self.assertEqual(url, "https://api.x.ai/v1/images/generations")
        self.assertEqual(cuerpo["aspect_ratio"], "16:9")
        self.assertEqual(cuerpo["model"], "grok-imagine-image-2.0")
        self.assertEqual(cab["Authorization"], "Bearer clave-falsa")
        self.assertEqual(info["coste"], 0.04)
        with Image.open(self.tmp / "f.png") as im:
            self.assertEqual(im.size, (1344, 768))

    def test_grok_es_de_pago_y_sin_clave_avisa(self):
        self.assertTrue(proveedores.Grok.de_pago)
        with mock.patch.dict(os.environ, {"XAI_API_KEY": ""}), self.assertRaises(RuntimeError):
            proveedores.Grok().generar("x", self.tmp / "f.png")

    def _run(self, respuestas):
        """Simula subprocess.run: 1.º «codex login status», 2.º «codex exec»."""
        llamadas = []

        def falso(cmd, **kw):
            llamadas.append((cmd, kw))
            r = respuestas[min(len(llamadas), len(respuestas)) - 1]
            if callable(r):
                return r(cmd, kw)
            return r
        return falso, llamadas

    @staticmethod
    def _res(code=0, out="", err=""):
        import types
        return types.SimpleNamespace(returncode=code, stdout=out, stderr=err)

    def test_chatgpt_sin_sesion_lo_dice_y_no_genera(self):
        falso, llamadas = self._run([self._res(1, "Not logged in")])
        with mock.patch.object(proveedores.subprocess, "run", side_effect=falso), \
             mock.patch.object(proveedores.ChatGPT, "ruta", return_value="codex"):
            with self.assertRaises(proveedores.ErrorMiniatura) as ctx:
                proveedores.ChatGPT().generar("x", self.tmp / "f.png")
        self.assertIn("CODEX_HOME", str(ctx.exception))
        self.assertEqual(len(llamadas), 1)

    def test_chatgpt_genera_con_codex_exec(self):
        def exec_ok(cmd, kw):
            carpeta = Path(cmd[cmd.index("-C") + 1])
            Image.new("RGB", (1536, 1024), (5, 5, 5)).save(carpeta / "img_01.png")
            return self._res(0, "img_01.png")
        falso, llamadas = self._run([self._res(0, "Logged in using ChatGPT"), exec_ok])
        with mock.patch.object(proveedores.subprocess, "run", side_effect=falso), \
             mock.patch.object(proveedores.ChatGPT, "ruta", return_value="codex"):
            info = proveedores.ChatGPT().generar("a notebook", self.tmp / "f.png", "16:9")
        cmd, kw = llamadas[1]
        self.assertEqual(cmd[:2], ["codex", "exec"])
        self.assertIn("workspace-write", cmd)
        self.assertIn('approval_policy="never"', cmd)
        self.assertTrue(kw["env"]["CODEX_HOME"])
        self.assertIn("image generation tool", kw["input"])
        self.assertIn("1536x1024", kw["input"])
        self.assertEqual(info["coste"], 0)
        self.assertFalse(proveedores.ChatGPT.de_pago)
        with Image.open(self.tmp / "f.png") as im:
            self.assertEqual(im.size, (1536, 1024))

    def test_chatgpt_limite_de_uso_para_sin_reintentar(self):
        falso, llamadas = self._run([self._res(0, "Logged in"),
                                     self._res(1, "", "ERROR: You've hit your usage limit. Try again in 3 hours.")])
        with mock.patch.object(proveedores.subprocess, "run", side_effect=falso), \
             mock.patch.object(proveedores.ChatGPT, "ruta", return_value="codex"):
            with self.assertRaises(proveedores.LimiteChatGPT):
                proveedores.ChatGPT().generar("x", self.tmp / "f.png")
        self.assertEqual(len(llamadas), 2)

    def test_chatgpt_sin_imagen_es_error(self):
        falso, _ = self._run([self._res(0, "Logged in"), self._res(0, "No pude")])
        with mock.patch.object(proveedores.subprocess, "run", side_effect=falso), \
             mock.patch.object(proveedores.ChatGPT, "ruta", return_value="codex"), \
             mock.patch.object(proveedores.ChatGPT, "_carpeta_imagenes", return_value=self.tmp / "nada"):
            with self.assertRaises(proveedores.ErrorMiniatura):
                proveedores.ChatGPT().generar("x", self.tmp / "f.png")

    def test_fondo_jpg_se_guarda_como_png(self):
        origen = self.tmp / "x.png"
        Image.new("RGB", (100, 50)).save(origen, "JPEG")
        mini._a_png(origen, self.tmp / "fondo.png")
        with Image.open(self.tmp / "fondo.png") as im:
            self.assertEqual(im.format, "PNG")


class PruebasVariantes(Base):
    CONCEPTOS = [{"concepto": f"idea {k}", "hook": f"GANCHO NUMERO {k}", "destacada": "NUMERO", "color": "rojo",
                  "prompt": f"scene {k}", "id": 10 + k} for k in range(1, 4)]

    def setUp(self):
        super().setUp()
        from pipeline.miniatura import variantes
        self.v = variantes
        self.falso = ProveedorFalso()
        mock.patch.dict(proveedores.PROVEEDORES, {"falso": lambda: self.falso}).start()
        d = variantes.ruta(self.carpeta, "falso")
        d.mkdir(parents=True)
        (d / "conceptos.json").write_text(json.dumps({"conceptos": self.CONCEPTOS}), encoding="utf-8")
        self.d = d

    def test_genera_n_variantes_con_hoja_y_no_toca_la_principal(self):
        r = self.v.generar_variantes(self.carpeta, 3, proveedor="falso", confirmado=True)
        self.assertEqual(self.falso.llamadas, 3)
        for k in (11, 12, 13):
            with Image.open(self.d / f"miniatura_{k}.jpg") as im:
                self.assertEqual(im.size, (1280, 720))
        self.assertTrue((self.d / "hoja_contactos.jpg").exists())
        self.assertFalse((self.carpeta / "05_miniatura" / "miniatura.jpg").exists())
        self.assertEqual(r["meta"]["coste_esta_vez"], 1650)

    def test_de_pago_sin_confirmar_no_gasta_y_luego_reutiliza(self):
        with self.assertRaises(PermissionError):
            self.v.generar_variantes(self.carpeta, 3, proveedor="falso")
        self.assertEqual(self.falso.llamadas, 0)
        self.v.generar_variantes(self.carpeta, 3, proveedor="falso", confirmado=True)
        r = self.v.generar_variantes(self.carpeta, 3, proveedor="falso")  # sin --confirmar: todo reutilizado
        self.assertEqual(self.falso.llamadas, 3)
        self.assertEqual(r["meta"]["coste_esta_vez"], 0)

    def test_cambiar_un_prompt_regenera_solo_esa(self):
        self.v.generar_variantes(self.carpeta, 3, proveedor="falso", confirmado=True)
        c = json.loads((self.d / "conceptos.json").read_text(encoding="utf-8"))
        c["conceptos"][1]["prompt"] = "otra escena"
        (self.d / "conceptos.json").write_text(json.dumps(c), encoding="utf-8")
        self.v.generar_variantes(self.carpeta, 3, proveedor="falso", confirmado=True)
        self.assertEqual(self.falso.llamadas, 4)

    def test_sin_conceptos_los_propone_claude(self):
        (self.d / "conceptos.json").unlink()
        llamar = mock.Mock(return_value=({"conceptos": self.CONCEPTOS}, {}, ""))
        self.v.generar_variantes(self.carpeta, 3, proveedor="falso", confirmado=True, llamar=llamar)
        self.assertEqual(llamar.call_count, 1)
        self.assertTrue((self.d / "conceptos.json").exists())

    def test_limite_de_chatgpt_guarda_lo_hecho_y_para(self):
        class Lote(ProveedorFalso):
            def __init__(self):
                super().__init__()
                self.tandas = 0

            def generar_lote(self, trabajos, aspecto="16:9"):
                self.tandas += 1
                if self.tandas > 1:
                    raise proveedores.LimiteChatGPT("usage limit")
                return [self.generar(p, t, aspecto) for p, t in trabajos]
        lote = Lote()
        mock.patch.dict(proveedores.PROVEEDORES, {"falso": lambda: lote}).start()
        with mock.patch.dict(os.environ, {"CHATGPT_LOTE": "2"}), self.assertRaises(proveedores.LimiteChatGPT):
            self.v.generar_variantes(self.carpeta, 3, proveedor="falso", confirmado=True)
        meta = json.loads((self.d / "variantes.json").read_text(encoding="utf-8"))
        hechas = [v for v in meta["variantes"] if v.get("huella_fondo")]
        self.assertEqual(len(hechas), 2)
        lote.tandas = 0
        self.v.generar_variantes(self.carpeta, 3, proveedor="falso", confirmado=True)
        self.assertEqual(lote.llamadas, 3)  # solo se rehace la que faltaba


class PruebasImportManual(Base):
    def test_importa_fondos_de_una_carpeta_sin_coste_y_en_su_carpeta(self):
        from pipeline.miniatura import variantes
        origen = self.tmp / "flow"
        origen.mkdir()
        for k in (21, 22):
            Image.new("RGB", (1376, 768), (30, 60, 90)).save(origen / f"fondo_{k}.png")
        d = variantes.ruta(self.carpeta, "nanobanana_flow")
        self.assertEqual(d.name, "variantes_nanobanana")
        d.mkdir(parents=True)
        conceptos = [{"id": k, "concepto": "x", "hook": "DOS PALABRAS", "destacada": "DOS", "color": "azul",
                      "prompt": f"p{k}"} for k in (21, 22)]
        (d / "conceptos.json").write_text(json.dumps({"conceptos": conceptos}), encoding="utf-8")
        with mock.patch.dict(os.environ, {"MINIATURA_MANUAL_DIR": str(origen)}):
            r = variantes.generar_variantes(self.carpeta, 2, proveedor="nanobanana_flow")  # sin --confirmar
        self.assertEqual(r["meta"]["coste_esta_vez"], 0)
        for k in (21, 22):
            with Image.open(d / f"miniatura_{k}.jpg") as im:
                self.assertEqual(im.size, (1280, 720))

    def test_falta_un_fondo_lo_dice_y_sigue_con_los_demas(self):
        from pipeline.miniatura import variantes
        origen = self.tmp / "flow"
        origen.mkdir()
        Image.new("RGB", (1376, 768)).save(origen / "fondo_01.png")
        d = variantes.ruta(self.carpeta, "manual")
        d.mkdir(parents=True)
        (d / "conceptos.json").write_text(json.dumps({"conceptos": [
            {"hook": "UNO", "destacada": "UNO", "color": "rojo", "prompt": "a"},
            {"hook": "DOS", "destacada": "DOS", "color": "rojo", "prompt": "b"}]}), encoding="utf-8")
        with mock.patch.dict(os.environ, {"MINIATURA_MANUAL_DIR": str(origen)}):
            r = variantes.generar_variantes(self.carpeta, 2, proveedor="manual")
        pendientes = [v for v in r["meta"]["variantes"] if v.get("pendiente")]
        self.assertEqual(len(pendientes), 1)  # falta importar: queda pendiente, no es un error
        self.assertIn("fondo_02", pendientes[0]["pendiente"])
        self.assertFalse([v for v in r["meta"]["variantes"] if v.get("error")])
        self.assertTrue((d / "miniatura_01.jpg").exists())


class PruebasDiezPorIA(Base):
    """Paso por defecto: N variantes por cada IA del canal, con ideas de estilos distintos para cada una."""

    def setUp(self):
        super().setUp()
        from pipeline.miniatura import variantes
        self.v = variantes
        self.pago = ProveedorFalso()
        self.gratis = ProveedorFalso()
        self.gratis.de_pago = False
        mock.patch.dict(proveedores.PROVEEDORES, {"pago": lambda: self.pago, "gratis": lambda: self.gratis}).start()

    def claude(self, nombres, n):
        def llamar(sistema, usuario, **kw):
            llamar.llamadas.append((sistema, usuario))
            return ({"conceptos": [{"proveedor": p, "estilo": f"estilo {p} {k}", "concepto": "c",
                                    "hook": f"GANCHO {p.upper()} {k}", "destacada": "GANCHO", "color": "rojo",
                                    "prompt": f"scene {p} {k}"} for p in nombres for k in range(n)]}, {}, "")
        llamar.llamadas = []
        return llamar

    def test_una_lluvia_para_todas_las_ias_y_numeracion_seguida(self):
        llamar = self.claude(["gratis", "grok_imagine_web"], 3)
        r = self.v.generar_todas(self.carpeta, n=3, nombres=["gratis", "grok_imagine_web"], llamar=llamar)
        self.assertEqual(len(llamar.llamadas), 1)
        self.assertIn("gratis", llamar.llamadas[0][0])
        ids = {p: [c["id"] for c in self.v.conceptos_de(self.carpeta, p)] for p in ("gratis", "grok_imagine_web")}
        self.assertEqual(ids, {"gratis": [1, 2, 3], "grok_imagine_web": [4, 5, 6]})
        self.assertTrue(r["gratis"]["ok"])
        self.assertTrue((self.v.ruta(self.carpeta, "gratis") / "hoja_contactos.jpg").exists())
        self.assertTrue((self.carpeta / "05_miniatura" / "lluvia_ideas.md").exists())

    def test_grok_web_escribe_prompts_espera_la_importacion_y_luego_compone(self):
        llamar = self.claude(["grok_imagine_web"], 2)
        r = self.v.generar_todas(self.carpeta, n=2, nombres=["grok_imagine_web"], llamar=llamar)  # sin --confirmar
        d = self.v.ruta(self.carpeta, "grok_imagine_web")
        self.assertEqual(d.name, "variantes_grok_web")
        self.assertEqual(r["grok_imagine_web"]["pendientes_importar"], 2)
        self.assertTrue(r["grok_imagine_web"]["ok"])  # pendiente no es error
        self.assertIn("scene grok_imagine_web 0", (d / "prompts_grok.md").read_text(encoding="utf-8"))
        marca = video.leer_estado(self.carpeta)["pendiente_importar"]  # para el panel: esperar, no error
        self.assertEqual(marca["grok_imagine_web"]["faltan"], 2)
        self.assertEqual(Path(marca["grok_imagine_web"]["carpeta"]).parts[-2:], ("variantes_grok_web", "importar"))
        for k in (1, 2):
            Image.new("RGB", (1408, 792), (70, 70, 70)).save(d / "importar" / f"fondo_{k:02d}.png")
        r = self.v.generar_todas(self.carpeta, n=2, nombres=["grok_imagine_web"], llamar=llamar)
        self.assertEqual(r["grok_imagine_web"]["pendientes_importar"], 0)
        self.assertTrue((d / "miniatura_02.jpg").exists())
        self.assertNotIn("pendiente_importar", video.leer_estado(self.carpeta))
        self.assertEqual(len(llamar.llamadas), 1)  # las ideas se reutilizan

    def test_proveedor_de_pago_sin_confirmar_no_para_a_los_demas(self):
        llamar = self.claude(["pago", "gratis"], 2)
        r = self.v.generar_todas(self.carpeta, n=2, nombres=["pago", "gratis"], llamar=llamar)
        self.assertIn("PermissionError", r["pago"]["error"])
        self.assertEqual(self.pago.llamadas, 0)
        self.assertTrue(r["gratis"]["ok"])
        self.assertEqual(self.gratis.llamadas, 2)

    def test_ideas_existentes_se_respetan_y_las_nuevas_evitan_sus_estilos(self):
        d = self.v.ruta(self.carpeta, "gratis")
        d.mkdir(parents=True)
        (d / "conceptos.json").write_text(json.dumps({"conceptos": [
            {"estilo": "plastilina", "concepto": "c", "hook": "UNO", "destacada": "UNO", "color": "rojo", "prompt": "a"},
            {"estilo": "tilt-shift", "concepto": "c", "hook": "DOS", "destacada": "DOS", "color": "rojo", "prompt": "b"}]}),
            encoding="utf-8")
        llamar = self.claude(["grok_imagine_web"], 2)
        self.v.generar_todas(self.carpeta, n=2, nombres=["gratis", "grok_imagine_web"], llamar=llamar)
        self.assertEqual(len(llamar.llamadas), 1)
        self.assertIn("plastilina", llamar.llamadas[0][1])
        self.assertNotIn("- gratis:", llamar.llamadas[0][0])
        self.assertEqual([c["hook"] for c in self.v.conceptos_de(self.carpeta, "gratis")], ["UNO", "DOS"])

    def test_si_falla_la_nueva_imagen_no_se_pierde_el_fondo_anterior(self):
        llamar = self.claude(["gratis"], 1)
        self.v.generar_todas(self.carpeta, n=1, nombres=["gratis"], llamar=llamar)
        d = self.v.ruta(self.carpeta, "gratis")
        antes = (d / "fondo_01.png").read_bytes()
        self.gratis.generar = mock.Mock(side_effect=proveedores.ErrorMiniatura("caído"))
        self.v.generar_todas(self.carpeta, n=1, nombres=["gratis"], forzar=True, llamar=llamar)
        self.assertEqual((d / "fondo_01.png").read_bytes(), antes)

    def test_lista_por_defecto_y_validacion_del_canal(self):
        from pipeline import canales
        self.assertEqual(self.v.proveedores_canal({}), ["grok_imagine_web", "chatgpt", "nanobanana_flow"])
        self.assertEqual(self.v.variantes_canal({}), 10)
        base = {"nombre": "X", "idioma": "es", "nicho": "h", "estilo": "realista",
                "voz": {"proveedor": "openspeaker", "id": "v", "velocidad": 1.0}}
        self.assertEqual(canales.validar_canal(base, "x")["reglas"]["miniatura_variantes"], 10)
        with self.assertRaises(canales.CanalInvalido):
            canales.validar_canal(dict(base, reglas={"miniatura_proveedores": ["noexiste"]}), "x")
        with self.assertRaises(canales.CanalInvalido):
            canales.validar_canal(dict(base, reglas={"miniatura_variantes": 0}), "x")


if __name__ == "__main__":
    unittest.main()
