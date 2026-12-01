"""Pruebas de la marca de agua quemada y de los metadatos del encode final.

python -m unittest tests.test_marca_agua -v
"""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from pipeline import canales, exportacion, marca_agua


def canal_base(**extra) -> dict:
    datos = {
        "nombre": "¿Sabías que…? Ingenio",
        "idioma": "es",
        "nicho": "Curiosidades",
        "voz": {"proveedor": "openspeaker", "id": "voz_prueba", "velocidad": 1.0},
        "estilo": "realista",
        "url_youtube": "https://www.youtube.com/@SabiasQueIngenio",
    }
    datos.update(extra)
    return canales.validar_canal(datos, extra.get("id", "ingenio-test"))


class PruebasConfig(unittest.TestCase):
    def test_por_defecto_usa_el_nombre_del_canal(self):
        cfg = marca_agua.resolver(canal_base())
        self.assertTrue(cfg["activa"])
        self.assertEqual(cfg["texto"], "¿Sabías que…? Ingenio")
        self.assertEqual(cfg["intervalo_s"], 30)
        self.assertAlmostEqual(cfg["opacidad"], 0.30)
        self.assertEqual(cfg["url_youtube"], "https://www.youtube.com/@SabiasQueIngenio")
        self.assertEqual(cfg["avisos"], [])

    def test_texto_propio_y_se_puede_apagar(self):
        c = canal_base(marca_agua={"activa": False, "texto": "Canal de prueba", "intervalo_s": 25, "opacidad": 0.28})
        cfg = marca_agua.resolver(c)
        self.assertFalse(cfg["activa"])
        self.assertEqual(cfg["texto"], "Canal de prueba")
        self.assertEqual(cfg["intervalo_s"], 25)
        self.assertAlmostEqual(cfg["opacidad"], 0.28)

    def test_stickman_sin_nombre_confirmado_avisa(self):
        c = canal_base(estilo="stickman", nombre="Stickman (provisional)")
        cfg = marca_agua.resolver(c)
        self.assertFalse(cfg["nombre_confirmado"])
        self.assertEqual(cfg["texto"], "Stickman (provisional)")
        self.assertTrue(any("no está confirmado" in a or "sin nombre confirmado" in a for a in cfg["avisos"]))

    def test_stickman_con_nombre_confirmado_no_avisa(self):
        c = canal_base(estilo="stickman", marca_agua={"nombre_confirmado": True})
        cfg = marca_agua.resolver(c)
        self.assertTrue(cfg["nombre_confirmado"])
        self.assertEqual(cfg["avisos"], [])

    def test_validacion_rechaza_opacidad_y_url_malas(self):
        base = {
            "nombre": "X", "idioma": "es", "nicho": "n",
            "voz": {"proveedor": "openspeaker", "id": "v", "velocidad": 1.0},
            "estilo": "realista",
        }
        with self.assertRaises(canales.CanalInvalido):
            canales.validar_canal(dict(base, marca_agua={"opacidad": 9}), "x")
        with self.assertRaises(canales.CanalInvalido):
            canales.validar_canal(dict(base, marca_agua={"activa": "sí"}), "x")
        with self.assertRaises(canales.CanalInvalido):
            canales.validar_canal(dict(base, url_youtube="no-es-una-url"), "x")

    def test_canal_prueba_carga_con_marca_agua(self):
        c = canales.cargar_canal("prueba")
        self.assertIn("marca_agua", c)
        self.assertTrue(c["marca_agua"]["activa"])
        self.assertEqual(c["marca_agua"]["intervalo_s"], 30)
        self.assertEqual(c["nombre"], "Historias de otro tiempo (prueba)")

    def test_canal_stickman_nombre_confirmado_sin_aviso(self):
        c = canales.cargar_canal("stickman")
        self.assertEqual(c["nombre"], "Todo lo cuenta Stickman")
        self.assertEqual(c["estilo"], "stickman")
        self.assertEqual(c["reglas"]["duracion_objetivo"], "8-12 min")
        self.assertTrue(c["reglas"]["subtitulos_quemados"])
        self.assertTrue(c["marca_agua"]["nombre_confirmado"])
        self.assertEqual(c["url_youtube"], "")
        cfg = marca_agua.resolver(c)
        self.assertEqual(cfg["texto"], "Todo lo cuenta Stickman")
        self.assertTrue(cfg["nombre_confirmado"])
        self.assertEqual(cfg["avisos"], [])
        self.assertEqual(cfg["url_youtube"], "")


