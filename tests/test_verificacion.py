"""Pruebas del paso «verificacion» y de la lectura del stream de Claude Code (Claude simulado).

python -m unittest tests.test_verificacion -v
"""
import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import pipeline.video as video
from pipeline.guion import claude
from pipeline.guion.claude import ErrorGuion, LimiteClaude
from pipeline.verificacion import verificador
from pipeline.verificacion.verificador import revisar_fuentes, verificar_guion

CIERRE = "Y tú, ¿habrías sobrevivido en esa época? Te leo en los comentarios."
PLANTEA = "Franz Schmidt llevaba un cuaderno que guarda algo que nunca dijo en voz alta."
CUMPLE = "Aquel cuaderno era, en el fondo, la defensa de su propia honra."
URL_OK = "https://en.wikipedia.org/wiki/Franz_Schmidt_(executioner)"
URL_INVENTADA = "https://historia-inventada.example/verdugos"


def guion_texto(extra=""):
    relleno = " ".join(["La ciudad de Núremberg vivía entre murallas y campanas."] * 80)
    return f"{PLANTEA}\n\n{relleno}\n\n{extra}\n\n{CUMPLE}\n\n{CIERRE}"


def eventos(estructurado, ventana=0.30, busquedas=("Franz Schmidt verdugo Núremberg",), es_error=False,
            subtype="success", estado_ventana="allowed"):
    ev = [{"type": "system", "subtype": "init"},
          {"type": "rate_limit_event", "rate_limit_info": {"status": estado_ventana, "unifiedWindows": {
              "five_hour": {"utilization": ventana, "resetsAt": int(time.time()) + 3600}}}}]
    for q in busquedas:
        ev.append({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "WebSearch", "input": {"query": q}}]}})
        ev.append({"type": "user", "message": {"content": [
            {"type": "tool_result", "content": f'Links: [{{"title":"Franz Schmidt","url":"{URL_OK}"}}]'}]}})
    ev.append({"type": "result", "is_error": es_error, "subtype": subtype, "num_turns": 4,
               "total_cost_usd": 0.5, "result": "usage limit reached" if es_error else "",
               "structured_output": estructurado,
               "modelUsage": {"claude-opus-x": {"outputTokens": 3000}}})
    return "\n".join(json.dumps(e, ensure_ascii=False) for e in ev)


def respuesta_verificacion(fuente=URL_OK, texto=None):
    return {
        "afirmaciones": [
            {"texto": "Franz Schmidt fue verdugo de Núremberg", "estado": "verificada",
             "correccion": "", "fuentes": [fuente], "nota": ""},
            {"texto": "Practicaba con animales", "estado": "eliminada", "correccion": "",
             "fuentes": [], "nota": "No hay fuente fiable"},
            {"texto": "Hace casi cinco siglos", "estado": "corregida", "correccion": "Hace unos cuatro siglos y medio",
             "fuentes": [URL_OK], "nota": "1578 son unos 450 años"},
        ],
        "guion_verificado": texto or guion_texto(),
        "pistola_chejov": {"objeto": "el cuaderno", "planteamiento": PLANTEA, "cumplimiento": CUMPLE},
        "titulo_nota": "Schmidt vivió en la Edad Moderna, no en la Edad Media.",
        "titulo_sugerido": "Cómo era vivir siendo verdugo en el siglo XVI",
        "resumen": "Se verificó la carrera de Schmidt. Se corrigió la fecha aproximada. Se eliminó lo de los animales.",
    }


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        raiz = Path(self.tmp.name)
        self.parches = [
            mock.patch.object(video, "CARPETA_SALIDA", raiz / "salida"),
            mock.patch.object(claude, "ARCHIVO_USO", raiz / "uso.json"),
            mock.patch.object(claude, "ruta_cli", return_value="/ruta/claude"),
            mock.patch.dict("os.environ", {"CLAUDE_OAUTH_TOKEN_FILE": str(raiz / "no-existe")}),
        ]
        for p in self.parches:
            p.start()
        for v in ("CLAUDE_MODEL", "CLAUDE_EFFORT", "CLAUDE_VERIF_EFFORT", "CLAUDE_USO_MAX",
                  "CLAUDE_VERIF_MAX_TURNOS", "CLAUDE_CODE_OAUTH_TOKEN"):
            os.environ.pop(v, None)
        self.carpeta = video.crear_carpeta_video("prueba", "Cómo era vivir siendo verdugo en la Edad Media")
        g = self.carpeta / "01_guion"
        (g / "guion.md").write_text(guion_texto(), encoding="utf-8")
        (g / "guion_meta.json").write_text(json.dumps({
            "palabras_objetivo": 750, "palabras_por_minuto": 150,
            "pistola_chejov": {"objeto": "el cuaderno", "planteamiento": PLANTEA, "cumplimiento": CUMPLE},
            "afirmaciones": ["Franz Schmidt fue verdugo de Núremberg"]}, ensure_ascii=False), encoding="utf-8")
        video.marcar_paso(self.carpeta, "guion")

    def tearDown(self):
        for p in reversed(self.parches):
            p.stop()
        self.tmp.cleanup()

    def run_cli(self, stdout, rc=0, stderr=""):
        return mock.patch.object(claude.subprocess, "run",
                                 return_value=subprocess.CompletedProcess([], rc, stdout, stderr))


