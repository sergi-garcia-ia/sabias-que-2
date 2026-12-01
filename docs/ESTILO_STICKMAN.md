# Estilo «stickman avanzado» · guía de estilo del canal

Esta guía recoge todas las decisiones visuales, de ritmo, de texto y de música del estilo `stickman`, para que cada vídeo nuevo las **reutilice** en vez de inventarlas. Los valores que usa el programa están en `estilos/stickman/estilo.yaml`, y lo que pone aquí y lo que pone allí tiene que coincidir.

**Fuente de verdad del dibujo:** la skill de Claude `stickman-avanzado`, definida por Atlas. Está en `~/.claude/skills/stickman-avanzado/` y hay una copia en `/workspace/claude_stickman/stickman-avanzado/`. Las reglas fijas están en su `SKILL.md`, y el detalle en `references/estilo_personajes.md`, `estilo_entorno.md`, `animacion.md` y `metodo_svg.md`. El análisis del canal de referencia, The Curious Stick (kiqiQzn12rc), está en `/workspace/youtube/style/kiqiQzn12rc/`. El ejemplo aprobado por Sergi, del mismo tema, es `/workspace/youtube/style/stickman_ejemplos/medieval/animacion/clip_verdugo_final_v2.mp4`. Si esta guía y la skill no coinciden, manda la skill.

Vídeos de prueba del estilo (el verdugo, 2:30), en `salida/prueba/2026-12-01_como-era-vivir-siendo-verdugo-en-la-edad-media/03_montaje/`:
- v1 `prueba_stickman.mp4`: dibujo SVG propio (motor determinista).
- **v2 `prueba_stickman_v2.mp4` (actual)**: planos desde la tabla `planos.csv` e ilustraciones de ChatGPT (§12–§15). Hoja de contactos `prueba_stickman_v2_hoja_contactos.jpg`; apoyo en `03_montaje/v2/`.

## 1. Decisiones de Sergi (1 dic 2026)
| Tema | Decisión | Dónde está |
|---|---|---|
| Duración de los vídeos del canal | **8–12 min**. El guion apunta al punto medio, 10 min | `estilo.yaml → canal.duracion_objetivo`; en el canal, `reglas.duracion_objetivo: "8-12 min"` |
| Subtítulos | **Sí, quemados en la imagen**, con el diseño de la §6 | `estilo.yaml → subtitulos.quemados: true`; en el canal, `reglas.subtitulos_quemados: true` |
| Música | **Según el tema de cada vídeo**, siempre sintetizada en local (nunca de bancos de música) | `estilo.yaml → musica.moods` (§7) |
| Dibujo | Todo se redibuja desde cero (SVG o generador). **Nunca** un filtro sobre una foto | skill, «Regla de oro» |
| Activos | **Antes de crear algo, se busca en la biblioteca**. Solo se crea desde cero lo que no existe (§9) | `biblioteca/indice.yaml` |
| Imagen→vídeo | Los clips de pago **no se usan** sin el OK de Sergi. Mientras tanto todo es cámara de montaje | `estilo.yaml → camara.imagen_a_video: false` |
| Motor de imagen (1 dic 2026) | **ChatGPT a través de Codex** (suscripción, nunca API), con UNA hoja de personaje + como mucho UNA referencia de escenario por llamada. Elegido frente al generador del bot (solo lo puede lanzar el bot) y a Grok Imagine web (con dos referencias duplicó al verdugo) | `estilo.yaml → ilustracion`, `motor/chatgpt.py` (§14) |
| Planos desde una tabla (1 dic 2026) | **La mayoría de planos salen de una tabla de datos** (una fila = un plano) con tipos de plano reutilizables; código a mano solo para planos `especial` | `03_montaje/planos.csv`, `biblioteca/tipos_plano.yaml`, `motor/tabla.py` (§12, §13) |
| Abaratar el motor (1 dic 2026) | **Ningún cambio para ahorrar se adopta sin prueba A/B**: mismo fragmento, las dos hojas de contacto, y **Sergi elige**. Tras la A/B del verdugo, Sergi adoptó el perfil `ahorro` (1 dic 2026). El método A queda como `calidad` (`STICKMAN_PERFIL=calidad`) | `estilo.yaml → ilustracion.perfil/perfiles`, `motor/ab.py` (§15) |

Para que un canal nuevo use este estilo: `estilo: stickman` y, en `reglas`, `duracion_objetivo: "8-12 min"` y `subtitulos_quemados: true`. `canales/prueba.yaml` no lo he cambiado, porque ese canal usa otro estilo.

