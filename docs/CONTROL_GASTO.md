# Control de gasto (desde el principio)

Cuatro medidas que pidió Sergi (1 dic 2026). Cada parte del sistema, también el **motor stickman**
(`estilos/stickman/`), tiene que usar estos ganchos en vez de reinventarlos.

| Medida | Módulo | Qué ve Sergi |
|---|---|---|
| Máximo de agentes a la vez | `pipeline/agentes.py` | Panel: «Agentes trabajando: 1 de 2» y un campo para cambiar el máximo |
| Leer solo lo necesario | `pipeline/fragmentos.py` | `costes.md` de cada vídeo: «Tamaño de lo enviado a los LLM» |
| No empezar de cero | `pipeline/checkpoints.py`, `pipeline/cuota.py` | Estado «Pausado por cuota … se reanuda solo hacia las HH:MM» |
| Estimar antes de lanzar | `pipeline/estimar.py` | Al crear un vídeo: estimación + «▶ Lanzar ahora» / «⏸ Esperar» |

## 1. Máximo global de agentes (`AGENTES_MAX_PARALELO`, por defecto 2)

Un **agente** es cualquier cosa que gasta ventana de suscripción: una llamada a Claude Code, una a Codex
(ChatGPT), un trabajador de navegador (Flow, Grok Imagine web) o cualquier otro LLM. El máximo vale **entre
todos los procesos** (panel, varios comandos a la vez, otras terminales): son archivos `salida/.agentes/hueco_N.lock`
con bloqueo del sistema operativo (`fcntl` en Linux/macOS, `msvcrt` en Windows). Si un proceso muere, el
sistema suelta su hueco solo.

- Es independiente de `PANEL_MAX_PARALELO` (vídeos a la vez). Con 3 vídeos en paralelo y 2 agentes, el tercero
  espera su turno cuando le toca usar Claude, sin gastar nada mientras.
- Se cambia en `.env` o desde el panel (Ajustes de la cola; se guarda en `salida/.panel.json`, manda lo del panel).
- Ya lo usan: `pipeline.guion.claude.llamar_cli` (guion, verificación, ficha, lluvia de ideas, juez del motor
  stickman) y `ChatGPT.generar_lote` (Codex).
- Reentrante en el mismo hilo: una función que ya tiene hueco y llama a otra que pide hueco no se bloquea.

```python
from pipeline.agentes import agente
with agente("navegador", "Flow: plano 12"):
    ...                                   # el trabajo del agente
```
Desde fuera de Python (p. ej. un trabajador de navegador):
`python -m pipeline.agentes ejecutar --tipo navegador -- <comando>` · estado: `python -m pipeline.agentes`.

## 2. Leer y enviar solo lo necesario

`pipeline/fragmentos.py`: `seccion_md`, `lineas`, `leer(ruta, max_car)`, `recortar`, `extracto`, `campos`.
Revisión de cada prompt (1 dic 2026):

| Paso | Qué envía | Decisión |
|---|---|---|
| Guion | reglas del canal + título | ya era mínimo |
| Verificación | guion entero + lista de afirmaciones | se queda entero: hay que comprobar TODAS las frases |
| Ficha | resumen de la verificación (máx. 1.500 car.) + guion | guion entero si cabe en 7.000 car. (≈10 min); si no, `extracto` (inicio, final y párrafos repartidos). `FICHA_MAX_CARACTERES_GUION` |
| Lluvia de ideas (miniaturas) | título + hook + guion | antes cortaba a 6.000 car. y perdía el final; ahora `extracto` de 6.000 |
| Miniaturas ChatGPT | solo los prompts de imagen | ya era mínimo |
| Subtítulos | — | no usa LLM |

**Registro**: dentro de `with fragmentos.con_registro(carpeta, "paso"):` cada llamada apunta en
`<vídeo>/prompts.json` caracteres de sistema/usuario, tokens aproximados y reales. `costes.md` lo resume por paso.
El motor stickman debe envolver sus llamadas igual (`con_registro(carpeta, "montaje")`).

## 3. Nunca empezar de cero tras un corte

**Puntos de control** (`pipeline/checkpoints.py`): `<vídeo>/.checkpoints/<paso>.json`, una entrada por unidad
terminada, escritura atómica.

| Paso | Unidad guardada |
|---|---|
| Verificación | la respuesta de Claude (si se corta después —enlaces, disco, apagón— no se vuelve a llamar). Por afirmación no es posible: Claude verifica todas en UNA llamada (un corte a mitad de llamada no deja nada aprovechable) |
| Voz (ai33) | cada trozo de audio (`02_audio/.trozos/`): al relanzar no se pagan otra vez. Ojo: con `VOZ_MAX_CARACTERES=20000` un vídeo de 10 min es 1 trozo; bájalo (p. ej. 3000) si quieres puntos de control más finos |
| Miniaturas | cada variante (ya existía: huella por fondo; `variantes.json` se guarda tras cada tanda) |
| Ficha | la respuesta de Claude (`ficha_claude.json`, ya existía) y cada archivo editado a mano se respeta |
| Motor stickman | API genérica: un plano / un activo por unidad |