class PruebasVerificacion(Base):
    def test_verificacion_completa(self):
        original = (self.carpeta / "01_guion" / "guion.md").read_text(encoding="utf-8")
        with self.run_cli(eventos(respuesta_verificacion())) as run:
            r = verificar_guion(self.carpeta, revisar_enlaces=False)
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[cmd.index("--tools") + 1], "WebSearch,WebFetch")
        self.assertEqual(cmd[cmd.index("--allowedTools") + 1], "WebSearch,WebFetch")
        self.assertEqual(cmd[cmd.index("--max-turns") + 1], "30")
        self.assertEqual(cmd[cmd.index("--output-format") + 1], "stream-json")
        self.assertIn("GUION:", run.call_args.kwargs["input"])
        self.assertIn("Te leo en los comentarios", cmd[cmd.index("--system-prompt") + 1])
        g = self.carpeta / "01_guion"
        for f in ("guion_verificado.md", "verificacion.json", "verificacion.md",
                  "prompt_verificacion.md", "respuesta_verificacion_cruda.jsonl"):
            self.assertTrue((g / f).exists(), f)
        self.assertEqual((g / "guion.md").read_text(encoding="utf-8"), original)  # nunca se toca
        m = r["datos"]["meta"]
        self.assertEqual(m["recuento"], {"verificada": 1, "corregida": 1, "eliminada": 1})
        self.assertEqual(m["busquedas"], 1)
        self.assertEqual(m["modelo"], "claude-opus-x")
        self.assertEqual(m["avisos"], [])
        self.assertTrue(video.leer_estado(self.carpeta)["pasos"]["verificacion"]["hecho"])
        md = (g / "verificacion.md").read_text(encoding="utf-8")
        for trozo in ("1 verificadas, 1 corregidas, 1 eliminadas", "Edad Moderna", "| eliminada |", "Resumen"):
            self.assertIn(trozo, md)

    def test_fuente_no_vista_y_no_url(self):
        resp = respuesta_verificacion(fuente=URL_INVENTADA)
        resp["afirmaciones"].append({"texto": "x", "estado": "verificada", "fuentes": ["un libro"]})
        with self.run_cli(eventos(resp)):
            r = verificar_guion(self.carpeta, revisar_enlaces=False)
        avisos = " | ".join(r["datos"]["meta"]["avisos"])
        self.assertIn("historia-inventada.example", avisos)
        self.assertIn("no es una URL", avisos)

    def test_estilo_del_guion_verificado(self):
        malo = respuesta_verificacion(texto=guion_texto("Te voy a explicar algo brutal.").replace(CIERRE, "Fin."))
        with self.run_cli(eventos(malo)):
            r = verificar_guion(self.carpeta, revisar_enlaces=False)
        avisos = " | ".join(r["datos"]["meta"]["avisos"])
        for esperado in ("instructor", "brutal", "frase de cierre"):
            self.assertIn(esperado, avisos)

    def test_enlaces_rotos_solo_avisan(self):
        with self.run_cli(eventos(respuesta_verificacion())), \
             mock.patch.object(verificador, "comprobar_enlaces", return_value={URL_OK: 404}):
            r = verificar_guion(self.carpeta)
        self.assertTrue(any("404" in a for a in r["datos"]["meta"]["avisos"]))

    def test_limite_para_y_no_marca(self):
        with self.run_cli(eventos(None, es_error=True, subtype="error"), rc=1) as run:
            with self.assertRaises(LimiteClaude):
                verificar_guion(self.carpeta, revisar_enlaces=False)
        self.assertEqual(run.call_count, 1)
        self.assertFalse(video.leer_estado(self.carpeta)["pasos"]["verificacion"]["hecho"])
        self.assertTrue((self.carpeta / "01_guion" / "prompt_verificacion.md").exists())

    def test_max_turnos_mensaje_claro(self):
        with self.run_cli(eventos(None, es_error=True, subtype="error_max_turns").replace("usage limit reached", ""), rc=1):
            with self.assertRaisesRegex(ErrorGuion, "turnos"):
                verificar_guion(self.carpeta, revisar_enlaces=False)

    def test_pocas_busquedas_avisa(self):
        resp = respuesta_verificacion()
        for i, a in enumerate(resp["afirmaciones"]):
            a["grupo"] = f"tema {i}"
        with self.run_cli(eventos(resp)):  # 1 búsqueda para 3 grupos
            r = verificar_guion(self.carpeta, revisar_enlaces=False)
        self.assertTrue(any("superficial" in a for a in r["datos"]["meta"]["avisos"]))

    def test_sin_guion(self):
        (self.carpeta / "01_guion" / "guion.md").unlink()
        with self.assertRaises(FileNotFoundError):
            verificar_guion(self.carpeta)

    def test_repetir_no_pisa(self):
        for _ in range(2):
            with self.run_cli(eventos(respuesta_verificacion())):
                verificar_guion(self.carpeta, revisar_enlaces=False)
        self.assertEqual(len(list((self.carpeta / "01_guion").glob("verificacion.anterior-*.json"))), 1)


class PruebasVentana(Base):
    def test_ventana_por_encima_del_maximo_no_llama(self):
        with self.run_cli(eventos(respuesta_verificacion(), ventana=0.65)):
            verificar_guion(self.carpeta, revisar_enlaces=False)  # esta llamada anota el 65 %
        with self.run_cli(eventos(respuesta_verificacion())) as run:
            with self.assertRaisesRegex(LimiteClaude, "65%"):
                verificar_guion(self.carpeta, revisar_enlaces=False)
        run.assert_not_called()

    def test_ventana_rechazada_es_limite(self):
        with self.run_cli(eventos(respuesta_verificacion(), estado_ventana="rejected")):
            with self.assertRaises(LimiteClaude):
                verificar_guion(self.carpeta, revisar_enlaces=False)

    def test_normalizar_wikipedia(self):
        avisos = revisar_fuentes([{"texto": "x", "estado": "verificada",
                                   "fuentes": ["https://es.wikipedia.org/wiki/Franz_Schmidt_(executioner)/"]}],
                                  [URL_OK])
        self.assertEqual(avisos, [])


if __name__ == "__main__":
    unittest.main()
