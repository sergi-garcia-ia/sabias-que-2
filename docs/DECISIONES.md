# Decisiones del proyecto
- 2026-11-30: se crea el repositorio con la estructura pipeline/, estilos/, canales/, web/, docs/, salida/.
- 2026-12-01: todas las claves de API se leen solo desde .env en la raíz mediante pipeline/config.py (python-dotenv); .env.example documenta cada clave y dónde conseguirla; .env nunca se sube (.gitignore).
- 2026-12-01: estilos como plugins. Interfaz común en estilos/base.py (entrada: guion, audio, canal, carpeta de salida; salida: vídeo + apoyo). Registro central estilos/registro.yaml; pipeline/estilos.py carga la carpeta por nombre. Añadir estilo = carpeta + línea en el registro, sin tocar el motor.
- 2026-12-01: entorno virtual propio del proyecto en .venv/ (ignorado por git) e instalación con un solo comando, que se puede repetir sin riesgo: instalar.ps1 (Windows, el PC principal) e instalar.sh (Linux/macOS). Python 3.10 como mínimo (el código ya usa `str | None`). Python, Git y ffmpeg son requisitos del sistema que se instalan a mano (winget en Windows): el script los comprueba y avisa, pero no los instala, porque eso exige permisos de administrador y depende de cada sistema. El instalador nunca sobrescribe .env. requirements.txt usa rangos dentro de la misma versión mayor (>=x,<x+1) y no exige versiones exactas. instalar.ps1 se guarda en UTF-8 con BOM para que Windows PowerShell 5.1 lea bien los acentos, y .gitattributes fija LF para .sh y CRLF para .ps1.
- 2026-12-01: un archivo YAML por canal en canales/<id>.yaml; el id es el nombre del archivo y los que empiezan por _ se ignoran (plantillas). Obligatorios: nombre, idioma, nicho, voz (proveedor openspeaker|elevenlabs, id, velocidad) y estilo, que debe existir en estilos/registro.yaml; las reglas son opcionales con valores por defecto, y reglas.extra admite reglas propias de cada canal sin tocar el código. La validación se hace al cargar, con mensajes en español que listan todos los fallos a la vez.
- 2026-12-01: cada vídeo tiene su propia carpeta salida/<canal>/<AAAA-MM-DD>_<slug-del-título>/ con subcarpetas numeradas por paso (01_guion … 07_subtitulos), para revisar cualquier paso sin regenerar. Nunca se sobrescribe una carpeta: si ya existe se añade -2, -3… estado.json guarda los pasos hechos con su fecha y una copia de la config del canal en el momento de crear el vídeo, para que un cambio posterior en el canal no altere vídeos ya empezados. El slug se limita a 50 caracteres y sin acentos para evitar problemas de rutas en Windows.
- 2026-12-01: el guion lo escribe SIEMPRE Claude, por decisión de Sergi. Por defecto a través de Claude Code (`claude -p`) con la suscripción de Sergi, no con la API de pago (CLAUDE_BACKEND=cli), igual que hace Atlas: salida JSON con --json-schema (guion, título, pistola de Chéjov, afirmaciones), sin herramientas, sin guardar sesión, --effort low y timeout de 600 s. Credencial: token OAuth de larga duración leído de CLAUDE_OAUTH_TOKEN_FILE y pasado solo al proceso como CLAUDE_CODE_OAUTH_TOKEN (nunca se imprime ni se guarda); sin archivo, se usa la sesión del propio Claude Code (lo previsto en Windows). ANTHROPIC_API_KEY se quita del entorno de Claude Code para que nunca cobre por API. La ventana de uso es compartida (regla: no pasar del 60 %): ante un límite de uso se para sin reintentar y se reanuda con --carpeta. La API de Anthropic (SDK oficial `anthropic`, ANTHROPIC_MODEL, por defecto claude-opus-5-5) queda como alternativa opcional con CLAUDE_BACKEND=api; el paquete sigue en requirements.txt porque es ligero y así la alternativa funciona cambiando una línea de .env.
- 2026-12-01: las reglas de estilo del guion viven en un archivo de prompt versionado (pipeline/guion/prompt_sistema.md, «version» en la primera línea), no en el código, para poder ajustarlas sin programar; cada guion_meta.json anota la versión y el hash del prompt, y prompt.md guarda el texto exacto enviado. Claude devuelve el guion junto con la pistola de Chéjov (objeto, planteamiento y cumplimiento literales) y la lista de afirmaciones, para poder comprobar la estructura y preparar la verificación futura; el formato de respuesta va en un archivo aparte por vía (formato_cli.md: JSON con esquema; formato_api.md: bloques <guion> y <meta>).
- 2026-12-01: la longitud se pide en palabras: minutos × 150 palabras/minuto (locución en español), ajustable por canal con reglas.extra.palabras_por_minuto. Los minutos salen de reglas.duracion_objetivo (un rango «8-10 min» se toma por su punto medio) o de --minutos.
- 2026-12-01: la comprobación automática del guion (frases de instructor, palabras prohibidas, longitud ±15 %, frase de cierre, posición de la pistola de Chéjov) solo avisa y no bloquea; la verificación de datos será un paso aparte. Regenerar en la misma carpeta guarda la versión anterior como *.anterior-<fecha>, y la clave se comprueba antes de crear la carpeta del vídeo.
- 2026-12-01: la verificación de datos es un paso aparte, después del guion, y la hace también Claude vía Claude Code con la suscripción, pero con WebSearch y WebFetch como únicas herramientas (--tools y --allowedTools) y un máximo de turnos. Para gastar poca ventana, como pidió Sergi: agrupar las afirmaciones por tema y hacer una o dos búsquedas amplias por grupo, nunca una por frase (de 4 a 12 en total). Lo que no se confirma se corrige con una versión verificada o se elimina reescribiendo la frase. guion.md nunca se modifica: el resultado va a guion_verificado.md, para poder comparar siempre.
- 2026-12-01: no se confía en las fuentes que declara el modelo. Claude Code se llama con --output-format stream-json y el programa recoge las URLs que de verdad aparecieron en los resultados de búsqueda o en las páginas abiertas; cualquier fuente que no esté ahí, o que no sea una URL, se avisa. Se prueban además unos cuantos enlaces. Todo son avisos, no bloquean, y quedan en verificacion.md.
- 2026-12-01: guardia de la ventana de uso compartida. El stream de Claude Code trae la ocupación de las ventanas de 5 horas y de 7 días; se guarda en salida/.uso_claude.json y, si la última lectura supera CLAUDE_USO_MAX (0.60, la regla de Sergi) y la ventana aún no se ha reiniciado, no se vuelve a llamar a Claude hasta que se reinicie. Un estado «rejected» o un mensaje de límite paran sin reintentar.
- 2026-12-01: prompt de verificación v2. La v1, con esfuerzo low, hizo una sola búsqueda para todo el guion y dio por buenos detalles sin comprobarlos. La v2 exige extraer frase a frase (también anécdotas y aproximaciones temporales, comprobadas contra el año actual), al menos una búsqueda por grupo, abrir la página si el fragmento no muestra el detalle, y no marcar como verificado lo que solo coincide en el tema. El código avisa si las búsquedas se quedan cortas para el número de grupos.
- 2026-12-01: la locución se hace con OpenSpeaker (ai33), voz de ElevenLabs a través de su biblioteca unificada y modelo eleven_multilingual_v2 por defecto. La voz de cada canal está en su YAML y se lee de la configuración actual del canal (no de la copia de estado.json), porque la voz se suele elegir después de crear el vídeo.
- 2026-12-01: control de calidad del audio objetivo y automático: ffmpeg (silencedetect y duración) más la transcripción que devuelve OpenSpeaker (~0,17 créditos/carácter más) comparada con el texto. Sin transcripción solo se detectan los cortes por duración y huecos. Máximo dos intentos (el primero y un reintento); después se para y se avisa, porque un audio defectuoso estropea todo lo que va detrás.
- 2026-12-01: los créditos de OpenSpeaker solo se gastan con permiso de Sergi: el comando no genera nada sin --confirmar y --estimar muestra antes el coste. Se mide el saldo (GET /v1/credits, gratis) antes y después de cada intento.
- 2026-12-01: regla de reutilización (pedida por Sergi): ningún paso de pago se repite si su resultado guardado sigue siendo válido, aunque se relance el proceso completo por otro motivo. Cada paso guarda una «huella» de su resultado (archivo, tamaño, sha256 y las entradas que lo determinan: huella del texto, voz, modelo, velocidad…) con pipeline/video.huella_resultado, y antes de rehacerse la compara con comprobar_reutilizable. Solo se rehace si el archivo falta o está dañado, si no pasó su control, si cambió alguna entrada o si se pide --forzar; nunca se reutiliza en silencio algo generado con otro texto u otra voz. Reutilizar no necesita --confirmar (no gasta); regenerar sí. El futuro comando del proceso completo debe llamar a cada paso a través de su función normal (generar_locucion, etc.), que ya hace esta comprobación, y no saltársela; los pasos nuevos de pago (imágenes, vídeo, avatar) deben seguir la misma regla.
- 2026-12-01: la ficha de YouTube (título, descripción, etiquetas) y los textos de la miniatura salen de UNA sola llamada a Claude (Claude Code, suscripción, esfuerzo low) para gastar poca ventana. Las reglas duras (sin adornos, sin «#», ≤ 500 caracteres de etiquetas, etiquetas fijas primero, título ≤ 100) las impone el código, no se confía en el modelo. Las fuentes de la descripción las añade el código desde verificacion.json (solo de datos verificados o corregidos).
- 2026-12-01: miniatura = fondo de un proveedor enchufable + texto compuesto con Pillow. El texto nunca lo dibuja la IA (se equivoca con las letras y no se puede retocar): así se cambia el hook gratis sin pagar otro fondo. Proveedor por defecto «local» (gratis, sin IA) porque en el ordenador no hay clave de imagen; los de pago (openspeaker, gemini, fal) solo gastan con --confirmar. El texto grande es un gancho de 2-4 palabras, no el título.
- 2026-12-01: los subtítulos se sacan de los tiempos por palabra que ya da la transcripción de la locución (gratis), alineados con el texto del guion para que la ortografía y las cifras sean las del guion. Normas: ≤ 2 líneas de 42 caracteres y 1-7 s por bloque.
- 2026-12-01: los archivos que Sergi puede retocar a mano antes de subir (titulo.txt, descripcion.txt, etiquetas.txt, .srt/.vtt) nunca se pisan al relanzar: se guarda el sha256 de lo que escribió el programa y, si el archivo ya no coincide, se conserva y se avisa. --forzar lo rehace guardando la versión editada como *.editado-<fecha>.

## Miniaturas con Grok Imagine y con ChatGPT (2026-12-01)
- Sergi autoriza Grok Imagine y ChatGPT para las miniaturas. La IA hace solo el fondo sin texto; el texto lo pone siempre el código.
- `grok`: API de xAI con XAI_API_KEY (de .env), modelo grok-imagine-image-2.0 a 1K, ~0,04 USD por imagen. Es de pago: solo genera con --confirmar y el fondo se reutiliza por huella.
- `chatgpt`: con la suscripción de ChatGPT de Sergi, sin clave de API, a través del CLI oficial de Codex (`codex exec` con su herramienta de imágenes), igual que Claude va por Claude Code. No cobra aparte, así que no pide --confirmar; si salta el límite de uso se para sin reintentar. Requiere que Sergi inicie sesión una vez (`codex login`).
- El canal prueba usa `grok` por defecto (`reglas.miniatura_proveedor`).
- Variantes (`--variantes N`): cada IA tiene su carpeta y sus propias ideas (Sergi quiere una lluvia de ideas con estilos distintos, no la misma idea en tres IAs). Las ideas van en un conceptos.json editable; el texto lo sigue poniendo el código. variantes.json se guarda tras cada tanda para que una interrupción no obligue a pagar otra vez lo ya generado.
- ChatGPT por Codex con la sesión ya guardada en CODEX_HOME (método de Atlas): `codex exec --json -m gpt-6.1-sol -c model_reasoning_effort=medium -c approval_policy="never" -s workspace-write`, 2-3 imágenes por llamada, y parada limpia ante el límite de uso.

## Estilos visuales guardados: plastilina y tilt_shift (2026-12-01)
- A Sergi le encantaron las miniaturas 21 (diorama de plastilina) y 28 (tilt-shift de maqueta) de Nano Banana Lite y quiere guardarlas como estilos para renderizar vídeos enteros si el stickman no convence.
- Se guardan como estilos del registro (estilos/<nombre>/) con un visual.yaml genérico (no ligado al verdugo): prompt_base con {escena}, negativo, notas y referencia. Así cualquier canal los elige con «estilo: plastilina» o «estilo: tilt_shift».
- Proveedor recomendado: nanobanana_flow (Nano Banana Lite en Flow, gratis, importado a mano); grok y chatgpt como alternativa por script. El montaje del vídeo con estos estilos queda para la fase de render.

## 10 miniaturas por IA, siempre (2026-12-01)
- Sergi quiere poder elegir siempre: el paso de miniatura hace, además de la principal, 10 variantes por cada IA del canal (configurable con reglas.miniatura_variantes y reglas.miniatura_proveedores).
- Las ideas no se repiten entre IAs: una lluvia de ideas en una sola llamada a Claude reparte estilos distintos según lo que mejor hace cada una; las ideas ya guardadas se respetan y se le pasan para no repetirlas.
- Grok se usa por la web (Grok Imagine incluido en su cuota mensual), igual que Nano Banana por Flow: el sistema deja los prompts listos para pegar y compone los ganchos cuando se importan los fondos. La API de pago de Grok queda como alternativa con --confirmar. Lista por defecto: grok_imagine_web, chatgpt, nanobanana_flow.
- Un proveedor que no puede (sin --confirmar, límite de ChatGPT, error) no para a los demás, y una variante pendiente de importar no cuenta como error.
- Miniatura principal: por defecto chatgpt (suscripción, gratis) en el canal prueba y en la plantilla; la API de Grok queda solo como alternativa con --confirmar.

## Panel web local y cola (2026-12-01)
- Biblioteca estándar (http.server), sin dependencias nuevas; escucha solo en 127.0.0.1 y rechaza peticiones con otro Host (DNS rebinding). Sin login: solo lo ve este ordenador.
- Cada paso se lanza con su comando del pipeline en un subproceso: así se respetan las mismas reglas (--confirmar, reutilización por huella) y un fallo no tumba el panel.
- Relanzar nunca rehace un paso marcado como hecho en estado.json; lo pagado además se reutiliza dentro de cada comando. Los pasos de pago solo con «aprobar pasos de pago» por vídeo.
- El estado de la cola va en estado.json («panel») y solo se escribe cuando no corre ningún comando de ese vídeo, para no pisar sus escrituras. Al arrancar, «en_curso» pasa a «interrumpido».

## Costes, gasto y panel siempre en marcha (2026-12-01)
- El desglose se recalcula desde los .json que ya deja cada paso (no se suma a mano): así relanzar no cuenta dos veces. Lo reutilizado sale a 0 y el coste original se conserva (el de una variante de Grok reutilizada se estima con el precio de lista).
- No se inventan precios: la voz va en créditos de ai33 hasta que se configure OPENSPEAKER_EUR_POR_CREDITO. USD_EUR por defecto 0,86 (aproximado, marcado como tal).
- Resumen siempre con dos campos lado a lado, 7 y 30 días (elección de Sergi). Un gasto raro pausa la cola (no lo que ya corre) hasta que Sergi lo revise.
- Autoarranque con tarea programada del usuario en vez de servicio de Windows: no pide administrador y corre en su sesión (necesita sus logins de Claude/ChatGPT).

## Control de gasto desde el principio (2026-12-01)
- Agentes = cualquier cosa que gasta ventana de suscripción (Claude Code, Codex, navegador). Máximo global por
  archivos con bloqueo del SO en salida/.agentes/: funciona entre procesos y en Windows, y un proceso muerto
  libera su hueco solo. Por defecto 2 (Sergi comparte las ventanas con otros agentes).
- Verificación: el guion va ENTERO (verificar a medias no sirve). Ficha y lluvia de ideas: extracto repartido con
  tope; para guiones de hasta ~10 min la ficha recibe lo mismo que antes (sin cambio de calidad).
- Un límite de cuota o un corte de conexión NO es un error: se pausa con hora de reanudar y se relanza solo; los
  puntos de control evitan repetir lo pagado. Por afirmación no se puede: la verificación es UNA llamada.
- La estimación de % de ventana es orientativa: la ventana es compartida; se calibra con lo que sube en cada llamada
  y, hasta tener medidas, con un supuesto visible (10 $ equivalentes = ventana llena).

## Marca de agua y metadatos (2026-12-01)
- La marca con el nombre del canal se quema en los píxeles en el encode final compartido
  (`pipeline/exportacion.py`), en la misma pasada que los subtítulos si se queman ahí; no va
  en una pista de superposición fácil de quitar. Alterna de posición cada 20–40 s con un
  fundido corto, con un ciclo algo variado pero determinista por semilla del vídeo, y evita
  la franja de subtítulos y el tercio inferior derecho (sello de lacre).
- El nombre del canal (y la URL de YouTube, si está configurada) se escribe también en los
  metadatos del archivo (title, artist, copyright, comment).
- Cada canal puede apagarla o ajustar texto, intervalo y opacidad en `marca_agua`. Si el
  nombre del canal stickman no está confirmado, se usa el nombre configurado y se avisa.

## Incidencias y reglas fijas (2026-12-01)
- El proceso de incidencias forma parte de la generación de cada vídeo. Cuando un vídeo o una fase no sale
  como se esperaba (fallo automático, excepción, control de calidad o aviso de Sergi), se registra primero
  (qué se esperaba, qué ha pasado, momento exacto). Antes de corregir nada se explica la causa; si falta,
  la incidencia se queda abierta y no puede pasar a arreglo. Luego se decide si fue puntual o una regla fija.
- Si es regla fija, se añade a `docs/REGLAS_FIJAS.md` (número, fecha, incidencia de origen, la regla y cómo
  se exige), al registro `docs/reglas_fijas.json` y a un test de regresión. `pipeline/reglas.py` se ejecuta
  antes de cada fase y antes de publicar; si un comprobador falla, el pipeline se niega a seguir.
- Las reglas R-01 a R-09 recogen decisiones ya tomadas: no pasar del 60 % de las ventanas de Claude/ChatGPT;
  suscripción y no API; el gasto de ai33 exige el OK de Sergi; reutilizar la biblioteca stickman; los cambios
  para abaratar el motor se adoptan solo tras una A/B aprobada; reanudar desde el punto de control, nunca
  desde cero; respetar el máximo de agentes; secretos solo en `.env` y nunca impresos; las anomalías de gasto
  sin revisar bloquean los vídeos nuevos.
- R-10 (petición de Sergi, 2026-12-01): antes de aplicar cualquier mejora o cambio se analiza si afecta a otros canales o estilos que ya funcionan y si hay riesgo de romper algo; si lo hay, primero una prueba aislada (rama, flag o vídeo de prueba). Plantilla en `docs/cambios/IMPACTO.md`.