class PruebasPrograma(unittest.TestCase):
    def setUp(self):
        self.cfg = marca_agua.resolver(canal_base())

    def test_misma_semilla_mismo_programa(self):
        a = marca_agua.programar(150.6, "demo-a", self.cfg)
        b = marca_agua.programar(150.6, "demo-a", self.cfg)
        c = marca_agua.programar(150.6, "demo-b", self.cfg)
        self.assertEqual([(t["t0"], t["t1"], t["posicion"]) for t in a],
                         [(t["t0"], t["t1"], t["posicion"]) for t in b])
        self.assertNotEqual([(t["t0"], t["t1"], t["posicion"]) for t in a],
                            [(t["t0"], t["t1"], t["posicion"]) for t in c])

    def test_tramos_cubren_el_video_y_duracion_en_rango(self):
        prog = marca_agua.programar(150.6, "cubrir", self.cfg)
        self.assertGreaterEqual(len(prog), 4)
        self.assertAlmostEqual(prog[0]["t0"], 0.0)
        self.assertAlmostEqual(prog[-1]["t1"], 150.6)
        for i, t in enumerate(prog):
            self.assertLess(t["t0"], t["t1"])
            if i:
                self.assertAlmostEqual(t["t0"], prog[i - 1]["t1"])
            if i < len(prog) - 1:  # el último puede alargarse para cerrar
                d = t["t1"] - t["t0"]
                self.assertGreaterEqual(d, 20 - 0.2)
                self.assertLessEqual(d, 40 + 0.2)

    def test_posiciones_alternan_y_evitan_zonas_prohibidas(self):
        prog = marca_agua.programar(180, "zonas", self.cfg, ancho=1920, alto=1080)
        vistas = [t["posicion"] for t in prog]
        self.assertGreater(len(set(vistas)), 1)
        for i, t in enumerate(prog):
            if i:
                self.assertNotEqual(t["posicion"], prog[i - 1]["posicion"])
            self.assertIn(t["posicion"], marca_agua.POSICIONES)
            # Caja aproximada con el tamaño real de la marca
            tw, th = int(len(self.cfg["texto"]) * 27 * 0.55), 34
            self.assertFalse(
                marca_agua.en_zona_prohibida(t["x"], t["y"], tw, th, 1920, 1080),
                f"{t['posicion']} cae en zona prohibida ({t['x']},{t['y']})",
            )
            # Ninguna esquina usada está en el tercio inferior derecho
            self.assertFalse(t["x"] + tw > 1920 * 2 / 3 and t["y"] + th > 1080 * 2 / 3)

    def test_abajo_centro_y_abajo_derecha_estan_prohibidos(self):
        # Centro inferior (subtítulos)
        self.assertTrue(marca_agua.en_zona_prohibida(800, 950, 300, 40, 1920, 1080))
        # Tercio inferior derecho (sello)
        self.assertTrue(marca_agua.en_zona_prohibida(1500, 850, 200, 40, 1920, 1080))
        # Arriba izquierda es válida
        self.assertFalse(marca_agua.en_zona_prohibida(40, 40, 200, 40, 1920, 1080))


