"""Pruebas del paso «audio» (OpenSpeaker simulado; los audios de prueba se fabrican con ffmpeg).

python -m unittest tests.test_voz -v
"""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pipeline.video as video
from pipeline.voz import calidad, locutor
from pipeline.voz.locutor import LocucionFallida, generar_locucion
from pipeline.voz.texto import contar_palabras_habladas, dividir_en_trozos, limpiar_texto

FRASE = "La ciudad de Núremberg vivía entre murallas y campanas."
FINAL = "Y tú, ¿habrías sobrevivido en esa época? Te leo en los comentarios."
GUION = "\n\n".join([" ".join([FRASE] * 10)] * 3 + [FINAL])  # ~280 palabras ≈ 112 s a 150 ppm
VOZ = {"proveedor": "openspeaker", "id": "elevenlabs_prueba", "modelo": "eleven_multilingual_v2",
       "velocidad": 1.0, "transcripcion": True, "palabras_por_minuto": 150}


def audio(ruta: Path, voz_s: float, silencio_ini=0.0, silencio_fin=0.0, hueco_s=0.0):
    """Tono continuo (voz) con silencios opcionales al principio, en medio y al final."""
    partes, filtros = [], []
    def sil(d):
        partes.extend(["-f", "lavfi", "-t", f"{d}", "-i", "anullsrc=r=44100:cl=mono"])
    def tono(d):
        partes.extend(["-f", "lavfi", "-t", f"{d}", "-i", "sine=frequency=220:sample_rate=44100"])
    orden = []
    if silencio_ini: sil(silencio_ini); orden.append(1)
    if hueco_s:
        tono(voz_s / 2); sil(hueco_s); tono(voz_s / 2); orden += [1, 1, 1]
    else:
        tono(voz_s); orden.append(1)
    if silencio_fin: sil(silencio_fin); orden.append(1)
    n = len(orden)
    entradas = "".join(f"[{i}:a]" for i in range(n))
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *partes, "-filter_complex",
                    f"{entradas}concat=n={n}:v=0:a=1[a]", "-map", "[a]", "-c:a", "libmp3lame", "-b:a", "64k",
                    str(ruta)], check=True)
    return ruta


class ClienteFalso:
    """Imita ClienteOpenSpeaker. `guiones`: una lista de dicts por intento con cómo debe salir el audio."""
    def __init__(self, tmp: Path, guiones: list[dict], creditos=100_000):
        self.tmp, self.guiones, self.saldo = tmp, list(guiones), creditos
        self.llamadas, self.n = [], 0
        self._tareas = {}

    def creditos(self):
        return self.saldo

    def crear_tts(self, texto, voice_id, velocidad=1.0, modelo=None, transcripcion=True):
        self.llamadas.append({"texto": texto, "voice_id": voice_id, "velocidad": velocidad, "modelo": modelo,
                              "transcripcion": transcripcion})
        g = self.guiones[min(self.n, len(self.guiones) - 1)]
        self.n += 1
        coste = round(len(texto) * 1.29)
        self.saldo -= coste
        tid = f"t{self.n}"
        ruta = self.tmp / f"{tid}.mp3"
        esperado = calidad.duracion_esperada(texto, 150)
        audio(ruta, esperado * g.get("factor", 1.0), g.get("ini", 0), g.get("fin", 0), g.get("hueco", 0))
        oido = g.get("oido", texto)
        palabras = [{"text": w, "start": i * 0.4, "end": i * 0.4 + 0.3, "type": "word"}
                    for i, w in enumerate(oido.split())]
        self._tareas[tid] = {"id": tid, "status": "done", "credit_cost": coste, "metadata": {
            "audio_url": str(ruta), "json_url": f"json:{tid}", "transcript_credit_cost": 10,
            "data": {"model_id": modelo}}, "_tr": [{"text": oido, "words": palabras}]}
        return tid

    def esperar(self, tid):
        return self._tareas[tid]

    def descargar(self, url, destino):
        Path(destino).write_bytes(Path(url).read_bytes())
        return destino

    def descargar_json(self, url):
        return self._tareas[url.split(":", 1)[1]]["_tr"]


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.salida = self.tmp / "salida"
        canal = {"id": "prueba", "nombre": "Prueba", "voz": dict(VOZ), "reglas": {}}
        mock.patch.object(video, "CARPETA_SALIDA", self.salida).start()
        mock.patch.object(video, "cargar_canal", return_value=canal).start()
        mock.patch.object(locutor, "cargar_canal", return_value=canal).start()
        mock.patch.dict(os.environ, {"CALLMEBOT_PHONE": "", "CALLMEBOT_API_KEY": "", "CALLMEBOT_APIKEY": "",
                                     "VOZ_MAX_CARACTERES": ""}).start()
        self.carpeta = video.crear_carpeta_video("prueba", "Verdugo de prueba")
        (self.carpeta / "01_guion" / "guion_verificado.md").write_text(GUION, encoding="utf-8")

    def tearDown(self):
        mock.patch.stopall()
        self._tmp.cleanup()

    def estado(self):
        return json.loads((self.carpeta / "estado.json").read_text(encoding="utf-8"))