## 2. Paleta (HEX)
Es la paleta de la skill, que es oscura y fría: mucho azul pizarra de noche, marrón barro y gris niebla, con acentos rojos y de fuego. **El protagonista es lo más saturado del cuadro.**

| Uso | HEX |
|---|---|
| Tinta (todo contorno) | `#030202`, negro cálido, nunca azulado |
| Cara y guantes | `#FCFCFC` · media luna `#D7D6D4` · de noche `#A6B1C4` · boca abierta `#CB8A8A` |
| Verdugo (protagonista) | capucha `#A8322B` / sombra `#7E231F` · jubón `#5A4E44` · calza roja `#7E2A25` · calza parda `#4E3D34` · zapatos `#4A3628` |
| Plaza de día (cielo cubierto) | cielo `#C9CBCB` con bandas `#BEC1C2` y `#C4C6C7` · yeso `#E6DABE` / sombra `#C9BC9C` · vigas `#4A3628` · teja `#8E4B3A` / `#6E3A2E` · adoquín `#8A7E6E`–`#9E927F`, juntas `#4A4238` |
| Interior de noche | piedra `#4A5566` / `#3E4857`, juntas `#2C3440` · madera `#3B2E25` / `#2A211B` · tablones `#5A4636` · cielo `#101824` · río `#1D2934` |
| Fuego (único acento cálido de noche) | `#D9822B` · `#E6C066` |
| Mapas y esquemas | papel `#F0E7CE` · rojo `#B7322B` · oliva `#545B35` · dorado `#E6C066` · ríos `#6C7F8E` |
| Cartelas | papel `#F0E7CE` · filete `#D9CBA6` · tinta `#030202` · acento `#B7322B` |

Perspectiva atmosférica: el fondo se mezcla entre un 30 y un 55 % hacia el gris del cielo (`svgkit.mezcla`). No hay degradados (el cielo va como mucho en 2–3 bandas planas), ni desenfoque, ni brillos. Tampoco sangre, heridas ni cadáveres: la violencia se cuenta con objetos (el hacha, el cadalso, la espada envainada).

## 3. Trazo
El grosor va en px a 1080 de alto, en el tamaño del plano general:

| Plano | Contorno | Líneas interiores |
|---|---|---|
| Primer plano o protagonista | **5** | 2,5 |
| Plano medio (casas, cadalso, pozo) | **4** | 2 |
| Fondo (iglesia, tejados lejanos, gente diminuta) | **2** | 1,5 |

Las uniones y los extremos son redondeados. En los primeros planos (zoom de encuadre) el trazo crece con la cámara, como en la referencia.

## 4. Personajes
- **Fórmula fija** (skill §1): cabeza en círculo blanco con media luna gris (variante Golden History, la del proyecto; no se mezcla con la cara plana de Ink Story). Ojos de punto negro ovalados, sin blanco ni brillo. **Las cejas finas llevan la expresión.** Nariz en «c» y boca de una sola línea. Los adultos miden **4,5 cabezas** y los niños 3. Las manos son **guantes blancos de 4 dedos**. Brazos y piernas son tubos sin codos. La ropa y los objetos llevan más detalle que el cuerpo.
- Los personajes se distinguen solo por el pelo, la ropa, el tocado y el color, **nunca por la forma de la cara**.
- **Expresiones intercambiables:** cada SVG trae varios `<g id="cara_<emoción>">` y el motor deja visible una sola. Las emociones permitidas son `neutro`, `serio`, `triste`, `sorprendido`, `contento`, `desprecio`, `miedo` y `ordenando`. La tabla de cejas y bocas es la de la skill.
- **Formato** (`biblioteca/CONTRATO_ACTIVOS.md`): viewBox 800×1000 y fondo transparente. La suela va en y = 915 y el centro en x = 400. El personaje mira a la derecha, y el motor lo voltea para mirar a la izquierda.
- **Reparto del verdugo**, que se reutiliza: `franz_pie` (de pie con el hacha en el suelo), `franz_camina`, `franz_escribe` (en el taburete, con el cuaderno y la vela), `heinrich` (leñador), `margrave` (noble que señala), `consejero` (toga negra y bolsa del sueldo), `vecino` y `vecina` (gente del pueblo).
- **Composición:** el protagonista ocupa entre el 60 y el 95 % del alto en los planos de personaje. Los secundarios van más apagados y detrás. La multitud se dibuja como figuras de ~3 % del alto.
- **Nunca** se acerca un objeto a la cara ni se cambia el agarre (lección del clip aprobado). Los cambios grandes de pose se hacen **cambiando de dibujo en el corte** (`franz_pie` → `franz_camina`), sin animar entre ellos.

