"""Pruebas del paso «guion» con un Claude simulado (no gasta suscripción ni API, ni necesita claves).

python -m unittest tests.test_guion -v
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pipeline.video as video
import subprocess

from pipeline.guion import claude, generador
from pipeline.guion.claude import ErrorGuion, LimiteClaude
from pipeline.guion.comprobacion import comprobar_estilo
from pipeline.guion.generador import generar_guion, minutos_de_regla

CIERRE = "Y tú, ¿habrías sobrevivido en esa época? Te leo en los comentarios."
PLANTEA = "Sobre la mesa queda una espada ancha, sin punta."
CUMPLE = "Por eso aquella espada no tenía punta: no servía para luchar, solo para un único golpe."


def respuesta_falsa(palabras=750, cierre=CIERRE, extra=""):
    relleno = " ".join(["La ciudad despierta entre el humo y las campanas."] * max(1, (palabras - 40) // 9))
    guion = f"{PLANTEA}\n\n{relleno}\n\n{extra}\n\n{CUMPLE}\n\n{cierre}"
    meta = {"titulo": "El oficio que nadie quería",
            "pistola_chejov": {"objeto": "la espada sin punta", "planteamiento": PLANTEA, "cumplimiento": CUMPLE},
            "afirmaciones": ["Las espadas de justicia no tenían punta"]}
    return f"<guion>\n{guion}\n</guion>\n<meta>\n{json.dumps(meta, ensure_ascii=False)}\n</meta>"


class ClienteFalso:
    def __init__(self, texto):
        self.texto, self.llamadas = texto, []
        self.messages = self

    def stream(self, **kw):
        self.llamadas.append(kw)
        msg = SimpleNamespace(content=[SimpleNamespace(type="thinking", thinking="..."),
                                       SimpleNamespace(type="text", text=self.texto)],
                              model=kw["model"], stop_reason="end_turn",
                              usage=SimpleNamespace(input_tokens=1000, output_tokens=2000))
        cm = mock.MagicMock()
        cm.__enter__.return_value.get_final_message.return_value = msg
        return cm


class PruebasGuion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = mock.patch.object(video, "CARPETA_SALIDA", Path(self.tmp.name))
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def test_minutos_de_regla(self):
        self.assertEqual(minutos_de_regla("8-10 min"), 9)
        self.assertEqual(minutos_de_regla("5 min"), 5)
        self.assertEqual(minutos_de_regla("60 s"), 1)
        self.assertEqual(minutos_de_regla(7), 7)
        self.assertIsNone(minutos_de_regla("corto"))
        self.assertIsNone(minutos_de_regla(None))

    def test_genera_archivos_y_marca_paso(self):
        cli = ClienteFalso(respuesta_falsa())
        r = generar_guion("prueba", "Cómo era vivir siendo verdugo en la Edad Media", minutos=5,
                          cliente=cli, modelo="claude-prueba")
        d = r["carpeta"] / "01_guion"
        for f in ("guion.md", "guion_meta.json", "prompt.md", "respuesta_cruda.txt"):
            self.assertTrue((d / f).exists(), f)
        meta = json.loads((d / "guion_meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["modelo"], "claude-prueba")
        self.assertEqual(meta["palabras_objetivo"], 750)
        self.assertEqual(meta["prompt_version"], "2")
        self.assertEqual(meta["pistola_chejov"]["objeto"], "la espada sin punta")
        self.assertEqual(meta["comprobacion_estilo"]["avisos"], [])
        self.assertTrue(video.leer_estado(r["carpeta"])["pasos"]["guion"]["hecho"])
        # reglas del canal inyectadas en el prompt, sin marcas sin rellenar ni comentarios
        sistema = cli.llamadas[0]["system"]
        for trozo in ("increíble", "brutal", CIERRE, "segunda persona", "750 palabras"):
            self.assertIn(trozo, sistema)
        self.assertNotIn("{{", sistema)
        self.assertNotIn("<!--", sistema)
        self.assertNotIn("thinking", (d / "guion.md").read_text(encoding="utf-8"))

    def test_minutos_del_canal_si_no_se_indica(self):
        r = generar_guion("prueba", "Aguadores de Madrid", cliente=ClienteFalso(respuesta_falsa(1350)), modelo="m")
        self.assertEqual(r["meta"]["minutos_objetivo"], 9)  # canal prueba: «8-10 min»
        self.assertEqual(r["meta"]["palabras_objetivo"], 1350)

    def test_avisos_de_estilo(self):
        malo = respuesta_falsa(300, cierre="Fin.", extra="Hoy vamos a ver algo increíble. Yo haría lo mismo, te voy a enseñar por qué.")
        r = generar_guion("prueba", "Verdugos", minutos=5, cliente=ClienteFalso(malo), modelo="m")
        avisos = " | ".join(r["meta"]["comprobacion_estilo"]["avisos"])
        for esperado in ("instructor", "increíble", "Longitud", "frase de cierre"):
            self.assertIn(esperado, avisos)

    def test_frase_de_cierre_no_cuenta_como_instructor(self):
        res = comprobar_estilo("Texto narrado. " + CIERRE, {"frase_cierre": CIERRE}, 5, 150,
                               {"objeto": "x", "planteamiento": "Texto narrado", "cumplimiento": "Texto narrado"})
        self.assertFalse([a for a in res["avisos"] if "instructor" in a])

    def test_regenerar_no_pisa_el_guion_anterior(self):
        r1 = generar_guion("prueba", "Verdugos", minutos=5, cliente=ClienteFalso(respuesta_falsa()), modelo="m")
        generar_guion("prueba", "Verdugos", minutos=5, carpeta=r1["carpeta"],
                      cliente=ClienteFalso(respuesta_falsa()), modelo="m")
        self.assertEqual(len(list((r1["carpeta"] / "01_guion").glob("guion.anterior-*.md"))), 1)

    def test_respuesta_sin_bloque_guion(self):
        with self.assertRaises(ErrorGuion):
            generar_guion("prueba", "Verdugos", minutos=5, cliente=ClienteFalso("hola"), modelo="m")

    def test_api_sin_clave_mensaje_claro_y_sin_carpeta(self):
        with mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": ""}):
            with self.assertRaisesRegex(RuntimeError, "ANTHROPIC_API_KEY"):
                generar_guion("prueba", "Verdugos", minutos=5, backend="api")
        self.assertFalse(any(Path(self.tmp.name).rglob("estado.json")))

    def test_modelo_desde_env(self):
        cli = ClienteFalso(respuesta_falsa())
        with mock.patch.dict("os.environ", {"ANTHROPIC_MODEL": "claude-desde-env"}):
            generar_guion("prueba", "Verdugos", minutos=5, cliente=cli)
        self.assertEqual(cli.llamadas[0]["model"], "claude-desde-env")



TOKEN = "tok-secreto-de-prueba-123"


def salida_cli(respuesta: str, rc=0, stderr="", es_error=False):
    """Simula subprocess.run de `claude -p --output-format json --json-schema …`."""
    estructurado = None
    if not es_error:
        d = claude.separar_etiquetas(respuesta)
        estructurado = {"guion": d["guion"], "titulo_propuesto": d.get("titulo"),
                        "pistola_chejov": d["pistola_chejov"], "afirmaciones": d["afirmaciones"]}
    datos = {"type": "result", "is_error": es_error, "result": respuesta if es_error else "",
             "structured_output": estructurado, "total_cost_usd": 0.1234, "num_turns": 1,
             "modelUsage": {"claude-haiku-x": {"outputTokens": 10}, "claude-opus-x": {"outputTokens": 2000}}}
    return subprocess.CompletedProcess(args=[], returncode=rc, stdout=json.dumps(datos), stderr=stderr)


class PruebasCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.token = Path(self.tmp.name) / "token"
        self.token.write_text(TOKEN + "\n", encoding="utf-8")
        self.parches = [
            mock.patch.object(video, "CARPETA_SALIDA", Path(self.tmp.name) / "salida"),
            mock.patch.object(claude, "ruta_cli", return_value="/ruta/claude"),
            # aislado de la ventana real (salida/.uso_claude.json la escriben las llamadas de verdad)
            mock.patch.object(claude, "ARCHIVO_USO", Path(self.tmp.name) / ".uso_claude.json"),
            mock.patch.dict("os.environ", {"CLAUDE_OAUTH_TOKEN_FILE": str(self.token),
                                           "ANTHROPIC_API_KEY": "sk-no-debe-pasar"}),
        ]
        for p in self.parches:
            p.start()
        for v in ("CLAUDE_BACKEND", "CLAUDE_MODEL", "CLAUDE_EFFORT", "CLAUDE_CODE_OAUTH_TOKEN"):
            os.environ.pop(v, None)

    def tearDown(self):
        for p in reversed(self.parches):
            p.stop()
        self.tmp.cleanup()

    def test_cli_por_defecto_comando_entorno_y_meta(self):
        with mock.patch.object(claude.subprocess, "run", return_value=salida_cli(respuesta_falsa())) as run:
            r = generar_guion("prueba", "Cómo era vivir siendo verdugo", minutos=5)
        cmd, kw = run.call_args.args[0], run.call_args.kwargs
        for trozo in ("-p", "--json-schema", "--no-session-persistence", "--system-prompt"):
            self.assertIn(trozo, cmd)
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        self.assertEqual(cmd[cmd.index("--effort") + 1], "low")
        self.assertNotIn("--model", cmd)
        self.assertEqual(kw["cwd"], tempfile.gettempdir())
        self.assertEqual(kw["timeout"], 600)
        self.assertIn("Cómo era vivir siendo verdugo", kw["input"])
        self.assertEqual(kw["env"]["CLAUDE_CODE_OAUTH_TOKEN"], TOKEN)
        self.assertNotIn("ANTHROPIC_API_KEY", kw["env"])
        self.assertNotIn(TOKEN, " ".join(cmd))
        meta = r["meta"]
        self.assertTrue(meta["backend"].startswith("cli"))
        self.assertEqual(meta["modelo"], "claude-opus-x")
        self.assertEqual(meta["coste_usd_orientativo"], 0.1234)
        self.assertEqual(meta["pistola_chejov"]["objeto"], "la espada sin punta")
        self.assertEqual(meta["comprobacion_estilo"]["avisos"], [])
        self.assertTrue(video.leer_estado(r["carpeta"])["pasos"]["guion"]["hecho"])
        for f in r["carpeta"].rglob("*"):
            if f.is_file():
                self.assertNotIn(TOKEN, f.read_text(encoding="utf-8"), f"token filtrado en {f}")
        self.assertIn("formato", (r["carpeta"] / "01_guion" / "prompt.md").read_text(encoding="utf-8").lower())

    def test_modelo_y_esfuerzo_desde_env(self):
        with mock.patch.dict("os.environ", {"CLAUDE_MODEL": "sonnet", "CLAUDE_EFFORT": "medium"}), \
             mock.patch.object(claude.subprocess, "run", return_value=salida_cli(respuesta_falsa())) as run:
            generar_guion("prueba", "Verdugos", minutos=5)
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[cmd.index("--model") + 1], "sonnet")
        self.assertEqual(cmd[cmd.index("--effort") + 1], "medium")

    def test_sin_archivo_de_token_usa_la_sesion_del_cli(self):
        self.token.unlink()
        with mock.patch.object(claude.subprocess, "run", return_value=salida_cli(respuesta_falsa())) as run:
            generar_guion("prueba", "Verdugos", minutos=5)
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", run.call_args.kwargs["env"])

    def test_limite_de_uso_para_sin_reintentar_y_conserva_carpeta(self):
        fallo = salida_cli("Claude AI usage limit reached|resets at 5pm", rc=1, es_error=True)
        with mock.patch.object(claude.subprocess, "run", return_value=fallo) as run:
            with self.assertRaisesRegex(LimiteClaude, "--carpeta"):
                generar_guion("prueba", "Verdugos", minutos=5)
        self.assertEqual(run.call_count, 1)
        carpeta = next((Path(self.tmp.name) / "salida" / "prueba").iterdir())
        self.assertTrue((carpeta / "01_guion" / "prompt.md").exists())
        self.assertFalse(video.leer_estado(carpeta)["pasos"]["guion"]["hecho"])
        # se reanuda en la misma carpeta
        with mock.patch.object(claude.subprocess, "run", return_value=salida_cli(respuesta_falsa())):
            r = generar_guion("prueba", "Verdugos", minutos=5, carpeta=carpeta)
        self.assertEqual(r["carpeta"], carpeta)

    def test_sin_sesion_mensaje_claro(self):
        fallo = subprocess.CompletedProcess([], 1, "", "Invalid API key · Please run /login")
        with mock.patch.object(claude.subprocess, "run", return_value=fallo):
            with self.assertRaisesRegex(ErrorGuion, "sesión"):
                generar_guion("prueba", "Verdugos", minutos=5)

    def test_sin_claude_code_no_crea_carpeta(self):
        with mock.patch.object(claude, "ruta_cli", side_effect=ErrorGuion("No encuentro Claude Code")):
            with self.assertRaises(ErrorGuion):
                generar_guion("prueba", "Verdugos", minutos=5)
        self.assertFalse((Path(self.tmp.name) / "salida").exists())

    def test_respuesta_en_result_si_no_hay_structured_output(self):
        d = json.loads(salida_cli(respuesta_falsa()).stdout)
        d["result"], d["structured_output"] = json.dumps(d["structured_output"]), None
        out = subprocess.CompletedProcess([], 0, json.dumps(d), "")
        with mock.patch.object(claude.subprocess, "run", return_value=out):
            r = generar_guion("prueba", "Verdugos", minutos=5)
        self.assertTrue(r["meta"]["palabras"] > 500)


if __name__ == "__main__":
    unittest.main()