```python
from pipeline import checkpoints
res = checkpoints.procesar(carpeta, "planos", [(f"p{i:03d}", lambda i=i: render_plano(i)) for i in range(n)])
# o a mano: cp = checkpoints.Checkpoint(carpeta, "activos"); cp.hecho(k); cp.guardar(k, resultado)
# clave estable: checkpoints.huella(texto, parámetros…) -> si cambia la entrada, se rehace
```

**Pausa por cuota** (`pipeline/cuota.py`): `LimiteClaude` y `LimiteChatGPT` son `PausaCuota`; ai33 (429,
créditos insuficientes, corte de conexión) también lanza `PausaCuota`. Lleva `proveedor` y `reanudar_en`
(hora de reinicio de la ventana si se sabe: `resetsAt` de Claude, «try again in N min»…).
Los comandos salen con **código 75** e imprimen `PAUSA_CUOTA proveedor=… reanudar=<epoch|?> motivo=…`.
El panel marca el vídeo **«Pausado por cuota»** (no ERROR), con la hora, y lo relanza solo a esa hora
(si no se sabe, a los `CUOTA_REINTENTO_MIN` minutos, 30 por defecto). «Reanudar ya» lo relanza a mano.
El motor stickman: dejar subir `PausaCuota` (o llamar a `cuota.salir(e)` en su `__main__`).

## 4. Estimación antes de cada vídeo

`python -m pipeline.estimar --canal X --minutos N [--estilo stickman] [--carpeta …] [--json]`

- **Claude Code**: llamadas, turnos, tokens y % de la ventana de 5 h por paso. Usa las medias REALES del
  historial (metas de `salida/`, escaladas por minuto en guion y verificación); si no hay, valores por defecto
  marcados «supuesto». El % sale de lo que sube la ventana en cada llamada (`uso_ventana_delta_5h`, se apunta
  desde ahora); hasta tener 3 medidas usa `CLAUDE_VENTANA_POR_USD` (supuesto: 10 $ equivalentes = ventana llena).
- **Ventana actual** (última lectura) y el máximo del 60 %: si no cabe, recomienda esperar y dice a qué hora se reinicia.
- **ChatGPT/Codex** e imágenes de **Flow / Grok web**: número de imágenes y llamadas (su ventana no se puede medir).
- **ai33**: créditos (caracteres × créditos/carácter medidos) y € si `OPENSPEAKER_EUR_POR_CREDITO` está puesto.
- **Lo ya hecho cuenta 0** (con `--carpeta`, o en el panel para vídeos empezados).
- **Panel**: el formulario «Vídeo nuevo» lleva a la estimación; no se crea nada hasta pulsar «▶ Lanzar ahora» o
  «⏸ Esperar» (con hora opcional, propuesta = reinicio de la ventana). «Esperar» deja el vídeo «En espera» y el
  panel lo lanza solo a esa hora.
- Stickman: añade el juez de «dudosos» y las sesiones de dibujo de activos nuevos (supuestos configurables:
  `STICKMAN_ACTIVOS_NUEVOS`, `STICKMAN_USD_POR_ACTIVO`, `STICKMAN_TURNOS_POR_ACTIVO`, `STICKMAN_DUDOSOS`).
  Cuando el motor guarde metas con `coste_usd_orientativo`/`turnos`, conviene que `estimar.historial()` las lea.

## 5. Abaratar solo con prueba A/B (regla de Sergi, 1 dic 2026)
Antes de adoptar cualquier cambio pensado para gastar menos (un modelo más barato, menos razonamiento, más trabajo por llamada, menos agentes, lo que sea), se hace una **prueba A/B**: el mismo fragmento con el método actual y con el nuevo, y se le enseñan a Sergi las **dos hojas de contacto** (o las dos salidas) para comparar. Mientras no elija:
- el método por defecto **no cambia**;
- el nuevo queda como **interruptor** desactivado (variable de entorno u opción en el YAML), nunca como cambio silencioso.

En el estilo stickman esto ya está montado: `estilos/stickman/motor/ab.py` y `estilo.yaml → ilustracion.perfiles` (ver `docs/ESTILO_STICKMAN.md` §15). Las pruebas A/B cuentan contra los mismos topes (60 % de cada ventana, 2 agentes a la vez) y se estiman antes de lanzarlas.

**Decisión, 1 dic 2026.** Primera A/B del motor (prueba del verdugo, planos 1, 2, 6, 8, 10 y 12; hojas en `03_montaje/ab/`). A (razonamiento medium, 1 imagen por llamada): ~1 % de la ventana de 5 h por imagen. B (`ahorro`: razonamiento low, hasta 3 por llamada): ~0,5 % por imagen, calidad muy parecida. Sergi eligió B. El perfil por defecto es `ahorro`; el método A queda como `calidad` (`STICKMAN_PERFIL=calidad`). La estimación de cuota (`pipeline/estimar.py`) usa 0,5 % por imagen.