class PruebasTexto(unittest.TestCase):
    def test_limpia_markdown_y_acotaciones(self):
        t = limpiar_texto("# Título\n\n**Hola** mundo [VISUAL: plano de la plaza]\n\n[Música tensa]\n\n- uno")
        self.assertEqual(t, "Hola mundo\n\nuno")

    def test_numeros_cuentan_como_varias_palabras(self):
        self.assertEqual(contar_palabras_habladas("En 1578 había 15 verdugos"), 3 + 4 + 1)

    def test_trozos_respetan_maximo_y_no_pierden_texto(self):
        trozos = dividir_en_trozos(GUION, 300)
        self.assertTrue(all(len(t) <= 300 for t in trozos))
        self.assertEqual(" ".join(" ".join(trozos).split()), " ".join(GUION.split()))


class PruebasCalidad(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.esperado = calidad.duracion_esperada(GUION, 150)

    def tearDown(self):
        self._tmp.cleanup()

    def test_audio_bueno_pasa(self):
        r = calidad.evaluar(audio(self.tmp / "a.mp3", self.esperado, 0.2, 0.4), GUION, 150, transcripcion=GUION)
        self.assertTrue(r["ok"], r["fallos"])

    def test_silencio_largo_al_principio_y_al_final(self):
        r = calidad.evaluar(audio(self.tmp / "a.mp3", self.esperado, 3.0, 4.0), GUION, 150)
        self.assertFalse(r["ok"])
        texto = " ".join(r["fallos"])
        self.assertIn("principio", texto)
        self.assertIn("final", texto)

    def test_hueco_a_mitad(self):
        r = calidad.evaluar(audio(self.tmp / "a.mp3", self.esperado, hueco_s=4.0), GUION, 150)
        self.assertTrue(any("pausa" in f for f in r["fallos"]), r["fallos"])

    def test_duracion_corta_es_corte(self):
        r = calidad.evaluar(audio(self.tmp / "a.mp3", self.esperado * 0.6), GUION, 150)
        self.assertTrue(any("cortado" in f for f in r["fallos"]), r["fallos"])

    def test_transcripcion_que_no_llega_al_final(self):
        oido = GUION.rsplit(FINAL, 1)[0]
        r = calidad.evaluar(audio(self.tmp / "a.mp3", self.esperado), GUION, 150, transcripcion=oido)
        self.assertTrue(any("corte a mitad de frase" in f for f in r["fallos"]), r["fallos"])

    def test_cifras_escritas_en_letra_no_cuentan_como_fallo(self):
        texto = "En 1578 empezó. " + GUION
        oido = "En mil quinientos setenta y ocho empezó. " + GUION
        r = calidad.comparar_transcripcion(texto, oido, calidad.Umbrales())
        self.assertGreaterEqual(r["cobertura"], 0.95)
        self.assertTrue(r["final_ok"])


class PruebasLocucion(Base):
    def test_sin_confirmar_no_gasta(self):
        cli = ClienteFalso(self.tmp, [{}])
        with self.assertRaises(PermissionError):
            generar_locucion(self.carpeta, cliente=cli)
        self.assertEqual(cli.llamadas, [])

    def test_bien_a_la_primera(self):
        cli = ClienteFalso(self.tmp, [{"ini": 0.2, "fin": 0.3}])
        r = generar_locucion(self.carpeta, cliente=cli, confirmado=True)
        self.assertTrue(r["audio"].exists())
        self.assertEqual(len(cli.llamadas), 1)
        self.assertEqual(cli.llamadas[0]["voice_id"], "elevenlabs_prueba")
        self.assertEqual(cli.llamadas[0]["modelo"], "eleven_multilingual_v2")
        self.assertNotIn("**", cli.llamadas[0]["texto"])
        m = json.loads((self.carpeta / "02_audio" / "locucion.json").read_text(encoding="utf-8"))
        self.assertTrue(m["aceptado"])
        self.assertEqual(m["intentos"][0]["creditos_gastados"], round(len(cli.llamadas[0]["texto"]) * 1.29))
        self.assertTrue((self.carpeta / "02_audio" / "transcripcion.json").exists())
        self.assertTrue(self.estado()["pasos"]["audio"]["hecho"])

    def test_falla_una_vez_y_el_reintento_sale_bien(self):
        cli = ClienteFalso(self.tmp, [{"ini": 4.0}, {}])
        r = generar_locucion(self.carpeta, cliente=cli, confirmado=True)
        self.assertEqual(len(cli.llamadas), 2)
        m = r["meta"]
        self.assertFalse(m["intentos"][0]["ok"])
        self.assertTrue(m["intentos"][1]["ok"])
        self.assertTrue((self.carpeta / "02_audio" / "locucion.fallido-1.mp3").exists())
        self.assertTrue(self.estado()["pasos"]["audio"]["hecho"])

    def test_falla_dos_veces_para_marca_error_y_avisa(self):
        cli = ClienteFalso(self.tmp, [{"factor": 0.5}, {"oido": GUION.rsplit(FINAL, 1)[0]}])
        with mock.patch.object(locutor, "avisar", return_value="WhatsApp no configurado") as av:
            with self.assertRaises(LocucionFallida):
                generar_locucion(self.carpeta, cliente=cli, confirmado=True)
        self.assertEqual(len(cli.llamadas), 2)          # nunca un tercer intento
        av.assert_called_once()
        self.assertIn("ha fallado el control de calidad 2 veces", av.call_args[0][0])
        paso = self.estado()["pasos"]["audio"]
        self.assertFalse(paso["hecho"])
        self.assertTrue(paso["error"])
        self.assertTrue(any("Intento 1" in x for x in paso["motivos"]))
        self.assertTrue(any("Intento 2" in x for x in paso["motivos"]))
        self.assertFalse((self.carpeta / "02_audio" / "locucion.mp3").exists())

    def test_whatsapp_se_envia_si_hay_claves(self):
        cli = ClienteFalso(self.tmp, [{"factor": 0.5}])
        with mock.patch.dict(os.environ, {"CALLMEBOT_PHONE": "+34600000000", "CALLMEBOT_API_KEY": "123"}), \
             mock.patch("urllib.request.urlopen") as uo:
            uo.return_value.__enter__.return_value.status = 200
            with self.assertRaises(LocucionFallida):
                generar_locucion(self.carpeta, cliente=cli, confirmado=True)
        url = uo.call_args[0][0]
        self.assertIn("api.callmebot.com", url)
        self.assertIn("phone=%2B34600000000", url)

    def test_trozos_se_unen_en_un_solo_audio(self):
        cli = ClienteFalso(self.tmp, [{}])
        with mock.patch.dict(os.environ, {"VOZ_MAX_CARACTERES": "600"}):
            r = generar_locucion(self.carpeta, cliente=cli, confirmado=True)
        self.assertGreater(len(cli.llamadas), 1)
        dur = calidad.duracion_audio(r["audio"])
        self.assertAlmostEqual(dur, calidad.duracion_esperada(limpiar_texto(GUION), 150), delta=3)

    def test_sin_guion_verificado_usa_guion_con_aviso(self):
        (self.carpeta / "01_guion" / "guion_verificado.md").rename(self.carpeta / "01_guion" / "guion.md")
        r = generar_locucion(self.carpeta, cliente=ClienteFalso(self.tmp, [{}]), confirmado=True)
        self.assertEqual(r["meta"]["origen_texto"], "guion.md")
        self.assertTrue(any("SIN verificar" in a for a in r["meta"]["avisos"]))

    def test_error_de_openspeaker_cuenta_como_intento(self):
        cli = ClienteFalso(self.tmp, [{}])
        original = cli.esperar
        llamadas = {"n": 0}
        def esperar(tid):
            llamadas["n"] += 1
            if llamadas["n"] == 1:
                raise locutor.ErrorOpenSpeaker("La tarea ha fallado en OpenSpeaker: error")
            return original(tid)
        cli.esperar = esperar
        r = generar_locucion(self.carpeta, cliente=cli, confirmado=True)
        self.assertIn("Error al generar", r["meta"]["intentos"][0]["fallos"][0])
        self.assertTrue(r["meta"]["aceptado"])

    def test_canal_sin_voz_no_gasta(self):
        locutor.cargar_canal.return_value = {"id": "prueba", "voz": {"proveedor": "openspeaker", "id": "PENDIENTE"}}
        cli = ClienteFalso(self.tmp, [{}])
        with self.assertRaises(ValueError):
            generar_locucion(self.carpeta, cliente=cli, confirmado=True)
        self.assertEqual(cli.llamadas, [])


class PruebasReutilizar(Base):
    """Nunca pagar la voz dos veces: se reutiliza la locución válida salvo que algo haya cambiado."""

    def generar_buena(self):
        cli = ClienteFalso(self.tmp, [{}])
        r = generar_locucion(self.carpeta, cliente=cli, confirmado=True)
        self.assertFalse(r["reutilizada"])
        self.assertEqual(len(cli.llamadas), 1)
        return r

    def meta(self):
        return json.loads((self.carpeta / "02_audio" / "locucion.json").read_text(encoding="utf-8"))

    def test_guarda_huella_al_generar(self):
        self.generar_buena()
        h = self.meta()["huella"]
        self.assertEqual(h["archivo"], "locucion.mp3")
        self.assertEqual(h["sha256"], video.sha256_archivo(self.carpeta / "02_audio" / "locucion.mp3"))
        self.assertEqual(h["entradas"]["voz"], "elevenlabs_prueba")
        self.assertEqual(h["entradas"]["texto_sha256"], video.sha256_texto(limpiar_texto(GUION)))

    def test_reutiliza_sin_llamar_a_openspeaker_ni_confirmar(self):
        self.generar_buena()
        cli = ClienteFalso(self.tmp, [{}])
        sha = self.meta()["huella"]["sha256"]
        r = generar_locucion(self.carpeta, cliente=cli)          # sin confirmado: no hace falta
        self.assertTrue(r["reutilizada"])
        self.assertEqual(r["creditos_gastados"], 0)
        self.assertEqual(cli.llamadas, [])
        self.assertEqual(video.sha256_archivo(r["audio"]), sha)  # el audio no se toca
        paso = self.estado()["pasos"]["audio"]
        self.assertTrue(paso["hecho"])
        self.assertTrue(paso["reutilizada"])
        self.assertTrue(paso["fecha"])
        self.assertEqual(len(self.meta()["reutilizaciones"]), 1)
        self.assertEqual(locutor.estimar(self.carpeta)["reutilizable"], True)

    def _regenera(self, motivo):
        cli = ClienteFalso(self.tmp, [{}])
        with self.assertRaises(PermissionError) as ctx:          # sin --confirmar no gasta, y dice por qué
            generar_locucion(self.carpeta, cliente=cli)
        self.assertIn(motivo, str(ctx.exception))
        self.assertEqual(cli.llamadas, [])
        self.assertIn(motivo, " ".join(locutor.estimar(self.carpeta)["motivos_regenerar"]))
        r = generar_locucion(self.carpeta, cliente=cli, confirmado=True)
        self.assertFalse(r["reutilizada"])
        self.assertEqual(len(cli.llamadas), 1)
        self.assertIn(motivo, " ".join(r["meta"]["motivo_generacion"]))
        self.assertNotIn("reutilizada", self.estado()["pasos"]["audio"])
        return r

    def test_regenera_si_cambia_el_texto(self):
        self.generar_buena()
        g = self.carpeta / "01_guion" / "guion_verificado.md"
        g.write_text(g.read_text(encoding="utf-8").replace("murallas", "torres", 1), encoding="utf-8")
        self._regenera("el texto ha cambiado")

    def test_espacios_o_markdown_no_cuentan_como_cambio(self):
        self.generar_buena()
        g = self.carpeta / "01_guion" / "guion_verificado.md"
        g.write_text("# Título\n\n" + g.read_text(encoding="utf-8").replace(". ", ".  ") + "\n\n", encoding="utf-8")
        self.assertTrue(generar_locucion(self.carpeta, cliente=ClienteFalso(self.tmp, [{}]))["reutilizada"])

    def test_regenera_si_cambia_la_voz(self):
        self.generar_buena()
        locutor.cargar_canal.return_value = {"id": "prueba", "voz": dict(VOZ, id="elevenlabs_otra"), "reglas": {}}
        self._regenera("ha cambiado la voz")

    def test_regenera_si_cambia_la_velocidad(self):
        self.generar_buena()
        locutor.cargar_canal.return_value = {"id": "prueba", "voz": dict(VOZ, velocidad=1.1), "reglas": {}}
        cli = ClienteFalso(self.tmp, [{}])
        with self.assertRaises(PermissionError) as ctx:
            generar_locucion(self.carpeta, cliente=cli)
        self.assertIn("velocidad", str(ctx.exception))

    def test_regenera_si_la_ultima_no_paso_el_control(self):
        cli = ClienteFalso(self.tmp, [{"factor": 0.5}])
        with self.assertRaises(LocucionFallida):
            generar_locucion(self.carpeta, cliente=cli, confirmado=True, avisar_whatsapp=False)
        self._regenera("no pasó el control")

    def test_regenera_si_falta_el_archivo(self):
        self.generar_buena()
        (self.carpeta / "02_audio" / "locucion.mp3").unlink()
        self._regenera("falta el archivo")

    def test_regenera_si_el_archivo_esta_danado(self):
        self.generar_buena()
        a = self.carpeta / "02_audio" / "locucion.mp3"
        datos = bytearray(a.read_bytes())
        datos[len(datos) // 2] ^= 0xFF                            # mismo tamaño, contenido distinto
        a.write_bytes(bytes(datos))
        self._regenera("sha256")

    def test_regenera_si_el_archivo_cambia_de_tamano(self):
        self.generar_buena()
        a = self.carpeta / "02_audio" / "locucion.mp3"
        a.write_bytes(a.read_bytes()[:1000])
        self._regenera("tamaño")

    def test_forzar_regenera_y_guarda_la_anterior(self):
        self.generar_buena()
        sha_viejo = self.meta()["huella"]["sha256"]
        cli = ClienteFalso(self.tmp, [{}])
        with self.assertRaises(PermissionError):                  # --forzar también exige --confirmar
            generar_locucion(self.carpeta, cliente=cli, forzar=True)
        self.assertEqual(cli.llamadas, [])
        r = generar_locucion(self.carpeta, cliente=cli, confirmado=True, forzar=True)
        self.assertFalse(r["reutilizada"])
        self.assertEqual(len(cli.llamadas), 1)
        anteriores = list((self.carpeta / "02_audio").glob("locucion.anterior-*.mp3"))
        self.assertEqual(len(anteriores), 1)
        self.assertEqual(video.sha256_archivo(anteriores[0]), sha_viejo)
        self.assertTrue(list((self.carpeta / "02_audio").glob("locucion.anterior-*.json")))

    def test_locucion_antigua_sin_huella_se_rellena_y_reutiliza(self):
        self.generar_buena()
        m = self.meta()
        del m["huella"]
        (self.carpeta / "02_audio" / "locucion.json").write_text(json.dumps(m), encoding="utf-8")
        cli = ClienteFalso(self.tmp, [{}])
        r = generar_locucion(self.carpeta, cliente=cli)
        self.assertTrue(r["reutilizada"])
        self.assertEqual(cli.llamadas, [])
        self.assertTrue(self.meta()["huella"]["rellenada"])

    def test_locucion_antigua_que_no_cuadra_no_se_reutiliza(self):
        self.generar_buena()
        m = self.meta()
        del m["huella"]
        m["duracion_s"] = m["duracion_s"] + 30                    # el mp3 no es el que se apuntó
        (self.carpeta / "02_audio" / "locucion.json").write_text(json.dumps(m), encoding="utf-8")
        self._regenera("no hay huella")


class PruebasHuella(unittest.TestCase):
    def test_comprobar_reutilizable_generico(self):
        with tempfile.TemporaryDirectory() as d:
            a = Path(d) / "x.bin"
            a.write_bytes(b"hola")
            h = video.huella_resultado(a, {"texto_sha256": "abc", "voz": "v1"})
            self.assertEqual(video.comprobar_reutilizable(Path(d), h, {"texto_sha256": "abc", "voz": "v1"}), [])
            self.assertTrue(video.comprobar_reutilizable(Path(d), h, {"texto_sha256": "abd", "voz": "v1"}))
            self.assertTrue(video.comprobar_reutilizable(Path(d), None, {}))


if __name__ == "__main__":
    unittest.main()