## 5. Escenarios (un par por vídeo, con mucho detalle)
Sergi pidió «un par de escenarios». Se reutilizan en muchos planos con otro encuadre, otros personajes y otra cámara.

| id | Qué es | Forma y capas | Zonas libres para actores (x) |
|---|---|---|---|
| `plaza` | Plaza de Núremberg, día cubierto | 3840×1080 (2 pantallas, para paneos). **Fondo:** cielo en bandas, nubes de bolas, iglesia gris pálida con campanario, tejados lejanos y vecinos diminutos. **Medio:** 6 casas de entramado (planta baja de sillares, dos pisos de yeso con vigas y aspas, tejado de dos aguas con hiladas, chimenea), letreros de taberna, barriles, cadalso con escalera (plataforma en y≈690) y pozo con polea. **Primer plano:** adoquines dibujados uno a uno, más grandes y con más trazo hacia abajo | 150–1500 · 1700–2400 · 3000–3300 |
| `casa` | Casa del verdugo junto al río, de noche | 2880×1080. **Fondo:** muro de sillares azul pizarra, vigas y postes. **Medio:** ventana al río (luna, ciudad lejana con ventanas encendidas, puente), estantes de remedios, huesos de estudio y vendas (es sanador), libros, espada envainada colgada, chimenea con **fuego quieto** (el único acento cálido) y banco y arcón. **Primer plano:** tablones con la mancha plana de luz del fuego | 1050–1650 · 1850–2250 |

Más el **20 % de mapas o esquemas** en papel: `mapa_imperio` (sur del Sacro Imperio: ríos, bosques de arbolitos, Alpes, límite discontinuo rojo, ruta Hof→Núremberg y puntos con id para rotular) y `dinastias` (árbol de 3 generaciones con cabecitas de la fórmula y la espada como eje). Ninguno lleva texto, porque los rótulos los pone el motor.

Los dibuja `estilos/stickman/biblioteca/generadores/` (plaza, casa, diagramas). Es determinista: la misma semilla da el mismo SVG. Los personajes los dibujó Claude con la skill.

## 6. Texto en pantalla
| Elemento | Regla |
|---|---|
| **Cartela** (frases clave y cifras) | Papel `#F0E7CE` con marco de tinta de 5 px, filete interior y **sombra dura** desplazada 9 px, sin difuminar. **Cinzel Bold** (OFL, en versalitas por diseño) a 64 px, que baja hasta 40 si no cabe. Como mucho 3 líneas y el 62 % del ancho. `*palabra*` sale en el acento rojo, para cifras y palabras clave. **Siempre en la franja superior** (arriba a la izquierda, al centro o a la derecha), nunca en el tercio inferior. **Nunca tapa una cara**: el motor (`render.posicion_cartela`) prueba la posición pedida y luego las otras dos, al principio y al final del movimiento de cámara; si ninguna queda libre, deja un aviso en `render.json → render.avisos` y hay que reencuadrar el plano (en primeros planos, el sujeto en un tercio y la cartela en el otro). Frase corta, de ≤ 6 palabras si se puede. **Entrada «pop»** de 6 fotogramas (opacidad 0→1, escala 1,10→1,00, sube 8 px, ease-out) y sale con un fundido de 5 fotogramas o en el corte |
| **Etiqueta de nombre** | Tira de papel `#F5F2E6` con marco de 4 px, sombra dura y flecha hacia el personaje. Cinzel Bold de 40 px. Va sobre la cabeza y la sigue con la cámara. Entra con «pop» en la primera mención del nombre |
| **Rótulos de mapa** | Cinzel de 38 px en tira de papel, pegados al punto (id del SVG). Se mueven con el mapa |
| **Subtítulos (quemados)** | **Alegreya Sans Bold** (OFL) de 50 px, blanco de la cara `#FCFCFC` con **contorno de tinta de 5 px**, sin caja ni sombra difusa. Centrados, con la base a 64 px del borde inferior, como mucho 2 líneas equilibradas y el 78 % del ancho. Salen del `.srt` del vídeo (`07_subtitulos/subtitulos.<idioma>.srt`), recortados y desplazados al tramo montado. Como las cartelas van siempre arriba, no chocan |

Las fuentes están en `estilos/stickman/fuentes/` con sus licencias OFL, así que funcionan igual en Windows.

