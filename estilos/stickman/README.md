# stickman

Estilo «stickman avanzado»: animación ilustrada determinista (SVG → resvg → Pillow → ffmpeg), sin imagen→vídeo de pago.
Guía completa y decisiones: [`docs/ESTILO_STICKMAN.md`](../../docs/ESTILO_STICKMAN.md). Fuente de verdad visual: skill `stickman-avanzado`.

- `estilo.py`: `generar(entrada)` (contrato de `estilos/base.py`).
- `estilo.yaml`: todos los parámetros (formato, paleta, trazo, ritmo, cámara, cartelas, subtítulos, música por tema, umbrales de la biblioteca).
- `motor/`: `svg` (caras intercambiables, revisión), `camara` (zoom ×1,055 en S hasta el 70 %), `texto` (cartelas, etiquetas, subtítulos), `render` (planos → vídeo, en paralelo), `plan` (validación, planificador, ayudas para Claude), `biblioteca` (reutilizar antes de crear), `musica` + `audio` (síntesis por mood, ducking, −13 LUFS).
- **v2 (actual):** los planos salen de una tabla `03_montaje/planos.csv` (una fila = un plano) con los tipos de `biblioteca/tipos_plano.yaml` (`motor/tabla.py`); las ilustraciones que faltan las dibuja ChatGPT vía Codex con la suscripción (`motor/chatgpt.py`); planos especiales en `motor/especiales/`. Perfil por defecto (1 dic 2026, A/B): `ahorro`. El método A queda como `calidad` (`STICKMAN_PERFIL=calidad`). Nuevos ahorros: solo tras prueba A/B (`motor/ab.py`).
- `biblioteca/`: activos reutilizables con `indice.yaml` y `CONTRATO_ACTIVOS.md`; `generadores/` regenera escenarios y mapas.
- `fuentes/`: Cinzel y Alegreya Sans (OFL).

Pruebas: `python -m unittest tests.test_estilo_stickman tests.test_stickman_tabla`.
