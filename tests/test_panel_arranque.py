"""Pruebas del arranque del panel sin consola (autoarranque de Windows): log a archivo y segunda copia.

python -m unittest tests.test_panel_arranque -v
"""
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import pipeline.video as video
import panel.__main__ as arranque
from panel import servidor, trabajos

RAIZ = Path(__file__).resolve().parent.parent


class TestArranque(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = mock.patch.object(video, "CARPETA_SALIDA", Path(self.tmp.name) / "salida")
        self.p.start()
        self.log = Path(self.tmp.name) / "panel.log"

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def _main_sin_consola(self, argv):
        """Como pythonw.exe: sys.stdout y sys.stderr son None."""
        abiertos, original = [], arranque._abrir_log

        def abrir(ruta):
            abiertos.append(original(ruta))
            return abiertos[-1]

        with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None), \
                mock.patch.object(arranque, "LOG_POR_DEFECTO", self.log), mock.patch.object(arranque, "_abrir_log", abrir):
            try:
                return arranque.main(argv)
            finally:
                for f in abiertos:
                    f.close()

    def test_segunda_copia_sale_sin_error_y_lo_escribe_en_el_log(self):
        srv = servidor.crear_servidor(0, trabajos.ColaTrabajos(ejecutar=lambda *a: (True, ""), max_paralelo=1))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            puerto = srv.server_address[1]
            self.assertTrue(servidor.panel_activo(puerto))
            self.assertEqual(self._main_sin_consola(["--no-abrir", "--puerto", str(puerto)]), 0)
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertIn("ya está en marcha", self.log.read_text(encoding="utf-8"))

    def test_puerto_ocupado_por_otro_programa_falla_con_mensaje(self):
        otro = socket.socket()
        otro.bind(("127.0.0.1", 0))
        otro.listen(1)
        try:
            puerto = otro.getsockname()[1]
            with mock.patch.object(servidor, "panel_activo", return_value=False):
                self.assertEqual(self._main_sin_consola(["--no-abrir", "--puerto", str(puerto)]), 1)
        finally:
            otro.close()
        self.assertIn("no se pudo usar el puerto", self.log.read_text(encoding="utf-8"))

    def test_no_reutiliza_el_puerto_en_windows(self):
        self.assertEqual(servidor.ServidorLocal.allow_reuse_address, servidor.os.name != "nt")

    def test_scripts_de_autoarranque(self):
        inst = (RAIZ / "panel" / "instalar_autoarranque.ps1").read_text(encoding="utf-8-sig")
        for clave in ("Register-ScheduledTask", "pythonw.exe", "-m panel --no-abrir", "-AtLogOn", "-RestartCount",
                      "IgnoreNew", "-RunLevel Limited", "Unregister-ScheduledTask"):
            self.assertIn(clave, inst)
        des = (RAIZ / "panel" / "desinstalar_autoarranque.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("Unregister-ScheduledTask", des)
        self.assertIn("panel.pid", des)
        self.assertIn("instalar_autoarranque.ps1", (RAIZ / "instalar.ps1").read_text(encoding="utf-8-sig"))
        for n in ("instalar_autoarranque.ps1", "desinstalar_autoarranque.ps1"):
            self.assertTrue((RAIZ / "panel" / n).read_bytes().startswith(b"\xef\xbb\xbf"))  # BOM para PS 5.1


if __name__ == "__main__":
    unittest.main()