## 7. Música según el tema
Siempre **sintetizada en local con numpy** (`motor/musica.py`): bordón, cuerdas de sierras desafinadas con paso bajo, laúd y pizzicato de armónicos que se apagan, tambor de marco o de guerra, campana inarmónica, metales y una reverberación por convolución. Nada descargado. Es determinista: la semilla es el id del vídeo.

**Del tema al mood:** `elegir_mood(guion)` cuenta en el guion las palabras clave de cada mood y elige el que más coincide. Si empatan, gana el primero de `estilo.yaml`, y si no hay ninguna coincidencia, `misterio`. El plan puede forzarlo con `"mood": "..."`.

| Mood | Cuándo (palabras clave) | Tempo · tónica · modo | Instrumentos |
|---|---|---|---|
| `medieval_oscuro` | Edad Media, verdugo, inquisición, peste, castillo, caballero, monje, hereje, tortura, bruja… | 62 · Re · eolio | bordón, cuerdas, laúd, tambor de marco, campana |
| `epico_antiguo` | Roma, legión, Grecia, Esparta, batalla, guerra, imperio, vikingo, asedio… | 84 · Do · dorio | bordón, cuerdas, metales, tambor de guerra |
| `misterio` | misterio, enigma, desaparición, crimen, secreto, maldición, leyenda… | 56 · Mi · eolio | bordón, cuerdas, campana |
| `oriental_antiguo` | Egipto, faraón, pirámide, Babilonia, Persia, otomano, desierto… | 70 · Re · frigio dominante | bordón, laúd, tambor de marco |
| `curioso_ligero` | curiosidades, inventos, ciencia, comida, costumbres, higiene, juegos… | 96 · Fa · mayor | laúd, pizzicato, campana |
| `industrial` | siglo XIX, revolución industrial, fábrica, ferrocarril, vapor, obreros… | 76 · La · eolio | bordón, cuerdas, pizzicato, tambor de marco |

El verdugo da `medieval_oscuro`, con 13 coincidencias.

**Mezcla:** la voz va siempre delante. La música se ajusta a 21 dB LUFS por debajo de la voz y lleva **ducking** con la voz como sidechain (umbral 0,03, ratio 6, ataque 30 ms, liberación 450 ms). La mezcla se normaliza a **−13 LUFS integrados** con pico ≤ −1 dBTP (loudnorm en dos pasadas a −1,5 dBTP, para que tras codificar en AAC quede por debajo de −1: en la prueba, −1,3), porque la referencia mide −13,3 LUFS. La música entra en 2,5 s y se apaga en los 3 últimos.

## 8. Animación, cámara y ritmo
- **30 fps, 1920×1080, H.264.** Si alguna fuente va a 24 fps, se duplican fotogramas. **Nunca se interpola**, porque deja fantasmas.
- **Unos 11 planos por minuto**, con una mediana de 4,6 s (entre 2,5 y 8 s): 80 % ilustración y 20 % mapas o esquemas. Se corta justo antes de la frase que cambia de idea.
- **Cámara de montaje** (receta de `scripts/zoom_camara.py`, en `motor/camara.py`):
  - zoom «in» ×1,055 con ease-in-out cúbica que **acaba al 70 % del plano** y después se queda quieto;
  - `clave` ×1,24 en los planos clave, como mucho uno de cada diez;
  - zoom «out» 1,10→1,00 en ~5 % de los planos;
  - paneos sobre las panorámicas, con su propio tramo y easing.
  
  No hay shake ni rotación.
- **Corte seco** entre planos. **Fundido a negro solo entre bloques** del guion (0,4 s) y al final (1,2 s).
- Los gestos y los cambios de pose se hacen **cambiando de dibujo en el corte**. El fuego, el humo y los árboles se quedan quietos. No hay lip-sync ni parpadeo.
- Imagen→vídeo (clips de ~5 s con un solo movimiento, cámara fija y la plantilla de prompt de `animacion.md`) **solo con el OK de Sergi**, porque es de pago. El motor ya admite un clip como fuente (está pendiente de conectar). Sin él, se puede animar por piezas el SVG (`data-pivot`, skill §6 de `animacion.md`).

