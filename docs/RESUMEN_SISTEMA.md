# Resumen del sistema

Punto de entrada para una conversación nueva. Recoge lo construido y acordado hasta el **1 de diciembre de 2026**: qué es el sistema, canales, estilos con sus reglas no negociables y decisiones de coste. El detalle está en los documentos enlazados. Si este resumen y un doc concreto no coinciden, manda el doc (y, en el dibujo stickman, la skill de Atlas).

## 1. Qué es y dónde corre

Herramienta para producir en automático vídeos de canales de YouTube sin cara a cámara. El guion lo escribe **siempre Claude**. Después se verifican los datos, se locuta, se monta según el estilo del canal, se exporta con marca de agua y se preparan ficha, miniatura y subtítulos para **subir a mano** (el sistema no publica en YouTube).

**Copias de trabajo**

- Caja (Linux): `/workspace/sabias-que-repo`
- PC de Sergi (Windows, el principal): `C:\sabias-que-2`

**Panel** local: [http://127.0.0.1:8765](http://127.0.0.1:8765) (solo este ordenador). En Windows puede quedar siempre en marcha con `panel\instalar_autoarranque.ps1` (tarea programada del usuario, sin administrador). Esa misma URL sirve de favorito. Ver `panel/README.md`.

**Fases** de cada vídeo, en `salida/<canal>/<AAAA-MM-DD>_<slug>/` (`estado.json`):

| Paso | Carpeta | Qué hace |
|---|---|---|
| `guion` | `01_guion/` | Claude Code con la suscripción de Sergi |
| `verificacion` | `01_guion/` | Claude comprueba hechos con búsquedas; no se toca `guion.md` |
| `audio` | `02_audio/` | Locución ai33 / OpenSpeaker; exige el OK de Sergi |
| `montaje` | `03_montaje/` | Motor del estilo del canal |
| `video` | `04_video/` | Encode final: marca de agua quemada y metadatos |
| `miniatura`, `ficha` | `05_miniatura/`, `06_ficha/` | Miniatura y textos para YouTube |
| `subtitulos` | `07_subtitulos/` | `.srt` / `.vtt` desde la transcripción (gratis) |

Nunca se sobrescribe una carpeta: si ya existe se añade `-2`, `-3`… Un cambio posterior en el canal no altera vídeos ya empezados (copia de la config en `estado.json`). Instalación y comandos: [README.md](../README.md). Cronología: [DECISIONES.md](DECISIONES.md). Historial: [CHANGELOG.md](CHANGELOG.md).

## 2. Canales

Un YAML por canal en `canales/<id>.yaml`. Los que empiezan por `_` son plantillas (`canales/_plantilla.yaml`).

### `stickman` — «Todo lo cuenta Stickman»

- Handle elegido el 1 dic 2026: `@sabiasque_stickman`. `@sabiasquestickman` (sin guion bajo) ya es de otro canal. El canal de YouTube **aún no está creado**: no configurar ni publicar nada sin el OK de Sergi. `url_youtube` va comentada (prevista: `https://www.youtube.com/@sabiasque_stickman`).
- Estilo `stickman`. Vídeos de **8–12 min** (el guion apunta a 10), **subtítulos quemados**, música según el tema. Marca de agua confirmada: «Todo lo cuenta Stickman».
- Nicho: historias de «qué pasaría si…» en segunda persona, con datos históricos reales y un giro humano (oficios, leyes y vidas de otra época). Tono narrativo y cercano, sin sensacionalismo ni giros fantásticos.
- Voz **provisional**: «Alejandro - Authoritative & Clear» (ai33 / OpenSpeaker), hasta que Sergi elija la de este canal.

### `prueba` — «Historias de otro tiempo (prueba)»

- Canal de pruebas; no publica nada. Estilo configurado: `realista` (ese montaje aún no está implementado; las pruebas stickman de esta carpeta se han hecho igual con el motor stickman).
- Duración objetivo 8–10 min; subtítulos no quemados. Voz provisional: la misma Alejandro.

### «¿Sabías que…? Ingenio» (`@SabiasQueIngenio`)

- Es el canal de curiosidades, documentado en [MARCA_AGUA.md](MARCA_AGUA.md). **Aún no tiene** archivo en `canales/`. La plantilla cita como ejemplo `canales/ingenio.yaml`.

## 3. Estilos y reglas no negociables

Registro central: `estilos/registro.yaml`. Añadir un estilo = carpeta + una línea, sin tocar el motor. Interfaz común en `estilos/base.py`. La marca de agua es del encode final compartido (`pipeline/exportacion.py`), no de cada estilo.

### stickman (en producción)

Guía: [ESTILO_STICKMAN.md](ESTILO_STICKMAN.md). **Fuente de verdad del dibujo:** la skill de Claude `stickman-avanzado`, definida por Atlas. Si la guía y la skill no coinciden, manda la skill. Ejemplo aprobado: el clip del verdugo de Atlas.

Reglas no negociables:

- **Aspecto de la skill de Atlas.** Paleta oscura y fría, tinta `#030202`, relleno plano con una sola sombra dura. Sin degradados, desenfoque, brillos ni filtro sobre una foto: todo se redibuja (SVG o generador). Fórmula de cara fija (círculo blanco, media luna, cejas para la expresión, guantes blancos de 4 dedos). Los personajes se distinguen por pelo, ropa, tocado y color, nunca por la forma de la cara. Sin sangre, heridas ni cadáveres: la violencia se cuenta con objetos.
- **Motor de imagen: ChatGPT vía Codex** (suscripción, nunca API). Por llamada, una hoja de personaje y como mucho una referencia de escenario. Elegido el 1 dic 2026 frente al generador del bot (solo lo puede lanzar el bot) y a Grok Imagine web (con dos referencias duplicó al verdugo).
- **Perfil por defecto desde el 1 dic 2026: `ahorro`** (método B). El método A queda como `calidad` (`STICKMAN_PERFIL=calidad`).
- **Tabla de planos.** La mayoría de los planos salen de `03_montaje/planos.csv` (una fila = un plano) con tipos reutilizables en `biblioteca/tipos_plano.yaml`. Código a mano solo para el tipo `especial`. En la prueba v2 del verdugo: 31 planos, ninguno especial.
- **Reutilizar la biblioteca antes de crear** cualquier escenario, personaje, objeto o diagrama (R-04). Solo se dibuja desde cero lo que de verdad no existe.
- **Formato del canal:** 8–12 min; unos **11 planos por minuto** (mediana 4,6 s, entre 2,5 y 8 s); 80 % ilustración y 20 % mapas o esquemas; 30 fps, 1920×1080; corte seco; fundido a negro solo entre bloques (0,4 s) y al final (1,2 s).
- **Subtítulos quemados** en la imagen (Alegreya Sans Bold, blanco con contorno de tinta, como mucho 2 líneas, base a 64 px del borde inferior).
- **Música sintetizada en local** según el tema de cada vídeo (`motor/musica.py`); **nunca de bancos**. La voz va delante; mezcla a −13 LUFS.
- **Sello de lacre**, recurso recurrente del canal: [RECURSO_SELLO.md](RECURSO_SELLO.md). Dos variantes: `mentira` (lacre rojo vivo, pluma tachada; se agrieta al estamparse) y `giro` (carmesí más oscuro, llave). Se estampa, dura **2,5 s** y se desvanece como tinta que se seca. Sitio y tamaño fijos (tercio inferior derecho, por encima de los subtítulos). Como mucho uno cada 90 s y nunca en dos planos seguidos. Sin texto en el sello. En la tabla, columna `sello`.
- **Marca de agua** quemada en los píxeles (no un superpuesto fácil de recortar), que alterna de esquina cada 20–40 s y evita subtítulos y el sello; el nombre del canal queda también en los metadatos del archivo. [MARCA_AGUA.md](MARCA_AGUA.md).
- **Imagen→vídeo** de pago: no se usa sin el OK de Sergi (`camara.imagen_a_video: false`). La conexión del motor a esos clips está pendiente.
- **Abaratar el motor** (modelo, agentes, etc.): solo tras una prueba A/B del mismo fragmento, con las dos hojas de contacto, y el OK de Sergi (R-05).

Lo que no cambia nunca con el tema o la época: la fórmula de la cara y los guantes, la tinta, los grosores 5/4/2, la tipografía (Cinzel y Alegreya Sans), el ritmo, la cámara (zoom ×1,055 que acaba al 70 % del plano) y la mezcla.

### plastilina y tilt_shift (visuales guardados; montaje pendiente)

Guardados el 1 dic 2026 a partir de miniaturas del verdugo (Nano Banana Lite en Flow), para renderizar vídeos enteros si el stickman no convence. Tienen `visual.yaml` y una imagen de referencia. El montaje (`estilo.py`) **está pendiente**. Proveedor recomendado: `nanobanana_flow` (importado a mano); alternativos `grok` y `chatgpt`. Ver `estilos/README.md`.

- **plastilina:** diorama de plastilina en stop-motion. Referencia: `estilos/plastilina/referencias/fondo_21.png`.
- **tilt_shift:** fotografía tilt-shift, el mundo como maqueta. Va mejor con escenas amplias que con primeros planos. Referencia: `estilos/tilt_shift/referencias/fondo_28.png`.

### Otros registrados, aún no implementados

`realista`, `tendencia`, `documental`, `shorts` y `testimonios` están en el registro, pero su `generar()` todavía lanza `NotImplementedError`. El canal `prueba` apunta a `realista`.

## 4. Reglas fijas del sistema

Detalle, origen y cómo se exigen: [REGLAS_FIJAS.md](REGLAS_FIJAS.md). `pipeline/reglas.py` se ejecuta antes de cada fase y antes de publicar; si un comprobador falla, el pipeline se niega a seguir. El proceso de incidencias (registrar qué se esperaba, qué pasó y el momento; explicar la causa antes de arreglar; convertir en regla fija lo que no puede repetirse) está en [INCIDENCIAS.md](INCIDENCIAS.md).

- **R-01.** No superar el 60 % de las ventanas de uso de Claude y ChatGPT.
- **R-02.** Claude y ChatGPT se usan con la suscripción, no con la API de pago.
- **R-03.** Gastar créditos de ai33 requiere el OK de Sergi.
- **R-04.** Reutilizar activos de la biblioteca stickman antes de crear otros nuevos.
- **R-05.** Los cambios para abaratar el motor se adoptan solo tras una A/B aprobada.
- **R-06.** Nunca rehacer desde cero tras un corte: reanudar desde el punto de control.
- **R-07.** Respetar el máximo de agentes en paralelo.
- **R-08.** Los secretos solo viven en `.env` y nunca se imprimen.
- **R-09.** Las anomalías de gasto sin revisar bloquean los vídeos nuevos.
- **R-10.** Antes de aplicar un cambio, analizar si afecta a otros canales o estilos y, si hay riesgo, hacer primero una prueba aislada.

## 5. Decisiones de coste

Todas con fecha **1 de diciembre de 2026**, salvo que se indique otra. Operativa: [CONTROL_GASTO.md](CONTROL_GASTO.md).

- **Suscripciones, no APIs.** Claude se llama por Claude Code (`CLAUDE_BACKEND=cli`) con la suscripción de Sergi (token OAuth, nunca impreso); se quita `ANTHROPIC_API_KEY` para que no cobre por API. ChatGPT se usa por Codex con la suscripción (`codex exec`); no se lee `auth.json`. La API de Anthropic o de OpenAI no se usa en el flujo normal. La API de Grok (~0,04 USD/imagen) solo como alternativa con `--confirmar`.
- **Tope del 60 %** de cada ventana de Claude y de ChatGPT (R-01). Si la última lectura ya está en el tope, no se llama a esos proveedores; se espera al reinicio.
- **ai33 / OpenSpeaker:** no se gasta sin el OK explícito de Sergi (`--confirmar` en la terminal o «Aprobar pago» en el panel). `--estimar` muestra el coste y no gasta. Si la locución guardada sigue siendo válida, se reutiliza a 0 créditos.
- **Máximo de agentes en paralelo: 2** (`AGENTES_MAX_PARALELO`), entre todos los procesos (Claude Code, Codex, navegador). Independiente de `PANEL_MAX_PARALELO` (vídeos a la vez, por defecto 1).
- **Leer solo los fragmentos necesarios** de cada archivo; el tamaño de cada prompt queda en `prompts.json` y en `costes.md`.
- **Reanudar, no reiniciar.** Puntos de control dentro de cada paso. Un corte de cuota o de conexión deja el vídeo «Pausado por cuota» (código 75) y el panel lo relanza a la hora de reinicio.
- **Estimación de cuota antes de cada vídeo** (`python -m pipeline.estimar`, o el formulario del panel: «Lanzar ahora» / «Esperar»).
- **A/B antes de abaratar** (R-05): el mismo fragmento con el método actual y con el nuevo, las dos hojas de contacto, y Sergi elige. Hasta entonces el método por defecto no cambia.
- **1 dic 2026, motor de imagen stickman:** se comparó el generador del bot, ChatGPT vía Codex y Grok Imagine web. Se eligió **ChatGPT**.
- **1 dic 2026, método B (`ahorro`) adoptado.** A (`calidad`): razonamiento medium, 1 imagen por llamada, ~**1 %** de la ventana de 5 h por imagen. B: razonamiento low, hasta 3 imágenes por llamada, ~**0,5 %** por imagen, calidad muy parecida. Sergi eligió B. La estimación de cuota usa 0,5 % por imagen.
- **Herramientas de coste.** `python -m pipeline.costes`: desglose por fase en cada carpeta (`costes.md` / `costes.json`). `python -m pipeline.gastos`: «Gasto 7 días» y «Gasto 30 días» lado a lado, por canal y fase. Las anomalías (pago donde lo normal es la suscripción, voz rechazada, créditos por carácter altos, fase > 2× la mediana del canal) pausan la cola de vídeos **nuevos** hasta que Sergi las revise (R-09). Lo incluido en suscripción sale a 0 € (se apunta el uso); lo reutilizado, a 0.

### Costes de la prueba del verdugo

Carpeta: `salida/prueba/2026-12-01_como-era-vivir-siendo-verdugo-en-la-edad-media/`. Desglose actualizado el 1 dic 2026 a las 19:33 (hora de Madrid, Europe/Madrid).

- Guion: 0 € (Claude Code, 2 turnos; equivale a 0,091 $ de API, no se paga).
- Verificación: 0 € (7 turnos, 4 búsquedas; equivale a 0,297 $ de API, no se paga).
- Voz: **5.477 créditos ai33** en el primer intento (aceptada a la primera, 4,68 min); reutilizada después a 0 créditos.
- Montaje v2 (ChatGPT): 17 imágenes nuevas en 17 llamadas, ventana de 5 h de **0 % a 23 %**; 6 activos reutilizados; render y música locales; 0 €.
- Miniatura / ficha: **0,38 €** (fondo Grok API 0,04 USD + 10 variantes Grok API 0,40 USD estimados; ficha, lluvia de ideas, 10 variantes ChatGPT y 10 de Flow a 0 €).
- Subtítulos: 0 € (88 bloques, locales).
- **Total: 0,38 € + 5.477 créditos ai33** (sin precio por crédito configurado; cambio aproximado 0,86 €/$).

Primera A/B (mismos planos 1, 2, 6, 8, 10 y 12): A, 6 llamadas, ~76 s y ~1 % por imagen; B, 4 llamadas, ~70 s y ~0,5 % por imagen.

## 6. Pendiente (según los docs)

- Crear el canal de YouTube `@sabiasque_stickman` y rellenar `url_youtube`: solo con el OK de Sergi. La disponibilidad definitiva se confirma al crearlo.
- Elegir la voz definitiva del canal stickman (y la de prueba); ahora es Alejandro, provisional.
- Crear el YAML de «¿Sabías que…? Ingenio» (`@SabiasQueIngenio`) cuando toque.
- Montaje de vídeo de **plastilina** y **tilt_shift** (`estilo.py` pendiente).
- Implementar los estilos registrados `realista`, `tendencia`, `documental`, `shorts` y `testimonios`.
- Conectar imagen→vídeo en stickman, solo si Sergi lo aprueba (es de pago).
- El sistema no sube nada a YouTube: la publicación es manual con lo dejado en ficha, miniatura y subtítulos.

## 7. Cómo empezar una conversación nueva

Dile al asistente que **lea primero `docs/RESUMEN_SISTEMA.md`**. Luego, según la tarea, los documentos específicos de abajo. No hace falta reexplicar estilos, reglas ni decisiones de coste desde cero.

## 8. Documentos de detalle

- [ESTILO_STICKMAN.md](ESTILO_STICKMAN.md) — estilo stickman (decisiones, paleta, tabla, ChatGPT, A/B)
- [RECURSO_SELLO.md](RECURSO_SELLO.md) — sello de lacre
- [MARCA_AGUA.md](MARCA_AGUA.md) — marca de agua y metadatos
- [CONTROL_GASTO.md](CONTROL_GASTO.md) — agentes, fragmentos, reanudar, estimación, A/B
- [INCIDENCIAS.md](INCIDENCIAS.md) — proceso de incidencias
- [REGLAS_FIJAS.md](REGLAS_FIJAS.md) — R-01 a R-10
- [DECISIONES.md](DECISIONES.md) — decisiones del proyecto
- [CHANGELOG.md](CHANGELOG.md) — historial de cambios
- [README.md](../README.md) — instalación y comandos
- `canales/*.yaml`, `estilos/README.md`, `estilos/registro.yaml`