class PruebasFiltroYMetadatos(unittest.TestCase):
    def setUp(self):
        self.canal = canal_base()
        self.cfg = marca_agua.resolver(self.canal)

    def test_filtro_tiene_drawtext_fundido_y_opacidad(self):
        prog = marca_agua.programar(90, "filtro", self.cfg, ancho=1920, alto=1080)
        vf = marca_agua.filtro_drawtext(self.cfg, prog, 1080)
        self.assertIn("drawtext=", vf)
        self.assertIn("fontfile=", vf)
        self.assertIn("enable='between(t,", vf)
        self.assertIn("alpha='if(lt(t-", vf)
        self.assertIn("fontsize=27", vf)  # 2.5 % de 1080
        self.assertIn("0.300", vf)  # opacidad en fontcolor
        self.assertIn(marca_agua.escapar_drawtext("¿Sabías que…? Ingenio"), vf)
        self.assertGreaterEqual(vf.count("drawtext="), 2)
        # Sin pistas de overlay/subtitle stream
        self.assertNotIn("overlay=", vf)

    def test_texto_con_caracteres_especiales_se_escapa(self):
        self.assertEqual(marca_agua.escapar_drawtext("a:b'c%d\\e"), r"a\:b\'c\%d\\e")

    def test_apagar_la_marca_deja_el_filtro_vacio(self):
        cfg = marca_agua.resolver(canal_base(marca_agua={"activa": False}))
        prog = marca_agua.programar(60, "off", cfg)
        self.assertEqual(marca_agua.filtro_drawtext(cfg, prog, 1080), "")

    def test_misma_pasada_incluye_subtitulos_y_marca(self):
        prog = marca_agua.programar(30, "subs", self.cfg)
        with tempfile.TemporaryDirectory() as tmp:
            srt = Path(tmp) / "s.srt"
            srt.write_text("1\n00:00:00,000 --> 00:00:02,000\nHola\n", encoding="utf-8")
            vf = marca_agua.filtro_video(self.cfg, prog, 1080, srt=srt)
        self.assertTrue(vf.startswith("subtitles="))
        self.assertIn("drawtext=", vf)
        # subtítulos primero, marca después (la marca queda por encima)
        self.assertLess(vf.index("subtitles="), vf.index("drawtext="))

    def test_argumentos_metadatos(self):
        args = marca_agua.argumentos_metadatos(self.canal, titulo="Cómo era vivir siendo verdugo")
        # lista plana: -metadata clave=valor
        self.assertEqual(args[0], "-metadata")
        pares = dict(a.split("=", 1) for a in args[1::2])
        keys = args[0::2]
        self.assertTrue(all(k == "-metadata" for k in keys))
        self.assertEqual(pares["title"], "Cómo era vivir siendo verdugo")
        self.assertEqual(pares["artist"], "¿Sabías que…? Ingenio")
        self.assertEqual(pares["copyright"], "© ¿Sabías que…? Ingenio")
        self.assertEqual(pares["comment"], "¿Sabías que…? Ingenio | https://www.youtube.com/@SabiasQueIngenio")

    def test_metadatos_sin_url_y_sin_titulo_usan_el_nombre(self):
        c = canal_base()
        c["url_youtube"] = ""
        pares = dict(a.split("=", 1) for a in marca_agua.argumentos_metadatos(c)[1::2])
        self.assertEqual(pares["title"], "¿Sabías que…? Ingenio")
        self.assertEqual(pares["comment"], "¿Sabías que…? Ingenio")
        self.assertNotIn("youtube.com", pares["comment"])

    def test_comando_exportar_reencodea_con_filtro_y_copia_el_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            entrada, salida = Path(tmp) / "in.mp4", Path(tmp) / "out.mp4"
            cmd, inf = exportacion.comando_exportar(
                entrada, salida, self.canal, titulo="T", semilla="cmd",
                duracion_s=90, ancho=1920, alto=1080, tiene_audio=True,
            )
        self.assertEqual(cmd[0], "ffmpeg")
        self.assertIn("-vf", cmd)
        self.assertIn("libx264", cmd)
        self.assertIn("-c:a", cmd)
        self.assertEqual(cmd[cmd.index("-c:a") + 1], "copy")
        self.assertIn("drawtext=", cmd[cmd.index("-vf") + 1])
        self.assertIn("-metadata", cmd)
        self.assertTrue(any(a.startswith("artist=") for a in cmd))
        self.assertGreaterEqual(len(inf["programa"]), 2)
        self.assertFalse(inf["subtitulos_quemados_en_esta_pasada"])

    def test_comando_sin_marca_copia_video_y_sigue_poniendo_metadatos(self):
        c = canal_base(marca_agua={"activa": False})
        with tempfile.TemporaryDirectory() as tmp:
            cmd, inf = exportacion.comando_exportar(
                Path(tmp) / "in.mp4", Path(tmp) / "out.mp4", c,
                duracion_s=10, ancho=1920, alto=1080, tiene_audio=True,
            )
        self.assertNotIn("-vf", cmd)
        self.assertIn("-c:v", cmd)
        self.assertEqual(cmd[cmd.index("-c:v") + 1], "copy")
        self.assertIn("-metadata", cmd)
        self.assertFalse(inf["activa"])
        self.assertEqual(inf["programa"], [])


class PruebasEncodeCorto(unittest.TestCase):
    """Un clip de 3 s para comprobar que ffmpeg acepta el filtro y escribe los tags."""

    def test_ffmpeg_quema_y_escribe_metadatos(self):
        canal = canal_base()
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            origen = tmp / "origen.mp4"
            destino = tmp / "final.mp4"
            r = subprocess.run(
                ["ffmpeg", "-hide_banner", "-y", "-f", "lavfi", "-i",
                 "color=c=0x101824:s=640x360:d=3:r=25",
                 "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                 "-t", "3", str(origen)],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stderr[-400:])
            inf = exportacion.exportar(
                origen, destino, canal, titulo="Clip de prueba", semilla="clip3s", preset="veryfast",
            )
            self.assertTrue(destino.is_file())
            tags = exportacion.leer_metadatos(destino)
            # ffmpeg puede devolver las claves en distinto caso según el contenedor
            tags_l = {k.lower(): v for k, v in tags.items()}
            self.assertEqual(tags_l.get("title"), "Clip de prueba")
            self.assertEqual(tags_l.get("artist"), "¿Sabías que…? Ingenio")
            self.assertIn("¿Sabías que…? Ingenio", tags_l.get("copyright", ""))
            self.assertIn("@SabiasQueIngenio", tags_l.get("comment", ""))
            self.assertGreaterEqual(len(inf["programa"]), 1)
            # Un fotograma se puede extraer (la marca está en los píxeles; no comprobamos OCR)
            png = exportacion.extraer_fotograma(destino, 1.0, tmp / "f.png")
            self.assertGreater(png.stat().st_size, 1000)


if __name__ == "__main__":
    unittest.main()