## 9. Reutilizar antes de crear (regla de Sergi)
Construir activos visuales nuevos es, con diferencia, lo más caro del proceso. Por eso, **para cada vídeo nuevo y antes de crear cualquier escenario, personaje u objeto**:
1. Se listan las necesidades visuales del guion (`Necesidad`: tipo, etiquetas, época y descripción).
2. `motor/biblioteca.py → emparejar()` las cruza con `biblioteca/indice.yaml`, con una puntuación de 0 a 1: 60 % etiquetas, 25 % descripción y 15 % época o tema, y el tipo tiene que coincidir.
   - Con **≥ 0,45** se reutiliza.
   - Entre **0,25 y 0,45** es dudoso y lo juzga Claude con una llamada corta (`plan.juez_claude`), que puede decir que no.
   - Por debajo, **se crea**.
   
   Un activo puede cubrir muchas necesidades.
3. Solo lo que sale «crear» se encarga a Claude con la skill (`plan.encargo_dibujo()`), y antes se mira si basta con una **variante barata**: otra cara del mismo SVG, voltearlo o recolorear uno que ya existe, como `vecino` sale de `heinrich` y `vecina` de `consejero`.
4. Cada activo nuevo se **registra** en el índice con id, tipo, archivo, etiquetas, época, tema, descripción, variantes (caras o poses), vídeo de origen, fecha y cómo se hizo.
5. Cada vídeo guarda en `03_montaje/activos.json` y `activos.md` qué ha **reutilizado** y qué ha **creado** (recuentos). `03_montaje/montaje_costes.json` lleva esos recuentos para el desglose de `costes.md`.

En la prueba del verdugo, que fue el primer vídeo, se crearon 12 activos y no se reutilizó ninguno, porque la biblioteca estaba vacía. Desde ahora, un vídeo medieval parecido debería salir casi todo reutilizado.

## 10. Cuándo reutilizar o adaptar
**Mismos temas o parecidos** (Edad Media o Moderna en Europa central, oficios, justicia, vida urbana): se reutiliza **todo**, es decir, la paleta, el trazo, las fuentes, la música `medieval_oscuro`, los escenarios `plaza` y `casa` y los personajes. Lo nuevo es solo lo que el guion necesite de verdad, como un personaje concreto o un mapa de otra región.

**Si cambia el tema, la época o la región**, se pasa esta lista antes de reutilizar nada. Con un «no», ese elemento se adapta o se crea, y el resto se sigue reutilizando:

| # | Comprobación | Si es «no»… |
|---|---|---|
| 1 | ¿La **arquitectura** del escenario es de la misma época y región? (Entramado alemán ≠ Roma, Japón o el Oeste americano) | escenario nuevo con la misma gramática de capas y trazo |
| 2 | ¿La **ropa y los tocados** de los personajes son coherentes con la época? | variante de ropa o personaje nuevo. La fórmula de la cabeza **no cambia nunca** |
| 3 | ¿Los **objetos y las armas** son de la época? (El hacha y la espada de ejecución no valen para el siglo XX) | objeto nuevo |
| 4 | ¿La **luz y el clima** encajan? (Plaza de día cubierto, interior de noche; un desierto pide arena `#E5C18A` y cielo claro) | otra variante de luz del escenario, por gradación global. Nunca degradados |
| 5 | ¿El **mood musical** sale bien de las palabras clave? | se fuerza `"mood"` en el plan o se añade un mood nuevo a `estilo.yaml` |
| 6 | ¿Hay **mapa** de la zona? | mapa nuevo con la misma gramática (papel, ríos, puntos con id, sin texto) |
| 7 | ¿El **tono** sigue siendo divulgativo y sin gore? | si el tema es más ligero, se puede subir la luz y usar `curioso_ligero`, sin tocar la paleta base de los personajes |
| 8 | ¿El espectador notaría una **incoherencia** si reutilizamos? | ante la duda, lo juzga Claude (`juez_claude`) y si no está claro se pregunta a Sergi |

**Lo que no cambia nunca con el tema:** la fórmula de la cara y los guantes, la tinta `#030202`, los grosores 5/4/2, el relleno plano con una sombra dura, la tipografía (Cinzel y Alegreya Sans), el ritmo (~11 planos/min, mediana de 4,6 s), la cámara (×1,055 hasta el 70 %) y la mezcla (−13 LUFS con la voz delante).

## 11. Cómo se usa
- Montar un vídeo: `pipeline.estilos.ejecutar_estilo(canal, guion, audio, carpeta)` con `estilo: stickman`, o directamente `estilos/stickman/estilo.py → generar()`.
- Si en la carpeta de montaje hay un `plan.json`, se usa ese, escrito por Claude o a mano. Si no, el planificador automático (`motor/plan.py → planificar`) hace uno básico desde los subtítulos y lo guarda para revisarlo.
- Salida en la carpeta del vídeo, en `03_montaje/`:
  - `<salida>.mp4`;
  - `fotogramas/*.png` y `hoja_contactos.jpg`;
  - `render.json` (ritmo, tiempos, mood y LUFS);
  - `activos.json` y `activos.md`;
  - `montaje_costes.json`;
  - `musica.wav`, `mezcla.wav` y `voz_tramo.wav`.
