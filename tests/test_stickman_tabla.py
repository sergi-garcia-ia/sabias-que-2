"""Estilo «stickman» v2: tabla de planos (una fila = un plano), catálogo de tipos, encargos a ChatGPT (falsos),
reutilización, tope de uso, reanudar, perfiles de ahorro y prueba A/B. Sin llamadas reales."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from estilos.stickman.motor import ab, biblioteca as bib, chatgpt, render, tabla

CFG = render.cargar_estilo()
CATALOGO = tabla.cargar_catalogo()
VIDEO = Path("salida/prueba/2026-12-01_como-era-vivir-siendo-verdugo-en-la-edad-media/03_montaje")


def _generado(a: dict) -> bool:
    """Activos que genera la propia prueba v2 (se quitan para que las pruebas no dependan de si ya se lanzó)."""
    return (a["id"].startswith(("il_", "ref_")) or a["id"] in ("hoja_heinrich", "hoja_margrave"))


INDICE = [a for a in bib.cargar_indice() if not _generado(a)]
CABECERA = "id;t0;t1;tipo;personajes;objetos;escenario;accion;texto;etiqueta;camara;encuadre;lado;imagen;modulo\n"


def fila(**k):
    base = {"id": "1", "t0": "0", "t1": "3", "tipo": "plano_general", "escenario": "plaza"}
    base.update({a: str(b) for a, b in k.items()})
    return base


def errores(f, ids=None):
    return tabla.validar_fila(f, CATALOGO, INDICE, CFG, ids)


class Validacion(unittest.TestCase):
    def test_fila_buena_de_cada_tipo(self):
        buenas = [fila(personajes="franz:serio, vecina:desprecio"),
                  fila(tipo="plano_medio", personajes="franz, consejero:serio", accion="talk"),
                  fila(tipo="primer_plano", personajes="franz:triste"),
                  fila(tipo="inserto_objeto", escenario="casa", objetos="a notebook"),
                  fila(tipo="mapa", escenario="mapa_imperio", etiqueta="Hof@punto_hof|Núremberg@punto_nuremberg"),
                  fila(tipo="diagrama_etiqueta", escenario="dinastias", texto="Dinastías"),
                  fila(tipo="tarjeta_texto", escenario="", texto="*40* años"),
                  fila(tipo="reencuadre", escenario="", imagen="casa_franz_escribe"),
                  fila(tipo="especial", escenario="dinastias", modulo="ejemplo")]
        for f in buenas:
            self.assertEqual(errores(f), [], f)

    def test_errores_de_fila(self):
        casos = [(fila(tipo="inventado"), "no está en el catálogo"),
                 (fila(tipo="hoja_personaje"), "no está en el catálogo"),
                 (fila(t1=""), "falta t1"), (fila(t1="0"), "t1 <= t0"),
                 (fila(tipo="plano_medio", personajes="franz"), "necesita «accion»"),
                 (fila(tipo="primer_plano", personajes="franz, vecina"), "admite 1-1"),
                 (fila(tipo="inserto_objeto", objetos="x", personajes="franz"), "admite 0-0"),
                 (fila(personajes="nadie"), "sin hoja ni ficha"),
                 (fila(personajes="franz:feliz"), "expresión «feliz»"),
                 (fila(escenario="luna"), "no está en la biblioteca"),
                 (fila(tipo="mapa", escenario="plaza"), "diagrama/mapa"),
                 (fila(camara="dron"), "cámara «dron»"), (fila(encuadre="raro"), "encuadre"),
                 (fila(texto_pos="abajo"), "texto_pos"), (fila(lado="arriba"), "lado"),
                 (fila(tipo="reencuadre", escenario="", imagen="no_existe"), "no está en la biblioteca"),
                 (fila(tipo="mapa", escenario="mapa_imperio", etiqueta="X@punto_x"), "punto «punto_x»"),
                 (fila(tipo="especial", modulo="no_hay"), "no existe motor/especiales")]
        for f, msg in casos:
            errs = errores(f)
            self.assertTrue(any(msg in e for e in errs), (f, errs))

    def test_imagen_de_fila_posterior(self):
        f = fila(tipo="reencuadre", escenario="", imagen="=9")
        self.assertTrue(any("apunta a una fila" in e for e in errores(f, {"1"})))
        self.assertEqual(errores(f, {"9"}), [])

    def test_reutilizar_no_pide_accion(self):
        self.assertEqual(errores(fila(tipo="plano_medio", personajes="franz", escenario="casa",
                                      imagen="casa_franz_escribe")), [])

    def test_tabla_huecos_e_ids(self):
        fs = [fila(id="1", t0=0, t1=3), fila(id="1", t0=3.5, t1=5)]
        errs = tabla.validar_tabla(fs, CATALOGO, INDICE, CFG)
        self.assertTrue(any("id repetido" in e for e in errs))
        self.assertTrue(any("hueco" in e for e in errs))
        self.assertEqual(tabla.validar_tabla([], CATALOGO, INDICE, CFG), ["la tabla de planos está vacía"])


class Lectura(unittest.TestCase):
    def test_csv_punto_y_coma_y_comentarios(self):
        txt = CABECERA + "# comentario;;\n1;0;3;plano_general;franz:serio, vecina;;plaza;;;;;;;;\n;;;;;;;;;;;;;;\n"
        fs = tabla.leer_texto(txt)
        self.assertEqual(len(fs), 1)
        self.assertEqual(tabla.personajes(fs[0]["personajes"]), [("franz", "serio"), ("vecina", None)])
        self.assertEqual(tabla.personajes("a+b|c:triste"), [("a", None), ("b", None), ("c", "triste")])

    def test_csv_con_comas(self):
        fs = tabla.leer_texto("id,t0,t1,tipo\n1,0,2,tarjeta_texto\n")
        self.assertEqual(fs[0]["tipo"], "tarjeta_texto")

    def test_tabla_del_verdugo_es_valida(self):
        ruta = VIDEO / "planos.csv"
        if not ruta.exists():
            self.skipTest("tabla de la prueba no presente")
        fs = tabla.leer_tabla(ruta)
        self.assertEqual(tabla.validar_tabla(fs, CATALOGO, bib.cargar_indice(), CFG), [])


class Compilar(unittest.TestCase):
    def compila(self, fs, indice=None):
        return tabla.compilar(fs, CATALOGO, indice or INDICE, CFG)

    def test_referencias_una_hoja_y_plaza_vacia(self):
        _, enc, inf = self.compila([fila(personajes="franz:serio, vecina:desprecio", accion="walks")])
        escena = [e for e in enc if e.fase == 2][0]
        self.assertEqual(escena.refs, ["hoja_franz", "ref_plaza_vacia"])
        self.assertLessEqual(sum(r.startswith("hoja") for r in escena.refs), 1)
        vacia = [e for e in enc if e.id == "ref_plaza_vacia"][0]
        self.assertEqual((vacia.fase, vacia.refs), (1, ["plaza#ref"]))
        self.assertIn("EMPTY", vacia.prompt)
        self.assertIn("Exactly one of each", escena.prompt)
        self.assertIn("reproduced EXACTLY", escena.prompt)
        self.assertEqual(inf["tabla_pct"], 100.0)

    def test_sin_personajes_usa_la_referencia_tal_cual(self):
        _, enc, _ = self.compila([fila(tipo="inserto_objeto", escenario="casa", objetos="a notebook")])
        self.assertEqual(enc[0].refs, ["casa#ref"])

    def test_hoja_de_fase_1_si_falta(self):
        _, enc, _ = self.compila([fila(tipo="primer_plano", personajes="heinrich:triste")])
        ids = {e.id: e for e in enc}
        self.assertEqual(ids["hoja_heinrich"].fase, 1)
        escena = [e for e in enc if e.fase == 2][0]
        self.assertEqual(escena.refs[0], "hoja_heinrich")

    def test_heredar_imagen_y_reutilizar_biblioteca(self):
        fs = [fila(id="1", personajes="franz", accion="x"),
              fila(id="2", t0=3, t1=5, tipo="reencuadre", escenario="", imagen="=1", encuadre="izq"),
              fila(id="3", t0=5, t1=7, tipo="plano_medio", escenario="casa", personajes="franz", imagen="casa_franz_escribe")]
        planos, enc, inf = self.compila(fs)
        self.assertEqual(planos[1]["ilustracion"], planos[0]["ilustracion"])
        self.assertEqual(planos[2]["ilustracion"], "casa_franz_escribe")
        self.assertEqual(len([e for e in enc if e.fase == 2]), 1)
        self.assertEqual(planos[1]["encuadre_rel"], tabla.encuadre_de("izq"))

    def test_especiales_cuentan_aparte(self):
        fs = [fila(id="1", tipo="tarjeta_texto", escenario="", texto="a"),
              fila(id="2", t0=3, t1=5, tipo="especial", escenario="dinastias", modulo="ejemplo")]
        planos, _, inf = self.compila(fs)
        self.assertEqual((inf["tabla_pct"], inf["especial_pct"]), (50.0, 50.0))
        self.assertEqual(planos[1]["origen"], "especial")

    def test_cartela_opuesta_al_sujeto(self):
        planos, _, _ = self.compila([fila(tipo="primer_plano", personajes="franz", texto="Hola", lado="izq")])
        self.assertEqual(planos[0]["cartela"]["pos"], "arriba_der")

    def test_clave_estable_y_reutilizacion_por_clave(self):
        f = fila(personajes="franz:serio", accion="walks")
        _, e1, _ = self.compila([f])
        _, e2, _ = self.compila([f])
        a, b = [e for e in e1 if e.fase == 2][0], [e for e in e2 if e.fase == 2][0]
        self.assertEqual(a.id, b.id)
        ind = INDICE + [{"id": a.id, "tipo": "ilustracion", **a.meta}]
        planos, enc, inf = self.compila([f], ind)
        self.assertEqual(planos[0]["ilustracion"], a.id)
        self.assertFalse([e for e in enc if e.fase == 2])
        self.assertTrue(inf["reutilizadas"])


class Generacion(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.bib = self.tmp / "biblioteca"
        shutil.copytree(bib.CARPETA, self.bib, ignore=shutil.ignore_patterns("il_*", "ref_*_vacia*", "hoja_heinrich*",
                                                                             "hoja_margrave*"))
        bib.guardar_indice(json.loads(json.dumps(INDICE)), self.bib / "indice.yaml")
        self.p = mock.patch.object(bib, "CARPETA", self.bib)
        self.p.start()
        self.uso = {"cinco_horas": 10.0, "semana": 5.0}
        self.u = mock.patch.object(chatgpt, "uso_chatgpt", lambda *a, **k: dict(self.uso))
        self.u.start()
        self.llamadas = []

    def tearDown(self):
        self.p.stop()
        self.u.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def falso(self, lote, indice, cfg, registro):
        self.llamadas.append(([e.id for e in lote], cfg["ilustracion"].get("esfuerzo")))
        registro.append({"lote": [e.id for e in lote], "segundos": 1.0})
        out = {}
        for e in lote:
            d = bib.CARPETA / e.meta["archivo"]
            d.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (160, 90), "#405060").save(d)
            out[e.id] = d
        return out

    def encargos(self):
        fs = [fila(id="1", personajes="heinrich:serio", accion="chops"),
              fila(id="2", t0=3, t1=5, tipo="primer_plano", personajes="franz:triste")]
        ind = bib.cargar_indice()
        return fs, ind, tabla.compilar(fs, CATALOGO, ind, CFG)[1]

    def test_genera_registra_y_reanuda(self):
        fs, ind, enc = self.encargos()
        cv = self.tmp / "video"
        inf = chatgpt.generar(enc, ind, CFG, video="v", carpeta_video=cv, llamar=self.falso)
        self.assertEqual(sorted(inf["hechas"]), sorted(e.id for e in enc))
        orden = [i for ids, _ in self.llamadas for i in ids]
        self.assertLess(orden.index("hoja_heinrich"), min(orden.index(e.id) for e in enc if e.fase == 2))
        guardado = {a["id"] for a in bib.cargar_indice()}
        self.assertTrue({e.id for e in enc} <= guardado)
        self.assertTrue((cv / ".checkpoints" / "ilustraciones.json").exists())
        self.llamadas.clear()
        inf2 = chatgpt.generar(enc, bib.cargar_indice(), CFG, llamar=self.falso)
        self.assertEqual(self.llamadas, [])
        self.assertEqual(len(inf2["ya_hechas"]), len(enc))

    def test_para_antes_del_tope(self):
        _, ind, enc = self.encargos()
        self.uso["cinco_horas"] = 59.8
        with self.assertRaises(chatgpt.LimiteUso):
            chatgpt.generar(enc, ind, CFG, llamar=self.falso)
        self.assertEqual(self.llamadas, [])

    def test_perfil_ahorro_por_defecto_y_calidad_como_interruptor(self):
        self.assertEqual(chatgpt.con_perfil(CFG)["ilustracion"]["_perfil"], "ahorro")
        self.assertEqual(chatgpt.con_perfil(CFG)["ilustracion"]["max_por_llamada"], 3)
        self.assertEqual(chatgpt.con_perfil(CFG)["ilustracion"]["esfuerzo"], "low")
        self.assertAlmostEqual(chatgpt.con_perfil(CFG)["ilustracion"]["pct_por_imagen"], 0.5)
        with mock.patch.dict("os.environ", {"STICKMAN_PERFIL": "calidad"}):
            c = chatgpt.con_perfil(CFG)["ilustracion"]
            self.assertEqual((c["_perfil"], c["esfuerzo"], c["max_por_llamada"]), ("calidad", "medium", 1))
        with mock.patch.dict("os.environ", {"STICKMAN_PERFIL": "actual"}):   # alias de calidad
            self.assertEqual(chatgpt.con_perfil(CFG)["ilustracion"]["_perfil"], "calidad")
        with self.assertRaises(ValueError):
            chatgpt.con_perfil(CFG, "inventado")
        _, ind, enc = self.encargos()
        chatgpt.generar(enc, ind, CFG, llamar=self.falso)
        self.assertTrue(all(ef == "low" for _, ef in self.llamadas))
        self.assertGreaterEqual(max(len(ids) for ids, _ in self.llamadas), 1)

    def test_ab_no_toca_la_biblioteca(self):
        cv = self.tmp / "video"
        cv.mkdir()
        (cv / "planos.csv").write_text(CABECERA + "1;0;3;plano_general;franz:serio;;plaza;walks;;;;;;;\n"
                                       "2;3;5;primer_plano;franz:triste;;plaza;;;;;;;;\n", encoding="utf-8")
        inf = ab.correr(cv, ["1", "2"], "calidad", llamar=self.falso)
        for k in ("hoja_A", "hoja_B", "lado_a_lado"):
            self.assertTrue(Path(inf[k]).exists())
        self.assertEqual(inf["B"]["perfil"], "calidad")
        self.assertEqual(inf["A"]["perfil"], "ahorro")
        ids = {a["id"] for a in bib.cargar_indice()}
        self.assertTrue(set(inf["imagenes"]) <= ids)                    # A se registra (es el método por defecto)
        self.assertTrue(all((cv / "ab" / "calidad" / f"{i}.png").exists() for i in inf["imagenes"]))
        self.assertTrue(all("calidad" not in str(a.get("archivo", "")) for a in bib.cargar_indice()))
        self.assertTrue(inf.get("decision"))


class Sello(unittest.TestCase):
    """Columna `sello` de la tabla (docs/RECURSO_SELLO.md): validación, frecuencia, render y golpe en el audio."""

    def test_validacion_de_la_columna(self):
        self.assertEqual(errores(fila(personajes="franz", sello="mentira")), [])
        self.assertEqual(errores(fila(personajes="franz", sello="giro", sello_t0="1.5")), [])
        self.assertTrue(any("sello «sorpresa»" in e for e in errores(fila(sello="sorpresa"))))
        self.assertTrue(any("sello_t0" in e for e in errores(fila(sello="giro", sello_t0="9"))))

    def test_compila_eventos_y_avisa_de_frecuencia(self):
        fs = [fila(id="1", t0=0, t1=3, personajes="franz", sello="mentira", sello_t0="0.5"),
              fila(id="2", t0=3, t1=6, personajes="franz", accion="x", sello="giro")]
        planos, _, inf = tabla.compilar(fs, CATALOGO, INDICE, CFG)
        self.assertEqual(inf["sellos"], [{"fila": "1", "variante": "mentira", "t": 0.5},
                                         {"fila": "2", "variante": "giro", "t": 3.0}])
        self.assertTrue(any("consecutivos" in a for a in inf["avisos"]))
        self.assertEqual(render.eventos_sello({"planos": planos}), [(0.5, "mentira"), (3.0, "giro")])

    @unittest.skipUnless(shutil.which("ffmpeg"), "sin ffmpeg")
    def test_golpe_en_el_audio(self):
        from estilos.stickman.motor import audio, sello
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            m = Path(d) / "mezcla.wav"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "2",
                            str(m)], check=True)
            info = audio.anadir_golpes(m, [(0.5, "mentira")], m, sello.CARPETA_ACTIVOS)
            self.assertEqual(info["golpes"], 1)
            r = subprocess.run(["ffmpeg", "-i", str(m), "-af", "volumedetect", "-f", "null", "-"],
                               capture_output=True, text=True)
            self.assertNotIn("max_volume: -91", r.stderr)          # ya no es silencio
            self.assertEqual(audio.anadir_golpes(m, [], m, sello.CARPETA_ACTIVOS), {"golpes": 0})


class Otros(unittest.TestCase):
    def test_lotes_y_estimacion(self):
        e = [tabla.Encargo(f"x{i}", "plano_general", "p", ["hoja_franz"]) for i in range(5)]
        self.assertEqual([len(l) for l in chatgpt.lotes(e, 3)], [3, 2])
        est = chatgpt.estimar(e, CFG, {"cinco_horas": 58.0, "semana": 1.0})
        self.assertEqual(est["recomendacion"], "esperar")
        self.assertEqual(est["llamadas"], 2)                         # perfil ahorro: hasta 3 imágenes por llamada
        self.assertEqual(chatgpt.estimar(e, CFG, None)["recomendacion"], "lanzar")

    def test_uso_desde_rollout_falso(self):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d) / "sessions" / "2026" / "rollout-x.jsonl"
            r.parent.mkdir(parents=True)
            r.write_text(json.dumps({"payload": {"rate_limits": {"primary": {"used_percent": 12.0, "resets_at": 4e9},
                                                                 "secondary": {"used_percent": 3.0, "resets_at": 4e9}}}}))
            u = chatgpt.uso_chatgpt(Path(d), ahora=1e9)
            self.assertEqual((u["cinco_horas"], u["semana"]), (12.0, 3.0))
            self.assertEqual(chatgpt.uso_chatgpt(Path(d), ahora=5e9)["cinco_horas"], 0.0)

    def test_raster_tarjeta_y_gradacion_fria(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = tabla.tarjeta_png("Hola *mundo*", Path(d), CFG)
            with Image.open(ruta) as t:
                self.assertEqual(t.size, (1920, 1080))
            im = Image.new("RGB", (64, 36), "#C08040")
            g = render.gradacion(im, CFG["ilustracion"]["gradacion"])
            r, gg, b = g.getpixel((5, 5))
            self.assertLess(r - b, 0xC0 - 0x40)                     # menos cálido que el original
            pl = {"id": 1, "t0": 0, "t1": 1, "camara": "zoom", "imagen_archivo": str(ruta), "tarjeta": "x",
                  "encuadre": {"cx": 960, "cy": 540, "ancho": 1920}}
            base = render._base_raster(pl, str(ruta), CFG)
            self.assertGreater(base.imagen.width, 0)


if __name__ == "__main__":
    unittest.main()