- Render en paralelo: los planos se reparten en tramos contiguos (`render.repartir`) que se codifican a la vez y se unen sin recodificar (concat de ffmpeg). `formato.procesos: 0` en `estilo.yaml` usa núcleos − 1 (máx. 6). En Windows funciona igual (multiprocessing con «spawn»), pero el script que llame a `generar()` debe ir dentro de `if __name__ == "__main__":`.
- Revisar un dibujo: `python -m estilos.stickman.motor.svg entrada.svg salida.png 960`.
- Regenerar los escenarios y diagramas: `python -m estilos.stickman.biblioteca.generadores`.
- Dependencias: `resvg-py` (rueda de pip, también para Windows), `numpy`, `Pillow`, `PyYAML` y `ffmpeg` en el PATH.
- Pruebas: `python -m unittest tests.test_estilo_stickman`.
- Pruebas de la tabla, ChatGPT (falso), reanudar, tope de uso, perfiles y A/B: `python -m unittest tests.test_stickman_tabla`.

- **Sello de lacre** (recurso recurrente del canal): regla, arte y tiempos en [`docs/RECURSO_SELLO.md`](RECURSO_SELLO.md); en la tabla, columna `sello` (§12). El render lo pega encima de cartela, etiquetas y subtítulos (`render.eventos_sello` + `sello.superponer`), el golpe (`biblioteca/sello/golpe_<variante>.wav`) se mezcla en el audio 0,1 s después de entrar, y `sello.validar_frecuencia` avisa si dos sellos van seguidos o a menos de 90 s (avisos en `render.json → sello` y en el informe de la tabla).
- **Exportación final** (marca de agua rotatoria quemada + metadatos del canal): `pipeline/exportacion.py`. En stickman **no pases `--srt`**: los subtítulos ya van quemados en el render.

## 12. Tabla de planos (una fila = un plano)
Regla de Sergi (1 dic 2026): para que el motor sea barato a largo plazo, **la mayoría de los planos se producen rellenando una tabla**, no escribiendo código por plano. La tabla es `03_montaje/planos.csv` (se abre con Excel o LibreOffice; separador `;` o `,`, se detecta solo; las filas que empiezan por `#` son comentarios). Junto a ella, `03_montaje/montaje.yaml` dice `salida`, `auxiliares` (subcarpeta de apoyo, p. ej. `v2`), `mood`, `duracion_s` y `fuente` (tramo de la locución). Si `planos.csv` existe, `generar()` la usa antes que `plan.json`.

| Columna | Qué lleva | Ejemplo |
|---|---|---|
| `id` | número o nombre único de la fila | `12` |
| `t0`, `t1` / `duracion` | segundos de inicio y fin (o duración); sin huecos ni solapes | `47.5`, `52.0` |
| `bloque` | bloque del guion (fundido solo entre bloques) | `1` |
| `tipo` | tipo de plano del catálogo (§13) | `plano_medio` |
| `personajes` | `clave[:expresión]`, separados por `,` `+` o `|`; el primero es el principal | `franz:neutro, consejero:serio` |
| `objetos` | objetos en inglés (obligatorio en `inserto_objeto`) | `a leather-bound notebook, a quill` |
| `escenario` | id de un escenario (ilustraciones) o de un mapa/esquema SVG (`mapa`, `diagrama_etiqueta`) | `plaza` |
| `accion` | qué pasa, en inglés (va al prompt) | `the councillor hands Franz a purse` |
| `texto` | cartela (`*palabra*` sale en rojo); en `tarjeta_texto`, la frase | `Un funcionario *necesario*` |
| `texto_pos` | `arriba_izq`, `arriba_centro`, `arriba_der` (si no, la del tipo; se aparta de las caras) | |
| `etiqueta` | rótulo con flecha; en `mapa`, `Texto@punto[:lado] | …` | `Hof@punto_hof|Núremberg@punto_nuremberg` |
| `camara` | `zoom` (×1,055 en S), `zoom_out`, `clave`, `fijo`, `pan_der`, `pan_izq`, `pan_arriba`, `pan_abajo` | `pan_der` |
| `encuadre` | `completo`, `izq`, `der`, `centro`, `arriba`, `abajo` o `cx/cy/ancho` en fracciones | `0.3/0.5/0.6` |
| `lado` | lado del sujeto en `primer_plano` (`izq`, `der`, `centro`) | `izq` |
| `imagen` | reutilizar: id de una ilustración de la biblioteca o `=N` (la de la fila N) | `=1` |
| `modulo` | solo `especial`: `motor/especiales/<modulo>.py` | `ejemplo` |
| `sello` | sello de lacre del canal: `mentira`, `giro` o vacío (regla fija en [`docs/RECURSO_SELLO.md`](RECURSO_SELLO.md)) | `giro` |
| `sello_t0` | segundos desde el inicio del plano en que se estampa (por defecto 0) | `0.5` |
| `nota` | libre (no se usa) | |

**Validación antes de gastar nada** (`tabla.validar_tabla`): tipo del catálogo, tiempos, columnas que exige el tipo (si la fila reutiliza `imagen`, no hace falta describirla), número de personajes del tipo, personajes con hoja o ficha en la biblioteca, expresiones conocidas (`estilo.yaml → ilustracion.expresiones`: neutro, serio, triste, miedo, sorprendido, enfadado, desprecio, ordenando, orgulloso, pensativo), escenario del tipo correcto, cámara, encuadre, `texto_pos`, `lado`, `imagen` existente o fila anterior, puntos del mapa que existen y módulo especial con `plano()`. Si hay errores, no se pide ninguna imagen.

**Personajes.** Con imagen: `tipo: hoja` (hoja de personaje PNG, p. ej. `hoja_franz`, `hoja_consejero`). Solo con descripción: `tipo: figurante` con `descripcion_en`; si lleva `necesita_hoja: true`, el motor encarga primero su hoja (fase 1) y luego la reutiliza siempre (así se hicieron `hoja_heinrich` y `hoja_margrave`).

## 13. Catálogo de tipos de plano (`biblioteca/tipos_plano.yaml`)
| Tipo | Genera | Personajes | Exige | Cámara / cartela por defecto |
|---|---|---|---|---|
| `plano_general` | ChatGPT | 0–6 | escenario | zoom · arriba_centro (deja libre el quinto superior) |
| `plano_medio` | ChatGPT | 1–3 | escenario, accion | zoom · arriba_centro |
| `primer_plano` | ChatGPT | 1 | escenario | zoom · cartela al lado opuesto del sujeto |
| `inserto_objeto` | ChatGPT | 0 | objetos | zoom · arriba_izq |
| `reencuadre` | 0 imágenes: otra cámara/encuadre sobre una imagen ya hecha | — | imagen | zoom · arriba_der |
| `mapa` | SVG de la biblioteca con rótulos en sus puntos | — | escenario | clave · arriba_izq |
| `diagrama_etiqueta` | SVG de la biblioteca + cartela | — | escenario, texto | zoom · arriba_centro |
| `tarjeta_texto` | cartela a pantalla completa (local) | — | texto | zoom |
| `especial` | código a mano en `motor/especiales/<modulo>.py` | — | modulo | la que devuelva |

Cada tipo de ChatGPT tiene una plantilla de prompt en inglés con `{escenario} {personajes} {accion} {objetos} {lado} {lado_opuesto}`. El prompt final se monta así: `base_estilo` (fórmula de la skill) + `paleta` (oscura y fría, sin sepia) + luz del escenario (`luces`) + plantilla del tipo + «exactly one of each character» + cómo usar la hoja y la referencia + `negativo` + «sin texto». Añadir un tipo nuevo = añadir una entrada al YAML (sin código).

**Reutilizar antes de crear.** Cada ilustración pedida tiene una clave estable (tipo + personajes con expresión + escenario + acción + objetos + lado). Si ya existe en la biblioteca con esa clave, o una muy parecida (mismo tipo, escenario y personajes, y acción parecida ≥ `umbral_reutilizar`), se reutiliza y no se pide nada. Si cambia la forma de los prompts, se sube `VERSION_PROMPT` en `motor/tabla.py`.

**Cuándo escribir un `especial`.** Solo si el plano no encaja en ningún tipo (p. ej. una animación con varias fases o un gráfico calculado). La plantilla es `motor/especiales/ejemplo.py`. Si un especial se repite en dos vídeos, se convierte en tipo del catálogo.

## 14. Ilustraciones con ChatGPT (Codex)
- Mismo mecanismo que `pipeline/miniatura/proveedores.py`: `codex exec --json` con el `CODEX_HOME` de la cuenta, `-i` con las referencias y el prompt por la entrada estándar. Nunca se lee `auth.json`; nunca API.
- Por llamada: **UNA hoja de personaje** (la del primer personaje que tenga hoja; los demás van descritos en texto) y **como mucho UNA referencia de escenario**. Si la referencia del escenario tiene personas (p. ej. `escena_plaza.png` de Atlas, con un verdugo) y el plano lleva personajes, se usa una versión vacía del escenario (`ref_<escenario>_vacia`, se encarga una vez en la fase 1). Así no se duplican personajes.
- Fases: 1 = hojas y referencias vacías; 2 = escenas.
- Huecos de agente globales (`AGENTES_MAX_PARALELO`, 2 por defecto): como mucho 2 llamadas a la vez.
- Antes de empezar se estima el % de la ventana de 5 h (`v2/estimacion_ilustraciones.json`) y, antes de cada llamada, se comprueba que no se pasará del 60 % (ni de la semanal). Si ChatGPT da el límite, se para sin reintentar.
- Reanudar: cada imagen se guarda en la biblioteca y se registra en `indice.yaml` al terminar (y en `.checkpoints/ilustraciones.json`); al relanzar no se repite nada.
- El % real se lee de los registros de sesión de Codex (`rate_limits`) y queda en `v2/ilustraciones.json` (inicio, fin y % medido por imagen).
- En el render, la imagen se recorta a la región de la cámara y se escala con LANCZOS, con una gradación global en frío (`ilustracion.gradacion`: saturación 0,86, sombras #1D2934, luces #DADFE6), porque las imágenes de ChatGPT tienden a salir cálidas.
- No se llama a Claude en el montaje de la tabla.

## 15. Abaratar el motor: siempre con prueba A/B (regla de Sergi, 1 dic 2026)
Antes de adoptar **cualquier** cambio pensado para abaratar el motor (modelo o razonamiento más barato, más imágenes por llamada, un modelo más barato para rellenar la tabla, menos agentes, lo que sea):
1. El método por defecto **no cambia** hasta que Sergi elige; el candidato se añade como **interruptor** (en ilustraciones: `estilo.yaml → ilustracion.perfiles`, con `ilustracion.perfil` o `STICKMAN_PERFIL=<perfil>`).
2. Se genera **el mismo fragmento** (5–6 planos) con los dos métodos: `motor/ab.py → correr(carpeta_montaje, filas, perfil_b)`. A son las imágenes del método por defecto (las de la biblioteca); B se guarda aparte en `03_montaje/ab/<perfil>/` y **no se registra** en la biblioteca.
3. Salen las dos hojas de contacto y una lado a lado: `03_montaje/ab/hoja_A_<perfil>.jpg`, `hoja_B_<perfil>.jpg` y `hoja_AB_lado_a_lado.jpg`, más `ab.json` (llamadas, tiempos y uso de cada uno).
4. **Sergi las compara y elige.** Solo entonces se cambia el perfil por defecto para los vídeos siguientes, y se anota aquí con la fecha.

Perfiles de ilustración hoy:
| Perfil | Razonamiento | Imágenes por llamada | % ventana 5 h / imagen (medido) | Estado |
|---|---|---|---|---|
| `ahorro` | low | hasta 3 (si comparten referencias) | ~0,5 % | **por defecto desde el 1 dic 2026** (Sergi lo eligió tras la A/B) |
| `calidad` | medium | 1 | ~1 % | el método A; se activa con `STICKMAN_PERFIL=calidad` (el alias `actual` también vale) |

Primera A/B (1 dic 2026, prueba del verdugo, planos 1, 2, 6, 8, 10 y 12):
- Hojas: `03_montaje/ab/hoja_A_actual.jpg`, `hoja_B_ahorro.jpg` y `hoja_AB_lado_a_lado.jpg`; números en `ab.json`.
- A (entonces el método actual, hoy `calidad`): 6 llamadas, ~76 s por imagen, ~1 % de la ventana de 5 h por imagen.
- B (`ahorro`): 4 llamadas, ~70 s por imagen, ~0,5 % por imagen.
- Calidad: a simple vista muy parecida.
- **Decisión de Sergi, 1 dic 2026:** adoptar B. El perfil por defecto pasa a `ahorro` y A queda como `calidad`. La estimación (`pipeline/estimar.py` y `ilustracion.pct_por_imagen`) usa 0,5 % por imagen.
